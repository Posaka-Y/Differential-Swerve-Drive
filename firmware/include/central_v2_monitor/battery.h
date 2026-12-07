#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    BATTERY_WARNING_UNKNOWN,
    BATTERY_WARNING_NORMAL,
    BATTERY_WARNING_LOW,
    BATTERY_WARNING_CRITICAL,
} battery_warning_t;

void battery_init(void);
void battery_poll(uint32_t now);
uint8_t battery_led_level(uint32_t now);
battery_warning_t battery_warning(void);
int battery_report(char *line, unsigned capacity, uint32_t now);

#ifdef __cplusplus
}
#endif
