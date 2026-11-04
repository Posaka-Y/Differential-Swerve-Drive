/* Standalone ICM-42688-P identity probe. HSI=16MHz, SPI3 mode 0,
 * 125kHz, PC10/11/12 AF6, PD2 CS. No CAN or encoder outputs.
 * Sources: TDK DS-000347 rev1.6 sections 9.6/14.58/14.59;
 * ST STM32F405 CMSIS register definitions / RM0090.
 * SRAM words: magic, sequence, elapsed polling ms, exception,
 * WHO_AM_I (0xffffffff on transfer error), attempts, matches, mismatches,
 * transfer failures, last timeout stage (1=TXE,2=RXNE,3=BSY), SPI SR,
 * GPIOC IDR. Multiword reads are not atomic; sequence odd = updating.
 */
#include <stdint.h>
#define REG32(a) (*(volatile uint32_t *)(a))
#define REG8(a) (*(volatile uint8_t *)(a))
#define RCC 0x40023800U
#define GPIOA 0x40020000U
#define GPIOB 0x40020400U
#define GPIOC 0x40020800U
#define GPIOD 0x40020C00U
#define SPI3 0x40003C00U
#ifdef ODOM_COMBINED
__attribute__((section(".diagnostic.imu"))) volatile uint32_t imu_diagnostic[12];
#define diagnostic imu_diagnostic
#else
__attribute__((section(".diagnostic"))) volatile uint32_t diagnostic[12];
#endif

#ifndef ODOM_COMBINED
static void delay_ms(uint32_t ms)
{
    while (ms--) {
        while ((REG32(0xE000E010U) & (1U << 16)) == 0U) { }
        diagnostic[2]++;
    }
}
#endif

static void pin(uint32_t port, uint32_t n, uint32_t mode, uint32_t af)
{
    uint32_t shift = n * 2U;
    REG32(port) = (REG32(port) & ~(3U << shift)) | (mode << shift);
    REG32(port + 4U) &= ~(1U << n);
    REG32(port + 8U) = (REG32(port + 8U) & ~(3U << shift)) | (1U << shift);
    REG32(port + 12U) &= ~(3U << shift);
    uint32_t afr = port + 32U + (n / 8U) * 4U;
    shift = (n % 8U) * 4U;
    REG32(afr) = (REG32(afr) & ~(15U << shift)) | (af << shift);
}

static void spi_init(void)
{
    REG32(RCC + 0x20U) |= 1U << 15;
    REG32(RCC + 0x20U) &= ~(1U << 15);
    /* SSM, SSI, master, /128, SPE; 8-bit, MSB first, mode 0. */
    REG32(SPI3) = (1U << 9) | (1U << 8) | (1U << 2) | (6U << 3) | (1U << 6);
}

static int wait_sr(uint32_t mask, uint32_t desired, uint32_t stage)
{
    for (uint32_t n = 0; n < 100000U; n++) {
        if ((REG32(SPI3 + 8U) & mask) == desired) return 1;
    }
    diagnostic[9] = stage;
    return 0;
}

static int exchange(uint8_t tx, uint8_t *rx)
{
    if (!wait_sr(2U, 2U, 1U)) return 0;
    REG8(SPI3 + 12U) = tx;
    if (!wait_sr(1U, 1U, 2U)) return 0;
    *rx = REG8(SPI3 + 12U);
    return 1;
}

static int transaction(uint8_t address, uint8_t value, uint8_t *rx)
{
    uint8_t discard;
    REG32(GPIOD + 24U) = 1U << 18; /* CS low */
    for (volatile uint32_t n = 0; n < 32U; n++) { }
    int ok = exchange(address, &discard) && exchange(value, rx);
    if (ok) ok = wait_sr(0x80U, 0U, 3U);
    REG32(GPIOD + 24U) = 1U << 2;
    for (volatile uint32_t n = 0; n < 32U; n++) { }
    if (!ok) spi_init();
    return ok;
}

void imu_bringup_init(void)
{
    REG32(RCC + 0x30U) |= 12U;
    REG32(RCC + 0x40U) |= 1U << 15;
    (void)REG32(RCC + 0x40U);
    REG32(GPIOD + 24U) = 1U << 2;
    pin(GPIOD, 2U, 1U, 0U);
    pin(GPIOC, 10U, 2U, 6U);
    pin(GPIOC, 11U, 2U, 6U);
    pin(GPIOC, 12U, 2U, 6U);
    spi_init();
    diagnostic[0] = 0xF4051C4DU;
}

int imu_bringup_poll(uint32_t elapsed_ms)
{
    uint8_t id = 0, discard;
    diagnostic[1]++;
    diagnostic[2] = elapsed_ms;
    diagnostic[5]++;
    diagnostic[9] = 0;
    int ok = transaction(0x76U, 0U, &discard) && transaction(0xF5U, 0U, &id);
    diagnostic[4] = ok ? id : 0xFFFFFFFFU;
    if (!ok) diagnostic[8]++;
    else if (id == 0x47U) diagnostic[6]++;
    else diagnostic[7]++;
    diagnostic[10] = REG32(SPI3 + 8U);
    diagnostic[11] = REG32(GPIOC + 16U);
    diagnostic[1]++;
    return ok && id == 0x47U;
}

#ifndef ODOM_COMBINED
int main(void)
{
    REG32(0xE000ED08U) = 0x08000000U;
    REG32(RCC + 0x30U) |= 3U;
    (void)REG32(RCC + 0x30U);
    pin(GPIOA, 5U, 1U, 0U);
    pin(GPIOB, 10U, 1U, 0U);
    pin(GPIOB, 11U, 1U, 0U);
    REG32(GPIOB + 24U) = 3U << 26;
    REG32(0xE000E014U) = 15999U;
    REG32(0xE000E018U) = 0U;
    REG32(0xE000E010U) = 5U;
    imu_bringup_init();
    delay_ms(100U);
    for (;;) {
        int ok = imu_bringup_poll(diagnostic[2]);
        REG32(GPIOA + 24U) = diagnostic[5] & 1U ? 1U << 5 : 1U << 21;
        REG32(GPIOB + 24U) = ok ? (1U << 10) | (1U << 27) : (1U << 26) | (1U << 11);
        delay_ms(500U);
    }
}

void Default_Handler(void)
{
    diagnostic[3] = 0xBADFA017U;
    REG32(GPIOB + 24U) = 1U << 11;
    for (;;) { }
}
#endif
