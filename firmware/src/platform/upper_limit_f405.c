#include <stdint.h>

#define REG32(address) (*(volatile uint32_t *)(address))
#define RCC_AHB1ENR REG32(0x40023830U)
#define GPIOA_MODER REG32(0x40020000U)
#define GPIOA_BSRR REG32(0x40020018U)
#define GPIOB_MODER REG32(0x40020400U)
#define GPIOB_BSRR REG32(0x40020418U)
#define GPIOC_MODER REG32(0x40020800U)
#define GPIOC_PUPDR REG32(0x4002080CU)
#define GPIOC_IDR REG32(0x40020810U)
#define SYST_CSR REG32(0xE000E010U)
#define SYST_RVR REG32(0xE000E014U)
#define SYST_CVR REG32(0xE000E018U)

enum {
    RUN_LED = 1U << 5,
    COMM_LED = 1U << 10,
    LIMIT_COUNT = 6,
    LIMIT_MASK = (1U << LIMIT_COUNT) - 1U,
    LIMIT_MODE_MASK = (1U << (2 * LIMIT_COUNT)) - 1U,
    DEBOUNCE_MS = 10,
};

/* J501..J506 map to PC0..PC5, mask bits 0..5 and counter indices 0..5. */
__attribute__((section(".diagnostic"))) static volatile struct {
    uint32_t magic;
    uint32_t uptime_ms;
    uint32_t closed_mask;
    uint32_t fault;
    uint32_t close_count[LIMIT_COUNT];
    uint32_t open_count[LIMIT_COUNT];
} diagnostic;

static uint32_t read_contacts(void)
{
    return ~GPIOC_IDR & LIMIT_MASK;
}

static void show_contacts(uint32_t closed_mask)
{
    GPIOB_BSRR = closed_mask ? COMM_LED : (COMM_LED << 16);
    diagnostic.closed_mask = closed_mask;
}

int main(void)
{
    REG32(0xE000ED08U) = 0x08000000U; /* VTOR */
    RCC_AHB1ENR |= 7U;
    (void)RCC_AHB1ENR;

    /* All six inputs use external pull-ups and contacts to GND. */
    GPIOC_MODER &= ~LIMIT_MODE_MASK;
    GPIOC_PUPDR &= ~LIMIT_MODE_MASK;
    GPIOA_BSRR = RUN_LED;
    GPIOA_MODER = (GPIOA_MODER & ~(3U << 10)) | (1U << 10);
    uint32_t closed_mask = read_contacts();
    show_contacts(closed_mask);
    GPIOB_MODER = (GPIOB_MODER & ~(3U << 20)) | (1U << 20);

    SYST_RVR = 16000U - 1U; /* 1 ms at reset HSI, polling without IRQ. */
    SYST_CVR = 0U;
    SYST_CSR = 5U;
    diagnostic.magic = 0x4C494D36U; /* LIM6 */

    uint8_t differing_ms[LIMIT_COUNT] = {0};
    for (;;) {
        while ((SYST_CSR & (1U << 16)) == 0U) { }
        diagnostic.uptime_ms++;
        const uint32_t sampled_mask = read_contacts();
        const uint32_t changed = sampled_mask ^ closed_mask;
        for (unsigned int index = 0; index < LIMIT_COUNT; ++index) {
            const uint32_t bit = 1U << index;
            if ((changed & bit) == 0U) {
                differing_ms[index] = 0U;
            } else if (++differing_ms[index] == DEBOUNCE_MS) {
                closed_mask ^= bit;
                if ((closed_mask & bit) != 0U) {
                    diagnostic.close_count[index]++;
                } else {
                    diagnostic.open_count[index]++;
                }
                differing_ms[index] = 0U;
            }
        }
        if (closed_mask != diagnostic.closed_mask) {
            show_contacts(closed_mask);
        }
    }
}

void Default_Handler(void)
{
    diagnostic.fault = 0xBADFA017U;
    for (;;) { }
}
