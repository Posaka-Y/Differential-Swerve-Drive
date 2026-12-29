#pragma once
#include <stdbool.h>
#include <stdint.h>

/* Experimental 1 kHz C620 input guard. One state per motor. False means
 * treat this RPM as missing, including for the existing freshness deadline.
 * No speculative byte correction, no unconditional delay on normal frames. */
typedef struct {
    uint32_t ms;
    uint16_t angle;
    int16_t rpm;
    bool ready;
    bool pending;
} c620_rpm_guard_t;

static inline int32_t rpm_guard_abs(int32_t x) { return x < 0 ? -x : x; }

static inline bool c620_rpm_accept(c620_rpm_guard_t *g, uint32_t ms, uint16_t angle, int16_t rpm,
                                   bool running) {
    /* Never mask the existing overspeed check, initial hold check, or a
     * second consecutive anomaly. Do not bridge an input gap or a reboot. */
    bool valid = running && angle < 8192u && rpm_guard_abs(rpm) < 10000;
    if (valid && g->ready && !g->pending && ms - g->ms == 1u &&
        rpm_guard_abs((int32_t)rpm - g->rpm) > 160) {
        int32_t counts = ((int32_t)angle - g->angle + 12288) % 8192 - 4096;
        /* Compare in rpm * 8192. Require the angle increment to support
         * the old speed and contradict the new one by half a byte step. */
        int32_t delta = counts * 60000;
        if (rpm_guard_abs(delta - 8192 * g->rpm) < 128 * 8192 &&
            rpm_guard_abs(delta - 8192 * rpm) > 128 * 8192) {
            g->pending = true;
            return false;
        }
    }
    *g = (c620_rpm_guard_t){ms, angle, rpm, valid, false};
    return true;
}
