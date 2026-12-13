#if defined(WAVE_WORKER) || defined(APP_UPDATE_WAVE)
#include "platform/update_wave.h"
#endif
#include "led_status.h"
#include "platform/led_f303.h"
#ifndef LED_BUILD_TAG
#define LED_BUILD_TAG 0x4C010001U
#endif
#ifdef LED_CAN_MAINTENANCE
#include "platform/led_update.h"
__attribute__((used,section(".update_marker"))) const uint8_t led_marker[16] = UPDATE_MARKER;
static odom_packet_t packet;
#endif
static LedStatus state;
static uint8_t pixels[64][3];
static void put32(uint8_t *d,uint32_t v) {for(unsigned i=0;i<4;++i)d[i]=(uint8_t)(v>>(8*i));}
int main(void) {
    led_hw_init();led_diagnostic[0]=0x4C535631U;led_diagnostic[12]=LED_BUILD_TAG;
    led_init(&state,led_hw_now());
    uint32_t frame_at=0,status_at=0,ident_at=0;
    uint8_t challenge_reply[8];int challenge_pending=0;
    for(;;) {
        uint32_t now=led_hw_now();uint16_t id;uint8_t d[8];
        /* Bound RX work to let timeout/render progress even on a busy bus. */
        for(unsigned i=0;i<3 && led_hw_receive(&id,d);++i) {
#ifdef LED_CAN_MAINTENANCE
            if (id==0x6b6) {
                if (odom_fragment(&packet,d,(uint64_t)now*1000U)) {
#ifdef APP_UPDATE_WAVE
#ifdef LED_WAVE_TAPE
                    /* Hand over a fresh, power-off STATE sequence. Never
                     * enter on an alert or a stale connection. */
                    if (state.bound && state.fresh && now-state.last_state < 100 &&
                        (state.flags & 0x83fU) == 0x800U)
                        wave_request(packet.data,LED_UID,
                            state.session | ((uint32_t)state.sequence << 16));
#else
                    wave_request(packet.data,LED_UID,6);
#endif
#endif
                    if (update_boot_request(packet.data,LED_UID)) led_reset();
                }
                continue;
            }
#endif
            int result=led_receive(&state,now,led_hw_entropy(),id,d);
            if(result==2) {put32(challenge_reply,state.nonce);put32(challenge_reply+4,state.challenge);challenge_pending=1;}
        }
        if(led_hw_errors()&4U) {state.bound=0;state.fresh=0;state.timed_out=1;state.event=255;state.pending=0;}
        led_tick(&state,now);
        if(challenge_pending && !state.pending) challenge_pending=0;
        if(challenge_pending && led_hw_send(0x696,challenge_reply)) challenge_pending=0;
        if(state.bound && now-status_at>=100) {
            led_status_bytes(&state,d);if(led_hw_send(0x686,d)) status_at=now;
        }
        if(state.bound && now-ident_at>=1000) {
            put32(d,LED_BUILD_TAG);d[4]=0;d[5]=1;d[6]=0;d[7]=LED_PROFILE_REVISION;
            if(led_hw_send(0x6A6,d)) ident_at=now;
        }
        if(!led_hw_busy() && now-frame_at>=25) {
            for(unsigned p=0;p<64;++p) led_pixel(&state,now,p,pixels[p]);
            led_hw_frame((const uint8_t (*)[3])pixels);frame_at=now;
        }
        led_diagnostic[13]=state.active;led_diagnostic[14]=state.sequence;
        led_diagnostic[15]=state.rejects;led_diagnostic[16]=state.bound;
        led_diagnostic[17]=state.fresh;led_diagnostic[18]=state.estop;
    }
}
