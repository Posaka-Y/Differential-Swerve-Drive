#include "battery.h"
#include "battery_voltage_warning.h"
#include "monitor/battery_measurement.h"
#include "stm32g4xx.h"

#include <cstdio>

namespace {
using namespace dsd::battery;

constexpr uint32_t timing = (4UL << 20) | (2UL << 16) | (65UL << 8) | 86UL;
constexpr uint32_t faults = I2C_ISR_NACKF | I2C_ISR_BERR | I2C_ISR_ARLO | I2C_ISR_OVR;
constexpr uint32_t clear_flags = faults | I2C_ISR_STOPF;
constexpr unsigned interval_ms = 200;
constexpr unsigned freshness_ms = 1000;

enum RegisterIndex { Manufacturer, Device, Config, Adc, Shunt, Bus, ConfigAgain, AdcAgain, Count };
constexpr uint8_t registers[Count] = {0xfe, 0xff, 0x00, 0x01, 0x04, 0x05, 0x00, 0x01};
enum Phase { Idle, Begin, Pointer, Restart, Read };

struct Port {
    I2C_TypeDef *bus;
    unsigned connector;
    uint8_t address;
    Phase phase = Idle;
    unsigned index = 0;
    unsigned bytes_left = 0;
    uint32_t started = 0, attempted = 0, updated = 0;
    uint32_t values[Count] = {};
    Measurement measurement;
    int32_t last_voltage_mv = 0, filtered_mv = 0;
    uint32_t samples = 0, errors = 0, consecutive_errors = 0;
    const char *failure = "STARTING";

    constexpr Port(I2C_TypeDef *peripheral, unsigned jack, uint8_t target)
        : bus(peripheral), connector(jack), address(target), measurement() {}
};

// The bare-metal startup does not run C++ global constructors.
Port ports[2] = {{nullptr, 0, 0}, {nullptr, 0, 0}};
BatteryVoltageThreshold low_voltage, critical_voltage;
battery_warning_t warning;


void configure(I2C_TypeDef *bus)
{
    bus->CR1 = 0;
    (void)bus->CR1;
    bus->TIMINGR = timing;
    bus->CR2 = 0;
    bus->ICR = clear_flags;
    bus->CR1 = I2C_CR1_PE;
}

bool fresh(const Port &port, uint32_t now)
{
    return port.measurement.valid && now - port.updated < freshness_ms;
}

int32_t millivolts(const Port &port)
{
    return static_cast<int32_t>(port.measurement.voltage_v * 1000 + 0.5);
}

int32_t lowest_voltage(uint32_t now, bool filtered)
{
    int32_t lowest = 0;
    for (const auto &port : ports) {
        if (filtered ? !fresh(port, now) : !port.samples || now - port.updated >= freshness_ms) continue;
        const int32_t mv = filtered ? port.filtered_mv : port.last_voltage_mv;
        if (mv > 0 && (!lowest || mv < lowest)) lowest = mv;
    }
    return lowest;
}

void finish(Port &port, uint32_t now)
{
    const auto *values = port.values;
    Raw raw;
    raw.read_ok = true;
    raw.config_stable = values[Config] == values[ConfigAgain] && values[Adc] == values[AdcAgain];
    raw.manufacturer = values[Manufacturer];
    raw.device = values[Device];
    raw.config = values[Config];
    raw.adc = values[Adc];
    raw.shunt = values[Shunt];
    raw.bus = values[Bus];
    const bool was_fresh = fresh(port, now);
    port.measurement = decode(raw);
    if (port.measurement.valid) {
        ++port.samples;
        port.consecutive_errors = 0;
        port.failure = nullptr;
        const int32_t mv = millivolts(port);
        port.last_voltage_mv = mv;
        port.filtered_mv = was_fresh && port.filtered_mv > 0 && mv > 0
            ? (3 * port.filtered_mv + mv + 2) / 4 : mv;
        port.updated = now;
    } else {
        ++port.errors;
        ++port.consecutive_errors;
        port.failure = error_name(port.measurement.error);
    }
    port.phase = Idle;
}

void poll(Port &port, uint32_t now)
{
    auto *bus = port.bus;
    if (port.phase == Idle) {
        if (now - port.attempted < interval_ms) return;
        port.attempted = now;
        port.index = 0;
        port.phase = Begin;
    }
    const uint32_t flags = bus->ISR;
    const uint32_t address = static_cast<uint32_t>(port.address) << 1;
    if (port.phase == Begin && !(flags & I2C_ISR_BUSY)) {
        bus->ICR = clear_flags;
        bus->CR2 = address | (1UL << I2C_CR2_NBYTES_Pos) | I2C_CR2_START;
        port.started = now;
        port.phase = Pointer;
        return;
    }
    if (port.phase == Begin || (flags & faults) || now - port.started >= 5U) {
        port.failure = port.phase == Begin ? "BUS_BUSY" :
                       (flags & I2C_ISR_NACKF) ? "I2C_NACK" :
                       (flags & faults) ? "I2C_BUS_ERROR" : "I2C_TIMEOUT";
        configure(bus);
        port.measurement.valid = false;
        ++port.errors;
        ++port.consecutive_errors;
        port.phase = Idle;
        return;
    }
    if (port.phase == Pointer && (flags & I2C_ISR_TXIS)) {
        bus->TXDR = registers[port.index];
        port.phase = Restart;
    } else if (port.phase == Restart && (flags & I2C_ISR_TC)) {
        const bool wide = (port.index == Shunt || port.index == Bus) &&
                          (port.values[Device] >> 4) == 0x228U;
        port.bytes_left = wide ? 3U : 2U;
        port.values[port.index] = 0;
        bus->CR2 = address | I2C_CR2_RD_WRN | I2C_CR2_AUTOEND | I2C_CR2_START |
                   (port.bytes_left << I2C_CR2_NBYTES_Pos);
        port.phase = Read;
    } else if (port.phase == Read) {
        if ((flags & I2C_ISR_RXNE) && port.bytes_left) {
            port.values[port.index] = (port.values[port.index] << 8) | bus->RXDR;
            --port.bytes_left;
        }
        if ((flags & I2C_ISR_STOPF) && !port.bytes_left) {
            bus->ICR = I2C_ICR_STOPCF;
            if (++port.index == Count) finish(port, now);
            else port.phase = Begin;
        }
    }
}

void report_port(char *line, unsigned capacity, const Port &port, uint32_t now)
{
    char values[64] = "\"voltage_mv\":null,\"current_ma\":null";
    char age[16] = "null";
    if (port.samples) std::snprintf(age, sizeof(age), "%lu", static_cast<unsigned long>(now - port.updated));
    const bool valid = fresh(port, now);
    if (valid) {
        const double ma = port.measurement.current_a * 1000;
        std::snprintf(values, sizeof(values), "\"voltage_mv\":%ld,\"current_ma\":%ld",
                      static_cast<long>(millivolts(port)), static_cast<long>(ma + (ma < 0 ? -0.5 : 0.5)));
    }
    const char *status = valid ? "OK" : port.failure ? port.failure : "STALE";
    std::snprintf(line, capacity,
                  "{\"port\":\"J%u\",\"address\":%u,\"die\":\"%03x\",\"valid\":%s,\"status\":\"%s\","
                  "\"age_ms\":%s,\"samples\":%lu,\"errors\":%lu,\"consecutive_errors\":%lu,%s}",
                  port.connector, static_cast<unsigned>(port.address), static_cast<unsigned>(port.measurement.die),
                  valid ? "true" : "false", status, age, static_cast<unsigned long>(port.samples),
                  static_cast<unsigned long>(port.errors), static_cast<unsigned long>(port.consecutive_errors), values);
}
}

