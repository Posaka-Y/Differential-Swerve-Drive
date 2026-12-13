#if defined(WAVE_WORKER) || defined(APP_UPDATE_WAVE)
#include "platform/update_wave.h"
#endif
#include "platform/drive_update_g474.h"
#include "platform/stm32g4xx_min.h"
#include <string.h>

#define REG(addr) (*(volatile uint32_t *)(addr))
#define APP ((const uint8_t *)UPDATE_BASE)
#define META ((const uint8_t *)UPDATE_META)
enum { PAGE = 2048, IWDG_SW = 1U<<16, DBANK = 1U<<22, BFB2 = 1U<<20, ECC_SINGLE = (1U<<30) | (1U<<28) };
#define ECC_DOUBLE ((1UL<<31) | (1UL<<29))
static volatile bool ecc_fault;

/* Interrupted double-word programming can leave an unreadable record.
 * Reject that validation pass even if the returned value happens to match. */
void NMI_Handler(void)
{
    if (!(FLASH->ECCR & ECC_DOUBLE)) for (;;) {}
    ecc_fault = true;
    FLASH->ECCR = ECC_DOUBLE;
    __asm volatile("dsb" ::: "memory");
}

bool drive_flash_supported(void)
{
    RCC->APB2ENR |= 1U; /* SYSCFGEN */
    (void)RCC->APB2ENR;
    return (REG(0xe0042000U) & 0xfff) == 0x469 &&
           *(volatile uint16_t *)0x1fff75e0U == 512 &&
           (FLASH->OPTR & (DBANK | BFB2 | IWDG_SW)) == (DBANK | IWDG_SW) &&
           !(REG(0x40010000U) & (1U<<8)); /* SYSCFG_MEMRMP.FB_MODE */
}

static void prepare_read(void)
{
    /* No cached reads of stale bank 2 after erase/program. */
    FLASH->ACR &= ~(3U << 9);
    FLASH->ACR |= 3U << 11;
    FLASH->ACR &= ~(3U << 11);
    FLASH->ECCR = ECC_SINGLE | ECC_DOUBLE;
    ecc_fault = false;
    __asm volatile("dsb\nisb" ::: "memory");
}

static bool read_ok(void)
{
    __asm volatile("dsb" ::: "memory");
    return !ecc_fault && !(FLASH->ECCR & (ECC_SINGLE | ECC_DOUBLE));
}

bool drive_flash_valid(void)
{
    prepare_read();
    if (memcmp(META + 8, UPDATE_COMMIT, 8)) return false;
    uint32_t size = REG(UPDATE_META), crc = REG(UPDATE_META + 4);
    return update_valid_image(APP, size) && update_crc(APP, size) == crc && read_ok();
}

static bool ready(void)
{
    for (unsigned i = 0; i < 2000000; ++i) {
        if (!(FLASH->SR & FLASH_SR_BSY)) return true;
#ifdef WAVE_WORKER
        wave_busy();
#endif
    }
    return false;
}

static bool complete(void)
{
    if (!ready()) drive_system_reset();
#ifdef WAVE_WORKER
    wave_service();
#endif
    bool ok = !(FLASH->SR & FLASH_SR_ERROR_FLAGS);
    FLASH->CR = 0;
    return ok;
}

static bool erase(uint32_t address)
{
    if (address != UPDATE_META &&
        (address < UPDATE_BASE || address >= UPDATE_BASE + UPDATE_CAPACITY)) return false;
    uint32_t page = (address - UPDATE_BASE) / PAGE;
    FLASH->SR = FLASH_SR_CLEARABLE_FLAGS;
    FLASH->CR = FLASH_CR_BKER | FLASH_CR_PER | (page << FLASH_CR_PNB_SHIFT);
    FLASH->CR |= FLASH_CR_STRT;
    return complete();
}

static bool write_pair(uint32_t address, uint32_t lo, uint32_t hi)
{
    if (address != UPDATE_META && address != UPDATE_META + 8 &&
        (address < UPDATE_BASE || address > UPDATE_BASE + UPDATE_CAPACITY - 8)) return false;
    FLASH->SR = FLASH_SR_CLEARABLE_FLAGS;
    FLASH->CR = FLASH_CR_PG;
    __asm volatile("cpsid i" ::: "memory");
    REG(address) = lo;
    __asm volatile("isb" ::: "memory");
    REG(address + 4) = hi;
#ifndef WAVE_WORKER
    __asm volatile("cpsie i" ::: "memory");
#endif
    return complete() && REG(address) == lo && REG(address + 4) == hi && read_ok();
}

static bool install(const uint8_t *bytes, uint32_t size, uint32_t crc)
{
    if (!erase(UPDATE_META)) return false;
    for (unsigned i = 0; i < 16; i += 4)
        if (REG(UPDATE_META + i) != UINT32_MAX || !read_ok()) return false;
    for (unsigned i = 0; i < size; i += PAGE)
        if (!erase(UPDATE_BASE + i)) return false;
    for (unsigned i = 0; i < size; i += 8) {
        uint32_t pair[2];
        memcpy(pair, bytes + i, 8); /* DATA includes verified FF tail padding. */
        if (!write_pair(UPDATE_BASE + i, pair[0], pair[1])) return false;
    }
    if (!update_valid_image(APP, size) || update_crc(APP, size) != crc || !read_ok())
        return false;
    uint32_t magic[2];
    memcpy(magic, UPDATE_COMMIT, 8);
    return write_pair(UPDATE_META, size, crc) &&
           write_pair(UPDATE_META + 8, magic[0], magic[1]) && drive_flash_valid();
}

bool drive_flash_install(const uint8_t *bytes, uint32_t size, uint32_t crc)
{
    if (!drive_flash_supported() || !update_valid_image(bytes, size) || !ready())
        return false;
    prepare_read();
    FLASH->KEYR = 0x45670123;
    FLASH->KEYR = 0xcdef89ab;
    if (FLASH->CR & FLASH_CR_LOCK) return false;
    bool ok = install(bytes, size, crc);
    FLASH->CR |= FLASH_CR_LOCK;
    return ok;
}

_Noreturn void drive_flash_jump(void)
{
    __asm volatile("cpsid i" ::: "memory");
    SYSTICK->CTRL = 0;
    SYSTICK->VAL = 0;
    REG(0xe000ed04U) = 1U << 25; /* PENDSTCLR, no other IRQ enabled */
    RCC->APB1RSTR1 |= RCC_APB1ENR1_FDCANEN;
    (void)RCC->APB1RSTR1;
    RCC->APB1RSTR1 &= ~RCC_APB1ENR1_FDCANEN;
    REG(0xe000ed08U) = UPDATE_BASE;
    __asm volatile("dsb\nisb\nmsr msp, %0\ncpsie i\nbx %1"
                   :: "r"(REG(UPDATE_BASE)), "r"(REG(UPDATE_BASE + 4)) : "memory");
    __builtin_unreachable();
}
