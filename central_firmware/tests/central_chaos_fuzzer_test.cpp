// Deterministic fault injection through host-bin/3, CAN1 and drive V2. No wall clock or GPIO.
#include "central_v3_app.h"
extern "C" {
#include "odom_v3_app.h"
}
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>

namespace {
using namespace dsd::central;
using namespace dsd::host;
using State = OperationState;
using Reason = OperationReason;
constexpr uint16_t neutral = Connected | Neutral | R1;
unsigned seed, tick_count, total_ticks;
#define CHECK(expr) do { if (!(expr)) { \
    std::fprintf(stderr,"seed=%u tick=%u line=%d: %s\n",seed,tick_count,__LINE__,#expr); \
    std::abort(); } } while (0)

// CentralIO callbacks have no context argument. One synchronous bus per episode.
struct Bus {
    Frame usb{};
    drive_v2_ready_t ready[3]{};
    uint32_t applied = 0;
    bool coil = false, estop_ok = true;
    unsigned diags = 0;
} bus;

CentralIO io() {
    CentralIO c{};
    c.usb_read=[](uint8_t *p, size_t cap) -> size_t {
        size_t size = bus.usb.size;
        CHECK(size <= cap);
        std::memcpy(p,bus.usb.bytes,size);
        bus.usb.size=0;
        return size;
    };
    c.usb_write=[](const uint8_t *p, size_t n) {
        Decoder decoder;
        Packet packet{};
        for (size_t i=0; i<n; ++i) if (decoder.push(p[i],packet) && packet.header.type==CONTROL_DIAG) {
            ControlDiag d;
            CHECK(packet.read(d) && d.gains_hash==DSD_CONTROL_GAINS_HASH);
            CHECK(d.kp_xy==DSD_CONTROL_KP_XY && d.kp_yaw==DSD_CONTROL_KP_YAW &&
                  d.kd_xy==DSD_CONTROL_KD_XY && d.kd_yaw==DSD_CONTROL_KD_YAW &&
                  d.max_corr_v_mps==DSD_CONTROL_MAX_CORR_V_MPS &&
                  d.max_corr_omega_rad_s==DSD_CONTROL_MAX_CORR_OMEGA_RAD_S &&
                  d.feedback_taper_mps==DSD_CONTROL_FEEDBACK_TAPER_MPS);
            ++bus.diags;
        }
        return true;
    };
    c.can1=[](uint16_t,const uint8_t*){return true;};
    c.can3=[](uint16_t id,const void *p,uint8_t n) {
        if (id>V2_PREPARE && id<=V2_PREPARE+3) {
            auto &q=bus.ready[id-V2_PREPARE-1].session;
            CHECK(n==sizeof q);
            std::memcpy(&q,p,n);
            q.flags=1;
            bus.applied=0;
        } else if (id==V2_COMMIT) {
            drive_v2_commit_t commit;
            CHECK(n==sizeof commit);
            std::memcpy(&commit,p,n);
            CHECK(commit.sequence==bus.applied+1);
            bus.applied=commit.sequence;
        }
        return true;
    };
    c.estop_ok=[](){return bus.estop_ok;};
    c.coil=[](bool enabled){bus.coil=enabled;};
    c.drive_tag=7;
    c.odom_tag=9;
    return c;
}

struct Episode {
    std::mt19937 rng{seed};
    CentralApp app{42,io()};
    uint64_t now, last_odom=0, last[3]{}, epoch=0;
    uint32_t sequence=0, requests=0, serial=UINT32_MAX-12;
    uint8_t odom_seq=251;
    int victim=rng()%3;
    uint32_t boots[3]{1,2,3};
    uint16_t drops=106, errors=0;
    bool lost=false, stale=false, bad_epoch=false, no_odom=false, invalid=false, no_imu=false;
    bool moving=false, jitter=true;
    State state=State::Off;

