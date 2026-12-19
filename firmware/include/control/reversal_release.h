#pragma once

/* Candidate C: host SIL only. H=0 is valid only for a flat unloaded hold.
 * The caller must grant a fresh permit each tick, including during travel
 * and hold. A missing permit discards all direction and dwell history. */
#include <math.h>
#include <stdint.h>

#ifndef DSD_SIL_RELEASE_RATE
#define DSD_SIL_RELEASE_RATE 4000.0f /* raw / second */
#endif
#ifndef DSD_SIL_RELEASE_TAU
#define DSD_SIL_RELEASE_TAU 0.040f /* seconds */
#endif

typedef struct {
    float delta_raw;
    uint16_t quiet_ticks;
    uint16_t remaining_ticks;
    int8_t travel;
    int8_t releasing;
} reversal_release_t;

static inline void reversal_clear(reversal_release_t *r)
{
    const reversal_release_t zero = {0.0f, 0, 0, 0, 0};
    *r = zero;
}

/* At 1 kHz. Speeds are wheel and steer-axis rpm, not rotor rpm.
 * A measured departure ends the correction even while the target persists.
 * Consume a qualified stop once. No new release until another actual run. */
static inline void reversal_step(reversal_release_t *r, int permitted,
                                 float dt, float target, float wheel,
                                 float steer, float angle_error, float *integral)
{
    enum { HOLD_TICKS = 200, RELEASE_TICKS = 200 };
    if (!permitted || dt != 0.001f || !(DSD_SIL_RELEASE_TAU > 0.0f) ||
        !(DSD_SIL_RELEASE_RATE > 0.0f) || !isfinite(target) ||
        !isfinite(wheel) || !isfinite(steer) || !isfinite(angle_error) ||
        !isfinite(*integral) || fabsf(steer) >= 3.0f ||
        fabsf(angle_error) > 0.5f) {
        reversal_clear(r);
        return;
    }
    r->delta_raw = 0.0f;
    if (fabsf(wheel) >= 3.0f) {
        /* Keep the last confirmed direction as the reference ramps down
         * or reaches zero before the mechanism comes to rest. */
        const int8_t travel = r->travel;
        reversal_clear(r);
        if (target * wheel >= 0.0f) r->travel = travel;
        if (wheel >= 3.0f && target >= 3.0f) r->travel = 1;
        if (wheel <= -3.0f && target <= -3.0f) r->travel = -1;
        return;
    }
    if (target == 0.0f) {
        r->releasing = 0;
        r->remaining_ticks = 0;
        if (r->travel && r->quiet_ticks < HOLD_TICKS) ++r->quiet_ticks;
        return;
    }
    /* Ignore sub-threshold interpolation during the first request. It
     * never earns new dwell time, and withdraws an active correction. */
    if (fabsf(target) <= 0.05f) {
        if (r->releasing) reversal_clear(r);
        else if (r->quiet_ticks < HOLD_TICKS) r->quiet_ticks = 0;
        return;
    }
    const int8_t direction = target > 0.0f ? 1 : -1;
    if (r->travel == direction && r->quiet_ticks < HOLD_TICKS) {
        r->quiet_ticks = 0;
        return;
    }
    if (r->quiet_ticks == HOLD_TICKS && direction == -r->travel) {
        r->releasing = direction;
        r->remaining_ticks = RELEASE_TICKS;
    }
    r->quiet_ticks = 0;
    r->travel = 0;
    const float opposed = -direction * *integral;
    if (r->releasing != direction || !r->remaining_ticks || opposed <= 0.0f) {
        reversal_clear(r);
        return;
    }
    --r->remaining_ticks;
    const float fraction = 1.0f - expf(-dt / DSD_SIL_RELEASE_TAU);
    const float cap = DSD_SIL_RELEASE_RATE * dt;
    r->delta_raw = direction * fminf(cap, opposed * fraction);
    *integral += r->delta_raw;
}
