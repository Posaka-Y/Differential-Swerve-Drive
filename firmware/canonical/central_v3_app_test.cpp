#include "central_v3_app.h"
#include "drive_v3_app.h"
#include <cassert>
#include <cmath>
#include <vector>
extern "C" {
#include "led_status.h"
}

using namespace dsd;
using namespace central;
using namespace host;
namespace {
uint64_t now;
uint16_t seq;
uint32_t inputs, requests, commits, mask, states;
bool missed_completion;
bool upper_received, coil, estop, fatal, synced, moving, reject, can1_fail, upper_moving, clock_lost;
uint64_t epoch;
unsigned polarity_acks,power_reports;
uint8_t reason;
DriveState report{};
MotorFeedback motor_report{};
unsigned motor_reports;
bool negative_wheel, overspeed;
uint16_t last_flags;
Frame rx{};
can1_payload_t latest{};
LedStatus led{};  // simulated LED F303 dev7
struct LedFrame { uint16_t id; uint8_t data[8]; };
std::vector<LedFrame> led_out;  // LED -> central, delivered after the tick (as from the bus)
uint32_t led_status_at;
drive_app_t drives[3];
CentralApp *app;
Twist2d correction{};
uint64_t control_at = 0;
size_t read_usb(uint8_t *p, size_t cap)
{
    size_t n=rx.size;
    assert(n<=cap);
    memcpy(p,rx.bytes,n);
    rx.size=0;
    return n;
}
bool write_usb(const uint8_t *p, size_t n)
{
    Decoder decode;
    Packet q;
    for (size_t i=0;i<n;i++) if (decode.push(p[i],q)) {
        if (q.header.type==HELLO) {
            Hello h;
            assert(q.read(h) && h.role==1 && h.constants_hash==DSD_ROBOT_CONSTANTS_HASH && h.central_boot_id==9);
            epoch=h.control_epoch;
        } else if (q.header.type==TIME_SYNC) {
            TimeSyncResp t;
            assert(q.read(t) && t.host_tx_ns==75 && t.central_rx_us==now && t.central_tx_us==now);
            synced=true;
        } else if (q.header.type==UPPER_STATE) {
            UpperState s;
            assert(q.read(s) && s.z_mm==50 && s.gripper==CAN1_GRIP_OPEN);
            upper_received=true;
        } else if (q.header.type==STATE_FAST) ++states;
        else if (q.header.type==POLARITY_ACK) {
            Polarity ack{};
            assert(q.read(ack) && ack.mask==1 && ack.epoch==epoch && ack.boot==9);
            ++polarity_acks;
        } else if (q.header.type==CONTROL_DIAG) {
            ControlDiag d{};
            assert(q.read(d) && d.time_us==now && d.gains_hash==DSD_CONTROL_GAINS_HASH);
            assert(d.kp_xy==4.5f && d.kp_yaw==3.5f && !d.kd_xy && !d.kd_yaw);
            assert(d.max_corr_v_mps==.2f && d.max_corr_omega_rad_s==.6f && d.feedback_taper_mps==.05f);
            assert(!control_at || now-control_at==500000);
            control_at=now;
        } else if (q.header.type==POWER_DIAG) {
            PowerDiag diag{};
            assert(q.read(diag) && diag.time_us==now && std::isnan(diag.volts[1]));
            assert(diag.volts[0]==24 && diag.amps[0]==2);
            ++power_reports;
        } else if (q.header.type==MOTOR_FEEDBACK) {
            assert(q.read(motor_report));
            ++motor_reports;
        } else if (q.header.type==DRIVE_STATE) {
            DriveState d{};
            assert(q.read(d));
            report=d;
            reason=d.reason[0];
        }
        return true;
    }
    return false;
}
bool can1(uint16_t id, const uint8_t *p)
{
    if (id==0x606 || id==0x616 || id==0x626 || id==0x636) {
        const int r=led_receive(&led,uint32_t(now/1000),0x1234567u,id,p);
        assert(r);  // the deployed LED firmware accepts every frame the central sends
        if (r==2) {
            LedFrame f{0x696,{}};
            memcpy(f.data,&led.nonce,4);
            memcpy(f.data+4,&led.challenge,4);
            led_out.push_back(f);
        }
        return true;
    }
    assert(id==CAN1_UPPER_GOAL);
    if (can1_fail) return false;
    assert(can1_decode(id,p,8,&latest));
    // The operator's motion goal (z 60 mm, open) versus the hold frame (measured 50 mm, HOLD).
    upper_moving=latest.goal.flags==CAN1_ENABLE && latest.goal.z_01mm==600;
    return true;
}
bool can3(uint16_t id, const void *p, uint8_t len)
{
    if (id>V2_TRAJECTORY && id<=V2_TRAJECTORY+3) {
        if (reject && id==V2_TRAJECTORY+2) return false;
        drive_v2_trajectory_t t;
        assert(len==48);
        memcpy(&t,p,len);
        assert(t.central_boot==9 && t.epoch==epoch && t.duration_us==5000);
        mask|=1u<<(id-V2_TRAJECTORY-1);
        const bool wheel=t.wheel_rpm_milli!=0 || t.wheel_accel_rpm_milli_s!=0;
        assert(!(wheel && upper_moving));  // never a drive frame while the upper goal moves
        moving|=wheel;
        if (id==V2_TRAJECTORY+1 && t.wheel_rpm_milli<0) negative_wheel=true;
    } else if (id==V2_COMMIT) {
        assert(mask==7 && len==24);
        ++commits;
        mask=0;
    }
    for (auto &d:drives) drive_rx(&d,now/1000,id,p,len);
    return true;
}
bool reply(void *, uint16_t id, const void *p, uint8_t len)
{
    if (overspeed && id==V2_STATE+1 && len==sizeof(drive_v2_state_t)) {
        drive_v2_state_t d;
        memcpy(&d,p,len);
        d.wheel_rpm_milli=3001;
        app->can3_rx(now,id,&d,len);
    } else app->can3_rx(now,id,p,len);
    return true;
}

template<class T> void host_send(Type type,const T &v,size_t n=sizeof(T))
{
    assert(encode(type,++seq,&v,n,rx));
}
void mode(Action a) { host_send(MODE_REQ,ModeReq{a,++requests}); }
void neutral() { host_send(TELEOP_INPUT,TeleopInput{++inputs,0,Connected|Neutral|R1,0,0,0}); }
void released() { host_send(TELEOP_INPUT,TeleopInput{++inputs,0,Connected|Neutral,0,0,0}); }
void sensor(uint16_t id,can1_payload_t &p)
{
    uint8_t wire[8];
    assert(can1_encode(id,&p,wire));
    app->can1_rx(now,id,wire,8);
}
OperationState step(int16_t j4_mm_s=0)
{
    now+=5000;
    drive_sample_t m{};
    m.calibrated=m.amt_ok=m.motors_ok=true;
    for (auto &d:drives) drive_tick(&d,now/1000,m);
    if (now%20000==5000 || fatal) {
        can1_payload_t p{};
        sensor(CAN1_ODOM_XY,p);
        sensor(CAN1_IMU_COMPACT,p);
        p.yaw.seq=now/5000;
        p.yaw.flags=fatal ? 0 : CAN1_VALID|CAN1_BIAS_OK;
        sensor(CAN1_ODOM_YAW,p);
        p.wheels={j4_mm_s,0,0,p.yaw.flags,p.yaw.seq};
        sensor(CAN1_ODOM_WHEELS,p);
    }
    auto &out=app->tick(now);
    for (auto &f:led_out) app->can1_rx(now,f.id,f.data,8);
    led_out.clear();
    led_tick(&led,uint32_t(now/1000));
    if (led.bound && now/1000-led_status_at>=100) {  // LED status every 100 ms
        LedFrame f{0x686,{}};
        led_status_bytes(&led,f.data);
        app->can1_rx(now,f.id,f.data,8);
        led_status_at=uint32_t(now/1000);
    }
    last_flags=out.state.degraded_flags;
    correction={out.command.vx_mps-out.reference.twist.vx_mps,
                out.command.vy_mps-out.reference.twist.vy_mps,
                out.command.omega_rad_per_s-out.reference.twist.omega_rad_per_s};

    return out.op.state;
}
void arm(unsigned expected)
{
    neutral(); step();
    mode(ARM); step();
    assert(!coil && epoch==expected);
    assert(step()==OperationState::Starting && coil);
    step();
    neutral();
    assert(step()==OperationState::Ready && coil);
    for (auto &d:drives) assert(d.permitted);
}
}
int main()
{
    static_assert(sizeof(Polarity)==25 && sizeof(OdomRecovery)==12);
    static_assert(next_control_us(0,12)==5012);
    static_assert(next_control_us(5000,5012)==10000);
    static_assert(next_control_us(5000,5250)==10000);
    static_assert(next_control_us(5000,5251)==10251);
    static_assert(next_control_us(5000,18400)==23400);
    ImuLoss loss{};
    auto group=[&](unsigned n, bool sentinel, bool bad=true) {
        const uint64_t t=10000ULL*(n+1);
        loss.invalid_at=sentinel ? t-1000 : 0;
        return loss.observe(t,t-10000,uint8_t(n),bad);
    };
    assert(!group(0,true));      // cold start
    assert(!group(1,true));
    assert(!group(2,false));     // missing packet breaks the sequence
    assert(!group(3,true));
    assert(!group(4,true,false)); // valid quality is not a double failure
    assert(!group(5,true));
    assert(!group(7,true));      // skipped group
    assert(!group(7,true));      // duplicate
    assert(!group(8,false,false));
    assert(!group(9,true));
    assert(group(10,true));
    assert(!group(254,false,false));
    assert(!group(255,true));
    assert(group(256,true));     // sequence wraps
    OdomDropWindow window{};
    window.observe(100,8,106);
    assert(window.healthy(100,8));
    window.observe(200,8,107);
    assert(!window.healthy(1000199,8) && window.healthy(1000200,8));
    window.observe(1000300,8,UINT16_MAX);
    assert(!window.healthy(3000300,8));
    window.observe(3000400,9,0);
    assert(!window.healthy(3000400,8) && window.healthy(3000400,9));
    // Independent physical oracle: IDs 1/2/3 at 10/2/6 o'clock, jig zero radial.
    // Start from the unwrapped steering angles recorded before the R4 abort.
    const auto geometry=installed_geometry();
    const float azimuth[]={60,-60,180}, jig_start[]={-493.418f,-311.66f,46.23f};
    ModuleFeedback measured[3]{};
    for (int i=0;i<3;i++) {
        measured[i]=installed[i].to_body({jig_start[i],0,true});
        assert(fabsf(measured[i].steer_unwrapped_deg-jig_start[i]-azimuth[i])<.001f);
        const auto &g=geometry.modules[i];
        assert(fabsf(g.x_m-.25f*cosf(azimuth[i]*.01745329252f))<1e-6f);
        assert(fabsf(g.y_m-.25f*sinf(azimuth[i]*.01745329252f))<1e-6f);
    }
    for (const Twist2d cmd : {Twist2d{.1f,0,0},Twist2d{0,.1f,0},Twist2d{0,0,.55f},Twist2d{0,0,-.55f}}) {
        CoordinatorState state{};
        CoordinatorOutput out{};
        assert(coordinate_twist(geometry,cmd,{},measured,&state,&out));
        for (int i=0;i<3;i++) {
            const auto local=installed[i].to_local(out.modules[i]);
            const float expected=cmd.omega_rad_per_s ? 90.f :
                (cmd.vy_mps ? 90.f : 0.f)-azimuth[i];
            assert(fabsf(remainderf(local.steer_unwrapped_deg-expected,180.f))<.01f);
            assert(fabsf(local.steer_unwrapped_deg-jig_start[i])<101.f);
        }
    }
    DriveInstallation radial{60,-60,-1};
    ModuleTarget target{};
    target.steer_unwrapped_deg=20;
    target.wheel_rpm=12;
    auto local=radial.to_local(target);
    auto body=radial.to_body({local.steer_unwrapped_deg,local.wheel_rpm,true});
    assert(local.steer_unwrapped_deg==-40 && local.wheel_rpm==-12);
    assert(body.steer_unwrapped_deg==20 && body.wheel_rpm==12);
    BatteryVoltageThreshold warning{};
    warning.update(0,20999,21000);
    warning.update(1999,20999,21000);
    assert(!warning.active);
    warning.update(2000,20999,21000);
    assert(warning.active);
    warning.update(2100,21299,21000);
    assert(warning.active);
    warning.update(2200,21300,21000);
    assert(!warning.active);
    StationaryBias bias{};
    assert(bias.update(1000,-1000,0,true));
    assert(!bias.update(INT16_MIN,2,3,true) && !bias.update(1,INT16_MIN,3,true));
    assert(!bias.update(1,2,INT16_MIN,true));
    assert(fabsf(bias.rest[0]-.1f)<1e-6f && fabsf(bias.rest[1]+.1f)<1e-6f);
    battery::Raw raw{};
    raw.read_ok=raw.config_stable=true;
    raw.manufacturer=0x5449;
    raw.device=0x2280;
    raw.adc=0xf000;
    raw.bus=122880u<<4;
    raw.shunt=1280u<<4;
    auto m=battery::decode(raw);
    assert(m.valid && m.voltage_v==24 && m.current_a==2);
    CentralApp central(9,{read_usb,write_usb,can1,can3,[]{return !estop;},[](bool v){coil=v;},
                          []{return !clock_lost;},[](uint32_t,PowerDiag &d){
                              d.volts[0]=24; d.amps[0]=2;
                          },[]{return !missed_completion;}});
    app=&central;
    for (int i=0;i<3;i++) drive_init(&drives[i],{nullptr,reply,[](void *,int16_t,int16_t){return true;}},i+1,i+10);
    Hello h{};
    h.constants_hash=1;
    host_send(HELLO,h); step();
    mode(ARM); step();
    assert(!coil && !states);
    host_send(HELLO,Hello{}); step();
    host_send(TIME_SYNC,TimeSyncReq{75}); step();
    assert(synced && states);
    for (int i=0;i<200 && !(led.bound && led.fresh);i++) { if (!(i%5)) neutral(); step(); }  // LED binds
    assert(led.bound && led.fresh && (led.flags&0x800) && !(led.flags&1));  // power off, no stop
    arm(1);
    step();
    const auto count=motor_reports;
    const auto at=now;
    drive_v2_current_t frame{108,-109,-117,118,0,8191,0xfffffff0};
    central.can3_rx(now,V2_CURRENT+3,&frame,sizeof frame);
    for (int i=0;i<4;i++) step();
    assert(motor_reports==count+1 && !motor_report.units[0].drive_boot && !motor_report.units[1].drive_boot);
    const auto &v=motor_report.units[2];
    assert(v.drive_boot==drives[2].session.node_boot && v.received_us==at && v.drive_us==frame.time_us);
    assert(v.command[0]==108 && v.command[1]==-109 && v.feedback[0]==-117 && v.feedback[1]==118);
    assert(!v.rotor[0] && v.rotor[1]==8191);
    central.can3_rx(now,V2_CURRENT+3,&frame,sizeof frame);
    central.can3_rx(now,V2_CURRENT+1,&frame,8);
    for (int i=0;i<4;i++) step();
    assert(motor_reports==count+1);
    frame.time_us+=20000;
    central.can3_rx(now,V2_CURRENT+3,&frame,sizeof frame);
    for (int i=0;i<4;i++) step();
    assert(motor_reports==count+2 && motor_report.units[2].drive_us==frame.time_us);
    assert(!(led.flags&0x800));  // coil on
    // Homed upper body reports READY at 50 mm. Upper mode needs R1 released, a zero drive
    // command and 100 ms of stillness; one host frame per 5 ms tick, so alternate input/goal.
    can1_payload_t upper{};
    upper.state={500,100,-1800,CAN1_GRIP_OPEN<<4,2};
    int ticks_to_upper=0;
    while (!upper_moving && ticks_to_upper<60) {
        sensor(CAN1_UPPER_STATE,upper);
        if (ticks_to_upper%2) host_send(UPPER_GOAL,UpperGoal{60,10,-180,CAN1_GRIP_OPEN,0});
        else released();
        assert(step()==OperationState::Ready);
        ++ticks_to_upper;
    }
    assert(upper_moving && ticks_to_upper>=20 && latest.goal.gripper_cmd==CAN1_GRIP_OPEN);
    // Goals stop (L1 released). After the 150 ms goal timeout the hold frame goes out at once.
    // A failed CAN1 send keeps the hold unacknowledged, so the trajectory cannot start.
    can1_fail=true;
    for (int i=0;i<34;i++) { sensor(CAN1_UPPER_STATE,upper); if (!(i%5)) neutral(); step(); }
    TrajectoryChunk c{};
    c.epoch=epoch; c.chunk_seq=1; c.segment_count=1; c.t0_us=now+10000;
    c.segments[0].duration_us=100000; c.segments[0].vx=.1f; c.segments[0].ax=.25f;
    host_send(TRAJECTORY_CHUNK,c,c.size()); step();
    neutral(); step();
    mode(RUN_TRAJ);
    assert(step()==OperationState::Ready && !moving && upper_moving);  // last accepted frame
    can1_fail=false;
    sensor(CAN1_UPPER_STATE,upper);
    neutral(); step();  // hold frame sent and acknowledged
    assert(!upper_moving && latest.goal.flags==CAN1_ENABLE && latest.goal.z_01mm==500 &&
           latest.goal.gripper_cmd==CAN1_GRIP_HOLD);
    c.segments[0].y=.08f; c.segments[0].yaw=-.25f;
    c.chunk_seq=2; c.t0_us=now+10000;
    host_send(TRAJECTORY_CHUNK,c,c.size()); step();
    neutral(); step();
    mode(RUN_TRAJ);
    assert(step()==OperationState::Running);
    for (int i=0;i<4 && !moving;i++) step();
    // Two bad wheel intervals during RUN_TRAJ. The real adapter must opt in,
    // supply valid three-drive FK and retain the explicit bridge indication.
    for (int i=0;i<12;i++) {
        if (!(i%5)) neutral();
        step(i<8 ? 600 : 1);
    }
    assert(last_flags==(J4_INCONSISTENT|J4_BRIDGED));
    assert(control_at && correction.vy_mps>0 && correction.omega_rad_per_s==-.6f);
    assert(std::abs(std::hypot(correction.vx_mps,correction.vy_mps)-.2f)<1e-5f);
    assert(led.flags&0x400);  // automatic: trajectory running
    assert(moving && commits>=3);
    host_send(UPPER_GOAL,UpperGoal{60,10,-180,CAN1_GRIP_OPEN,0});  // driving: held back
    for (int i=0;i<4;i++) { sensor(CAN1_UPPER_STATE,upper); step(1); }
    assert(!upper_moving && latest.goal.z_01mm==500);  // still holding
    clock_lost=true;  // crystal failed: reported in STATE_FAST degraded flags
    step(1);
    assert(last_flags&CLOCK_DEGRADED);
    for (int i=0;i<12;i++) { if (!(i%5)) neutral(); step(1); }
    assert(last_flags==CLOCK_DEGRADED);
    assert(led.flags&0x10);  // LED warning
    clock_lost=false;
    step();
    assert(!(last_flags&CLOCK_DEGRADED));
    assert(upper_received);
    mode(STOP);
    assert(step()==OperationState::Stopping);
    for (int i=0;i<21;i++) { if (!(i%5)) neutral(); step(); }
    assert(!coil);
    arm(2);
    estop=true;
    central.poll_estop();
    assert(!coil && step()==OperationState::Fault);
    for (int i=0;i<12;i++) { if (!(i%5)) neutral(); step(); }
    assert((led.flags&1) && (led.flags&0x800) && led.fresh);  // stop display, power off
    estop=false;
    mode(CLEAR_FAULT); step();
    for (int i=0;i<12;i++) { if (!(i%5)) neutral(); step(); }
    assert(led.flags&1);  // stays latched until the next accepted start
    arm(3);
    for (int i=0;i<12;i++) { if (!(i%5)) neutral(); step(); }
    assert(!(led.flags&1) && !(led.flags&0x800));
    unsigned before=commits;
    reject=true;
    assert(step()==OperationState::Ready && coil && commits==before);
    assert(step()==OperationState::Ready && coil && commits==before);
    assert(step()==OperationState::Fault && !coil && commits==before);
    assert(led.active==10 && (led.flags&3)==2);
    reject=false;
    mask=0;
    mode(CLEAR_FAULT); step();
    assert(!(led.flags&3) && led.active!=10);
    arm(4);
    fatal=true;
    assert(step()==OperationState::Ready && coil);
    assert(step()==OperationState::Ready && coil);
    assert(step()==OperationState::Fault && !coil);
    fatal=false;
    mode(CLEAR_FAULT);
    assert(step()==OperationState::Fault);
    for (int n=0;n<22;n++) assert(step()==OperationState::Fault && !coil);
    assert(last_flags&ESTIMATOR_FATAL);
    mode(CLEAR_FAULT);
    assert(step()==OperationState::Off && !coil && !(last_flags&ESTIMATOR_FATAL));
    assert(power_reports>1);
    drives[0].errors=1|(1u<<11);
    for (int i=0;i<4;i++) step();
    assert(reason==11);
    drives[0].errors=0;
    while (report.time_us!=now) step();
    for (int i=0;i<6;i++) assert(!report.currents[i]);
    // Exercise Drive's 12 ms TX slot, skipped by the normal 5 ms simulation steps.
    const int16_t commands[]={16384,-16384,8192,-4096,32767,-32768};
    drive_sample_t sample{};
    sample.calibrated=sample.amt_ok=sample.motors_ok=true;
    sample.actual_current[0]=123;
    for (int i=0;i<3;i++) {
        auto tx=drives[i];
        assert(!tx.permitted);
        tx.output.motor1_current=commands[2*i];
        tx.output.motor2_current=commands[2*i+1];
        drive_tick(&tx,now/20000*20+12,sample);
    }
    for (int i=0;i<16;i++) step();
    const int expected[]={20000,-20000,10000,-5000,32767,-32767};
    for (int i=0;i<6;i++) assert(report.currents[i]==expected[i]);
    drive_v2_current_t truncated{};
    truncated.cmd_m1_raw=8192;  // A short frame must not refresh the expired command.
    central.can3_rx(now,V2_CURRENT+1,&truncated,8);
    for (int i=0;i<4;i++) step();
    assert(report.time_us==now);
    for (int i=0;i<6;i++) assert(!report.currents[i]);
    Hello ros{};
    ros.build_id=0;
    host_send(HELLO,ros); step();
    arm(epoch+1);
    mode(RUN_TELEOP); step();
    auto reject_set=[](Polarity q) {
        const auto before=polarity_acks;
        host_send(POLARITY_SET,q); step();
        assert(before==polarity_acks);
    };
    reject_set({9,epoch,now-95000,1});
    reject_set({9,epoch,now+5001,1});
    reject_set({8,epoch,now,1});
    reject_set({9,epoch+1,now,1});
    reject_set({9,epoch,now,8});
    overspeed=true;
    for (int i=0;i<5;i++) { neutral(); step(); }
    reject_set({9,epoch,now,1});
    overspeed=false;
    for (int i=0;i<5;i++) { neutral(); step(); }
    Polarity q{9,epoch,now,1};
    host_send(POLARITY_SET,q); step();
    assert(polarity_acks==1);
    reject_set(q);
    auto run=[] {
        negative_wheel=moving=false;
        for (int i=0;i<20;i++) {
            host_send(TELEOP_INPUT,TeleopInput{++inputs,0,Connected|R1,.1f,0,0});
            assert(step()==OperationState::Running);
        }
        assert(moving);
    };
    run();
    assert(negative_wheel);
    reject_set({9,epoch,now,1});
    moving=false;
    neutral(); assert(step()==OperationState::Ready && moving);
    reject_set({9,epoch,now,1}); // Ready but still ramping down
    mode(STOP); step();
    for (int i=0;i<150 && coil;i++) { released(); step(); }
    assert(!coil);
    arm(epoch+1);
    mode(RUN_TELEOP); step();
    run();
    assert(!negative_wheel);

    mode(STOP); step();
    for (int i=0;i<150 && coil;i++) { released(); step(); }
    assert(!coil);
    // Keep the legacy local-manual handshake covered as well.
    Hello dev{};
    dev.build_id=DevHost;
    host_send(HELLO,dev); step();
    released(); step();
    host_send(TELEOP_INPUT,TeleopInput{++inputs,0,Connected|Neutral|Options,0,0,0});
    step();
    for (int i=0;i<8;i++) { neutral(); step(); }
    assert(coil);
    q={9,epoch,now,1};
    host_send(POLARITY_SET,q); step();
    host_send(POLARITY_SET,q); step();
    assert(polarity_acks==2);
    negative_wheel=false;
    host_send(TELEOP_INPUT,TeleopInput{++inputs,0,Connected|R1,.1f,0,0});
    assert(step()==OperationState::Running && negative_wheel);
    // Two consecutive completion losses clear on success. Three consecutive
    // asynchronous misses must drop the coil, even if enqueue always works.
    missed_completion=true;
    assert(step()==OperationState::Running && coil);
    assert(step()==OperationState::Running && coil);
    missed_completion=false;
    assert(step()==OperationState::Running && coil);
    missed_completion=true;
    assert(step()==OperationState::Running && coil);
    assert(step()==OperationState::Running && coil);
    assert(step()==OperationState::Fault && !coil);
}
