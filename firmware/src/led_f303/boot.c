#include "platform/led_update.h"
#include "platform/led_f303.h"
#include <string.h>

static drive_update_t update;
static odom_packet_t packet;

static void respond(uint8_t reply[35])
{
    odom_wrap(reply);
    uint32_t start = led_hw_now();
    for (unsigned part=0; part<5; ++part) {
        uint8_t frame[8] = {0xe0U+part};
        memcpy(frame+1,reply+7*part,7);
        while (!led_hw_send(0x6d6,frame))
            if (led_hw_now()-start > 10) return;
    }
}

int main(void)
{
    led_hw_init();
    bool supported = led_flash_supported();
    bool valid = supported && led_flash_valid();
    uint32_t deadline = led_hw_now()+1200;
    for (;;) {
        uint32_t now = led_hw_now();
        if (valid && !update.session && now >= deadline) led_jump();
        uint16_t id;
        uint8_t frame[8], reply[35];
        if (!led_hw_receive(&id,frame) || id != 0x6b6 || !odom_fragment(&packet,frame,(uint64_t)now*1000U))
            continue;
        update_action_t action = update_request(&update,packet.data,LED_UID,supported,
                                                 led_flash_install,reply);
        if (action == UPDATE_RUN) led_reset();
        if (action == UPDATE_REPLY) {
            if (!memcmp(packet.data,"INFO",4)) deadline = now+3000;
            respond(reply);
        }
    }
}