    Episode() {
        bus={};
        tick_count=0;
        // Cross either the 32-bit microsecond stamp or the controller's millisecond wrap.
        now=(UINT64_C(1)<<32)*(seed&16 ? 1000 : 1) - (45+rng()%40)*1000;
        send(HELLO,Hello{});
    }
    template<class T> void send(Type type,const T &p,size_t len=sizeof(T)) {
        CHECK(encode(type,uint16_t(tick_count),&p,len,bus.usb));
        app.poll_host(now);
    }
    void pad(uint16_t flags=neutral,uint16_t age=0) {
        send(TELEOP_INPUT,TeleopInput{++sequence,age,flags,0,0,0});
    }
    void mode(Action a) { send(MODE_REQ,ModeReq{a,++requests}); }
    void can1(uint16_t id,can1_payload_t p) {
        uint8_t wire[8];
        CHECK(can1_encode(id,&p,wire));
        app.can1_rx(now,id,wire,8);
    }
    void odom() {
        const uint8_t ident[8]={9,0,0,0,3,UPD1_ODOM_CONFIG,0x47,0}, boot[8]={6};
        app.can1_rx(now,UPD1_ODOM_IDENT,ident,8);
        app.can1_rx(now,UPD1_ODOM_BOOT,boot,8);
        can1_payload_t p{};
        p.tx_diag={0,errors,errors,drops};
        can1(CAN1_ODOM_TX_DIAG,p);
        if (no_odom || tick_count%2) return;
        const uint8_t flags=CAN1_BIAS_OK | (invalid ? 0 : CAN1_VALID) | (moving ? 0 : CAN1_STATIONARY);
        p={};
        can1(CAN1_ODOM_XY,p);
        p.yaw={0,uint16_t(now/1000),++odom_seq,flags};
        can1(CAN1_ODOM_YAW,p);
        p.imu={0,0,0,uint16_t(now/1000)};
        if (!no_imu) can1(CAN1_IMU_COMPACT,p);
        const int16_t v=moving ? 300 : 0;
        p.wheels={0,v,v,flags,odom_seq};
        can1(CAN1_ODOM_WHEELS,p);
        last_odom=now;
    }
    void drives() {
        ++serial;
        for (int i=0; i<3; ++i) {
            uint32_t h[8]={boots[i],0,7,3,DSD_ROBOT_CONSTANTS_HASH,uint32_t(i+1)|0x700,0,0};
            app.can3_rx(now,UPD1_DRIVE_HELLO+i+1,h,sizeof h);
            if (i==victim && lost) continue;
            const auto &r=bus.ready[i];
            if (r.session.flags) app.can3_rx(now,V2_READY+i+1,&r,sizeof r);
            drive_v2_state_t d{};
            d.node_boot=boots[i];
            d.epoch=r.session.epoch;
            if (i==victim && bad_epoch) --d.epoch;
            d.central_boot=r.session.central_boot;
            d.sequence=serial;
            d.applied_sequence=bus.applied;
            d.time_us=uint32_t(now+173*i);
            d.steer_mdeg=int32_t(installed[i].front_local_deg*1000);
            d.flags=V2_CAL|V2_AMT|V2_MOTORS|(bus.applied ? V2_OUTPUT : 0);
            d.validity=63;
            if (i==victim && stale) d.sequence-=100;
            else last[i]=now;
            app.can3_rx(now,V2_STATE+i+1,&d,sizeof d);
        }
    }
    const RtOutput &tick(State expected, bool press=false) {
        drives();
        odom();
        const auto &o=app.tick(now);
        const auto &op=o.op;
        if (op.state!=expected)
            std::fprintf(stderr,"state=%u expected=%u reason=%u\n",unsigned(op.state),unsigned(expected),unsigned(op.reason));
        CHECK(op.state==expected && op.start_accepted==press);
        if (press) ++epoch;
        CHECK(op.epoch==epoch && op.prepare_requested==press);
        CHECK(bool(o.state.motor_en)==bus.coil && bus.coil==op.motor_power_enable);
        CHECK(bus.coil==(expected!=State::Off && expected!=State::Fault));
        CHECK(op.output_permitted==(bus.coil && expected!=State::Starting));
        if (bus.coil) {
            CHECK(epoch && bus.estop_ok && now-last_odom<30000 && !(o.state.degraded_flags&ESTIMATOR_FATAL));
            CHECK(op.input_fresh || expected==State::Stopping);
            for (int i=0; i<3; ++i) {
                const auto &q=bus.ready[i].session;
                CHECK(now-last[i]<30000 && q.node_boot==boots[i] && q.central_boot==42 && q.epoch==epoch);
                CHECK(!bad_epoch);
            }
        }
        CHECK(o.allocation.common_scale>=0 && o.allocation.common_scale<=1);
        for (float v : {o.state.x_m,o.state.y_m,o.state.yaw_rad,o.state.vx,o.state.vy,o.state.omega,
                        o.command.vx_mps,o.command.vy_mps,o.command.omega_rad_per_s,
                        o.derivative.ax_mps2,o.derivative.ay_mps2,o.derivative.alpha_rad_per_s2})
            CHECK(std::isfinite(v));
        for (int i=0; i<3; ++i) {
            const auto &m=o.allocation.modules[i];
            CHECK(std::abs(m.steer_unwrapped_deg)<=36000 && std::abs(m.steer_rate_deg_per_s)<=kMaxSteerDps);
            CHECK(std::abs(o.steer_accel_dps2[i])<=3600.1f && std::abs(m.wheel_rpm)<=1400);
            CHECK(std::abs(m.wheel_accel_rpm_per_s)<=20000 && m.motor_budget_used_rpm>=0 &&
                  m.motor_budget_used_rpm<=DSD_DRIVE_PLANNED_MOTOR_RPM+.01f);
            if (!op.output_permitted) CHECK(!m.wheel_rpm && !m.steer_rate_deg_per_s);
        }
        state=expected;
        ++total_ticks;
        ++tick_count;
        now+=jitter ? 4500+rng()%1001 : 5000;
        return o;
    }

