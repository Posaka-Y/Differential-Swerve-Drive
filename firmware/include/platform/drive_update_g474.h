#pragma once
#include "protocol/drive_update.h"

#define DRIVE_UID ((const uint8_t *)0x1fff7590U)
static inline _Noreturn void drive_system_reset(void)
{
    __asm volatile("dsb" ::: "memory");
    *(volatile uint32_t *)0xe000ed0cU = 0x05fa0004U;
    __asm volatile("dsb" ::: "memory");
    for (;;) {}
}

bool drive_flash_supported(void);
bool drive_flash_valid(void);
bool drive_flash_install(const uint8_t *bytes, uint32_t size, uint32_t crc);
_Noreturn void drive_flash_jump(void);
