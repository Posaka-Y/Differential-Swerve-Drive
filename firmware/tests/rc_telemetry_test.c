#include "control/rc_telemetry.h"
#include <assert.h>
#include <stdio.h>

int main(void)
{
    rc_state_tx_t s = {0};
    assert(!rc_state_tx_fault(&s, false, 100));
    assert(!rc_state_tx_fault(&s, false, 119));
    assert(rc_state_tx_fault(&s, false, 120));
    assert(rc_state_tx_fault(&s, false, 121)); /* retries never extend window */
    assert(!rc_state_tx_fault(&s, true, 121));
    assert(!s.pending);
    assert(!rc_state_tx_fault(&s, false, 200));
    assert(!rc_state_tx_fault(&s, true, 201)); /* transient full recovers */
    assert(!rc_state_tx_fault(&s, false, 0xfffffff0U));
    assert(!rc_state_tx_fault(&s, false, 3));
    assert(rc_state_tx_fault(&s, false, 4)); /* clock wrap */
    puts("rc_telemetry_test: PASS");
    return 0;
}