    void start() {
        pad();
        tick(State::Off);
        pad(neutral|Options);
        mode(ARM);
        send(MODE_REQ,ModeReq{ARM,requests}); // retransmission
        // Batched edge, or a pulse lasting one, two or four nominal 5 ms ticks.
        const unsigned held_ticks=1u<<(rng()%3);
        const bool batched=rng()%4==0;
        if (batched) pad();
        tick(State::Off,true);
        for (unsigned n=1;n<=2 || (!batched && n<held_ticks);++n) {
            if (!batched && n==held_ticks) pad();
            tick(State::Starting);
        }
        pad();
        tick(State::Ready);
    }
    void run() {
        start();
        mode(RUN_TELEOP);
        tick(State::Ready);
        moving=true;
        const unsigned count=10+2*(rng()%11);
        for (unsigned k=0;k<count;++k) {
            auto axis=[&](){return (int(rng()%2001)-1000)*.001f;};
            send(TELEOP_INPUT,TeleopInput{++sequence,0,Connected|R1,.6f+.2f*axis(),axis(),axis()});
            tick(State::Running);
        }
        CHECK(bus.diags);
        jitter=false;
        // Align with a complete 100 Hz group for exact timeout boundaries.
        while (tick_count%2) tick(State::Running);
        tick(State::Running);
    }
    void recover() {
        moving=lost=stale=bad_epoch=no_odom=no_imu=invalid=false;
        bus.estop_ok=true;
        if (state==State::Running) {
            mode(STOP);
            tick(State::Stopping);
        }
        if (state==State::Stopping) {
            for (int i=1;i<=20;++i) {
                pad(neutral|Options);
                mode(ARM);
                tick(i<20 ? State::Stopping : State::Off);
            }
        }
        if (state==State::Fault) {
            for (int i=0;i<(drops>106 ? 205 : 14);++i) {
                pad(neutral|Options);
                tick(State::Fault);
            }
            mode(CLEAR_FAULT);
            tick(State::Off);
        }
        pad(neutral|Options);
        mode(ARM);
        tick(State::Off); // still held, even without a new HELLO
        send(HELLO,Hello{});
        for (unsigned i=0;i<4;++i) {
            pad(neutral|Options);
            mode(ARM);
            tick(State::Off);
        }
        pad(neutral,151);
        tick(State::Off);
        pad(neutral|Options);
        mode(ARM);
        tick(State::Off);
        start(); // new release, new edge, new handshake
        TrajectoryChunk c{1,epoch-1,now,1,{}};
        c.segments[0]={50000,0,1,0,0,0,0,0,0,0,0,0};
        send(TRAJECTORY_CHUNK,c,c.size());
        mode(RUN_TRAJ);
        CHECK(!tick(State::Ready).state.applied_chunk_seq);
        c.epoch=epoch;
        c.t0_us=now;
        send(TRAJECTORY_CHUNK,c,c.size());
        mode(RUN_TRAJ);
        CHECK(tick(State::Running).state.applied_chunk_seq==1);
    }
};

