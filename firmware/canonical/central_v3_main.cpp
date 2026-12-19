#include "central_v3_app.h"
extern "C" {
#include "platform/clock.h"
#include "platform/drive_jig_boot.h"
#include "platform/fdcan_fd_bench.h"
#include "platform/gpio.h"
#include "platform/stm32g4xx_min.h"
}

#if DSD_USE_TINYUSB
extern "C" {
void dsd_usb_early_boot();
void dsd_usb_init();
void dsd_usb_poll();
size_t usb_read(uint8_t *, size_t);
bool usb_write(const uint8_t *, size_t);
}
#else
// No host present until a board transport overrides the weak hooks.
extern "C" {
__attribute__((weak)) void dsd_usb_init() {}
__attribute__((weak)) void dsd_usb_poll() {}
__attribute__((weak)) size_t usb_read(uint8_t *, size_t) { return 0; }
__attribute__((weak)) bool usb_write(const uint8_t *, size_t) { return false; }
}
#endif

// System clock 16 MHz from the 8 MHz crystal Y201 (HSE -> PLL M1 N16 R8), the same frequency
// as the reset HSI, so SysTick, FDCAN bit timing (PCLK1) and delays are unchanged; only the
// time base gets crystal accuracy for host TIME_SYNC (HSI measured ~114 ppm off, sd ~340 us).
// Without a crystal it stays on HSI. CSS falls back to HSI (also 16 MHz) if the crystal stops.
static volatile bool hse_clock;
static bool clock_ok() { return hse_clock; }
extern "C" void NMI_Handler()
{
    volatile uint32_t &cifr=*(volatile uint32_t *)(RCC_BASE+0x1C), &cicr=*(volatile uint32_t *)(RCC_BASE+0x20);
    const bool css=cifr&(1u<<8);
    if (css) { cicr=1u<<8; hse_clock=false; } // CSSF: hardware already switched to HSI (same 16 MHz)
    // Any other NMI source (Flash double ECC error, SRAM parity) means corrupted code or data:
    // release the power coil and stop. The drives then lose the central and stop themselves.
    const uint32_t eccr=*(volatile uint32_t *)0x40022018u;   // FLASH_ECCR, ECCD bit 31
    if (!css || (eccr&(1u<<31))) {
        GPIOC->BSRR=2u<<16;                                 // PC1 low: coil off
        for (;;) {}
    }
}
static bool clock_hse16()
{
    auto timeout=[](auto done) { for (uint32_t i=0; !done(); ++i) if (i>200000) return true; return false; };
    auto back_to_hsi=[&] {
        RCC->CFGR=(RCC->CFGR&~3u)|1u;                       // SW=01 HSI16 (00 is reserved)
        timeout([] { return ((RCC->CFGR>>2)&3u)==1u; });
        RCC->CR&=~((1u<<24)|(1u<<16));                      // PLL and HSE off
        return false;
    };
    RCC->CR|=1u<<16;                                        // HSEON
    if (timeout([] { return (RCC->CR&(1u<<17))!=0; })) return back_to_hsi();
    RCC->CR&=~(1u<<24);                                     // PLL off before configuring
    if (timeout([] { return !(RCC->CR&(1u<<25)); })) return back_to_hsi();
    RCC->PLLCFGR=3u | (0u<<4) | (16u<<8) | (1u<<24) | (3u<<25); // HSE, M=1, N=16, R enable, R=8
    RCC->CR|=1u<<24;
    if (timeout([] { return (RCC->CR&(1u<<25))!=0; })) return back_to_hsi();
    RCC->CFGR=(RCC->CFGR&~3u)|3u;                           // SYSCLK = PLL (16 MHz, 0 wait states)
    if (timeout([] { return ((RCC->CFGR>>2)&3u)==3u; })) return back_to_hsi();
    RCC->CR|=1u<<19;                                        // CSSON
    return true;
}

static bool estop_ok() { return (GPIOC->IDR&5)==4; } // PC0 EST_OK_N, PC2 USB fault_N
static void coil(bool on) { GPIOC->BSRR=on && estop_ok() ? 2 : 2u<<16; }
#ifdef DSD_CAN_RELAY
extern "C" const uint8_t __v3_tag;
static bool maintenance_ok()
{
    return estop_ok() && clock_ok() && !((GPIOC->IDR | GPIOC->ODR)&2u);
}

// At most one service frame outstanding. Never cancel a normal LED or upper slot.
static bool maintenance_tx(bool drive,uint16_t id,const uint8_t *data,uint8_t len)
{
    auto *can=drive ? FDCAN2 : FDCAN3;
    if (!maintenance_ok() || (can->TXFQS & (1u<<21))) return false;
    const uint32_t slot=1u<<((can->TXFQS>>16)&3);
    fdcan_frame_t frame{};
    frame.id=id;
    frame.fd=frame.brs=drive;
    frame.dlc=len;
    memcpy(frame.data,data,len);
    const uint32_t start=clock_micros();
    if (!fdcan_send(drive ? FDCAN_DRIVE_FD : FDCAN_SENSOR_CLASSIC,&frame)) return false;
    while (can->TXBRP&slot) {
        if (!maintenance_ok() || clock_micros()-start>=1800) {
            can->TXBCR=slot;
            return false;
        }
    }
    return (can->TXBTO&slot) && maintenance_ok();
}
#endif

