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

#include "../src/central_v2_battery.cpp"

static volatile uint32_t *const iwdg=(volatile uint32_t *)0x40003000u;
static void watchdog_start()
{
    iwdg[0]=0xcccc;
    iwdg[0]=0x5555;
    iwdg[1]=3; // LSI / 32, nominally 1 kHz
    iwdg[2]=349;
    while (iwdg[3]&3u) {}
    iwdg[0]=0xaaaa;
}

static volatile bool hse_clock;
static bool clock_ok() { return hse_clock; }
extern "C" void NMI_Handler()
{
    volatile uint32_t &cifr=*(volatile uint32_t *)(RCC_BASE+0x1C), &cicr=*(volatile uint32_t *)(RCC_BASE+0x20);
    const bool css=cifr&(1u<<8);
    if (css) { cicr=1u<<8; hse_clock=false; }
    // CSS changes the APB and SysTick rates. Release immediately and let
    // IWDG reset the device instead of continuing with incorrect deadlines.
    // Other NMIs (ECC, parity) also require immediate power removal.
    GPIOC->BSRR=2u<<16;
    for (;;) {}
}

// Called once, after the boot journal write and before CAN init. No hot switch.
static inline bool clock_wait128(volatile uint32_t *reg,uint32_t mask,uint32_t value) {
    for(unsigned n=0;n<200000u;n++)if((*reg&mask)==value)return true;
    return false;
}

static inline bool run128(bool crystal) {
    // Reset HSI16, APB1/APB2 and SysTick run at 16 MHz before and after.
    if((RCC->CFGR&0x3ffc)!=4 || (RCC->CR&(3u<<24)))return false;
    RCC->APB1ENR1|=1u<<28;
    (void)RCC->APB1ENR1;
    if((*(volatile uint32_t*)0x40007000&0x600u)!=0x200u)return false;
    FLASH->ACR=(FLASH->ACR&~15u)|4u;
    if((FLASH->ACR&15)!=4)return false;
    if(crystal){
        RCC->CR|=1u<<16;
        if(!clock_wait128(&RCC->CR,1u<<17,1u<<17))return false;
    }
    RCC->PLLCFGR=(crystal?3u:18u)|(32u<<8)|(1u<<24); // HSE8 or HSI16/2, N32 R2
    RCC->CR|=1u<<24;
    if(!clock_wait128(&RCC->CR,1u<<25,1u<<25))return false;
    RCC->CFGR=(RCC->CFGR&~0x3ff0u)|0x3680u;
    for(volatile unsigned n=0;n<100;n++){}
    RCC->CFGR=(RCC->CFGR&~3u)|3u;
    if(!clock_wait128(&RCC->CFGR,12,12)){
        RCC->CFGR=(RCC->CFGR&~3u)|1u;
        if(clock_wait128(&RCC->CFGR,12,4))RCC->CFGR&=~0x3ff0u;
        return false;
    }
    for(volatile unsigned n=0;n<100;n++){}
    RCC->CFGR&=~0xf0u;
    __asm volatile("dsb\nisb":::"memory");
    SYSTICK->CTRL=0;
    SYSTICK->VAL=0;
    SYSTICK->CTRL=SYSTICK_CTRL_TICKINT|SYSTICK_CTRL_ENABLE;
    if(crystal)RCC->CR|=1u<<19;
    // Verify the core/timebase ratio before allowing control.
    *(volatile uint32_t*)0xe000edfc|=1u<<24;
    volatile uint32_t *dwt=(volatile uint32_t*)0xe0001000;
    dwt[0]|=1;
    uint32_t t=clock_millis();
    while(clock_millis()==t){}
    uint32_t start=dwt[1];
    t=clock_millis();
    while(clock_millis()-t<4){}
    uint32_t cycles=dwt[1]-start;
    return (RCC->CFGR&0x3fff)==0x360f && cycles>510000 && cycles<514000;
}

static bool estop_ok() { return clock_ok() && (GPIOC->IDR&5)==4; } // PC0 EST_OK_N, PC2 USB fault_N
static void coil(bool on) { GPIOC->BSRR=on && clock_ok() && estop_ok() ? 2 : 2u<<16; }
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

// One ordered batch per tick. A COMMIT cannot overtake a trajectory
// or survive its failed completion. Nothing waits in the control loop.
static struct {
    fdcan_frame_t frames[7];
    unsigned next,count;
    uint32_t slot,started;
    bool failed;
} tx;
static bool bus_off() { return FDCAN2->PSR&(1u<<7); }
static void abort_batch()
{
    if (tx.slot) FDCAN2->TXBCR=tx.slot;
    tx.next=tx.count=tx.slot=0;
}
static void poll_tx()
{
    if (!tx.count) return;
    if (bus_off() || (!estop_ok() && tx.frames[0].id!=V2_ESTOP) ||
        clock_micros()-tx.started>=3000) {
        abort_batch();
        tx.failed=true;
        return;
    }
    if (tx.slot) {
        if (FDCAN2->TXBRP&tx.slot) return;
        if (!(FDCAN2->TXBTO&tx.slot)) {
            abort_batch();
            tx.failed=true;
            return;
        }
        tx.slot=0;
        if (++tx.next==tx.count) { tx.next=tx.count=0; return; }
    }
    const uint32_t slot=1u<<((FDCAN2->TXFQS>>16)&3);
    if (fdcan_send(FDCAN_DRIVE_FD,&tx.frames[tx.next])) tx.slot=slot;
}
static bool tx_complete()
{
    const bool ok=!tx.failed && !tx.count;
    abort_batch();
    tx.failed=false;
    return ok;
}
static bool can3(uint16_t id,const void *data,uint8_t len)
{
    if (id==V2_ESTOP) abort_batch();
    if (tx.count>=7 || len>64 || bus_off()) return false;
    if (!tx.count) tx.started=clock_micros();
    auto &f=tx.frames[tx.count++];
    f.id=id;
    f.dlc=len;
    f.fd=f.brs=true;
    memcpy(f.data,data,len);
    return true;
}

int main()
{
#if DSD_USE_TINYUSB
    dsd_usb_early_boot(); // before clock_init: may jump to the ROM DFU loader
#endif
    clock_init();
    board_io_init();
    coil(false);
    GPIOC->MODER=(GPIOC->MODER&~63u)|4u;
    GPIOC->PUPDR=(GPIOC->PUPDR&~63u)|1u;
    uint64_t boot=drive_jig_next_boot();
    watchdog_start();
    hse_clock=run128(true);
    if (!clock_ok()) {
        // Only HSI16 with reset dividers is usable for diagnostics.
        if ((RCC->CFGR&0x3fff)!=4) for (;;) {}
        clock_init();
    }
    ina::init();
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
        ,maintenance_ok,uintptr_t(&__v3_tag),maintenance_tx,DSD_FIELD_DRIVE_TAG,DSD_FIELD_ODOM_TAG
#endif
        ,ina::snapshot,tx_complete,bus_off
    });
    for (;;) {
        app.poll_estop();
        poll_tx();
        for (auto &port:ina::ports) ina::poll(port,clock_millis());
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
            iwdg[0]=0xaaaa;
        }
    }
}
