// The real CentralApp and three drive applications. Synthetic motor/encoder
// feedback follows the last command. This checks the wire and interlocks,
// not actual motor response, installed polarity or stopping distance.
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
uint64_t now=100000;
uint32_t seq,requests,permissions,commits,nonzero;
bool coil,estop,stuck,zero,reverse_yaw;
bool send_counters=true, omit_yaw=false;
uint16_t odom_drops=0, flags=0;
bool pipe_mode,ordinary,defer_prepare;
drive_v2_request_t queued[3]{};
unsigned delay_ms;
uint64_t powered_at;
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
    if (defer_prepare && id>V2_PREPARE && id<=V2_PREPARE+3) {
        assert(!coil && len==sizeof(queued[0]));
        memcpy(&queued[id-V2_PREPARE-1],data,len);
        return true;
    }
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
        memcpy(&t,data,len);
        assert(std::abs(t.wheel_rpm_milli)<=18365);
        if (t.wheel_rpm_milli) {
            ++nonzero;
            assert((t.wheel_rpm_milli<0)==bool(signs&(1u<<i)));
            if (!ordinary) for (float v:angle) assert(fabsf(remainderf(v-90,180))<2);
        }
        if (!stuck) assert(fabsf(t.steer_mdeg*.001f-angle[i])<.21f);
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
void step() {
    for (unsigned j=0;j<5;j++) {
        now+=1000;
        for (unsigned i=0;i<3;i++) {
            auto &d=drives[i];
            if (queued[i].request) {
                drive_rx(&d,now/1000,V2_PREPARE+i+1,&queued[i],sizeof queued[i]);
                queued[i]={};
            }
            drive_sample_t m{};
            constexpr unsigned lead[]={0,60,20};
            m.motors_ok=coil && (now-powered_at)/1000+lead[i]>=delay_ms;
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
        const uint16_t counters[]={111,0,5,odom_drops};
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
        if (!omit_yaw) app->can1_rx(now,0x301,yaw,8);
        app->can1_rx(now,0x303,imu,8);
        app->can1_rx(now,0x302,w,8);
    }
    const bool was_powered=coil;
    const auto &r=app->tick(now);
    if (coil && !was_powered) powered_at=now;
    op=r.op;
    flags=r.state.degraded_flags;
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
    for (int i=0;i<40;i++) { if (i%4==0) sample(); step(); }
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

// Exercise the same CentralApp and drive_tick watchdogs as the stand,
// including a fresh power qualification before each independent lift.
void startup(unsigned delay, uint8_t profile, Action action, bool deferred=true) {
    CentralApp test(9,{read_usb,write_usb,can1,can3,[]{return true;},[](bool on){coil=on;},
                       []{return true;},[]{return !coil;},0x12345678,nullptr});
    app=&test;
    op={}; report={};
    zero=ordinary=false;
    delay_ms=0;
    // Ordinary startup drives forward. Start parallel in local jig coordinates.
    const float forward[3]={-60,60,0};
    if (!profile) signs=7; // all negative local RPM in this posture
    for (int i=0;i<3;i++) {
        angle[i]=profile ? 0.f : forward[i];
        drive_init(&drives[i],{nullptr,reply,[](void*,int16_t a,int16_t b){
            assert(!zero || (!a && !b)); return true;
        }},i+1,boots[i]);
    }
    if (profile==Lifted) motor_check();
    if (profile) assert(select(profile));
    else {
        ordinary=true;
        send(HELLO,Hello{});
        hold(6,false);
    }
    // PREPARE is normally delivered on the next 1 ms drive tick.
    // Also test simultaneous watchdogs with zero transport delay.
    defer_prepare=deferred;
    delay_ms=delay;
    unsigned grants=permissions, sent=commits;
    sample(); step(); sample(Connected|Neutral|Options); mode(ARM); step();
    assert(op.start_accepted && op.prepare_requested && !coil);
    const auto start=now, epoch=op.epoch;
    assert(epoch==(profile==Lifted ? 2u : 1u));
    for (int i=0;i<400;i++) {
        if (i%4==0) sample();
        step();
        if (i==0) {
            assert(coil && op.state==OperationState::Starting);
            for (auto &d:drives) {
                assert(d.session.epoch==epoch && d.session.central_boot==9);
                assert(d.prepared==!zero && !d.permitted);
            }
        }
        if (op.state==OperationState::Ready) break;
        assert(permissions==grants && commits==sent);
    }
    if (delay>2000) {
        assert(now-start==2000000 && !coil);
        if (deferred || zero) {
            assert(op.state==OperationState::Off && op.reason==OperationReason::StartTimeout);
        } else {
            assert(op.state==OperationState::Fault && op.reason==OperationReason::DriveLost);
        }
        hold(100,false);
        assert(!coil && op.epoch==epoch && permissions==grants && commits==sent);
        if (profile) assert(report.phase==Aborted);
        return;
    }
    assert(coil && op.state==OperationState::Ready && now-start<2000000);
    assert(now-powered_at>=delay*1000u);
    hold(6,false);
    if (zero) {
        hold(100,false); done();
        assert(permissions==grants && commits==sent);
        return;
    }
    assert(permissions==grants+3 && commits>sent);
    if (profile==Lifted) {
        enable(); hold(1000); done();
        return;
    }
    sample(Connected|Neutral|R1); step();
    if (action==RUN_TRAJ) {
        TrajectoryChunk c{};
        c.chunk_seq=c.segment_count=1;
        c.epoch=epoch; c.t0_us=now+5000;
        c.segments[0].duration_us=60000;
        c.segments[0].vx=.01f;
        Frame f;
        assert(encode(TRAJECTORY_CHUNK,++seq,&c,c.size(),f));
        bytes.insert(bytes.end(),f.bytes,f.bytes+f.size);
    }
    mode(action); step();
    if (action==RUN_TELEOP) { sample(Connected|R1,0,.01f); step(); }
    assert(op.state==OperationState::Running && coil);
    mode(STOP); step(); hold(60,false);
    assert(!coil && op.state==OperationState::Off);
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
    CentralApp central(9,{read_usb,write_usb,can1,can3,[]{return !estop;},[](bool on){coil=on;},
                          []{return true;},[]{return !coil && !estop;},0x12345678,
                          nullptr});
    app=&central;
    for (int i=0;i<3;i++)
        drive_init(&drives[i],{nullptr,reply,[](void *,int16_t a,int16_t b){
            assert(!zero || (!a && !b)); return true;
        }},i+1,boots[i]);
    if (argc==2 && !strcmp(argv[1],"--pipe")) return pipe_trial();
    assert(argc==1);
    send_counters=false;
    assert(select(MotorCheck) && !coil); // complete measurements suffice without 0x374
    send_counters=true;
    assert(!select(Ground));
    sample(); step(); mode(ARM); step(); assert(!op.start_accepted && !coil);
    assert(!select(Lifted));
    motor_check();
    assert(!permissions && !nonzero);
    assert(select(Lifted));
    sample(Connected|Options|Neutral); mode(ARM); step();
    assert(!op.start_accepted && !coil);
    motor_check();
    assert(select(Lifted)); arm(); enable(); hold(1000); done();
    assert(nonzero>0 && permissions==3);
    assert(fabsf(angle[0]+90)<.001f && fabsf(angle[1]+90)<.001f && fabsf(angle[2]-90)<.001f);
    unsigned before=nonzero;
    angle[1]+=8;
    assert(!select(Ground,5) && !coil);
    angle[1]-=8;
    assert(select(Ground,5)); arm(); enable(); hold(320); done();
    assert(nonzero>before && !select(Ground,5));
    motor_check(); assert(select(Lifted)); arm(); enable(); hold(50);
    sample(); step(); hold(100,false);
    assert(!coil && report.phase==Aborted && !select(Ground));
    motor_check(); assert(select(Lifted)); arm(); enable(); hold(50);
    for (int i=0;i<260;i++) step();  // input disappears
    assert(!coil && report.phase==Aborted && report.error==RotationTrial::MissedDeadline);
    motor_check(); assert(select(Lifted)); arm(); enable(); hold(8);
    sample(Connected|R1,0,.1f); step(); hold(120,false);
    assert(!coil && report.phase==Aborted && report.error==RotationTrial::InvalidCommand);
    motor_check(); assert(select(Lifted)); arm(); enable(); hold(8);
    send(UPPER_GOAL,UpperGoal{30,0,0,1,0}); step(); hold(120,false);
    assert(!coil && report.phase==Aborted && report.error==RotationTrial::InvalidCommand);
    motor_check(); assert(select(Lifted)); arm(); enable(); hold(50);
    estop=true; step();
    assert(!coil && op.state==OperationState::Fault);
    estop=false;
    // Independent boots for failure tests. No clearing or resuming a failed run.
    for (unsigned fault=0;fault<10;fault++) {
        CentralApp test(9,{read_usb,write_usb,can1,can3,[]{return true;},[](bool on){coil=on;},
                            []{return true;},[]{return !coil;},0x12345678,nullptr});
        app=&test;
        op={};
        send_counters=true;
        odom_drops=0;
        reverse_yaw=false;
        for (unsigned i=0;i<3;i++) {
            angle[i]=0;
            drive_init(&drives[i],{nullptr,reply,[](void*,int16_t,int16_t){return true;}},i+1,boots[i]);
        }
        if (fault==6) odom_drops=106;
        if (fault==7) {
            motor_check();
            omit_yaw=true; hold(32,false); omit_yaw=false;
            hold(220,false);
            assert(!select(Lifted)); // origin change invalidates the prior check
            motor_check();
            continue;
        }
        if (fault==8) {
            assert(select(MotorCheck));
            sample(); step(); sample(Connected|Neutral|Options); mode(ARM); step();
            assert(op.prepare_requested && !coil);
            // No complete group for >150 ms while PREPARE is outstanding.
            now+=153000;
            op=app->tick(now).op;
            assert(op.state==OperationState::Fault && !coil);
            now+=2000;
            hold(230,false);
            assert(op.state==OperationState::Fault && !coil);
            assert(flags&ESTIMATOR_FATAL); // a fault during PREPARE never self-recovers
            continue;
        }
        motor_check();
        assert(select(Lifted)); arm(); enable();
        if (fault==9) {
            hold(50); sample(); step(); step();
            assert(coil && op.state==OperationState::Stopping);
            omit_yaw=true; hold(2,false); omit_yaw=false;
            assert(coil && op.state==OperationState::Stopping);
            hold(230,false);
            assert(!coil && op.state==OperationState::Off && !(flags&ESTIMATOR_FATAL));
            continue;
        }
        unsigned count=nonzero;
        if (fault==0) {
            stuck=true;
            hold(160);
            assert(!coil && op.state==OperationState::Fault && nonzero==count);
            stuck=false;
        } else if (fault==1) {
            test.can1_rx_lost();
            sample(Connected|R1,.25f);
            step();
            assert(coil && op.state==OperationState::Running && nonzero==count);
        } else if (fault==2) {
            hold(1000); done();
            assert(select(Ground,0)); arm(); enable();
            reverse_yaw=true;
            hold(400);
            assert(!coil && report.phase==Aborted && report.error==RotationTrial::WrongYaw);
        } else {
            if (fault==3) odom_drops=1;
            if (fault==4) {
                const uint8_t detail[]={0xc7,1,7,0x71,5,0,0,0};
                test.can1_rx(now,CAN1_ODOM_TX_FAULT,detail,8);
            }
            if (fault==5) send_counters=false;
            hold(510);
            assert(coil && op.state==OperationState::Running && nonzero>count);
            omit_yaw=true; hold(2); omit_yaw=false;
            assert(coil && op.state==OperationState::Running);
            hold(2);
            omit_yaw=true; hold(32); omit_yaw=false;
            assert(!coil && op.state==OperationState::Fault);
            hold(230,false);
            assert(!coil && op.state==OperationState::Fault && report.phase==Aborted);
            assert(flags&ESTIMATOR_FATAL); // nor one while driving
        }
    }
    for (unsigned delay:{0,500,1000,1750,1900,2100}) {
        startup(delay,MotorCheck,ARM);
        startup(delay,Lifted,RUN_TELEOP);
        startup(delay,0,RUN_TELEOP);
        startup(delay,0,RUN_TRAJ);
    }
    startup(2100,Lifted,RUN_TELEOP,false);
    startup(2100,MotorCheck,ARM,false);
    puts("zero-output motor check, tangent alignment, signed pulse, single start, release and estop OK");
}