extern "C" void battery_init()
{
    RCC->APB1ENR1 |= RCC_APB1ENR1_I2C3EN;
    RCC->APB1ENR2 |= RCC_APB1ENR2_I2C4EN;
    (void)RCC->APB1ENR2;
    // J511 uses PC8/PC9 (I2C3), J512 uses PC6/PC7 (I2C4). External pull-ups.
    GPIOC->OTYPER |= 0x3c0UL;
    GPIOC->PUPDR &= ~(0xffUL << 12);
    GPIOC->AFR[0] = (GPIOC->AFR[0] & ~(0xffUL << 24)) | (0x88UL << 24);
    GPIOC->AFR[1] = (GPIOC->AFR[1] & ~0xffUL) | 0x88UL;
    GPIOC->MODER = (GPIOC->MODER & ~(0xffUL << 12)) | (0xaaUL << 12);
    ports[0] = Port(I2C3, 511, 0x45);
    ports[1] = Port(I2C4, 512, 0x41);
    for (auto &port : ports) {
        configure(port.bus);
        port.attempted = 0U - interval_ms;
    }
}

extern "C" void battery_poll(uint32_t now)
{
    for (auto &port : ports) poll(port, now);
    const int32_t mv = lowest_voltage(now, false);
    low_voltage.update(now, mv, 21600);
    critical_voltage.update(now, mv, 21000);
    warning = mv == 0 ? BATTERY_WARNING_UNKNOWN :
              critical_voltage.active ? BATTERY_WARNING_CRITICAL :
              low_voltage.active ? BATTERY_WARNING_LOW : BATTERY_WARNING_NORMAL;
}

extern "C" battery_warning_t battery_warning()
{
    return warning;
}

extern "C" uint8_t battery_led_level(uint32_t now)
{
    const int32_t mv = lowest_voltage(now, true);
    if (!mv) return 255;
    constexpr int32_t lower = CENTRAL_V2_BATTERY_LED_EMPTY_MV;
    constexpr int32_t upper = CENTRAL_V2_BATTERY_LED_FULL_MV;
    if (mv <= lower) return 0;
    if (mv >= upper) return 100;
    return ((mv - lower) * 100 + (upper - lower) / 2) / (upper - lower);
}

extern "C" int battery_report(char *line, unsigned capacity, uint32_t now)
{
    char first[320], second[320];
    report_port(first, sizeof(first), ports[0], now);
    report_port(second, sizeof(second), ports[1], now);
    const uint8_t level = battery_led_level(now);
    char percent[8] = "null";
    if (level != 255) std::snprintf(percent, sizeof(percent), "%u", static_cast<unsigned>(level));
    const char *warning_json = warning == BATTERY_WARNING_CRITICAL ? "\"critical\"" :
                               warning == BATTERY_WARNING_LOW ? "\"low\"" :
                               warning == BATTERY_WARNING_NORMAL ? "\"normal\"" : "null";
    return std::snprintf(line, capacity,
                         "{\"battery_v\":1,\"ms\":%lu,\"battery\":[%s,%s],\"led_voltage_pct\":%s,"
                         "\"voltage_warning\":%s}\n",
                         static_cast<unsigned long>(now), first, second, percent, warning_json);
}
