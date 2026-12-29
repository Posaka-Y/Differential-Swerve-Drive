#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef struct {
    uint8_t tec_fault_threshold;
    uint32_t tec_hold_ms;
} can_fault_config_t;

typedef struct {
    uint32_t transient_tec_events, high_since_ms;
    uint8_t previous_tec;
    bool high;
} can_fault_policy_t;

extern const can_fault_config_t can_fault_defaults;
// One zero-initialized state per bus. Caller latches the stop.
bool can_fault_step(can_fault_policy_t *s, const can_fault_config_t *cfg,
                    uint32_t now_ms, uint8_t tec, bool passive,
                    bool bus_off, bool commit_expired);