void episode(unsigned scenario) {
    Episode e;
    e.pad(neutral|Options);
    e.mode(ARM);
    e.tick(State::Off);
    e.pad();
    e.tick(State::Off);
    e.pad(neutral|Options|Circle);
    e.mode(ARM);
    e.tick(State::Off);
    e.run();
    e.send(TELEOP_INPUT,TeleopInput{e.sequence+1,0,Connected|Circle,NAN,0,0});
    e.send(TELEOP_INPUT,TeleopInput{e.sequence+1,0,Connected|Circle,0,INFINITY,0});
    switch (scenario) {
    case 0: // TX error recovered by retry, then an actual final discard.
        ++e.errors;
        e.tick(State::Running);
        ++e.drops;
        CHECK(e.tick(State::Fault).op.reason==Reason::SensorLost);
        break;
    case 1:
        e.no_odom=true;
        for (int i=1;i<=5;++i) e.tick(State::Running);
        CHECK(e.tick(State::Fault).op.reason==Reason::SensorLost); // 30 ms, not fusion's >50 ms
        for (int i=0;i<5;++i) e.tick(State::Fault);
        break;
    case 2: // One lost CAN IMU frame vs persistent invalid pose.
        e.no_imu=true;
        e.tick(State::Running);
        e.tick(State::Running);
        e.no_imu=false;
        e.tick(State::Running);
        e.tick(State::Running);
        e.invalid=true;
        for (int i=1;i<6;++i) e.tick(State::Running);
        CHECK(e.tick(State::Fault).state.degraded_flags&ESTIMATOR_FATAL);
        break;
    case 3: case 4: case 5:
        e.lost=true;
        e.tick(State::Running);
        e.lost=false;
        e.tick(State::Running);
        if (scenario==4) e.stale=true; // old STATE flooding cannot extend the lease
        else e.lost=true;
        if (scenario==5) e.mode(STOP);
        for (int i=1;i<6;++i) e.tick(scenario==5 ? State::Stopping : State::Running);
        CHECK(e.tick(State::Fault).op.reason==Reason::DriveLost);
        break;
    case 6: case 7:
        if (scenario==7) { e.mode(STOP); e.tick(State::Stopping); }
        e.boots[e.victim]+=100;
        CHECK(e.tick(State::Fault).op.reason==Reason::Configuration);
        break;
    case 8:
        e.bad_epoch=true;
        CHECK(e.tick(State::Fault).op.reason==Reason::DriveLost);
        break;
    case 9: case 10: case 11: {
        const auto age=uint16_t(149+scenario-9);
        e.send(TELEOP_INPUT,TeleopInput{++e.sequence,age,Connected|R1,.3f,0,0});
        if (age<150) e.tick(State::Running);
        e.send(TELEOP_INPUT,TeleopInput{e.sequence,0,neutral,0,0,0});
        CHECK(e.tick(State::Stopping).op.reason==Reason::InputLost);
        break;
    }
    case 12:
        if (seed&32) {
            e.pad(0);
            CHECK(e.tick(State::Stopping).op.reason==Reason::InputLost);
        } else {
            e.send(HELLO,Hello{});
            e.pad(neutral|Options);
            CHECK(e.tick(State::Stopping).op.reason==Reason::SourceChanged);
        }
        break;
    case 13:
        e.pad(neutral|Options);
        e.mode(ARM);
        e.mode(STOP);
        CHECK(e.tick(State::Stopping).op.reason==Reason::StopRequested);
        break;
    case 14:
        for (int k=1;k<=30;++k) {
            e.send(TELEOP_INPUT,TeleopInput{e.sequence-1,0,neutral|Circle,0,0,0});
            // Refresh once, then send only older frames.
            if (k==1) e.send(TELEOP_INPUT,TeleopInput{++e.sequence,0,Connected|R1,.5f,0,0});
            e.tick(State::Running);
        }
        CHECK(e.tick(State::Stopping).op.reason==Reason::InputLost);
        break;
    case 15:
        bus.estop_ok=false;
        CHECK(e.tick(State::Fault).op.reason==Reason::Estop);
        break;
    }
    e.recover();
}
// A4 shadow comparison. Keep the relay's diagnostic and sample leases independent.
// Only a single recovered loss with fresh evidence is a warning in this comparison.
void drop_policy() {
    OdomDropWindow window;
    window.observe(100,8,106);
    CHECK(window.healthy(100,8));
    window.observe(200,8,107);
    CHECK(!window.healthy(1000199,8) && window.healthy(1000200,8));
    auto warning_only=[](const OdomDropWindow &d, uint64_t now, uint64_t last,
                         uint64_t diag_at, uint64_t previous_boot, uint16_t previous) {
        return d.boot==previous_boot && d.boot && d.drops!=UINT16_MAX &&
               d.drops==previous+1 && now-last<30000 && now-diag_at<1000000;
    };
    CHECK(warning_only(window,30199,200,200,8,106));
    CHECK(!warning_only(window,30200,200,200,8,106));
    CHECK(!warning_only(window,1000200,1000200,200,8,106));
    CHECK(!warning_only(window,300,250,200,9,106));
    CHECK(!warning_only(window,300,250,200,8,105));
    window.observe(400,8,UINT16_MAX);
    CHECK(!window.healthy(1000500,8) && !warning_only(window,500,450,400,8,UINT16_MAX-1));
    window.observe(600,9,0);
    CHECK(window.healthy(600,9) && !window.healthy(600,8));
}

