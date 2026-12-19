// Hardware-free V3 service tests. --pipe connects the host updater to simulated CAN boards.
#include "central_v3_app.h"
extern "C" {
#include "sensor_codec.h"
}
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace dsd;
using namespace central;
using namespace host;

namespace dsd::central {
// Force an internal fatal before an otherwise complete group. The default
// fusion configuration does not normally exercise residual timeout.
struct FusionFaultInjection {
    static void fail(CentralApp &app) { app.fusion.step(FusionInput{}); }
};
}
namespace {
struct Message { uint8_t bus; uint16_t id; std::vector<uint8_t> data; };
std::vector<Message> out;
std::vector<uint8_t> input;
bool pins_ok=true, tx_ready=true, crystal=true;
uint64_t now=0;
uint32_t simulated_tag=0x12345678;

bool write(uint8_t bus,uint16_t id,const void *raw,size_t n)
{
    auto bytes=static_cast<const uint8_t *>(raw);
    out.push_back({bus,id,{bytes,bytes+n}});
    return true;
}
CentralIO io() {
    return {[](uint8_t *p,size_t cap){
                assert(input.size()<=cap);
                auto size=input.size();
                if (size) memcpy(p,input.data(),size);
                input.clear();
                return size;
            },
            [](const uint8_t *p,size_t n){return write(0,0,p,n);},
            [](uint16_t id,const uint8_t *p){return tx_ready && write(1,id,p,8);},
            [](uint16_t id,const void *p,uint8_t n){return tx_ready && write(3,id,p,n);},
            []{return true;}, [](bool enabled){assert(!enabled);},
            []{return crystal;}, []{return pins_ok;}, simulated_tag,
            [](bool drive,uint16_t id,const uint8_t *p,uint8_t n) {
                return tx_ready && write(drive ? 3 : 1,id,p,n);
            },0x11223344,0xaabbccdd};
}
void submit(CentralApp &app, Type type, const void *p, size_t n) {
    out.clear();
    Frame f;
    assert(encode(type,1,p,n,f));
    input.assign(f.bytes,f.bytes+f.size);
    app.poll_host(now);
}
void hello(CentralApp &app) {
    Hello h{};
    submit(app,HELLO,&h,sizeof h);
    assert(out.size()==1);
}
MaintenanceRequest opening(uint8_t unit=1) {
    return {8,123,1,0,unit,MaintOpen,{}};
}
void service(CentralApp &app, MaintenanceRequest r) {
    submit(app,CAN_MAINT,&r,sizeof r);
}
void begin(CentralApp &app, MaintenanceRequest &r) {
    hello(app);
    service(app,r);
    assert(out.size()==1 && out[0].bus==0);
    ++r.request;
    r.op=MaintTransfer;
    memcpy(r.packet,"INFO",4);
    r.packet[4]=1;
    memcpy(r.packet+28,"UPD1",4);
}
void normal_samples(CentralApp &app,uint32_t sample,uint32_t drive_version=3,
                    bool omit_hello2=false,bool omit_state2=false) {
    for (uint8_t i=1;i<=3;i++) {
        uint32_t h[8]={i,0,0x11223344,drive_version,DSD_ROBOT_CONSTANTS_HASH,uint32_t(i)|0x700,0,0};
        if (i!=2 || !omit_hello2) app.can3_rx(now,0x400+i,h,sizeof h);
        drive_v2_state_t s{};
        s.node_boot=i;
        s.sequence=sample;
        s.flags=V2_AMT|V2_CAL;
        s.validity=1;
        if (i!=2 || !omit_state2) app.can3_rx(now,V2_STATE+i,&s,sizeof s);
    }
    const uint8_t ident[8]={0xdd,0xcc,0xbb,0xaa,3,UPD1_ODOM_CONFIG,0x47,0};
    const uint8_t boot[8]={9};
    app.can1_rx(now,0x6c4,ident,8);
    app.can1_rx(now,0x6f4,boot,8);
    uint8_t xy[8]{},yaw[8]{},imu[8]{},wheels[8]{};
    yaw[6]=wheels[7]=sample;
    yaw[7]=wheels[6]=CAN1_VALID|CAN1_BIAS_OK|CAN1_STATIONARY;
    app.can1_rx(now,CAN1_ODOM_XY,xy,8);
    app.can1_rx(now,CAN1_ODOM_YAW,yaw,8);
    app.can1_rx(now,CAN1_IMU_COMPACT,imu,8);
    app.can1_rx(now,CAN1_ODOM_WHEELS,wheels,8);
}
uint8_t last_mask() {
    Decoder decoder;
    Packet p;
    uint8_t mask=255;
    for (auto &m:out) if (!m.bus)
        for (auto b:m.data) if (decoder.push(b,p) && p.header.type==PEER_DIAG) {
            PeerDiag d{};
            assert(p.read(d));
            mask=d.matched;
        }
    return mask;
}
DriveLinkDiag latest_drive_link() {
    Decoder decoder;
    Packet packet;
    DriveLinkDiag d{};
    for (const auto &m:out) if (!m.bus)
        for (uint8_t b:m.data) if (decoder.push(b,packet) && packet.header.type==DRIVE_LINK_DIAG)
            assert(packet.read(d));
    assert(d.time_us==now);
    return d;
}

void drive_link_diagnostics() {
    CentralApp app(8,io());
    hello(app);
    unsigned seq=0;
    auto tick=[&](bool skip_id=false,bool skip_state=false) {
        now+=5000;
        normal_samples(app,++seq,3,skip_id,skip_state);
        assert(!app.tick(now).op.motor_power_enable);
    };
    tick(); tick();
    assert(last_mask()==15 && !latest_drive_link().mismatch[1]);
    for (int i=0;i<200;i++) tick(true);
    auto d=latest_drive_link();
    assert(last_mask()==13 && d.hello_age_us[1]==1000000 && d.mismatch[1]==2 && !d.state_age_us[1]);
    for (int i=0;i<20;i++) tick(false,i>=14);
    d=latest_drive_link();
    assert(last_mask()==13 && d.state_age_us[1]==30000 && d.mismatch[1]==16 && !d.hello_age_us[1]);
    app.can3_rx_lost(2);
    for (int i=0;i<20;i++) tick();
    d=latest_drive_link();
    assert(last_mask()==15 && !d.mismatch[1] && d.sequence_gaps[1]==6 && d.rx_loss_events==2);
    assert(!d.sequence_gaps[0] && !d.sequence_gaps[2]);
}
void odom_link_diagnostics() {
    CentralApp app(8,io());
    hello(app);
    now+=10000;
    normal_samples(app,25);
    assert(!app.tick(now).state.degraded_flags);
    out.clear();
    app.can1_rx_lost();
    app.can1_rx_lost();
    const uint8_t diag[]={1,0,2,0,3,0,4,1};
    app.can1_rx(now+1,CAN1_ODOM_TX_DIAG,diag,7);
    assert(out.empty());
    app.can1_rx(now+2,CAN1_ODOM_TX_DIAG,diag,8);
    assert(out.size()==1 && !out[0].bus);
    Decoder decoder;
    Packet packet{};
    OdomLinkDiag link{};
    for (uint8_t b:out[0].data) if (decoder.push(b,packet)) {
        assert(packet.header.type==ODOM_LINK_DIAG && packet.read(link));
    }
    assert(link.time_us==now+2 && link.arbitration_lost==1 && link.tx_errors==2);
    assert(link.retries==3 && link.drops==260 && link.can1_rx_loss_events==2);

    // Replay boot 12: fresh XY, IMU and WHEELS 26 but no YAW 26.
    // Diagnostic traffic cannot stand in for a sample or reset the fault.
    uint8_t data[8]{};
    app.can1_rx(now+7000,CAN1_ODOM_XY,data,8);
    app.can1_rx(now+9000,CAN1_IMU_COMPACT,data,8);
    data[6]=13; data[7]=26;
    now+=10043;
    app.can1_rx(now,CAN1_ODOM_WHEELS,data,8);
    assert(app.tick(now).state.degraded_flags&ESTIMATOR_FATAL);
    for (int i=0;i<2;i++) {
        now+=10000;
        normal_samples(app,27+i);
        assert(app.tick(now).state.degraded_flags&ESTIMATOR_FATAL);
    }
    for (auto &m:out) if (!m.bus)
        for (auto b:m.data) if (decoder.push(b,packet) && packet.header.type==ODOM_FAULT) {
            OdomFault fault{};
            assert(packet.read(fault) && fault.cause==1 && fault.gap_us==10043);
            assert(fault.yaw_seq==25 && fault.wheel_seq==26 && fault.quality==13);
            return;
        }
    assert(false && "missing YAW must remain diagnosable");
}
void complete_measurement_groups() {
    // Last group's IMU is only 10 ms old and its XY can be less than 10 ms
    // old. Neither can be reused to complete a different WHEELS sequence.
    for (uint16_t missing : {CAN1_ODOM_XY,CAN1_ODOM_YAW,CAN1_IMU_COMPACT}) {
        CentralApp app(8,io());
        hello(app);
        now+=10000;
        normal_samples(app,255);
        assert(!app.tick(now).state.degraded_flags);
        uint8_t xy[8]{},yaw[8]{},imu[8]{},wheels[8]{};
        yaw[7]=wheels[6]=13;
        if (missing!=CAN1_ODOM_XY) app.can1_rx(now+7000,CAN1_ODOM_XY,xy,8);
        if (missing!=CAN1_ODOM_YAW) app.can1_rx(now+8000,CAN1_ODOM_YAW,yaw,8);
        if (missing!=CAN1_IMU_COMPACT) app.can1_rx(now+9000,CAN1_IMU_COMPACT,imu,8);
        now+=10000;
        app.can1_rx(now,CAN1_ODOM_WHEELS,wheels,8);
        assert(app.tick(now).state.degraded_flags&ESTIMATOR_FATAL);
        for (int i=1;i<=2;i++) {
            now+=10000;
            normal_samples(app,i);
            assert(app.tick(now).state.degraded_flags&ESTIMATOR_FATAL);
        }
        Decoder decoder;
        Packet packet{};
        OdomFault fault{};
        for (auto &m:out) if (!m.bus)
            for (auto b:m.data) if (decoder.push(b,packet) && packet.header.type==ODOM_FAULT)
                assert(packet.read(fault));
        assert(fault.cause==(missing==CAN1_IMU_COMPACT ? 2 : 1));
        assert(fault.gap_us==10000 && fault.wheel_seq==0);
    }
}

void recovery_tests() {
    for (int test=0;test<8;test++) {
        CentralApp app(8,io());
        hello(app);
        uint32_t n=190;
        auto group=[&](unsigned dt=10000) {
            now+=dt;
            normal_samples(app,++n);
            const auto &r=app.tick(now);
            assert(!r.op.start_accepted && !r.op.prepare_requested && !r.op.motor_power_enable);
            return bool(r.state.degraded_flags&ESTIMATOR_FATAL);
        };
        assert(!group());
        if (test==1) FusionFaultInjection::fail(app);
        assert(group(test==1 ? 10000 : 33000));
        const auto first=now;
        // A 33 ms gap ends with a complete group. It is the first group
        // of the new window. A skipped sequence at 20 ms restarts it.
        for (int i=0;i<80;i++) assert(group());
        if (test==2) { ++n; assert(group(20000)); }
        if (test==3) { pins_ok=false; assert(group()); pins_ok=true; assert(group()); }
        if (test==4) crystal=false;
        if (test==5) assert(group(20001));
        if (test==6) {
            const uint8_t bad[8]={};
            app.can1_rx(now+1,UPD1_ODOM_IDENT,bad,8);
            assert(group());
        }
        if (test==7) {
            uint8_t w[8]{};
            w[6]=CAN1_VALID|CAN1_BIAS_OK;
            w[7]=++n; // WHEELS only: no fresh XY, YAW or IMU
            now+=10000;
            app.can1_rx(now,CAN1_ODOM_WHEELS,w,8);
            assert(app.tick(now).state.degraded_flags&ESTIMATOR_FATAL);
            assert(group());
        }
        for (int i=0;i<(test==0 ? 19 : 99);i++) assert(group());
        assert(group()==(test==1 || test==4));
        crystal=true;
        for (int i=0;i<10;i++) assert(group()==(test==1 || test==4));
        OdomRecovery recovered{};
        OdomFault fault{};
        Decoder decoder;
        Packet packet{};
        for (auto &m:out) if (!m.bus) for (auto b:m.data) if (decoder.push(b,packet)) {
            if (packet.header.type==ODOM_RECOVERY) assert(packet.read(recovered));
            if (packet.header.type==ODOM_FAULT) assert(packet.read(fault));
        }
        assert(fault.time_us==first && fault.cause==(test==1 ? 8 : 4));
        if (test==1 || test==4) assert(!recovered.count);
        else assert(recovered.count==1 && recovered.time_us==now-100000);
        if (test==0) {
            auto input_step=[&](unsigned i,bool options,bool arm) {
                TeleopInput a{i,0,uint16_t(Connected|Neutral|(options ? Options : 0)),0,0,0};
                submit(app,TELEOP_INPUT,&a,sizeof a);
                ModeReq req{ARM,i};
                if (arm) submit(app,MODE_REQ,&req,sizeof req);
                now+=5000;
                normal_samples(app,++n);
                return app.tick(now).op.start_accepted;
            };
            assert(!input_step(1,true,true));  // no new release
            assert(!input_step(2,false,false));
            assert(!input_step(3,false,true)); // ARM alone
            assert(!input_step(4,false,false));
            assert(input_step(5,true,true));
        }
    }
}

void first_tx_loss() {
    CentralApp app(8,io());
    hello(app);
    now+=10000;
    normal_samples(app,1);
    const uint64_t first=now+11;
    const uint8_t detail[]={0xc7,1,255,0x71,5,0x30,0x32,0x51};
    app.can1_rx(first-1,CAN1_ODOM_TX_FAULT,detail,7);
    app.can1_rx(first,CAN1_ODOM_TX_FAULT,detail,8);
    // A later loss and a disconnected host must not overwrite the first.
    const uint8_t later[]={0,0,1,0x20,0,4,0,0};
    app.can1_rx(first+1,CAN1_ODOM_TX_FAULT,later,8);
    hello(app);
    for (int i=0;i<55;i++) {
        now+=5000;
        normal_samples(app,i+2);
        app.tick(now);
    }
    Decoder decoder;
    Packet packet{};
    unsigned messages=0;
    for (auto &m:out) if (!m.bus)
        for (auto b:m.data) if (decoder.push(b,packet) && packet.header.type==ODOM_TX_FAULT) {
            OdomTxFault fault{};
            assert(packet.read(fault) && fault.first_rx_us==first && fault.odom_boot==9);
            assert(fault.age_us==455 && fault.sequence==255 && fault.detail==0x71);
            assert(fault.tsr==5 && fault.esr==0x30 && fault.tec==0x32 && fault.rec==0x51);
            ++messages;
        }
    assert(messages==2);
}

void service_gap() {
    CentralApp app(8,io());
    hello(app);
    for (int i=0;i<4;i++) {
        now+=5000;
        normal_samples(app,i+1);
        assert(!app.tick(now).state.degraded_flags);
    }
    assert(last_mask()==15);
    auto req=opening(4);
    service(app,req);
    for (int i=0;i<25;i++) {
        now+=5000;
        assert(!app.tick(now).state.degraded_flags);
    }
    req.op=MaintClose; ++req.request;
    service(app,req);
    hello(app);
    for (int i=0;i<20;i++) {
        now+=5000;
        normal_samples(app,i+5,2);
        assert(!app.tick(now).state.degraded_flags);
    }
    assert(last_mask()==8); // legacy HELLO, even with shared drive STATE addresses
    for (int i=0;i<20;i++) {
        now+=5000;
        normal_samples(app,i+25);
        assert(!app.tick(now).state.degraded_flags);
    }
    assert(last_mask()==15);
    // An actual unplanned gap must stay latched even through maintenance.
    now+=40000;
    const auto fault_time=now;
    normal_samples(app,45);
    assert(app.tick(now).state.degraded_flags&ESTIMATOR_FATAL);
    service(app,opening());
    auto close=opening(); close.op=MaintClose; close.request=2;
    service(app,close);
    hello(app);
    now+=5000;
    normal_samples(app,46);
    assert(app.tick(now).state.degraded_flags&ESTIMATOR_FATAL);
    Decoder decoder;
    Packet p;
    for (unsigned k=0;k<205;k++) {
        now+=5000;
        normal_samples(app,47+k);
        app.tick(now);
    }
    for (auto &m:out) if (!m.bus)
        for (auto b:m.data) if (decoder.push(b,p) && p.header.type==ODOM_FAULT) {
            OdomFault fault{};
            assert(p.read(fault) && fault.time_us==fault_time && fault.gap_us==40000);
            assert(fault.cause==4 && fault.wheel_seq==45 && fault.yaw_seq==45);
            return;
        }
    assert(false && "first fault missing after reconnect");
}
void expect_reply(const MaintenanceRequest &r,uint16_t id,const uint8_t *data) {
    assert(out.size()==1 && !out.front().bus);
    Decoder decoder;
    Packet packet{};
    bool complete=false;
    for (uint8_t b:out.front().data) complete=decoder.push(b,packet);
    assert(complete && packet.header.type==CAN_MAINT_RX &&
           packet.header.length==offsetof(MaintenanceEvent,data)+32);
    MaintenanceEvent e{};
    memcpy(&e,packet.data,packet.header.length);
    assert(e.key==r.key && e.request==r.request && e.unit==r.unit && e.id==id &&
           e.length==32 && !memcmp(e.data,data,32));
}

void service_isolation() {
    CentralApp app(8,io());
    hello(app);
    for (unsigned id:{0u,5u,6u,255u}) {
        service(app,opening(uint8_t(id)));
        assert(out.empty());
    }
    auto r=opening(2);
    begin(app,r);
    service(app,r);
    assert(out.size()==1 && out[0].bus==3 && out[0].id==0x412);
    out.clear();
    uint8_t reply[35]={'U','P','A','1',1,0,0,0,'I','N','F','O'};
    upd1_wrap(reply);
    // A shared bus can deliver other drives' replies, unrelated telemetry or a wrong DLC.
    app.can3_rx(now,0x5d1,reply,32);
    app.can3_rx(now,0x5d3,reply,32);
    app.can3_rx(now,0x5d2,reply,16);
    app.can3_rx(now,0x402,reply,32);
    app.can1_rx(now,0x6c4,reply,8);
    assert(out.empty());
    app.can3_rx(now,0x5d2,reply,32);
    expect_reply(r,0x5d2,reply);
    r.op=MaintClose;
    ++r.request;
    service(app,r);
    service(app,opening(4));
    assert(out.empty()); // no reuse of the closed binding

    r=opening(4);
    ++r.key;
    begin(app,r);
    service(app,r);
    for (int i=0;i<4;i++) app.poll_host(++now);
    out.clear();
    app.can3_rx(now,0x5d2,reply,32);
    auto fragment=[&](unsigned i) {
        uint8_t f[8]={uint8_t(0xe0+i)};
        memcpy(f+1,reply+i*7,7);
        app.can1_rx(now,0x6d4,f,8);
    };
    fragment(0);
    now+=30001;
    for (unsigned i=1;i<5;i++) fragment(i);
    reply[34]^=1;
    for (unsigned i=0;i<5;i++) fragment(i);
    assert(out.empty()); // expired and bad-CRC replies are never exposed over USB
    reply[34]^=1;
    for (unsigned i=0;i<5;i++) fragment(i);
    expect_reply(r,0x6d4,reply);
}

void legacy_pose() {
    CentralApp app(8,io());
    hello(app);
    service(app,opening(4));
    out.clear();
    uint8_t raw[68]{},payload[32]{},data[8]{};
    assert(sensor_block(raw,1,32,129,777,1,6,payload)==68);
    auto push=[&](unsigned part,int fault) {
        sensor_fragment(raw,68,part,777,data);
        if (part==4 && fault==1) return;
        if (part==4 && fault==2) data[0]^=1;
        if (part==4 && fault==3) data[4]^=1;
        if (part==4 && fault==4) now+=20000;
        now+=140;
        app.can1_rx(now,0x304,data,8);
    };
    for (int fault=1;fault<=4;fault++) {
        for (unsigned part=0;part<14;part++) push(part,fault);
        assert(out.empty());
    }
    for (unsigned part=0;part<14;part++) push(part,0);
    assert(out.size()==1 && !out[0].bus);
    Decoder d;
    Packet pkt;
    bool ok=false;
    for (auto b:out[0].data) ok=d.push(b,pkt);
    assert(ok && pkt.header.type==CAN_MAINT_RX);
    MaintenanceEvent event{};
    assert(pkt.read(event) && event.id==0x304 && event.length==68);
    assert(!memcmp(event.data,raw,68));
    for (unsigned part=0;part<14;part++) push(part,0);
    assert(out.size()==1); // bounded USB rate
    out.clear();
}

void invalid_transfers() {
    struct BadOp { const char *name; uint32_t arg; };
    const BadOp bad[]={{"BOOT",1},{"DATA",3},{"DATA",65536},{"BEGN",0x211},
                       {"DONE",65537},{"RUN!",0},{"WAVE",0}};
    for (uint8_t id:{1,4}) for (auto op:bad) {
        CentralApp app(8,io());
        auto r=opening(id);
        begin(app,r);
        memcpy(r.packet,op.name,4);
        memcpy(r.packet+8,&op.arg,4);
        service(app,r);
        app.poll_host(++now);
        assert(out.empty());
        r.op=MaintKeep;
        ++r.request;
        service(app,r);
        assert(out.empty()); // reject ends the maintenance session on both buses
    }
}

void tests() {
    legacy_pose();
    for (uint8_t id=1;id<=4;id++) {
        CentralApp app(8,io());
        auto r=opening(id);
        service(app,r);
        assert(out.empty()); // no HELLO
        begin(app,r);
        service(app,r);
        for (int i=0;i<7;i++) app.poll_host(++now);
        if (id==4) {
            assert(out.size()==5);
            upd1_rx_t group{};
            for (auto &m:out) {
                assert(m.bus==1 && m.id==0x6b4 && m.data.size()==8);
                bool good=upd1_fragment(&group,m.data.data(),now);
                assert(good==(&m==&out.back()));
            }
            assert(!memcmp(r.packet,group.bytes,32));
        } else {
            assert(out.size()==1 && out[0].bus==3 && out[0].id==0x410+id);
        }
        service(app,r);
        assert(out.empty()); // replay closes the session
        r.request++;
        service(app,r);
        assert(out.empty());
    }
    for (int fault=0;fault<9;fault++) {
        CentralApp app(8,io());
        auto r=opening();
        begin(app,r);
        switch (fault) {
        case 0: pins_ok=false; break;
        case 1: r.unit=2; break;
        case 2: r.key++; break;
        case 3: r.central_boot++; break;
        case 4: now+=1200000; break;
        case 5: memcpy(r.packet,"MOVE",4); break;
        case 6: memset(r.packet+28,0,4); break;
        case 7: r.packet[4]=0; break;
        case 8: {
            ModeReq arm{ARM,1};
            submit(app,MODE_REQ,&arm,sizeof arm);
            break;
        }
        }
        service(app,r);
        assert(out.empty());
        pins_ok=true;
        service(app,opening());
        assert(out.empty());
    }
    CentralApp app(8,io());
    hello(app);
    TeleopInput neutral{1,0,Connected|Neutral,0,0,0};
    submit(app,TELEOP_INPUT,&neutral,sizeof neutral);
    hello(app);
    service(app,opening());
    assert(out.empty()); // rebinding never clears a motion input seen this boot
    CentralApp other(8,io());
    auto r=opening(4);
    begin(other,r);
    tx_ready=false;
    service(other,r);
    other.poll_host(now+19999);
    tx_ready=true;
    other.poll_host(now+20000);
    assert(out.empty()); // do not drain a stalled Classic CAN request after failure
    for (int fault=0;fault<3;fault++) {
        CentralApp c(8,io());
        auto q=opening(4);
        begin(c,q);
        service(c,q);
        assert(out.size()==1 && out[0].data[0]==0xe0);
        out.clear();
        if (!fault) { q.op=MaintClose; q.request++; service(c,q); }
        if (fault==1) pins_ok=false;
        c.poll_host(now+20000);
        pins_ok=true;
        c.poll_host(now+21000);
        assert(out.empty());
    }
}

// Synchronous packets on stdin/stdout. No serial, USB or CAN interface is opened.
void pipe_test() {
    CentralApp app(8,io());
    uint64_t next=0;
    for (;;) {
        uint8_t bus;
        uint16_t id,n;
        if (!fread(&now,sizeof now,1,stdin)) return;
        assert(fread(&bus,1,1,stdin) && fread(&id,2,1,stdin) && fread(&n,2,1,stdin));
        assert(n<=MaxFrame && (!bus || n<=64));
        std::vector<uint8_t> bytes(n);
        if (n) assert(fread(bytes.data(),1,n,stdin)==n);
        out.clear();
        while (next<=now) {
            app.tick(next);
            next+=5000;
        }
        if (bus==0) input=bytes;
        if (bus==1) app.can1_rx(now,id,bytes.data(),uint8_t(n));
        if (bus==3) app.can3_rx(now,id,bytes.data(),uint8_t(n));
        for (int k=0;k<7;k++) app.poll_host(now);
        for (const auto &m:out) {
            uint16_t size=uint16_t(m.data.size());
            fwrite(&m.bus,1,1,stdout);
            fwrite(&m.id,2,1,stdout);
            fwrite(&size,2,1,stdout);
            fwrite(m.data.data(),1,size,stdout);
        }
        fputc(255,stdout);
        fflush(stdout);
    }
}
}

int main(int argc,char **argv)
{
    if (argc==1) { tests(); service_isolation(); invalid_transfers(); service_gap();
                   odom_link_diagnostics(); drive_link_diagnostics();
                   complete_measurement_groups(); first_tx_loss(); recovery_tests(); }
    else if (argc==3 && !strcmp(argv[1],"--pipe")) {
        simulated_tag=uint32_t(strtoul(argv[2],nullptr,16));
        pipe_test();
    } else return 2;
}
