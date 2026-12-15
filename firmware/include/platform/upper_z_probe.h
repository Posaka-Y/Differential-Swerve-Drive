#pragma once
#include <stdbool.h>
#include <stdint.h>

/* Temporary output-shaft test. 2 / 0x12 only. No arbitrary frames. */
typedef struct {
    float pmax,vmax,tmax;
    uint32_t mode,timeout;
    uint32_t faults, replies, disabled, halt_attempts;
} z_bus_t;

bool z_read_profile(z_bus_t *bus);
bool z_poll_disabled(z_bus_t *bus,uint8_t feedback[8]);
bool z_enable(z_bus_t *bus,uint8_t feedback[8]);
bool z_sample(z_bus_t *bus,uint16_t position,bool damped,uint8_t feedback[8]);
bool z_halt(z_bus_t *bus,uint8_t feedback[8]);
bool z_input_ok(void);
