#include "platform/drive_update_g474.h"
#include "platform/clock.h"
#include "platform/fdcan_fd_bench.h"
#include "platform/stm32g4xx_min.h"
#include <string.h>

static drive_update_t update;

int main(void)
{
    clock_init();
    bool supported = drive_flash_supported();
    bool valid = supported && drive_flash_valid();
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOCEN;
    (void)RCC->AHB2ENR;
    for (unsigned p = 6; p <= 8; ++p) {
        GPIOC->MODER &= ~(3U << (p*2));
        GPIOC->PUPDR = (GPIOC->PUPDR & ~(3U << (p*2))) | (1U << (p*2));
    }
    clock_delay_ms(10);
    uint8_t id = (~GPIOC->IDR >> 6) & 7;
    if (id < 1 || id > 3 || !fdcan_init(FDCAN_BUS_CENTRAL, FDCAN_MODE_NORMAL) ||
        !fdcan_filter_rc_unit(id)) for (;;) {}

    uint32_t start = clock_millis(), window = 1000;
    fdcan_frame_t ack = {.id = 0x5d0U + id, .dlc = 32, .fd = true, .brs = true};
    for (;;) {
        if (valid && !update.session && clock_millis() - start >= window)
            drive_flash_jump();

        fdcan_frame_t f;
        if (!fdcan_receive(FDCAN_BUS_CENTRAL, &f) || f.id != 0x410U + id ||
            f.extended || f.remote || !f.fd || !f.brs || f.dlc != 32) continue;
        update_action_t action = update_request(&update, f.data, DRIVE_UID,
                                                supported, drive_flash_install, ack.data);
        if (action == UPDATE_RUN) drive_system_reset();
        if (action == UPDATE_REPLY) {
            if (!memcmp(f.data, "INFO", 4)) {
                start = clock_millis();
                window = 3000;
            }
            (void)fdcan_send(FDCAN_BUS_CENTRAL, &ack);
        }
    }
}
