#include "platform/odom_update.h"
#include "platform/odom_f405.h"
#include <string.h>

static drive_update_t update;
static odom_packet_t packet;

static void respond(uint8_t reply[35])
{
    odom_wrap(reply);
    uint64_t start = odom_hw_time();
    for (unsigned part=0; part<5; ++part) {
        uint8_t frame[8] = {0xe0U+part};
        memcpy(frame+1,reply+7*part,7);
        while (!odom_hw_tx(0x6d4,frame))
            if (odom_hw_time()-start > 10000) return;
    }
}

int main(void)
{
    odom_hw_init();
    bool supported = odom_flash_supported();
    bool valid = supported && odom_flash_valid();
    uint64_t deadline = odom_hw_time()+1200000;
    for (;;) {
        uint64_t now = odom_hw_time();
        if (valid && !update.session && now >= deadline) odom_jump();
        uint16_t id;
        uint8_t frame[8], reply[35];
        if (!odom_hw_rx(&id,frame) || id != 0x6b4 || !odom_fragment(&packet,frame,now))
            continue;
        update_action_t action = update_request(&update,packet.data,ODOM_UID,supported,
                                                 odom_flash_install,reply);
        if (action == UPDATE_RUN) odom_reset();
        if (action == UPDATE_REPLY) {
            if (!memcmp(packet.data,"INFO",4)) deadline = now+3000000;
            respond(reply);
        }
    }
}
