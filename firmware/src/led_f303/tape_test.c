/* Finite WS2811 showcase: aurora, cyan/pink ribbons, warm gold sparkles.
 * PA6 AF2 TIM3_CH1, TIM3_UP -> DMA1 channel 3 (RM0316).
 * PA7 HIGH enables AHCT via Q401. CAN is not configured.
 * HSI/2 * 16 = 64MHz; APB1 /2 gives TIM3 64MHz.
 * 800kbit/s: 80 ticks/bit, high 20 (0) / 40 (1), reset >300us.
 * RGB order verified on the user's tape. Three 8-second effects, then off.
 */
#include <stdint.h>
#include "tape_effects.h"
#define R(a) (*(volatile uint32_t *)(a))
#define GPIO 0x48000000UL
#define TIM  0x40000400UL
#define DMA  0x40020000UL
#define CH3  (DMA + 0x30UL)
/* Transmit excess pixels to cover the short strip without assuming IC count. */
#define PIXELS 64U
#define SLOTS (PIXELS * 24U + 256U)
volatile uint32_t tape_diag[10] __attribute__((section(".diagnostic")));
static uint16_t wave[SLOTS];
static uint32_t last_cycle, milliseconds, remainder;

static void disable_output(void)
{
    R(GPIO + 0x18) = (1U << 23) | (1U << 22);
    R(TIM + 0x0C) = 0;
    R(TIM) = 0;
    R(CH3) = 0;
    R(GPIO) = (R(GPIO) & ~(3U << 12)) | (1U << 12);
}

void Default_Handler(void)
{
    disable_output();
    tape_diag[4] = 0xBAD00001U;
    for (;;) { }
}

static void fail(uint32_t reason)
{
    disable_output();
    tape_diag[4] = reason;
    for (;;) { }
}

static uint32_t now(void)
{
    uint32_t cycle = R(0xE0001004UL);
    uint32_t delta = cycle - last_cycle;
    last_cycle = cycle;
    remainder += delta;
    milliseconds += remainder / 64000U;
    remainder %= 64000U;
    tape_diag[1] = milliseconds;
    R(GPIO + 0x18) = (milliseconds % 1000U < 200U) ? (1U << 2) : (1U << 18);
    return milliseconds;
}

static void wait_ms(uint32_t duration)
{
    uint32_t start = now();
    while (now() - start < duration) { }
}

static void frame(uint32_t mode, uint32_t phase)
{
    for (uint32_t pixel = 0; pixel < PIXELS; ++pixel) {
        uint8_t rgb[3];
        tape_rgb(mode, phase, pixel, rgb);
        for (uint32_t bit = 0; bit < 24U; ++bit)
            wave[pixel * 24U + bit] = (rgb[bit / 8U] & (1U << (7U - bit % 8U))) ? 40U : 20U;
    }
    for (uint32_t i = PIXELS * 24U; i < SLOTS; ++i) wave[i] = 0;
    R(TIM) = 0;
    R(TIM + 0x0C) = 0;
    R(CH3) = 0;
    R(DMA + 4) = 0xF00U;
    R(TIM + 0x34) = 0;
    R(TIM + 0x14) = 1U; /* Load zero duty before starting DMA. */
    R(TIM + 0x10) = 0;
    R(CH3 + 4) = SLOTS;
    R(CH3 + 8) = TIM + 0x34;
    R(CH3 + 12) = (uint32_t)wave;
    /* High priority, 16-bit memory/peripheral, increment memory, M->P. */
    R(CH3) = (2U << 12) | (1U << 10) | (1U << 8) | (1U << 7) | (1U << 4) | 1U;
    R(TIM + 0x0C) = 1U << 8; /* update DMA */
    R(TIM) = (1U << 7) | 1U;
    uint32_t start = now();
    while (!(R(DMA) & (1U << 9))) {
        if (R(DMA) & (1U << 11)) fail(2);
        if (now() - start > 20U) fail(3);
    }
    tape_diag[5] = R(DMA);
    tape_diag[6] = R(CH3 + 4);
    /* Tail contains 256 zero-duty slots; allow final preload to drain. */
    wait_ms(1);
    R(TIM + 0x0C) = 0;
    R(TIM) = 0;
    R(CH3) = 0;
    ++tape_diag[2];
}

int main(void)
{
    R(0x40021014UL) |= (1U << 17) | 1U;
    (void)R(0x40021014UL);
    R(GPIO + 0x18) = (1U << 5) | ((1U << 2 | 1U << 3 | 1U << 6 | 1U << 7) << 16);
    const uint32_t mask = (3U << 4) | (3U << 6) | (3U << 10) | (3U << 12) | (3U << 14);
    R(GPIO) = (R(GPIO) & ~mask) | (1U << 4) | (1U << 6) | (1U << 10) | (1U << 12) | (1U << 14);
    tape_diag[0] = 0x54415035U; /* TAP5: smoothly blended showcase */
    R(0x40022000UL) = 0x12U; /* prefetch, TWO wait states (numeric 2). */
    R(0x40021004UL) = 0x00380400U; /* HSI/2 PLLx16, APB1 /2 */
    R(0x40021000UL) |= 1U << 24;
    uint32_t timeout = 1000000;
    while (!(R(0x40021000UL) & (1U << 25))) if (!--timeout) fail(1);
    R(0x40021004UL) |= 2U;
    timeout = 1000000;
    while ((R(0x40021004UL) & 12U) != 8U) if (!--timeout) fail(1);
    tape_diag[7] = R(0x40021004UL);
    R(0xE000EDFCUL) |= 1U << 24;
    R(0xE0001004UL) = 0;
    R(0xE0001000UL) |= 1U;
    R(0x4002101CUL) |= 2U; /* TIM3 clock */
    R(TIM + 0x28) = 0;
    R(TIM + 0x2C) = 79U;
    R(TIM + 0x18) = (6U << 4) | (1U << 3); /* PWM1, preload */
    R(TIM + 0x20) = 1U;
    R(TIM + 0x34) = 0;
    R(TIM + 0x14) = 1U;
    R(GPIO + 0x20) = (R(GPIO + 0x20) & ~(15U << 24)) | (2U << 24);
    R(GPIO + 8) |= 3U << 12;
    R(GPIO) = (R(GPIO) & ~(3U << 12)) | (2U << 12);
    wait_ms(1000);
    R(GPIO + 0x18) = 1U << 7;
    wait_ms(1);
    frame(0, 0);
    for (uint32_t stage = 1; stage <= 3; ++stage) {
        tape_diag[3] = stage;
        for (uint32_t phase = 0; phase < 320U; ++phase) {
            uint32_t start = now();
            frame(stage + 3U, phase);
            while (now() - start < 25U) { }
        }
    }
    frame(0, 0);
    disable_output();
    tape_diag[3] = 4;
    tape_diag[8] = R(GPIO + 0x14);
    tape_diag[9] = 1;
    for (;;) (void)now();
}
