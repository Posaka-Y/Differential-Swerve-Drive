// Optional board adapter for a locally supplied TinyUSB device library.
// DSD_USE_TINYUSB=1 TINYUSB_INCLUDE=.../src TINYUSB_CONFIG_DIR=... TINYUSB_LIB=.../libtusb.a
#include "platform/clock.h"
#include "platform/stm32g4xx_min.h"
#include "tusb.h"
#include "usb_serial.h"

// USB DFU entry, same marker and conditions as the Central V2 monitor `reboot-dfu`:
// the host opens the CDC port at 1200 bps (dfu touch) while the power coil (PC1) is released.
// The marker survives the software reset; dsd_usb_early_boot() then jumps to the ROM DfuSe loader.
enum { DFU_MARKER=0x6abe47d1u, DFU_TOUCH_BPS=1200 };
#define REG(a) (*(volatile uint32_t *)(a))
#define RCC_CSR REG(RCC_BASE+0x94)
#define SCB_VTOR REG(0xE000ED08u)
#define SCB_AIRCR REG(0xE000ED0Cu)
#define SYSCFG_MEMRMP REG(0x40010000u)
static volatile uint32_t dfu_request __attribute__((section(".noinit")));

static void system_reset(void)
{
    __asm volatile("dsb":::"memory");
    SCB_AIRCR=0x05FA0004u;
    __asm volatile("dsb":::"memory");
    for (;;) {}
}

__attribute__((naked, noreturn)) static void jump_to_rom(void)
{
    __asm volatile(
        "ldr r0, =0x1fff0000\n"
        "ldr r1, [r0, #0]\n"
        "ldr r2, [r0, #4]\n"
        "msr msp, r1\n"
        "bx r2\n");
}

void dsd_usb_early_boot(void)
{
    // DfuSe leave/GO can start the app with the ROM's clocks and USB still running.
    if (((RCC->CFGR>>2)&3u)!=1u || (RCC->APB1ENR1&(1u<<23))) {
        dfu_request=0;
        system_reset();
    }
    const int requested=(RCC_CSR&(1u<<28)) && dfu_request==DFU_MARKER; // SFTRSTF
    dfu_request=0;
    RCC_CSR|=1u<<23; // RMVF
    if (requested) {
        RCC->APB2ENR|=1u; // SYSCFGEN
        (void)RCC->APB2ENR;
        SYSCFG_MEMRMP=(SYSCFG_MEMRMP&~7u)|1u; // system flash at 0
        SCB_VTOR=0x1FFF0000u;
        __asm volatile("dsb\nisb":::"memory");
        jump_to_rom();
    }
}

void tud_cdc_line_coding_cb(uint8_t itf, cdc_line_coding_t const *coding)
{
    (void)itf;
    // Refuse while the coil is commanded on or its pin still reads high (V2 checked the pin).
    if (coding->bit_rate!=DFU_TOUCH_BPS || (GPIOC->ODR&2u) || (GPIOC->IDR&2u)) return;
    tud_disconnect();
    clock_delay_ms(100);
    dfu_request=DFU_MARKER;
    system_reset();
}

void USB_HP_IRQHandler(void) { tud_int_handler(0); }
void USB_LP_IRQHandler(void) { tud_int_handler(0); }
void USBWakeUp_IRQHandler(void) { tud_int_handler(0); }
uint32_t tusb_time_millis_api(void) { return clock_millis(); }

void dsd_usb_init(void)
{
    volatile uint32_t *crrcr=(volatile uint32_t *)(RCC_BASE+0x98);
    volatile uint32_t *crs=(volatile uint32_t *)0x40002000;
    *crrcr|=1;
    while (!(*crrcr&2)) {}
    RCC->CCIPR&=~(3u<<26); // HSI48, synchronize to USB SOF
    RCC->APB1ENR1|=(1u<<8)|(1u<<23);
    (void)RCC->APB1ENR1;
    crs[1]=(2u<<28)|(34u<<16)|47999;
    crs[0]|=0x60;
    GPIOA->MODER&=~(15u<<22);
    GPIOA->PUPDR&=~(15u<<22);
    const tusb_rhport_init_t config={.role=TUSB_ROLE_DEVICE,.speed=TUSB_SPEED_FULL};
    if (!tusb_init(0,&config)) for (;;) {}
}

void dsd_usb_poll(void) { tud_task(); }
size_t usb_read(uint8_t *p, size_t n) { return tud_cdc_read(p,n); }
bool usb_write(const uint8_t *p, size_t n)
{
    if (!tud_cdc_connected() || tud_cdc_write_available()<n) return false;
    size_t written=tud_cdc_write(p,n);
    tud_cdc_write_flush();
    return written==n;
}

const uint8_t *tud_descriptor_device_cb(void)
{
    static const tusb_desc_device_t device={
        .bLength=sizeof device,.bDescriptorType=TUSB_DESC_DEVICE,.bcdUSB=0x0200,
        .bDeviceClass=TUSB_CLASS_MISC,.bDeviceSubClass=MISC_SUBCLASS_COMMON,
        .bDeviceProtocol=MISC_PROTOCOL_IAD,.bMaxPacketSize0=CFG_TUD_ENDPOINT0_SIZE,
        .idVendor=0xcafe,.idProduct=0x4001, // TinyUSB bench IDs only
        .bcdDevice=0x0300,.iManufacturer=0,.iProduct=1,.iSerialNumber=2,.bNumConfigurations=1
    };
    return (const uint8_t *)&device;
}
const uint8_t *tud_descriptor_configuration_cb(uint8_t index)
{
    static const uint8_t config[]={
        TUD_CONFIG_DESCRIPTOR(1,2,0,TUD_CONFIG_DESC_LEN+TUD_CDC_DESC_LEN,0,500),
        TUD_CDC_DESCRIPTOR(0,0,0x81,8,0x03,0x82,64)
    };
    return index ? NULL : config;
}
const uint16_t *tud_descriptor_string_cb(uint8_t index, uint16_t lang)
{
    (void)lang;
    static uint16_t d[1+USB_SERIAL_CHARS];
    static const char product[]="DSD Central V3";
    if (index==0) {
        d[0]=(TUSB_DESC_STRING<<8)|4;
        d[1]=0x0409;
    } else if (index==1) {
        d[0]=(uint16_t)((TUSB_DESC_STRING<<8)|(2*sizeof product));
        for (unsigned i=0; i+1<sizeof product; ++i) d[1+i]=(uint8_t)product[i];
    } else if (index==2) {
        const volatile uint32_t *uid=(const volatile uint32_t *)0x1FFF7590u; // RM0440 UID_BASE
        const uint32_t words[3]={uid[0],uid[1],uid[2]};
        usb_serial_descriptor(words,d);
    } else {
        return NULL;
    }
    return d;
}

// Leave endpoint headroom for an entire control/diagnostic burst.
bool usb_trace_write(const uint8_t *p, size_t n)
{
    return tud_cdc_write_available()>=n+1024 && usb_write(p,n);
}