static bool can1(uint16_t id, const uint8_t *data)
{
    fdcan_frame_t f{};
    f.id=id;
    f.dlc=8;
    memcpy(f.data,data,8);
    return fdcan_send(FDCAN_SENSOR_CLASSIC,&f);
}

static bool can3(uint16_t id, const void *data, uint8_t len)
{
    fdcan_frame_t f{};
    f.id=id;
    f.dlc=len;
    f.fd=f.brs=true;
    memcpy(f.data,data,len);
    uint32_t slot=1u<<((FDCAN2->TXFQS>>16)&3);
    uint32_t start=clock_millis();
    if (!fdcan_send(FDCAN_DRIVE_FD,&f)) return false;
    while (FDCAN2->TXBRP&slot) {
        if (clock_millis()-start>=2 || (id!=V2_ESTOP && !estop_ok())) {
            FDCAN2->TXBCR=slot;
            return false;
        }
    }
    return FDCAN2->TXBTO&slot;
}

int main()
{
#if DSD_USE_TINYUSB
    dsd_usb_early_boot(); // before clock_init: may jump to the ROM DFU loader
#endif
    clock_init();
    hse_clock=clock_hse16();
    board_io_init();
    coil(false);
    GPIOC->MODER=(GPIOC->MODER&~63u)|4u;
    GPIOC->PUPDR=(GPIOC->PUPDR&~63u)|1u;
    uint64_t boot=drive_jig_next_boot();
    if (!boot || !fdcan_init(FDCAN_DRIVE_FD,FDCAN_MODE_NORMAL) ||
        !fdcan_init(FDCAN_SENSOR_CLASSIC,FDCAN_MODE_NORMAL)) for (;;) {}
    uint64_t us=0, next=0;
    uint32_t previous=clock_micros();
#ifdef DSD_CAN_RELAY
    fdcan_rx_start();
    uint32_t previous_sensor_losses=0, previous_drive_losses=0;
#endif
    dsd_usb_init();
    static dsd::central::CentralApp app(boot,{usb_read,usb_write,can1,can3,estop_ok,coil,clock_ok
#ifdef DSD_CAN_RELAY
        ,maintenance_ok,uintptr_t(&__v3_tag),maintenance_tx
#endif
    });
    for (;;) {
        if (FDCAN2->PSR&(1u<<7)) app.bus_off(true);
        else if (FDCAN3->PSR&(1u<<7)) app.bus_off(false);
        app.poll_estop();
        dsd_usb_poll();
        uint32_t now=clock_micros();
        us+=uint32_t(now-previous);
        previous=now;
#ifdef DSD_CAN_RELAY
        const uint32_t sensor_losses=fdcan_rx_losses(FDCAN_SENSOR_CLASSIC);
        const uint32_t drive_losses=fdcan_rx_losses(FDCAN_DRIVE_FD);
        app.can1_rx_lost(sensor_losses-previous_sensor_losses);
        app.can3_rx_lost(drive_losses-previous_drive_losses);
        previous_sensor_losses=sensor_losses;
        previous_drive_losses=drive_losses;
        fdcan_rx_event_t event;
        // Both queues are single-consumer. A queued frame keeps its ISR time,
        // never the time when host processing or a COMMIT finally returns.
        for (unsigned i=0;i<16;i++) {
            bool busy=false;
            if (fdcan_rx_pop(FDCAN_DRIVE_FD,now,&event)) {
                busy=true;
                const uint32_t age=now-event.arrival_us;
                if (age>us || age>=10000) app.can3_rx_lost();
                else app.can3_rx(us-age,event.id,event.data,event.dlc);
            }
            if (fdcan_rx_pop(FDCAN_SENSOR_CLASSIC,now,&event)) {
                busy=true;
                const uint32_t age=now-event.arrival_us;
                if (age>us || age>=10000) app.can1_rx_lost();
                else app.can1_rx(us-age,event.id,event.data,event.dlc);
            }
            if (!busy) break;
        }
#else
        if (FDCAN3->IR&(1u<<2)) {
            FDCAN3->IR=1u<<2;
            app.can1_rx_lost();
        }
#endif
        app.poll_host(us);
#ifndef DSD_CAN_RELAY
        fdcan_frame_t f;
        for (int i=0;i<3;i++) {
            if (fdcan_receive(FDCAN_DRIVE_FD,&f) && !f.extended && !f.remote && f.fd && f.brs)
                app.can3_rx(us,f.id,f.data,f.dlc);
            if (fdcan_receive(FDCAN_SENSOR_CLASSIC,&f) && !f.extended && !f.remote && !f.fd)
                app.can1_rx(us,f.id,f.data,f.dlc);
        }
#endif
        if (us>=next) {
            next=us+5000;
            app.tick(us);
        }
    }
}
