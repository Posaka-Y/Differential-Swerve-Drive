#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "battery.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Receive runs in the J401 IRQ. Mask that IRQ while polling on the main loop. */
void led_indicator_receive(uint32_t now, uint16_t id, const uint8_t data[8]);
void led_indicator_poll(uint32_t now, bool loop_ok, bool motor_enabled, bool automatic, bool warning, uint8_t battery_level,
                        battery_warning_t battery_warning,
                        bool *fresh, uint8_t *display);

#ifdef __cplusplus
}
#endif
