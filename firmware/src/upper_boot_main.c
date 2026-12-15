#include "platform/upper_f405.h"
#include "platform/odom_update.h"
#include <string.h>

static drive_update_t update;

int main(void)
{
    upper_hw_init();
    bool supported=odom_flash_supported();
    bool valid=supported && odom_flash_valid();
    uint64_t deadline=upper_time_us()+1200000;
    for (;;) {
        upper_service();
        if (valid && !update.session && upper_time_us()>=deadline) odom_jump();
        uint8_t request[32],reply[35];
        if (!upper_receive(request)) continue;
        update_action_t action=update_request(&update,request,ODOM_UID,supported,
                                              odom_flash_install,reply);
        if (action==UPDATE_RUN) odom_reset();
        if (action==UPDATE_REPLY) {
            if (!memcmp(request,"INFO",4)) deadline=upper_time_us()+3000000;
            upper_reply(reply);
        }
    }
}
