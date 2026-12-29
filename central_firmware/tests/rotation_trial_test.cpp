// The wire fixture uses ideal feedback by default. --dynamic and --stall
// close the loop through the V3 motor model instead of copying the target.
#include "../sil/drive_plant.h"
#include "central_v3_app.h"
#include "drive_v3_app.h"
#include <cassert>
#include <cmath>
#include <cstdio>
#include <vector>

using namespace dsd;
using namespace central;
using namespace host;
namespace {
CentralApp *app;
drive_app_t drives[3];
drive_v2_trajectory_t target[3];
float angle[3]={-17.23f,-179.91f,166.11f};
uint64_t now=100000, coil_since, motor_delay_us;
uint32_t seq,requests,permissions,commits,nonzero;
bool coil,estop,stuck,zero,reverse_yaw;
bool send_counters=true;
uint16_t odom_drops=0;
bool pipe_mode, dynamic_load;
sil::MotorPlant plant[3];
bool saw_accel, saw_fraction, saw_decel;
uint8_t signs;
std::vector<uint8_t> bytes;
RotationStatus report{};
OperationOutputs op{};
constexpr uint64_t boots[4]={101,102,103,104};

template<class T> void send(Type type,const T &value) {
    Frame f;
    assert(encode(type,++seq,&value,sizeof value,f));
    bytes.insert(bytes.end(),f.bytes,f.bytes+f.size);
}
size_t read_usb(uint8_t *out,size_t len) {
    assert(bytes.size()<=len);
    if (!bytes.empty()) memcpy(out,bytes.data(),bytes.size());
    auto n=bytes.size(); bytes.clear(); return n;
}
bool write_usb(const uint8_t *data,size_t n) {
    if (pipe_mode) assert(fwrite(data,1,n,stdout)==n);
    Decoder d; Packet p;
    for (size_t i=0;i<n;i++) if (d.push(data[i],p) && p.header.type==ROTATION_STATUS)
        assert(p.read(report));
    return true;
}
bool can1(uint16_t id,const uint8_t *p) {
    if (id==CAN1_UPPER_GOAL) assert(!(p[7]&CAN1_ENABLE));
    return true;
}
bool can3(uint16_t id,const void *data,uint8_t len) {
    if (id>V2_PERMISSION && id<=V2_PERMISSION+3) {
        drive_v2_request_t q{};
        memcpy(&q,data,len);
        if (q.flags) {
            assert(coil && !zero);
            ++permissions;
        }
    }
    if (id==V2_COMMIT) { assert(!zero); ++commits; }
    if (id>V2_TRAJECTORY && id<=V2_TRAJECTORY+3) {
        assert(coil && !zero && len==48);
        unsigned i=id-V2_TRAJECTORY-1;
        auto &t=target[i];
        const auto previous=t;
        memcpy(&t,data,len);
        const int direction=signs&(1u<<i) ? -1 : 1;
        const int slope=t.wheel_accel_rpm_milli_s*direction;
        const int max_slope=report.kind==Lifted ? 300000 : 200000;
        const int max_rpm=report.kind==Lifted ? 36730 : 18365;
        assert(std::abs(slope)<=max_slope);
        const double endpoint=t.wheel_rpm_milli*direction+.005*slope;
        assert(endpoint>=-.51 && endpoint<=max_rpm);
        if (previous.epoch==t.epoch) {
            const double prior=previous.wheel_rpm_milli+.005*previous.wheel_accel_rpm_milli_s;
            assert(std::abs(prior-t.wheel_rpm_milli)<1.01);
        }
        saw_accel |= slope==max_slope;
        saw_fraction |= slope>0 && slope<max_slope;
        saw_decel |= slope==-max_slope;
        assert(std::abs(t.wheel_rpm_milli)<=max_rpm);
        if (t.wheel_rpm_milli) {
            ++nonzero;
            assert((t.wheel_rpm_milli<0)==bool(signs&(1u<<i)));
            for (float v:angle) assert(fabsf(remainderf(v-90,180))<2);
        }
        if (!stuck && !dynamic_load) assert(fabsf(t.steer_mdeg*.001f-angle[i])<.21f);
    }
    for (auto &d:drives) drive_rx(&d,now/1000,id,data,len);
    return true;
}
bool reply(void *,uint16_t id,const void *data,uint8_t n) {
    app->can3_rx(now,id,data,n);
    return true;
}
void sample(uint16_t flags=Connected|Neutral,float omega=0,float x=0) {
    send(TELEOP_INPUT,TeleopInput{++requests,0,flags,x,0,omega});
}
void mode(Action a) { send(MODE_REQ,ModeReq{a,++requests}); }
void set_coil(bool on) {
    if (on && !coil) coil_since=now;
    coil=on;
}
void step() {
    for (unsigned j=0;j<5;j++) {
        now+=1000;
        for (unsigned i=0;i<3;i++) {
            auto &d=drives[i];
            if (dynamic_load) {
                auto m=plant[i].sample(now/1000);
                m.motors_ok=coil;
                drive_tick(&d,now/1000,m);
                plant[i].advance(now/1000,d.output.motor1_current,d.output.motor2_current);
                angle[i]=plant[i].steer_deg;
                continue;
            }
            drive_sample_t m{};
            m.motors_ok=coil && now-coil_since>=motor_delay_us;
            m.amt_ok=m.calibrated=true;
            if (d.permitted) {
                assert(!zero);
                if (!stuck) angle[i]=target[i].steer_mdeg*.001f;
                m.rpm1=std::lround(target[i].wheel_rpm_milli*.001f*19/DSD_DRIVE_DRIVE_RATIO);
                m.rpm2=-m.rpm1;
            }
            m.steer_deg=angle[i];
            drive_tick(&d,now/1000,m);
        }
    }
    for (uint8_t i=1;i<=3;i++) {
        uint32_t h[8]={100u+i,0,0x1234,3,DSD_ROBOT_CONSTANTS_HASH,uint32_t(i)|0x300,0,0};
        app->can3_rx(now,0x400+i,h,32);
    }
    const uint8_t id[8]={0x78,0x56,0,0,3,8,0x47,0};
    app->can1_rx(now,0x6c4,id,8);
    app->can1_rx(now,0x6f4,reinterpret_cast<const uint8_t *>(&boots[3]),8);
    if (send_counters) {
        const uint16_t counters[]={111,0,111,odom_drops};
        app->can1_rx(now,CAN1_ODOM_TX_DIAG,reinterpret_cast<const uint8_t *>(counters),8);
    }
    if (!(now%10000)) {
        const uint8_t n=uint8_t(now/10000);
        uint8_t xy[8]{},yaw[8]{},imu[8]{},w[8]{};
        yaw[6]=w[7]=n; yaw[7]=w[6]=13;
        if (report.kind==Ground && drives[0].permitted && target[0].wheel_rpm_milli) {
            const int16_t gz=reverse_yaw?1300:-1300;
            memcpy(imu+4,&gz,2);
            const int16_t wheels[3]={45,18,-18};
            memcpy(w,wheels,6);
        }
        app->can1_rx(now,0x300,xy,8);
        app->can1_rx(now,0x301,yaw,8);
        app->can1_rx(now,0x303,imu,8);
        app->can1_rx(now,0x302,w,8);
    }
    op=app->tick(now).op;
}
bool select(uint8_t kind,uint8_t invert=0) {
    report={};
    zero=kind==MotorCheck;
    signs=invert;
    send(HELLO,Hello{});
    for (int i=0;i<5;i++) step();
    RotationSetup cfg{9,op.epoch,{},++requests,kind,invert};
    memcpy(cfg.peers,boots,sizeof boots);
    send(ROTATION_SETUP,cfg); step();
    return report.nonce==cfg.nonce;
}
void arm() {
    sample(); step(); sample(Connected|Neutral|Options); mode(ARM); step();
    assert(op.start_accepted && !coil);
    for (unsigned i=0;i<40+motor_delay_us/5000;i++) { if (i%4==0) sample(); step(); }
    assert(coil && op.state==OperationState::Ready && report.phase==AwaitHold);
}
void hold(unsigned ticks,bool run=true) {
    for (unsigned i=0;i<ticks;i++) {
        if (i%4==0) {
            if (run) sample(Connected|R1,.25f); else sample();
        }
        step();
    }
}
void enable() {
    sample(); mode(RUN_TELEOP); step();
    sample(Connected|Neutral|R1); step();
}
void done() {
    assert(!coil && op.state==OperationState::Off && report.phase==Complete);
    for (auto &d:drives) assert(!d.permitted);
    unsigned before=nonzero;
    sample(); step(); sample(Connected|Neutral|Options); mode(ARM); step();
    assert(!coil && !op.start_accepted && nonzero==before);
}
void motor_check() {
    unsigned prior=commits;
    assert(select(MotorCheck));
    arm(); hold(100,false); done();
    assert(commits==prior);
}

// The Python trial runner can supply the same host-bin packets as the ROS
// bridge. One request advances the test clock 5 ms. No real devices.
int pipe_trial() {
    pipe_mode=true;
    uint16_t n;
    while (fread(&n,2,1,stdin)==1) {
        assert(n<=2*MaxFrame);
        bytes.resize(n);
        if (n) assert(fread(bytes.data(),1,n,stdin)==n);
        Decoder d; Packet p;
        for (auto b:bytes) if (d.push(b,p) && p.header.type==ROTATION_SETUP) {
            RotationSetup s{};
            assert(p.read(s));
            zero=s.kind==MotorCheck;
            signs=s.reverse_mask;
        }
        step();
        // Zero-length COBS record marks the end of this clock step.
        fputc(0,stdout);
        fflush(stdout);
    }
    assert(!coil && !op.output_permitted);
    return 0;
}
}

