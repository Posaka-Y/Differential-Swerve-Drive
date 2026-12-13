#pragma once
#include <stdint.h>

/* Physical positions, in order from one end of the row to the other.
 * The time unit is 32 us. One PWM period is 2.048 ms and the sweep
 * takes 1.049 s round trip. Cross-fade adjacent emitters in lightness. */
static inline uint32_t update_wave_mask(uint32_t ticks)
{
    uint32_t x = (ticks >> 7) & 255U;
    if (x > 128U) x = 256U - x;
    uint32_t pwm = (ticks & 63U) << 6;
    uint32_t mask = 0;
    for (unsigned i = 0; i < 3; ++i) {
        unsigned center = i*64U;
        unsigned distance = x > center ? x-center : center-x;
        if (distance < 64U && (64U-distance)*(64U-distance) > pwm)
            mask |= 1U << i;
    }
    return mask;
}

#ifdef APP_UPDATE_WAVE
/* Check after a board's existing output/idle gate. Returns only if ignored. */
void wave_request(const uint8_t packet[32], const uint8_t uid[12], unsigned unit);
#endif

#ifdef WAVE_WORKER
uint32_t wave_service(void);
void wave_busy(void);
#endif
