/* Opt-in, application-supplied updater. All code and data are in SRAM before
 * any erase. Only the existing board-specific installer has Flash access. */
#include "platform/update_wave.h"
#include "platform/wave_io.h"
#ifdef LED_WAVE_TAPE
#include "platform/wave_tape.h"
#endif
#include <string.h>
#if defined(STM32G474xx)
#include "platform/drive_update_g474.h"
#define UID DRIVE_UID
#define SUPPORTED drive_flash_supported
#define INSTALL drive_flash_install
#elif defined(ODOM_CAN_MAINTENANCE)
#include "platform/odom_update.h"
#define UID ODOM_UID
#define SUPPORTED odom_flash_supported
#define INSTALL odom_flash_install
#else
#include "platform/led_update.h"
#define UID LED_UID
#define SUPPORTED led_flash_supported
#define INSTALL led_flash_install
#endif

static drive_update_t update;
extern uint32_t _sbss, _ebss;

_Noreturn void wave_reset(void)
{
    __asm volatile("dsb" ::: "memory");
    *(volatile uint32_t *)0xe000ed0cU=0x05fa0004U;
    __asm volatile("dsb" ::: "memory");
    for (;;) {}
}

_Noreturn void wave_main(uint32_t session, unsigned unit)
{
    for (volatile uint32_t *p=&_sbss; p<&_ebss; ++p) *p=0;
    wave_io_init();
    if (!session || !SUPPORTED()) wave_reset();
#ifdef LED_WAVE_TAPE
    tape_start(unit);
    unit = 6;
#endif
    uint32_t last=wave_cycles();
    /* A lost DONE reply may be retried after a 6 s host wait. */
    while (!wave_expired(last,update.done ? 26000 : 5000)) {
        uint8_t request[32], reply[35];
        wave_service();
        if (!wave_read(unit,request) || memcmp(request+4,&session,4)) continue;
        update_action_t action=update_request(&update,request,UID,true,INSTALL,reply);
        if (action==UPDATE_RUN) wave_reset();
        if (action==UPDATE_REPLY) {
            /* INFO detail 2 distinguishes this worker from resident loader 1. */
            if (!memcmp(request,"INFO",4)) {
                uint32_t detail = request[8]==1 ? wave_report() : 2;
#ifdef LED_WAVE_TAPE
                if (request[8]==2) detail=tape_report();
#endif
                memcpy(reply+16,&detail,sizeof(detail));
            }
            if (!reply[12]) last=wave_cycles();
            wave_reply(unit,reply);
        }
    }
    /* Lost host. The untouched loader validates Flash before any app starts. */
    wave_reset();
}
