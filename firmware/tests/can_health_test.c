#include "control/can_health.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    can_health_t h[2] = {{0}};
    /* TEC tracking and no action while error-active/passive. */
    assert(can_health_step(&h[0], 0x00000010U, false, 0) == CAN_HEALTH_OK && h[0].tec_max == 16);
    assert(can_health_step(&h[0], 0x00000008U, false, 1) == CAN_HEALTH_OK && h[0].tec_max == 16);
    /* Bus-off: new once, wait 100ms, then recover; counted once per event. */
    assert(can_health_step(&h[0], 0xF8U, true, 1000) == CAN_HEALTH_BUSOFF_NEW && h[0].busoff_count == 1);
    assert(can_health_step(&h[0], 0xF8U, true, 1099) == CAN_HEALTH_BUSOFF_WAIT);
    assert(can_health_step(&h[0], 0xF8U, true, 1100) == CAN_HEALTH_RECOVER);
    assert(can_health_step(&h[0], 0xF8U, true, 1150) == CAN_HEALTH_RECOVER && h[0].busoff_count == 1);
    assert(can_health_step(&h[0], 0x00U, false, 1200) == CAN_HEALTH_OK && !h[0].busoff_latched && h[0].tec_max == 255);
    assert(can_health_step(&h[0], 0xF8U, true, 2000) == CAN_HEALTH_BUSOFF_NEW && h[0].busoff_count == 2);
    /* Clock wrap. */
    can_health_t w = {0};
    assert(can_health_step(&w, 0, true, 0xFFFFFFF0U) == CAN_HEALTH_BUSOFF_NEW);
    assert(can_health_step(&w, 0, true, 0x00000060U) == CAN_HEALTH_RECOVER);
    /* Encoding. */
    uint8_t out[8];
    h[1].tec_max = 130;
    can_health_encode(h, 0x00012AF8U, 0x000000E7U, 0x00000305U, 0x00000020U, out);
    assert(out[0] == 0xF8 && out[1] == 0x2A && out[2] == 0x05 && out[3] == 0x03);
    assert(out[4] == 2 && out[5] == 0 && out[6] == 255);
    assert(out[7] == (1 | 2 | 4 | 16 | 64));
    puts("can_health_test PASS: TEC max, bus-off once/hold/recover, wrap, encoding");
    return 0;
}
