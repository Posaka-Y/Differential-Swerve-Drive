#include "central_v3_app.h"
#include <string.h>
extern "C" {
#include "sensor_codec.h"
}

namespace dsd::central {
using namespace host;
namespace {
constexpr uint64_t lease_us=1200000;

bool valid_request(const uint8_t *p)
{
    // UPD1 is shared with the drive PREPARE address. Never accept raw CAN frames.
    uint32_t nonce,arg;
    memcpy(&nonce,p+4,4);
    memcpy(&arg,p+8,4);
    if (!nonce || memcmp(p+28,"UPD1",4)) return false;
    if (!memcmp(p,"INFO",4) || !memcmp(p,"BOOT",4)) return arg==0;
    if (!memcmp(p,"DATA",4)) return arg<65536 && !(arg&15);
    return arg>=0x212 && arg<=65536 &&
           (!memcmp(p,"BEGN",4) || !memcmp(p,"DONE",4) || !memcmp(p,"RUN!",4));
}
}

bool CentralApp::service_allowed() const
{
    return connected && boot && !motion_seen && !estop && !failed && !running &&
           op.state==OperationState::Off && !op.epoch && !op.prepare_requested &&
           !op.motor_power_enable && !op.output_permitted && io.maintenance_ok && io.maintenance_tx &&
           io.maintenance_ok();
}

void CentralApp::drive_identity(uint64_t us,uint16_t id,const void *data,uint8_t len)
{
    const unsigned i=id-UPD1_DRIVE_HELLO-1;
    if (len!=32) { ++rejected; return; }
    const auto *p=static_cast<const uint8_t *>(data);
    uint64_t generation;
    uint32_t tag, version, profile;
    memcpy(&generation,p,8);
    memcpy(&tag,p+8,4);
    memcpy(&version,p+12,4);
    memcpy(&profile,p+16,4);
    constexpr uint8_t zero[10]{};
    if (!generation || version!=3 || profile!=DSD_ROBOT_CONSTANTS_HASH || p[20]!=i+1 ||
        (p[21]&~7u) || memcmp(p+22,zero,sizeof zero) || tag!=io.drive_tag) {
        ++rejected;
        return;
    }
    if (nodes[i].expected_boot && generation!=nodes[i].expected_boot) failed=true;
    peers.diag.boots[i]=generation;
    peers.diag.tags[i]=tag;
    peers.seen[i]=us;
}

void CentralApp::odom_identity(uint64_t us,uint16_t id,const uint8_t *d,uint8_t len)
{
    if (len!=8) { ++rejected; good_since=0; return; }
    if (id==UPD1_ODOM_IDENT) {
        uint32_t tag;
        memcpy(&tag,d,4);
        if (d[4]!=3 || d[5]!=UPD1_ODOM_CONFIG || d[6]!=0x47 || d[7] || tag!=io.odom_tag) {
            ++rejected;
            good_since=0;
            return;
        }
        peers.diag.tags[3]=tag;
        peers.seen[3]=us;
    } else {
        uint64_t generation;
        memcpy(&generation,d,8);
        if (!generation) { ++rejected; return; }
        if (peers.diag.boots[3] && peers.diag.boots[3]!=generation) {
            peers.seen[3]=0;
            good_since=0;
            if (op.motor_power_enable || op.prepare_requested) failed=true;
        }
        peers.diag.boots[3]=generation;
        peers.odom_boot_at=us;
    }
}

bool CentralApp::odom_identity_ok(uint64_t us) const
{
    return io.odom_tag && peers.diag.tags[3]==io.odom_tag && peers.diag.boots[3] &&
           peers.seen[3] && loss_stage(LOSS_IDENTITY,(us-peers.seen[3])/1000)!=LINK_STOP &&
           peers.odom_boot_at && loss_stage(LOSS_IDENTITY,(us-peers.odom_boot_at)/1000)!=LINK_STOP;
}

uint8_t CentralApp::peer_mask(uint64_t us)
{
    // IDENT and BOOT are sent every 250 ms. The ordinary state deadlines still apply.
    for (auto at:peers.seen) if (at) observe(LOSS_IDENTITY,us-at);
    if (peers.odom_boot_at) observe(LOSS_IDENTITY,us-peers.odom_boot_at);
    auto age=[us](uint64_t at){return at && us-at<UINT32_MAX ? uint32_t(us-at) : UINT32_MAX;};
    drive_link.time_us=us;
    uint8_t mask=0;
    for (unsigned i=0;i<3;i++) {
        drive_link.hello_age_us[i]=age(peers.seen[i]);
        drive_link.state_age_us[i]=age(nodes[i].at);
        drive_link.mismatch[i]=(!peers.seen[i] ? 1 : loss_stage(LOSS_IDENTITY,(us-peers.seen[i])/1000)==LINK_STOP ? 2 : 0) |
            (!io.drive_tag || peers.diag.tags[i]!=io.drive_tag ? 4 : 0) |
            (!peers.diag.boots[i] || peers.diag.boots[i]!=nodes[i].state.node_boot ? 8 : 0) |
            (loss_stage(LOSS_STATE,drive_link.state_age_us[i]/1000)==LINK_STOP ? 16 : 0);
        if (!drive_link.mismatch[i]) mask|=1u<<i;
    }
    if (odom_identity_ok(us) && last_wheels && loss_stage(LOSS_ODOM_GROUP,(us-last_wheels)/1000)!=LINK_STOP)
        mask|=8;
    return mask;
}

void CentralApp::service_end()
{
    service={};
    connected=false; // a new HELLO is required even after an orderly close
}

void CentralApp::service_poll(uint64_t us)
{
    if (!service.unit) return;
    if (us-service.last>=lease_us || !service_allowed()) { service_end(); return; }
    if (!service.part) return;
    if (us-service.pending_since>=20000) { service_end(); return; }
    // One TX-confirmed fragment per pass. Stop after an unresolved send.
    uint8_t frame[8]={uint8_t(0xdf+service.part)};
    memcpy(frame+1,service.tx+7*(service.part-1),7);
    if (!io.maintenance_tx(false,UPD1_ODOM_REQUEST,frame,8)) { service_end(); return; }
    if (++service.part==6) service.part=0;
}

void CentralApp::service_event(uint64_t us,uint16_t id,const void *data,uint8_t len)
{
    MaintenanceEvent e{};
    e.time_us=us;
    e.key=service.key;
    e.request=service.request;
    e.id=id;
    e.unit=service.unit;
    e.length=len;
    if (len) memcpy(e.data,data,len);
    Frame f;
    if (encode(CAN_MAINT_RX,++seq,&e,e.size(),f)) io.usb_write(f.bytes,f.size);
}

void CentralApp::service_host(uint64_t us,const Packet &p)
{
    MaintenanceRequest r{};
    if (!service_allowed() || !p.read(r) || r.central_boot!=boot || !r.key ||
        !r.request || !r.unit || r.unit>4) {
        if (service.unit) service_end();
        return;
    }
    if (!service.unit) {
        if (r.op!=MaintOpen || r.request!=1) return;
        // An intentional telemetry pause is not a missing sample. Start a new estimator
        // history while Off, before any control epoch. Never clear a real latched fault.
        if (!(in.degraded_flags&ESTIMATOR_FATAL)) {
            fusion=CentralFusion{};
            in.degraded_flags=0;
        }
        good_since=0;
        sample={};
        in.pose={};
        in.twist={};
        group_at=last_wheels=imu_at=xy_at=yaw_at=0;
        yaw_seq=wheel_seq=flags=0;
        rest[0]=rest[1]=0;
        for (auto &n:nodes) n={};
        peers={};
        service.key=r.key;
        service.unit=r.unit;
    } else if (r.unit!=service.unit || r.key!=service.key || r.op==MaintOpen ||
               r.request<=service.request || us-service.last>=lease_us) {
        service_end();
        return;
    }
    service.last=us;
    service.request=r.request;
    if (r.op==MaintClose) { service_end(); return; }
    if (r.op==MaintOpen || r.op==MaintKeep) {
        service_event(us,0,nullptr,0);
        return;
    }
    if (service.part) { service_end(); return; }
    if (r.op==MaintIdentify && r.subscription) {
        // Existing dev16 and dev14 emit identity only under a diagnostic subscription.
        service.writing=false;
        uint8_t query[8]={'J','G','1',1};
        memcpy(query+4,&r.subscription,4);
        if (r.unit==4) {
            memcpy(query,"OD2",3);
            if (!io.maintenance_tx(false,UPD1_ODOM_REQUEST,query,8)) service_end();
        } else if (!io.maintenance_tx(true,0x6a0+r.unit,query,8)) service_end();
        return;
    }
    if (r.op!=MaintTransfer || !valid_request(r.packet)) { service_end(); return; }
    service.pose_part=0;
    service.writing=true;
    if (r.unit==4) {
        memcpy(service.tx,r.packet,32);
        upd1_wrap(service.tx);
        service.part=1;
        service.pending_since=us;
    } else {
        // No speculative retries. The host can repeat an idempotent step after a lost reply.
        if (!io.maintenance_tx(true,UPD1_DRIVE_REQUEST+r.unit,r.packet,32)) service_end();
    }
}

// dev14 sends 14 Classic frames in a burst. Encoding a USB packet per fragment
// overruns the three-entry CAN FIFO. Reassemble in order and keep the block CRC.
void CentralApp::service_legacy_pose(uint64_t us,const uint8_t *f)
{
    auto &s=service;
    if (s.pose_sent && us-s.pose_sent<100000) return;
    const uint16_t sample=uint16_t(f[0])|(uint16_t(f[1])<<8);
    const uint8_t part=f[2];
    if (!part) {
        s.pose_part=0;
        s.pose_sequence=sample;
        s.pose_started=us;
    }
    if (part>=14 || part!=s.pose_part || sample!=s.pose_sequence || us-s.pose_started>=20000) {
        s.pose_part=0;
        return;
    }
    memcpy(s.pose+5*part,f+3,part==13 ? 3 : 5);
    if (++s.pose_part!=14) return;
    s.pose_part=0;
    uint32_t crc;
    memcpy(&crc,s.pose+64,4);
    if (s.pose[0]!=2 || s.pose[1]!=1 || s.pose[2]!=32 || s.pose[3] ||
        s.pose[12]!=f[0] || s.pose[13]!=f[1] || sensor_crc(s.pose,64)!=crc) return;
    s.pose_sent=us;
    service_event(us,0x304,s.pose,sizeof s.pose);
}

void CentralApp::service_rx(uint64_t us,bool drive_bus,uint16_t id,const void *data,uint8_t len)
{
    if (us-service.last>=lease_us || !service_allowed()) { service_end(); return; }
    if (drive_bus) {
        if (service.unit>3) return;
        if ((id==UPD1_DRIVE_REPLY+service.unit && len==32) ||
            (!service.writing && ((id==UPD1_DRIVE_HELLO+service.unit && len==32) ||
             (id==V2_STATE+service.unit && len==64)))) service_event(us,id,data,len);
    } else if (service.unit==4 && len==8) {
        if (id==UPD1_ODOM_REPLY) {
            if (upd1_fragment(&service.rx,static_cast<const uint8_t *>(data),us))
                service_event(us,id,service.rx.bytes,32);
        } else if (!service.writing && id==0x304) {
            service_legacy_pose(us,static_cast<const uint8_t *>(data));
        } else if (!service.writing && (id==UPD1_ODOM_IDENT || id==UPD1_ODOM_BOOT ||
                   (id>=CAN1_ODOM_XY && id<=CAN1_IMU_COMPACT))) {
            service_event(us,id,data,len);
        }
    }
}
}
