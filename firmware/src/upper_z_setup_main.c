/* Temporary J301 commissioning image, explicit UID-bound request only.
 * No motor data is transmitted on power-up or CAN recovery. */
#include "platform/upper_f405.h"
#include "platform/upper_z_setup.h"
#include "platform/odom_update.h"
#include <string.h>

__attribute__((used,section(".update_marker"))) const uint8_t marker[16]=UPDATE_MARKER;

int main(void)
{
    upper_hw_init();
    for (;;) {
        uint8_t request[32],reply[35]={0};
        upper_service();
        if (!upper_receive(request)) continue;
        if (update_boot_request(request,ODOM_UID)) odom_reset();
        uint32_t op,token,arg,words[5]={0};
        memcpy(&op,request,4);
        memcpy(&token,request+4,4);
        memcpy(&arg,request+8,4);
        if (!token || memcmp(request+28,"UPD1",4) || memcmp(request+12,ODOM_UID,12)) continue;
        if (!memcmp(request,"PING",4)) {
            words[0]=upper.tag;
            words[1]=upper.ms;
            memcpy(words+2,ODOM_UID,12);
        } else if (!memcmp(request,"STAT",4)) {
            words[0]=upper.ms;
            words[1]=upper.motor_rx;
            words[2]=upper.motor_esr;
            words[3]=upper.overrun;
            words[4]=upper.used | (upper.raw_high<<8) | (upper.stable_high<<16);
        } else if (!memcmp(request,"DIAG",4)) {
            words[0]=upper.uplink_esr;
            words[1]=upper.uplink_overrun;
            words[2]=upper.uplink_failed;
            words[3]=upper.ignored;
            words[4]=upper.read_failed;
        } else if (!memcmp(request,"SLOT",4) && arg<upper.used && arg<UPPER_SLOTS) {
            const upper_slot_t *s=&slots[arg];
            words[0]=s->id | (s->dlc<<16);
            words[1]=s->count;
            words[2]=s->ms;
            memcpy(words+3,s->data,8);
        } else if (!memcmp(request+24,"Z012",4) &&
                   (!memcmp(request,"ZCHK",4) || !memcmp(request,"ZSET",4) || !memcmp(request,"ZREP",4))) {
            upper_z_setup(words,op,arg,token);
        } else continue;
        memcpy(reply,"UMN1",4);
        memcpy(reply+4,&token,4);
        memcpy(reply+8,&op,4);
        memcpy(reply+12,words,20);
        upper_reply(reply);
    }
}
