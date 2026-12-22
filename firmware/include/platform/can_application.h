#pragma once
#include <stdint.h>

/* The linker puts the normalized build tag in read-only Flash at app+0x21c. */
extern const uint32_t dsd_app_build_tag;

#if defined(DSD_DRIVE_CAN_APP)
#define DSD_APP_UID ((const uint8_t *)0x1fff7590U)
void drive_watchdog_start(void);
void drive_watchdog_feed(void);
#elif defined(DSD_ODOM_CAN_APP)
#define DSD_APP_UID ((const uint8_t *)0x1fff7a10U)
#endif

static inline _Noreturn void can_app_reset(void)
{
    __asm volatile("dsb" ::: "memory");
    *(volatile uint32_t *)0xe000ed0cU=0x05fa0004U;
    __asm volatile("dsb" ::: "memory");
    for (;;) {}
}
