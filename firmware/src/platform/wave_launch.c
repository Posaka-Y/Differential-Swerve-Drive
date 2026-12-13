/* Application-side handoff to a fixed, linked-in SRAM program.
 * There is no CAN command which takes an execution address or executable RAM data. */
#include "platform/update_wave.h"
#include <string.h>

#ifdef DRIVE_CAN_MAINTENANCE
#include "platform/stm32g4xx_min.h"
#include "platform/drive_update_g474.h"
#endif

#define REG(a) (*(volatile uint32_t *)(a))
extern _Noreturn void wave_enter(uint32_t session, unsigned unit);

__attribute__((noipa))
void wave_request(const uint8_t packet[32], const uint8_t uid[12], unsigned unit)
{
    uint32_t session, arg;
    memcpy(&session,packet+4,4);
    memcpy(&arg,packet+8,4);
    if (!session || memcmp(packet,"WAVE",4) || memcmp(packet+28,"UPD1",4) ||
        memcmp(packet+12,uid,12) || arg ||
        memcmp(packet+24,"WAV1",4)) return;

#ifdef DRIVE_CAN_MAINTENANCE
    /* Enter only from an idle drive. Cancel pending frames and take the
     * separate C620 controller completely offline before yielding SRAM. */
    FDCAN2->TXBCR = 7;
    FDCAN2->CCCR |= FDCAN_CCCR_INIT;
    for (unsigned n=0; !(FDCAN2->CCCR & FDCAN_CCCR_INIT); ++n)
        if (n==100000) drive_system_reset();
    FDCAN1->TXBCR = 7;
#elif defined(LED_CAN_MAINTENANCE)
    /* PA7 disables the tape buffer. Stop TIM3 and DMA1 channel 3 before
     * reusing the application's buffers. The tape worker owns its own DMA. */
    REG(0x48000018U) = 1U << 23;
    REG(0x4000040cU) = 0;
    REG(0x40000400U) = 0;
    REG(0x40020030U) = 0;
    while (REG(0x40020030U) & 1U) {}
#endif
    wave_enter(session,unit);
}
