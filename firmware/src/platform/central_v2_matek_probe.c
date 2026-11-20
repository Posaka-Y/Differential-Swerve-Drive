#include "platform/central_v2_matek_probe.h"

#include <stdbool.h>

#include "platform/clock.h"
#include "platform/stm32g4xx_min.h"

typedef struct {
    volatile uint32_t CR1;
    volatile uint32_t CR2;
    uint32_t reserved0[2];
    volatile uint32_t TIMINGR;
    uint32_t reserved1;
    volatile const uint32_t ISR;
    volatile uint32_t ICR;
    uint32_t reserved2;
    volatile const uint32_t RXDR;
    volatile uint32_t TXDR;
} i2c_registers_t;

#define CENTRAL_I2C3 ((i2c_registers_t *)(PERIPH_BASE + 0x7800UL))
#define CENTRAL_I2C4 ((i2c_registers_t *)(PERIPH_BASE + 0x8400UL))

enum {
    I2C_PE = 1U,
    I2C_READ = 1U << 10,
    I2C_START = 1U << 13,
    I2C_NBYTES_SHIFT = 16U,
    I2C_AUTOEND = 1U << 25,
    I2C_TXIS = 1U << 1,
    I2C_RXNE = 1U << 2,
    I2C_NACK = 1U << 4,
    I2C_STOP = 1U << 5,
    I2C_TC = 1U << 6,
    I2C_ERRORS = (1U << 8) | (1U << 9) | (1U << 10),
    I2C_BUSY = 1U << 15,
    I2C_WAIT_MS = 10U,
    I2C3_SCL = 1U << 8,
    I2C4_SCL = 1U << 6,
    /* ~20 kHz at PCLK1=16 MHz, allowing extra rise time on a bench harness. */
    I2C_TIMING = (7U << 28) | (5U << 20) | (1U << 16) | (47U << 8) | 47U,
};

void central_v2_matek_probe_init(void)
{
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOCEN;
    RCC->APB1ENR1 |= 1UL << 30;
    RCC->APB1ENR2 |= 1UL << 1;
    (void)RCC->APB1ENR2;

    for (uint32_t pin = 6U; pin <= 9U; ++pin) {
        const uint32_t mode_shift = 2U * pin;
        const uint32_t af_shift = 4U * (pin % 8U);
        GPIOC->OTYPER |= 1UL << pin;
        GPIOC->PUPDR &= ~(3UL << mode_shift);
        GPIOC->AFR[pin / 8U] = (GPIOC->AFR[pin / 8U] & ~(15UL << af_shift)) |
                               (8UL << af_shift);
        GPIOC->MODER = (GPIOC->MODER & ~(3UL << mode_shift)) | (2UL << mode_shift);
    }

    CENTRAL_I2C3->TIMINGR = I2C_TIMING;
    CENTRAL_I2C4->TIMINGR = I2C_TIMING;
    CENTRAL_I2C3->CR1 = I2C_PE;
    CENTRAL_I2C4->CR1 = I2C_PE;
}

static matek_probe_status_t wait_flag(i2c_registers_t *i2c, uint32_t flag)
{
    const uint32_t started = clock_millis();
    do {
        const uint32_t status = i2c->ISR;
        if ((status & I2C_ERRORS) != 0U) {
            return MATEK_PROBE_BUS_ERROR;
        }
        if ((status & I2C_NACK) != 0U) {
            return MATEK_PROBE_NACK;
        }
        if ((status & flag) != 0U) {
            return MATEK_PROBE_OK;
        }
    } while (clock_millis() - started < I2C_WAIT_MS);
    return MATEK_PROBE_TIMEOUT;
}

static matek_probe_status_t read_id_register(i2c_registers_t *i2c, uint8_t address,
                                             uint8_t reg, uint8_t result[2])
{
    const uint32_t target = (uint32_t)address << 1;
    i2c->CR2 = target | (1U << I2C_NBYTES_SHIFT) | I2C_START;
    matek_probe_status_t status = wait_flag(i2c, I2C_TXIS);
    if (status != MATEK_PROBE_OK) {
        return status;
    }
    i2c->TXDR = reg;
    status = wait_flag(i2c, I2C_TC);
    if (status != MATEK_PROBE_OK) {
        return status;
    }

    i2c->CR2 = target | (2U << I2C_NBYTES_SHIFT) | I2C_START | I2C_READ | I2C_AUTOEND;
    for (uint32_t index = 0U; index < 2U; ++index) {
        status = wait_flag(i2c, I2C_RXNE);
        if (status != MATEK_PROBE_OK) {
            return status;
        }
        result[index] = (uint8_t)i2c->RXDR;
    }
    return wait_flag(i2c, I2C_STOP);
}

matek_probe_status_t central_v2_matek_read_id(uint8_t bus, uint8_t address,
                                             uint8_t reg, uint8_t result[2])
{
    i2c_registers_t *const i2c = bus == 3U ? CENTRAL_I2C3 : CENTRAL_I2C4;
    const uint32_t scl = bus == 3U ? I2C3_SCL : I2C4_SCL;
    const uint32_t sda = scl << 1;
    const uint32_t levels = GPIOC->IDR & (scl | sda);
    if (levels == 0U) {
        return MATEK_PROBE_BOTH_LOW;
    }
    if (levels == sda) {
        return MATEK_PROBE_SCL_LOW;
    }
    if (levels == scl) {
        return MATEK_PROBE_SDA_LOW;
    }
    if ((i2c->ISR & I2C_BUSY) != 0U) {
        return MATEK_PROBE_BUS_NOT_IDLE;
    }

    i2c->ICR = I2C_NACK | I2C_STOP | I2C_ERRORS;
    const matek_probe_status_t status = read_id_register(i2c, address, reg, result);
    if (status != MATEK_PROBE_OK) {
        i2c->CR1 = 0U;
        (void)i2c->CR1;
        i2c->CR1 = I2C_PE;
    } else {
        i2c->ICR = I2C_STOP;
    }
    return status;
}

