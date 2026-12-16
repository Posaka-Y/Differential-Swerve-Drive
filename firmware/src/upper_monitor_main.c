/* No actuator controller is linked to this image. The six level bits are
 * physical PC0..PC5, not a vehicle calibration or a homing permit. */
#include "platform/upper_f405.h"
#include "platform/upper_z_position.h"
#include "platform/odom_update.h"
#include <string.h>

__attribute__((used,section(".update_marker"))) const uint8_t marker[16]=UPDATE_MARKER;
static upper_z_position_t z;

static void monitor(const uint8_t req[32])
{
    uint32_t token,arg;
    memcpy(&token,req+4,4);
    memcpy(&arg,req+8,4);
    if (!token || memcmp(req+28,"UPD1",4) || memcmp(req+12,ODOM_UID,12)) return;
    uint8_t reply[35]={0};
    memcpy(reply,"UMN1",4);
    memcpy(reply+4,req+4,4);
    memcpy(reply+8,req,4);
    uint32_t data[5]={0};
    if (!memcmp(req,"PING",4)) {
        data[0]=upper.tag;
        data[1]=upper.ms;
        memcpy(data+2,ODOM_UID,12);
    } else if (!memcmp(req,"STAT",4)) {
        data[0]=upper.ms;
        data[1]=upper.motor_rx;
        data[2]=upper.motor_esr;
        data[3]=upper.overrun;
        data[4]=upper.used | (upper.raw_high<<8) | (upper.stable_high<<16);
    } else if (!memcmp(req,"ZPOS",4)) {
        data[0]=upper.ms;
        data[1]=z.stamp;
        data[2]=z.position | ((uint32_t)z.edge_position<<16);
        data[3]=z.edge_stamp;
        data[4]=(upper.raw_high&12U) | ((upper.stable_high&12U)<<4) |
                ((uint32_t)z.edge_pin<<8) | ((uint32_t)z.reference<<12) |
                ((uint32_t)z.fresh<<16) | ((z.edge_count&0x7fffU)<<17);
    } else if (!memcmp(req,"DIAG",4)) {
        data[0]=upper.uplink_esr;
        data[1]=upper.uplink_overrun;
        data[2]=upper.uplink_failed;
        data[3]=upper.ignored;
        data[4]=upper.read_failed;
    } else if (!memcmp(req,"SLOT",4) && arg<upper.used && arg<UPPER_SLOTS) {
        const upper_slot_t *s=&slots[arg];
        data[0]=s->id | (s->dlc<<16);
        data[1]=s->count;
        data[2]=s->ms;
        memcpy(data+3,s->data,8);
    } else if (!memcmp(req,"LIMT",4) && arg<6) {
        data[0]=upper.raw_high;
        data[1]=upper.stable_high;
        data[2]=upper.rises[arg];
        data[3]=upper.falls[arg];
        data[4]=arg;
    } else if (!memcmp(req,"DMRD",4)) {
        data[0]=upper_read_id(arg&0xffffU,arg>>16);
        data[1]=upper.read_requests;
        data[2]=upper.read_failed;
        data[3]=upper.ms;
        data[4]=arg;
    } else return;
    memcpy(reply+12,data,20);
    upper_reply(reply);
}

int main(void)
{
    upper_hw_init();
    unsigned index=0;
    for (;;) {
        uint8_t request[32];
        upper_service();
        while (index<upper.used && slots[index].id!=0x12) ++index;
        upper_z_update(&z,index<upper.used ? &slots[index] : NULL,upper.ms,
                       upper.raw_high,upper.stable_high,
                       upper.fault || upper.overrun || upper.ignored || (upper.motor_esr&7));
        if (!upper_receive(request)) continue;
        if (update_boot_request(request,ODOM_UID)) odom_reset();
        monitor(request);
    }
}
