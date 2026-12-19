#include "central_v3_app.h"
#include <string.h>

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
           !op.motor_power_enable && !op.output_permitted && io.maintenance_ok && io.maintenance_ok();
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
    // Feed one fragment per main-loop pass. No waits inside the 200 Hz control loop.
    uint8_t frame[8]={uint8_t(0xdf+service.part)};
    memcpy(frame+1,service.tx+7*(service.part-1),7);
    if (io.can1(UPD1_ODOM_REQUEST,frame) && ++service.part==6) service.part=0;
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
            io.can1(UPD1_ODOM_REQUEST,query);
        } else io.can3(0x6a0+r.unit,query,8);
        return;
    }
    if (r.op!=MaintTransfer || !valid_request(r.packet)) { service_end(); return; }
    service.writing=true;
    if (r.unit==4) {
        memcpy(service.tx,r.packet,32);
        upd1_wrap(service.tx);
        service.part=1;
        service.pending_since=us;
    } else {
        // No speculative retries. The host can repeat an idempotent step after a lost reply.
        io.can3(UPD1_DRIVE_REQUEST+r.unit,r.packet,32);
    }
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
        } else if (!service.writing && (id==UPD1_ODOM_IDENT || id==UPD1_ODOM_BOOT ||
                   id==0x304 || (id>=CAN1_ODOM_XY && id<=CAN1_IMU_COMPACT))) {
            service_event(us,id,data,len);
        }
    }
}
}