// Exercise the F405 gap latch itself. A lost CAN group alone does not model this case.
unsigned steps;
bool missing;
void gyro_trial(unsigned gap_ms, bool motion) {
    odom_app_t a{};
    steps=0;
    missing=false;
    odom_app_init(&a,{
        [](uint16_t *c){c[0]=0; c[1]=uint16_t(-steps); c[2]=uint16_t(steps);},
        [](int16_t *d){d[1]=d[2]=d[6]=0; d[3]=2048; return int(!missing);},
        [](uint16_t,const uint8_t*){return 1;}},0);
    unsigned ms=0;
    auto tick=[&](){
        if (motion && ms>=2000) steps+=10;
        odom_tick(&a,++ms*1000u);
        CHECK(std::isfinite(a.gyro.pose.x_mm) && std::isfinite(a.gyro.pose.yaw_rad));
    };
    while (ms<2050) tick();
    CHECK(a.gyro.ready && !a.gyro.pose.faults);
    missing=true;
    for (unsigned i=0;i<gap_ms;++i) tick();
    CHECK(a.gyro.pose.faults==(gap_ms>=10 ? unsigned(ODOM_GYRO_GAP) : 0u));
    missing=false;
    // A 9 ms hole also reaches 10 ms at the next 1 kHz sample, before advance().
    for (int i=0;i<30;++i) tick();
    if (gap_ms<9) {
        CHECK(!a.gyro.pose.faults && a.gyro.ready);
        return;
    }
    CHECK(a.gyro.pose.faults==ODOM_GYRO_GAP);
    CHECK(bool(odom_quality_stationary(&a.quality,a.wheels.counts))==!motion);
    auto combined=a.gyro;
    combined.pose.faults|=ODOM_JUMP;
    odom_gyro_reset_gap(&combined);
    CHECK(combined.pose.faults==(ODOM_GYRO_GAP|ODOM_JUMP));
    if (motion) return; // no reset across unobserved motion
    const float x=a.gyro.pose.x_mm;
    odom_gyro_reset_gap(&a.gyro); // explicit stationary re-reference, test only
    CHECK(!a.gyro.ready);
    tick();
    CHECK(a.gyro.ready && !a.gyro.pose.faults && a.gyro.pose.x_mm==x);
}

void recovery_edge(bool strict, bool release_at_clear) {
    OperationConfig cfg;
    cfg.require_release_on_clear=strict;
    OperationController controller(42,cfg);
    CHECK(controller.bind_source(1,1));
    OperationInputs i;
    i.options_start=false;
    i.drives_ok=i.configuration_ok=i.odometry_ok=i.estop_ok=true;
    auto &p=i.input;
    p.source_boot=p.connection_token=p.sequence=1;
    p.connected=p.axes_neutral=true;
    CHECK(controller.step(0,i).state==State::Off);
    i.estop_ok=false;
    CHECK(controller.step(5,i).state==State::Fault);
    i.estop_ok=true;
    i.clear_fault=true;
    if (release_at_clear) ++p.sequence;
    CHECK(controller.step(10,i).state==State::Off);
    i.clear_fault=false;
    ++p.sequence;
    p.options=i.arm_requested=true;
    const auto o=controller.step(15,i);
    CHECK(o.start_accepted==(!strict || release_at_clear));
    if (!o.start_accepted) {
        ++p.sequence;
        p.options=i.arm_requested=false;
        CHECK(!controller.step(20,i).start_accepted);
        ++p.sequence;
        p.options=i.arm_requested=true;
        CHECK(controller.step(25,i).start_accepted);
    }
}
} // namespace

int main() {
    drop_policy();
    for (unsigned ms : {8,9,10,11}) for (bool motion : {false,true}) gyro_trial(ms,motion);
    for (bool strict : {false,true}) for (bool fresh : {false,true}) recovery_edge(strict,fresh);
    for (seed=0;seed<512;++seed) episode(seed%16);
    std::printf("512 seeds, 16 scenarios, %u ticks checked\n",total_ticks);
}
