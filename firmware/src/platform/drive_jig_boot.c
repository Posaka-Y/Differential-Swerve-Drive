#include "platform/drive_jig_boot.h"
#include <stdbool.h>
#include "platform/stm32g4xx_min.h"

#define WORD(address) (*(volatile uint32_t *)(address))
enum { PAGE_BYTES = 2048, RECORD_BYTES = 16 };
extern uint8_t _boot_journal_start, _boot_journal_alt;

typedef struct {
    uint32_t start;
    uint32_t next;
    uint64_t highest;
} journal_page_t;

static bool ready(void)
{
    for (unsigned i = 0; i < 2000000; ++i) {
        if (!(FLASH->SR & FLASH_SR_BSY)) return true;
    }
    return false;
}

static journal_page_t scan(uint32_t start)
{
    journal_page_t page = {start, start, 0};
    for (uint32_t a = start; a < start + PAGE_BYTES; a += RECORD_BYTES) {
        uint32_t lo = WORD(a), hi = WORD(a + 4);
        uint32_t inv_lo = WORD(a + 8), inv_hi = WORD(a + 12);
        if ((lo & hi & inv_lo & inv_hi) == UINT32_MAX) continue;
        page.next = a + RECORD_BYTES;
        if (inv_lo == ~lo && inv_hi == ~hi) {
            uint64_t value = ((uint64_t)hi << 32) | lo;
            if (value > page.highest) page.highest = value;
        }
    }
    return page;
}

static bool erase_page(uint32_t start)
{
    uint32_t bank_page = (start - 0x08040000U) / PAGE_BYTES;
    FLASH->SR = FLASH_SR_CLEARABLE_FLAGS;
    FLASH->CR = FLASH_CR_PER | FLASH_CR_BKER |
                (bank_page << FLASH_CR_PNB_SHIFT);
    FLASH->CR |= FLASH_CR_STRT;
    bool ok = ready() && !(FLASH->SR & FLASH_SR_ERROR_FLAGS);
    FLASH->CR &= ~(FLASH_CR_PER | FLASH_CR_BKER | FLASH_CR_PNB_MASK);
    return ok;
}

static bool append(uint32_t address, uint64_t boot)
{
    uint32_t lo = (uint32_t)boot, hi = (uint32_t)(boot >> 32);
    const uint32_t words[] = {lo, hi, ~lo, ~hi};
    for (unsigned i = 0; i < 4; i += 2) {
        FLASH->SR = FLASH_SR_CLEARABLE_FLAGS;
        FLASH->CR |= FLASH_CR_PG;
        WORD(address + i * 4) = words[i];
        __asm volatile("isb" ::: "memory");
        WORD(address + (i + 1) * 4) = words[i + 1];
        bool ok = ready() && !(FLASH->SR & FLASH_SR_ERROR_FLAGS);
        FLASH->CR &= ~FLASH_CR_PG;
        if (!ok) return false;
    }
    for (unsigned i = 0; i < 4; ++i) {
        if (WORD(address + i * 4) != words[i]) return false;
    }
    return true;
}

uint64_t drive_jig_next_boot(void)
{
    if (!(FLASH->OPTR & (1U << 22)) || !ready()) return 0;
    FLASH->ACR &= ~(1U << 10);
    FLASH->ACR |= 1U << 12;
    FLASH->ACR &= ~(1U << 12);
    __asm volatile("dsb\nisb" ::: "memory");

    journal_page_t primary = scan((uint32_t)&_boot_journal_start);
    journal_page_t alternate = scan((uint32_t)&_boot_journal_alt);
    journal_page_t *active = &primary, *other = &alternate;
    if (alternate.highest > primary.highest) {
        active = &alternate;
        other = &primary;
    }
    if (active->highest == UINT64_MAX) return 0;
    uint64_t boot = active->highest + 1;
    FLASH->KEYR = 0x45670123;
    FLASH->KEYR = 0xcdef89ab;
    if (FLASH->CR & FLASH_CR_LOCK) return 0;

    bool ok;
    if (active->next < active->start + PAGE_BYTES) {
        ok = append(active->next, boot);
    } else {
        /* Keep the last committed boot on the active page during rollover. */
        ok = (other->next == other->start || erase_page(other->start)) &&
             append(other->start, boot);
    }
    FLASH->CR |= FLASH_CR_LOCK;
    return ok ? boot : 0;
}