int main(int argc,char **argv) {
    CentralApp central(9,{read_usb,write_usb,can1,can3,[]{return !estop;},set_coil,
                          []{return true;},[]{return !coil && !estop;},0x12345678,
                          nullptr,0x1234,0x5678});
    app=&central;
    for (int i=0;i<3;i++)
        drive_init(&drives[i],{nullptr,reply,[](void *,int16_t a,int16_t b){
            assert(!zero || (!a && !b)); return true;
        }},i+1,boots[i]);
    if (argc==2 && !strcmp(argv[1],"--pipe")) return pipe_trial();
    if (argc==2 && (!strcmp(argv[1],"--dynamic") || !strcmp(argv[1],"--stall"))) {
        const bool stalled=!strcmp(argv[1],"--stall");
        dynamic_load=true;
        for (int i=0;i<3;i++) {
            const double initial[]={-449.824, -432.598, 89.736};
            angle[i]=plant[i].steer_deg=initial[i];
            // High realistic stiction (600..900 raw, matching R8/R11 bench units)
            // must break away cleanly on Lifted. An immobilized wheel must abort
            // with WheelError and power off without bricking Central into Fault.
            plant[i].stiction=(stalled && i==1) ? 5000 : 600+150*i;
        }
        assert(select(Lifted)); arm(); enable(); hold(600);
        assert(saw_accel && saw_fraction);
        if (stalled) {
            assert(!coil && op.state==OperationState::Off &&
                   report.phase==Aborted && report.error==RotationTrial::WheelError);
        } else {
            assert(saw_decel);
            done();
        }
        return 0;
    }
    assert(argc==1);
    send_counters=false;
    assert(!select(MotorCheck) && !coil); // booted, no counter report
    send_counters=true;
    assert(!select(Ground));
    sample(); step(); mode(ARM); step(); assert(!op.start_accepted && !coil);
    // A tick between Options and ARM consumes the edge while still Off.
    assert(select(MotorCheck));
    sample(); step(); sample(Connected|Neutral|Options); step();
    mode(ARM); step();
    assert(!op.start_accepted && !coil);
    for (int i=0;i<5;i++) step();
    assert(!op.start_accepted && !coil && report.error==RotationTrial::StartFailed);
    motor_delay_us=1750000;
    motor_check();
    for (auto &d:drives) assert(!(d.errors & DRIVE_ERR_TIMEOUT));
    motor_delay_us=0;
    assert(!permissions && !nonzero);
    // Lifted can be selected directly (even after a failed/cancelled attempt) without
    // forcing a redundant MotorCheck, while Ground still strictly requires a passing Lifted.
    assert(select(Lifted));
    sample(Connected|Options|Neutral); mode(ARM); step();
    assert(!op.start_accepted && !coil);
    assert(select(Lifted)); arm(); enable(); hold(1200); done();
    assert(nonzero>0 && permissions==3);
    assert(fabsf(angle[0]+90)<.001f && fabsf(angle[1]+90)<.001f && fabsf(angle[2]-90)<.001f);
    unsigned before=nonzero;
    angle[1]+=8;
    assert(!select(Ground,5) && !coil);
    angle[1]-=8;
    assert(select(Ground,5)); arm(); enable(); hold(320); done();
    assert(nonzero>before && !select(Ground,5));
    assert(select(Lifted)); arm(); enable(); hold(50);
    sample(); step(); hold(100,false);
    assert(!coil && report.phase==Aborted && !select(Ground));
    assert(select(Lifted)); arm(); enable(); hold(50);
    for (int i=0;i<260;i++) step();  // input disappears
    assert(!coil && report.phase==Aborted && report.error==RotationTrial::MissedDeadline);
    assert(select(Lifted)); arm(); enable(); hold(8);
    sample(Connected|R1,0,.1f); step(); hold(120,false);
    assert(!coil && report.phase==Aborted && report.error==RotationTrial::InvalidCommand);
    assert(select(Lifted)); arm(); enable(); hold(8);
    send(UPPER_GOAL,UpperGoal{30,0,0,1,0}); step(); hold(120,false);
    assert(!coil && report.phase==Aborted && report.error==RotationTrial::InvalidCommand);
    assert(select(Lifted)); arm(); enable(); hold(50);
    estop=true; step();
    assert(!coil && op.state==OperationState::Fault);
    estop=false;
    // Clean CLEAR_FAULT recovery after HELLO: releases dead trial, transitions Fault -> Off
    // without reboot or auto-restart, and permits a fresh commissioning stage.
    send(HELLO,Hello{});
    for (int i=0;i<5;i++) step();
    assert(!coil && op.state==OperationState::Fault);
    sample(); mode(CLEAR_FAULT); step();
    assert(!coil && op.state==OperationState::Off);
    assert(select(MotorCheck));
    // Independent boots for failure tests.
    for (unsigned fault=0;fault<7;fault++) {
        CentralApp test(9,{read_usb,write_usb,can1,can3,[]{return true;},set_coil,
                            []{return true;},[]{return !coil;},0x12345678,nullptr,0x1234,0x5678});
        app=&test;
        op={};
        send_counters=true;
        odom_drops=0;
        reverse_yaw=false;
        for (unsigned i=0;i<3;i++) {
            angle[i]=0;
            drive_init(&drives[i],{nullptr,reply,[](void*,int16_t,int16_t){return true;}},i+1,boots[i]);
        }
        if (fault==6) {
            // Historical baseline is admissible (including historical CAN RX losses).
            // A new odom drop needs a quiet second.
            odom_drops=106;
            test.can1_rx_lost();
            test.can3_rx_lost();
            assert(select(MotorCheck) && !coil);
            odom_drops++;
            assert(!select(MotorCheck) && !coil);
            hold(201,false);
            assert(select(MotorCheck) && !coil);
            continue;
        }
        motor_check();
        assert(select(Lifted)); arm(); enable();
        unsigned count=nonzero;
        if (fault==0) {
            stuck=true;
            hold(160);
            assert(!coil && op.state==OperationState::Fault && nonzero==count);
            stuck=false;
        } else if (fault==1) {
            test.can1_rx_lost();
            step();
            assert(!coil && op.state==OperationState::Fault && nonzero==count);
        } else if (fault==2) {
            hold(1200); done();
            assert(select(Ground,0)); arm(); enable();
            reverse_yaw=true;
            hold(400);
            assert(!coil && report.phase==Aborted && report.error==RotationTrial::WrongYaw);
        } else {
            if (fault==3) odom_drops=1;
            if (fault==4) {
                const uint8_t detail[]={0xc7,1,7,0x71,5,0,0,0};
                test.can1_rx(now,CAN1_ODOM_TX_FAULT,detail,8);
                step();
                assert(coil); // periodic replay of historical first fault
                odom_drops=1;
            }
            if (fault==5) {
                send_counters=false;
                hold(199,false);
                assert(coil); // 995 ms since last counter report
            }
            step();
            assert(!coil && op.state==OperationState::Fault && nonzero==count);
            send_counters=true;
            odom_drops=0;
            hold(60,false);
            assert(!coil && report.phase==Aborted && nonzero==count);
        }
    }
    puts("zero-output motor check, tangent alignment, signed pulse, single start, release and estop OK");
}
