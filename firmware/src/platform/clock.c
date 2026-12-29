#include "platform/clock.h"

#include "platform/stm32g4xx_min.h"

enum { HSI_CLOCK_HZ = 16000000U };

static volatile uint32_t milliseconds;

void clock_init(void)
{
    /* Reset state uses the 16 MHz HSI. Configure SysTick for 1 ms ticks. */
    SYSTICK->LOAD = (HSI_CLOCK_HZ / 1000U) - 1U;
    SYSTICK->VAL = 0U;
    SYSTICK->CTRL = SYSTICK_CTRL_CLKSOURCE | SYSTICK_CTRL_TICKINT |
                    SYSTICK_CTRL_ENABLE;
}

uint32_t clock_frequency_hz(void)
{
    return HSI_CLOCK_HZ;
}

uint32_t clock_millis(void)
{
    return milliseconds;
}

uint32_t clock_micros(void)
{
    volatile const uint32_t *icsr = (volatile const uint32_t *)0xE000ED04UL;
    uint32_t ms, ticks, pending;
    do {
        ms = milliseconds;
        const uint32_t before = *icsr & (1UL << 26);
        ticks = SYSTICK->VAL;
        pending = *icsr & (1UL << 26); /* PENDSTSET: reload happened, handler not run yet */
        if (before == pending && ticks && ms == milliseconds) break;
    } while (1);
    const uint32_t load = SYSTICK->LOAD;
    if (pending) ++ms;
    return ms * 1000U + (load - ticks) / (HSI_CLOCK_HZ / 1000000U);
}

void clock_delay_ms(uint32_t duration_ms)
{
    const uint32_t start = clock_millis();
    while ((uint32_t)(clock_millis() - start) < duration_ms) {
        __asm volatile("wfi");
    }
}

void clock_delay_us(uint32_t duration_us)
{
    const uint32_t period_ticks = SYSTICK->LOAD + 1U;
    const uint32_t ticks_per_us = HSI_CLOCK_HZ / 1000000U;
    uint32_t previous = SYSTICK->VAL;
    uint32_t fraction = 0;
    while (duration_us) {
        const uint32_t current = SYSTICK->VAL;
        fraction += previous >= current ? previous - current
                                        : previous + period_ticks - current;
        previous = current;
        const uint32_t us = fraction / ticks_per_us;
        if (us >= duration_us) break;
        duration_us -= us;
        fraction %= ticks_per_us;
    }
}

void clock_systick_handler(void)
{
    ++milliseconds;
}
