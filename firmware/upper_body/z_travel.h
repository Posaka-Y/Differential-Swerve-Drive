#pragma once
#include <stdbool.h>
#include <stdint.h>

/* Measured DM ID 2, positive travel is up. Reset only at a new trial origin.
 * The datum is relative, never an absolute home. */
typedef struct {
    uint16_t raw;
    uint32_t stamp_us;
    int32_t up_counts;
    bool initialized, invalid;
} ZTravel;

static inline float z_travel_mm(const ZTravel *z)
{
    return z->up_counts * (358.75f / 1201154.f);
}

static inline bool z_travel_update(ZTravel *z, uint16_t raw, uint32_t now)
{
    if (!z || z->invalid) return false;
    if (z->initialized) {
        uint32_t elapsed = now - z->stamp_us;
        int step = (int)z->raw - raw;
        if (step > 32767) step -= 65536;
        if (step < -32768) step += 65536;
        /* 435 output rpm, 96 mm/rev, measured scale plus 3% allowance.
         * At 10 ms even that bound is below half of a 16-bit wrap. */
        int max_step = elapsed <= 10000 ? (int)(2.41f * elapsed) + 2 : 0;
        if (elapsed == 0 || elapsed > 10000 || step < -max_step || step > max_step ||
            z->up_counts > 1250000 - step || z->up_counts < -1250000 - step) {
            z->invalid = true;
            return false;
        }
        z->up_counts += step;
    }
    z->initialized = true;
    z->raw = raw;
    z->stamp_us = now;
    return true;
}