/* Independent open-drain GPIO clock for bring-up A/B testing. */
#define GPIO_I2C_HALF_PERIOD_US 30U
#define GPIO_I2C_PINS (0xFUL << 6)
#define GPIO_I2C_MODE_MASK (0xFFUL << 12)
#define GPIO_I2C_OUTPUT_MODE (0x55UL << 12)

void central_v2_matek_gpio_init(void)
{
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOCEN;
    (void)RCC->AHB2ENR;
    GPIOC->OTYPER |= GPIO_I2C_PINS;
    GPIOC->PUPDR &= ~GPIO_I2C_MODE_MASK;
    GPIOC->BSRR = GPIO_I2C_PINS;
    GPIOC->MODER = (GPIOC->MODER & ~GPIO_I2C_MODE_MASK) | GPIO_I2C_OUTPUT_MODE;
}

static bool gpio_clock_high(uint32_t scl)
{
    GPIOC->BSRR = scl;
    const uint32_t start = clock_millis();
    while ((GPIOC->IDR & scl) == 0U) {
        if (clock_millis() - start >= 3U) {
            return false;
        }
    }
    return true;
}

static bool gpio_start(uint32_t scl)
{
    const uint32_t sda = scl << 1;
    GPIOC->BSRR = sda;
    clock_delay_us(GPIO_I2C_HALF_PERIOD_US);
    if (!gpio_clock_high(scl)) {
        return false;
    }
    clock_delay_us(GPIO_I2C_HALF_PERIOD_US);
    GPIOC->BSRR = sda << 16;
    clock_delay_us(GPIO_I2C_HALF_PERIOD_US);
    GPIOC->BSRR = scl << 16;
    return true;
}

static bool gpio_bit(uint32_t scl, bool release, bool *sample)
{
    const uint32_t sda = scl << 1;
    GPIOC->BSRR = release ? sda : (sda << 16);
    clock_delay_us(GPIO_I2C_HALF_PERIOD_US);
    if (!gpio_clock_high(scl)) {
        return false;
    }
    clock_delay_us(GPIO_I2C_HALF_PERIOD_US);
    *sample = (GPIOC->IDR & sda) != 0U;
    GPIOC->BSRR = scl << 16;
    return true;
}

static matek_probe_status_t gpio_write_byte(uint32_t scl, uint8_t value)
{
    bool sample;
    for (unsigned bit = 0x80U; bit != 0U; bit >>= 1U) {
        const bool release = (value & bit) != 0U;
        if (!gpio_bit(scl, release, &sample)) {
            return MATEK_PROBE_SCL_LOW;
        }
        if (release && !sample) {
            return MATEK_PROBE_SDA_LOW;
        }
    }
    if (!gpio_bit(scl, true, &sample)) {
        return MATEK_PROBE_SCL_LOW;
    }
    return sample ? MATEK_PROBE_NACK : MATEK_PROBE_OK;
}

static matek_probe_status_t gpio_read_bytes(uint32_t scl, uint8_t address, uint8_t reg,
                                            uint8_t result[2])
{
    matek_probe_status_t status = gpio_write_byte(scl, (uint8_t)(address << 1U));
    if (status == MATEK_PROBE_OK) {
        status = gpio_write_byte(scl, reg);
    }
    if (status != MATEK_PROBE_OK) {
        return status;
    }
    if (!gpio_start(scl)) {
        return MATEK_PROBE_SCL_LOW;
    }
    status = gpio_write_byte(scl, (uint8_t)((address << 1U) | 1U));
    if (status != MATEK_PROBE_OK) {
        return status;
    }

    for (unsigned index = 0U; index < 2U; ++index) {
        uint8_t value = 0U;
        bool sample;
        for (unsigned bit = 0U; bit < 8U; ++bit) {
            if (!gpio_bit(scl, true, &sample)) {
                return MATEK_PROBE_SCL_LOW;
            }
            value = (uint8_t)((value << 1U) | (sample ? 1U : 0U));
        }
        result[index] = value;
        if (!gpio_bit(scl, index == 1U, &sample)) {
            return MATEK_PROBE_SCL_LOW;
        }
    }
    return MATEK_PROBE_OK;
}

matek_probe_status_t central_v2_matek_gpio_read_id(uint8_t bus, uint8_t address, uint8_t reg,
                                                  uint8_t result[2])
{
    const uint32_t scl = bus == 3U ? I2C3_SCL : I2C4_SCL;
    const uint32_t sda = scl << 1;
    const uint32_t initial = GPIOC->IDR & (scl | sda);
    if (initial == 0U) {
        return MATEK_PROBE_BOTH_LOW;
    }
    if (initial == sda) {
        return MATEK_PROBE_SCL_LOW;
    }
    if (initial == scl) {
        return MATEK_PROBE_SDA_LOW;
    }

    const matek_probe_status_t status = gpio_start(scl) ? gpio_read_bytes(scl, address, reg, result)
                                                       : MATEK_PROBE_SCL_LOW;
    GPIOC->BSRR = (scl | sda) << 16;
    clock_delay_us(GPIO_I2C_HALF_PERIOD_US);
    const bool stop_clock = gpio_clock_high(scl);
    clock_delay_us(GPIO_I2C_HALF_PERIOD_US);
    GPIOC->BSRR = sda;
    return stop_clock ? status : MATEK_PROBE_SCL_LOW;
}
