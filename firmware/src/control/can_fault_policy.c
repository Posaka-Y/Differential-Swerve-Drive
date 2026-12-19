#include "control/can_fault_policy.h"

const can_fault_config_t can_fault_defaults = {96, 20};

bool can_fault_step(can_fault_policy_t *s, const can_fault_config_t *cfg,
                    uint32_t now_ms, uint8_t tec, bool passive,
                    bool bus_off, bool commit_expired)
{
    if (bus_off || commit_expired) return true;
    const bool high = passive || tec >= cfg->tec_fault_threshold;
    if (high && !s->high) s->high_since_ms = now_ms;
    if (tec > s->previous_tec && !high) ++s->transient_tec_events;
    s->previous_tec = tec;
    s->high = high;
    return high && now_ms - s->high_since_ms >= cfg->tec_hold_ms;
}
