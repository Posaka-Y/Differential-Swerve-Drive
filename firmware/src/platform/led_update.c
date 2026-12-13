#if defined(WAVE_WORKER) || defined(APP_UPDATE_WAVE)
#include "platform/update_wave.h"
#endif
#include "platform/led_update.h"
#include <string.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define HALF(a) (*(volatile uint16_t *)(a))
#define RCC 0x40021000U
#define FLASH 0x40022000U
#define SR REG(FLASH+12)
#define CR REG(FLASH+16)
#define APP ((const uint8_t *)UPDATE_BASE)
#define META ((const uint8_t *)UPDATE_META)
enum { PAGE=2048, LOCK=128, ERRORS=0x14 };

_Noreturn void led_reset(void)
{
    __asm volatile("dsb" ::: "memory");
    REG(0xe000ed0cU)=0x05fa0004U;
    for (;;) {}
}

bool led_flash_supported(void)
{
    return (REG(0xe0042000U)&0xfffU)==0x438U && HALF(0x1ffff7ccU)==64 &&
           (REG(FLASH+0x1c)&0x107U)==0x100U && REG(FLASH+0x20)==UINT32_MAX;
}

static bool finish(void)
{
    while (SR&1U) {
#ifdef WAVE_WORKER
        wave_busy();
#endif
    }
    CR=0;
    return !(SR&ERRORS);
}

static bool erase(uint32_t addr)
{
    if ((addr&(PAGE-1)) || (addr!=UPDATE_META &&
        (addr<UPDATE_BASE || addr>=UPDATE_BASE+UPDATE_CAPACITY))) return false;
    SR=ERRORS|32U;
    CR=2U;
    REG(FLASH+20)=addr;
    CR|=1U<<6;
    return finish();
}

static bool program(uint32_t addr,uint16_t value)
{
    if ((addr&1U) || !((addr>=UPDATE_META && addr<UPDATE_META+16) ||
                       (addr>=UPDATE_BASE && addr<UPDATE_BASE+UPDATE_CAPACITY))) return false;
    SR=ERRORS|32U;
    CR=1;
    HALF(addr)=value;
    __asm volatile("dsb" ::: "memory");
    return finish() && HALF(addr)==value;
}

bool led_flash_valid(void)
{
    if (memcmp(META+8,UPDATE_COMMIT,8)) return false;
    uint32_t size=REG(UPDATE_META);
    return update_valid_image(APP,size) && update_crc(APP,size)==REG(UPDATE_META+4);
}

static bool install(const uint8_t *image,uint32_t size,uint32_t crc)
{
    if (!erase(UPDATE_META)) return false;
    for (unsigned i=0;i<16;i+=4) if (REG(UPDATE_META+i)!=UINT32_MAX) return false;
    for (unsigned i=0;i<UPDATE_CAPACITY;i+=PAGE)
        if (!erase(UPDATE_BASE+i)) return false;
    for (unsigned i=0;i<size;i+=2) {
        uint16_t word=image[i] | ((uint16_t)(i+1<size ? image[i+1] : 255)<<8);
        if (!program(UPDATE_BASE+i,word)) return false;
    }
    if (!update_valid_image(APP,size) || update_crc(APP,size)!=crc) return false;
    uint16_t record[8];
    memcpy(record,&size,4);
    memcpy(record+2,&crc,4);
    memcpy(record+4,UPDATE_COMMIT,8);
    for (unsigned i=0;i<8;i++)
        if (!program(UPDATE_META+i*2,record[i])) return false;
    return led_flash_valid();
}

bool led_flash_install(const uint8_t *image,uint32_t size,uint32_t crc)
{
    if (!led_flash_supported() || !update_valid_image(image,size) ||
        update_crc(image,size)!=crc || (SR&1U)) return false;
    REG(FLASH+4)=0x45670123U;
    REG(FLASH+4)=0xcdef89abU;
    if (CR&LOCK) return false;
    bool ok=install(image,size,crc);
    CR=LOCK;
    return ok;
}

_Noreturn void led_jump(void)
{
    REG(RCC)|=1;
    while (!(REG(RCC)&2)) {}
    REG(RCC+4)&=~3U;
    while (REG(RCC+4)&12) {}
    REG(RCC)&=~(1U<<24);
    while (REG(RCC)&(1U<<25)) {}
    REG(RCC+0x10)|=(1U<<25)|2U;
    REG(RCC+0x10)&=~((1U<<25)|2U);
    REG(0xe000ed08U)=UPDATE_BASE;
    __asm volatile("dsb\nisb\nmsr msp,%0\nbx %1"
                   :: "r"(REG(UPDATE_BASE)), "r"(REG(UPDATE_BASE+4)) : "memory");
    __builtin_unreachable();
}
