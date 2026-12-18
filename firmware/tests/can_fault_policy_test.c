#include "control/can_fault_policy.h"
#include <assert.h>

int main(void)
{
    can_fault_policy_t s = {0};
    const can_fault_config_t *cfg = &can_fault_defaults;
    for (unsigned i = 1; i <= 16; ++i) {
        assert(!can_fault_step(&s, cfg, i, i, false, false, false));
        assert(!can_fault_step(&s, cfg, i, 0, false, false, false));
    }
    assert(s.transient_tec_events == 16);
    assert(!can_fault_step(&s, cfg, 20, 96, false, false, false));
    assert(!can_fault_step(&s, cfg, 39, 95, false, false, false));
    assert(!can_fault_step(&s, cfg, 40, 96, false, false, false));
    assert(!can_fault_step(&s, cfg, 59, 127, false, false, false));
    assert(can_fault_step(&s, cfg, 60, 96, false, false, false));
    assert(!can_fault_step(&s, cfg, 61, 0, false, false, false));
    assert(!can_fault_step(&s, cfg, UINT32_MAX-9, 0, true, false, false));
    assert(can_fault_step(&s, cfg, 10, 0, true, false, false));
    assert(can_fault_step(&s, cfg, 11, 0, false, true, false));
    assert(can_fault_step(&s, cfg, 12, 0, false, false, true));
}
