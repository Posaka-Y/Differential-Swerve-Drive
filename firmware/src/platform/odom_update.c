#if defined(WAVE_WORKER) || defined(APP_UPDATE_WAVE)
#include "platform/update_wave.h"
#endif
#include "platform/odom_update.h"
#include <string.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define FLASH 0x40023c00U
#define RCC 0x40023800U
#define CR REG(FLASH+16)
#define SR REG(FLASH+12)
#define APP ((const uint8_t *)UPDATE_BASE)
#define META ((const uint8_t *)UPDATE_META)
enum { ERRORS=0xf2U, BUSY=1U<<16, WORD=2U<<8 };
#define LOCK (1UL<<31)

_Noreturn void odom_reset(void)
{
    __asm volatile("dsb" ::: "memory");
    REG(0xe000ed0cU)=0x05fa0004U;
    for (;;) {}
}

bool odom_flash_supported(void)
{
    /* F405RG, 1 MiB, software watchdog, RDP0 and writable sectors 3,4. */
    return (REG(0xe0042000U)&0xfffU)==0x413U &&
           *(volatile uint16_t *)0x1fff7a22U==1024 &&
           (REG(FLASH+20)&0x18ff20U)==0x18aa20U;
}

static bool complete(void)
{
    while (SR & BUSY) {
#ifdef WAVE_WORKER
        wave_busy();
#endif
    }
    CR=0;
    return !(SR & ERRORS);
}

static bool erase(unsigned sector)
{
    if (sector!=3 && sector!=4) return false;
    SR=ERRORS|1U;
    CR=WORD|(sector<<3)|2U;
    CR|=1U<<16;
    return complete();
}

static bool program(uint32_t addr,uint32_t value)
{
    if ((addr&3) || !((addr>=UPDATE_META && addr<UPDATE_META+16) ||
                      (addr>=UPDATE_BASE && addr<UPDATE_BASE+UPDATE_CAPACITY))) return false;
    SR=ERRORS|1U;
    CR=WORD|1U;
    REG(addr)=value;
    __asm volatile("dsb" ::: "memory");
    return complete() && REG(addr)==value;
}

bool odom_flash_valid(void)
{
    if (memcmp(META+8,UPDATE_COMMIT,8)) return false;
    uint32_t size=REG(UPDATE_META);
    return update_valid_image(APP,size) && update_crc(APP,size)==REG(UPDATE_META+4);
}

static bool install(const uint8_t *bytes,uint32_t size,uint32_t crc)
{
    if (!erase(3)) return false;
    for (unsigned i=0;i<16;i+=4) if (REG(UPDATE_META+i)!=UINT32_MAX) return false;
    if (!erase(4)) return false;
    for (uint32_t i=0;i<size;i+=4) {
        uint32_t value=UINT32_MAX;
        memcpy(&value, bytes+i, size-i<4 ? size-i : 4);
        if (!program(UPDATE_BASE+i,value)) return false;
    }
    if (!update_valid_image(APP,size) || update_crc(APP,size)!=crc) return false;
    uint32_t magic[2];
    memcpy(magic,UPDATE_COMMIT,8);
    return program(UPDATE_META,size) && program(UPDATE_META+4,crc) &&
           program(UPDATE_META+8,magic[0]) && program(UPDATE_META+12,magic[1]) &&
           odom_flash_valid();
}

bool odom_flash_install(const uint8_t *image,uint32_t size,uint32_t crc)
{
    if (!odom_flash_supported() || !update_valid_image(image,size) ||
        update_crc(image,size)!=crc || (SR&BUSY)) return false;
    /* odom_hw_init uses instruction cache only. Flush before reading new code. */
    REG(FLASH)&=~(3U<<9);
    REG(FLASH)|=3U<<11;
    REG(FLASH)&=~(3U<<11);
    REG(FLASH+4)=0x45670123U;
    REG(FLASH+4)=0xcdef89abU;
    if (CR & LOCK) return false;
    bool ok=install(image,size,crc);
    CR=LOCK;
    return ok;
}

_Noreturn void odom_jump(void)
{
    /* No IRQ or SysTick in the loader. Return to HSI before app PLL setup. */
    REG(RCC)|=1U;
    while (!(REG(RCC)&2U)) {}
    REG(RCC+8)&=~3U;
    while (REG(RCC+8)&12U) {}
    REG(RCC)&=~(1U<<24);
    while (REG(RCC)&(1U<<25)) {}
    REG(RCC+0x20)|=(1U<<25)|(1U<<15)|7U;
    REG(RCC+0x20)&=~((1U<<25)|(1U<<15)|7U);
    REG(0xe000ed08U)=UPDATE_BASE;
    __asm volatile("dsb\nisb\nmsr msp,%0\nbx %1"
                   :: "r"(REG(UPDATE_BASE)), "r"(REG(UPDATE_BASE+4)) : "memory");
    __builtin_unreachable();
}
