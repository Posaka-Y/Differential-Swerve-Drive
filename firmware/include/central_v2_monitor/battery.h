#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

void battery_init(void);
void battery_poll(uint32_t now);
uint8_t battery_led_level(uint32_t now);
int battery_report(char *line, unsigned capacity, uint32_t now);

#ifdef __cplusplus
}
#endif
