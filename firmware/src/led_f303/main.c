/* LED CAN node first bring-up. HSI 8 MHz, no interrupts, no CAN/tape traffic.
 * Pin map: hardware/led-can-node netlist; registers: ST stm32f303x8.h.
 * PA7 LOW keeps the inverting transistor off and AHCT /OE HIGH.
 */
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))
#define GPIOA 0x48000000UL
volatile uint32_t led_diag[4] __attribute__((section(".diagnostic")));

void Default_Handler(void)
{
    REG(GPIOA + 0x18) = (1U << (7 + 16));
    led_diag[3] = 0xBAD00001U;
    for (;;) { }
}

int main(void)
{
    REG(0x40021000UL) |= 1U; /* HSI on */
    while (!(REG(0x40021000UL) & 2U)) { }
    REG(0x40021004UL) &= ~3U;
    while (REG(0x40021004UL) & 12U) { }
    REG(0x40021004UL) &= ~0xF0U; /* AHB /1 */
    REG(0x40021014UL) |= 1U << 17;
    (void)REG(0x40021014UL);
    /* Preload output levels before enabling drivers; preserve SWD pins. */
    REG(GPIOA + 0x18) = (1U << 5) | ((1U << 2 | 1U << 3 | 1U << 6 | 1U << 7) << 16);
    const uint32_t pins = (3U << 4) | (3U << 6) | (3U << 10) | (3U << 12) | (3U << 14);
    REG(GPIOA) = (REG(GPIOA) & ~pins) | (1U << 4) | (1U << 6) | (1U << 10) | (1U << 12) | (1U << 14);
    led_diag[0] = 0x4C454431U; /* LED1 */
    REG(0xE000E014UL) = 7999U;
    REG(0xE000E018UL) = 0;
    REG(0xE000E010UL) = 5U; /* core clock, enabled, interrupt disabled */
    for (;;) {
        while (!(REG(0xE000E010UL) & (1U << 16))) { }
        ++led_diag[1];
        uint32_t on = (led_diag[1] % 1000U) < 200U;
        REG(GPIOA + 0x18) = on ? (1U << 2) : (1U << 18);
        led_diag[2] = REG(GPIOA + 0x14);
    }
}
