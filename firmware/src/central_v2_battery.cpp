// Included by the bare-metal Central target (fixed canonical source list).
#include <string.h>
#include "monitor/battery_measurement.h"
#include "protocol/host_bin_v3.h"
#include "platform/stm32g4xx_min.h"

namespace ina {
using namespace dsd::battery;
// G474 RM0440, I2C register offsets 0x00..0x28.
struct I2C_TypeDef {
    volatile uint32_t CR1,CR2,OAR1,OAR2,TIMINGR,TIMEOUTR,ISR,ICR,PECR,RXDR,TXDR;
};
constexpr uint32_t I2C_ISR_TXIS=2,I2C_ISR_RXNE=4,I2C_ISR_NACKF=16,I2C_ISR_STOPF=32,
    I2C_ISR_TC=64,I2C_ISR_BERR=256,I2C_ISR_ARLO=512,I2C_ISR_OVR=1024,I2C_ISR_BUSY=1<<15,
    I2C_CR2_NBYTES_Pos=16,I2C_CR2_START=1<<13,I2C_CR2_RD_WRN=1<<10,I2C_CR2_AUTOEND=1<<25,
    I2C_ICR_STOPCF=32,I2C_CR1_PE=1,RCC_APB1ENR1_I2C3EN=1u<<30,RCC_APB1ENR2_I2C4EN=2;
constexpr uint32_t timing = (4UL << 20) | (2UL << 16) | (65UL << 8) | 86UL;
constexpr uint32_t faults = I2C_ISR_NACKF | I2C_ISR_BERR | I2C_ISR_ARLO | I2C_ISR_OVR;
constexpr uint32_t clear_flags = faults | I2C_ISR_STOPF;
constexpr unsigned interval_ms = 100;
constexpr unsigned freshness_ms = 300;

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
    uint32_t good=0, bad=0, last_good=0;
    Measurement measurement;
    constexpr Port(I2C_TypeDef *peripheral, unsigned jack, uint8_t target)
        : bus(peripheral), connector(jack), address(target), measurement() {}
};

// The bare-metal startup does not run C++ global constructors.
Port ports[2] = {{nullptr, 0, 0}, {nullptr, 0, 0}};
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
    port.measurement=decode(raw);
    if (port.measurement.valid) { ++port.good; port.last_good=now; }
    else ++port.bad;
    port.updated=now;
    port.phase=Idle;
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
        configure(bus);
        ++port.bad;
        port.measurement.error=Error::i2c;
        port.measurement.valid = false;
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

void init()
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
    ports[0] = Port((I2C_TypeDef*)0x40007800u, 511, 0x45);
    ports[1] = Port((I2C_TypeDef*)0x40008400u, 512, 0x41);
    for (auto &port : ports) {
        configure(port.bus);
        port.attempted = 0U - interval_ms;
    }
}

void detail(uint32_t now,uint32_t *out) {
    for (const auto &p:ports) {
        *out++=static_cast<uint32_t>(p.measurement.error);
        *out++=p.good;
        *out++=p.bad;
        *out++=p.good ? now-p.last_good : UINT32_MAX;
        out+=2; // voltage and current come from the same snapshot as POWER_DIAG
    }
}

void snapshot(uint32_t now,dsd::host::PowerDiag &p)
{
    for (int i=0;i<2;i++) if (fresh(ports[i],now)) {
        float v=static_cast<float>(ports[i].measurement.voltage_v);
        float a=static_cast<float>(ports[i].measurement.current_a);
        memcpy(&p.volts[i],&v,sizeof v);
        memcpy(&p.amps[i],&a,sizeof a);
    }
}
}
