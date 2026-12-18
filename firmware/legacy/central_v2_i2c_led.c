/* Standalone MATEK bring-up on Central V2 J511/I2C3 and J512/I2C4. */
#include "platform/central_v2_matek_probe.h"
#include "platform/clock.h"
#include "platform/gpio.h"

static unsigned fault_pulses(matek_probe_status_t status)
{
    switch (status) {
    case MATEK_PROBE_SCL_LOW: return 4U;
    case MATEK_PROBE_SDA_LOW: return 5U;
    case MATEK_PROBE_BOTH_LOW: return 6U;
    case MATEK_PROBE_TIMEOUT: return 9U;
    default: return 7U;
    }
}

static unsigned probe_port(uint8_t bus)
{
    static const uint8_t addresses[] = { 0x45U, 0x44U, 0x41U, 0x40U };
    for (unsigned index = 0U; index < sizeof(addresses); ++index) {
        const uint8_t address = addresses[index];
        uint8_t value[2];
        const matek_probe_status_t status = central_v2_matek_gpio_read_id(bus, address, 0x3EU, value);
        if (status == MATEK_PROBE_NACK) {
            continue;
        }
        if (status != MATEK_PROBE_OK) {
            return fault_pulses(status);
        }
        if (value[0] != 0x54U || value[1] != 0x49U) {
            return 8U;
        }
        const matek_probe_status_t device_status = central_v2_matek_gpio_read_id(bus, address, 0x3FU, value);
        if (device_status != MATEK_PROBE_OK) {
            return fault_pulses(device_status);
        }
        const unsigned device = ((unsigned)value[0] << 4U) | (value[1] >> 4U);
        if (device == 0x228U) {
            return 2U;
        }
        if (device == 0x238U) {
            return 3U;
        }
        return 8U;
    }
    return 1U;
}

static void emit_run_pulses(unsigned count, unsigned on_ms)
{
    for (unsigned pulse = 0; pulse < count; ++pulse) {
        status_led_write(true);
        clock_delay_ms(on_ms);
        status_led_write(false);
        clock_delay_ms(180U);
    }
}

int main(void)
{
    clock_init();
    board_io_init();
    central_v2_matek_gpio_init();

    for (;;) {
        for (uint8_t bus = 3U; bus <= 4U; ++bus) {
            const unsigned result = probe_port(bus);
            emit_run_pulses((unsigned)bus - 2U, 450U);
            clock_delay_ms(450U);
            emit_run_pulses(result, 120U);
            clock_delay_ms(1600U);
        }
    }
}
