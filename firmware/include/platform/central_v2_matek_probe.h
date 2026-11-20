#pragma once

#include <stdint.h>

typedef enum {
    MATEK_PROBE_OK = 0,
    MATEK_PROBE_NACK,
    MATEK_PROBE_BUS_NOT_IDLE,
    MATEK_PROBE_TIMEOUT,
    MATEK_PROBE_BUS_ERROR,
    MATEK_PROBE_SCL_LOW,
    MATEK_PROBE_SDA_LOW,
    MATEK_PROBE_BOTH_LOW,
} matek_probe_status_t;

void central_v2_matek_probe_init(void);
void central_v2_matek_gpio_init(void);
matek_probe_status_t central_v2_matek_gpio_read_id(uint8_t bus, uint8_t address, uint8_t reg,
                                                  uint8_t result[2]);
/* The caller supplies bus 3 or 4 and a supported MATEK address/ID register. */
matek_probe_status_t central_v2_matek_read_id(uint8_t bus, uint8_t address,
                                             uint8_t reg, uint8_t result[2]);
