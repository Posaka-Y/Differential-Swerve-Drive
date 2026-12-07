#include "led_indicator.h"
#include "control/led_safety_link.h"

extern "C" {
#include "platform/fdcan_fd_bench.h"
}

static LedSafetyLink link;
static bool initialized;
static bool was_enabled;

extern "C" void led_indicator_receive(uint32_t now, uint16_t id, const uint8_t data[8])
{
    link.receive(now, id, data);
}

extern "C" void led_indicator_poll(uint32_t now, bool loop_ok, bool motor_enabled, bool automatic, bool warning, uint8_t battery_level,
                                   battery_warning_t battery_warning,
                                   bool *fresh, uint8_t *display)
{
    if (!initialized) {
        link.estop_latched = false;
        initialized = true;
    }
    link.observe(loop_ok, motor_enabled && !was_enabled);
    was_enabled = motor_enabled;
    link.automatic = motor_enabled && automatic;
    // The existing LED firmware displays WARNING as slow yellow and CRITICAL as fast red.
    link.warning = warning || battery_warning == BATTERY_WARNING_LOW;
    link.battery_low = battery_warning == BATTERY_WARNING_LOW;
    link.battery_critical = battery_warning == BATTERY_WARNING_CRITICAL;
    link.battery_level = battery_level;
#ifdef CENTRAL_V2_LED_POWER_OFF
    link.power_off = !motor_enabled;
#endif
    LedSafetyLink::Frame frame;
    if (link.next(now, frame)) {
        fdcan_frame_t tx{};
        tx.id = frame.id;
        tx.dlc = 8;
        for (unsigned i = 0; i < 8; ++i) tx.data[i] = frame.data[i];
        if (fdcan_send(FDCAN_BUS_CENTRAL_V2_UPPER, &tx)) link.sent(now, frame);
    }
    *fresh = link.fresh(now);
    *display = *fresh ? link.active_display : 255U;
}
