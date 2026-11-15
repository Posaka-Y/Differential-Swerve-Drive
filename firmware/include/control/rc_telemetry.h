#pragma once
#include <stdbool.h>
#include <stdint.h>

/* RC-only TX backpressure. Retry the latest STATE without blocking the motor
 * loop. A continuously full FIFO faults after 20ms; successful enqueue clears
 * the window. Optional DIAG loss must not reset or extend this STATE window. */
typedef struct {
    bool pending;
    uint32_t since;
} rc_state_tx_t;

static inline bool rc_state_tx_fault(rc_state_tx_t *s, bool accepted, uint32_t now)
{
    if (accepted) {
        s->pending = false;
        return false;
    }
    if (!s->pending) {
        s->pending = true;
        s->since = now;
    }
    return (uint32_t)(now - s->since) >= 20U;
}
