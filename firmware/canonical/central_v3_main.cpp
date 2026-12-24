#include "central_v3_app.h"
extern "C" {
#include "platform/clock.h"
#include "platform/run128.h"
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
bool usb_trace_write(const uint8_t *, size_t);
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

static bool estop_ok() { return clock_ok() && (GPIOC->IDR&5)==4; } // PC0 EST_OK_N, PC2 USB fault_N
static uint32_t cancelling;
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
    if (drive && (cancelling || can->TXBAR || can->TXBRP || can->TXBCR)) return false;
    if (!maintenance_ok() || (can->TXFQS & (1u<<21))) return false;
    const uint32_t slot=1u<<((can->TXFQS>>16)&3);
    fdcan_frame_t frame{};
    frame.id=id;
    frame.fd=frame.brs=drive;
    frame.dlc=len;
    memcpy(frame.data,data,len);
    const uint32_t start=clock_micros();
    if (!fdcan_send(drive ? FDCAN_DRIVE_FD : FDCAN_SENSOR_CLASSIC,&frame)) return false;
    while ((can->TXBAR&slot) || (can->TXBRP&slot)) {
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
    unsigned next,count,width,first;
    uint32_t slot,started,last,gap,command;
    bool failed;
} tx;
static bool bus_off() { return FDCAN2->PSR&(1u<<7); }
// A cancellation can race a delayed BAR. Keep draining even between batches.
static bool draining()
{
    if (!cancelling) return false;
    const uint32_t bar=FDCAN2->TXBAR;
    const uint32_t pending=(bar | FDCAN2->TXBRP) & cancelling;
    if (pending) FDCAN2->TXBCR=pending;
    else if (!(FDCAN2->TXBCR & cancelling)) cancelling=0;
    return cancelling!=0;
}
static void abort_batch()
{
    cancelling |= tx.slot;
    draining();
    tx.next=tx.count=tx.slot=0;
}
enum TxReason { Peak, Deadline, Unsent, Enqueue, Estop, BusOff, LateComplete, NextTick };
#ifdef DSD_CAN_RELAY
static dsd::central::CentralApp *controller;
static uint64_t time_base;
static uint32_t clock_base;
#endif

static void finish_tx(TxReason reason,uint32_t now,uint32_t psr,uint16_t rejected=0)
{
#ifdef DSD_CAN_RELAY
    alignas(8) v3_tx_trace_t r{};
    r.us=time_base+uint32_t(now-clock_base);
    r.command=tx.command;
    r.elapsed=now-tx.started;
    r.gap=tx.gap;
    unsigned index=tx.next;
    if (tx.slot && tx.width>1) {
        const uint32_t bar=FDCAN2->TXBAR, brp=FDCAN2->TXBRP, bto=FDCAN2->TXBTO;
        while (index+1<tx.next+tx.width &&
               !((bar | brp | ~bto) & (1u<<((tx.first+index-tx.next)%3)))) ++index;
    }
    r.id=rejected ? rejected : tx.frames[index].id;
    r.reason=reason;
    r.frame=rejected ? tx.count+1 : index+1;
    r.count=tx.count+bool(rejected);
    r.slot=tx.slot;
    if (reason) {
        r.brp=FDCAN2->TXBRP;
        r.bto=FDCAN2->TXBTO;
        r.bcf=FDCAN2->TXBCF;
        r.fqs=FDCAN2->TXFQS;
        r.psr=psr;
        r.ecr=FDCAN2->ECR;
        r.bar=FDCAN2->TXBAR;
    }
#else
    (void)now;
    (void)psr;
#endif
    if (reason==Peak || reason==LateComplete || reason==Unsent) tx.slot=0;
    if (reason && !rejected) tx.failed=true;
    abort_batch();
#ifdef DSD_CAN_RELAY
    controller->trace_tx(r);
#endif
}
#ifdef DSD_CAN_RELAY
static TxReason blocked;
static bool tx_allowed()
{
    if (!estop_ok() && tx.frames[0].id!=V2_ESTOP) blocked=Estop;
    else if (bus_off()) blocked=BusOff;
    else if (clock_micros()-tx.started>=3000) blocked=Enqueue;
    else return true;
    return false;
}
#endif
static void poll_tx()
{
    const bool busy=draining();
    if (!tx.count) return;
    const uint32_t now=clock_micros(), psr=FDCAN2->PSR;
    if (now-tx.last>tx.gap) tx.gap=now-tx.last;
    tx.last=now;
    if (psr&(1u<<7)) return finish_tx(BusOff,now,psr);
    if (!estop_ok() && tx.frames[0].id!=V2_ESTOP) return finish_tx(Estop,now,psr);
    const bool expired=now-tx.started>=3000;
    if (tx.slot) {
        // RM0440 44.4.28-32: a scan can delay BAR -> BRP. Do not use
        // a completion from the previous request while either is pending.
        if ((FDCAN2->TXBAR&tx.slot) || (FDCAN2->TXBRP&tx.slot)) {
            if (expired) finish_tx(Deadline,now,psr);
            return;
        }
        if ((FDCAN2->TXBTO&tx.slot)!=tx.slot) return finish_tx(Unsent,now,psr);
        // BTO proves delivery but has no timestamp. Preserve the watchdog.
        if (tx.next+tx.width==tx.count) {
            const uint32_t at=clock_micros();
            return finish_tx(at-tx.started>=3000 ? LateComplete : Peak,at,psr);
        }
        tx.slot=0;
        tx.next+=tx.width;
        if (expired) return finish_tx(Deadline,now,psr);
    }
    if (expired) return finish_tx(Enqueue,now,psr);
    // A previous cancellation is asynchronous. Do not queue behind it.
    if (busy || FDCAN2->TXBAR || FDCAN2->TXBRP || FDCAN2->TXBCR) return;
    tx.width=1;
#ifdef DSD_CAN_RELAY
    const auto *f=&tx.frames[tx.next];
    if (tx.next+3<=tx.count && (f->id==V2_TRAJECTORY+1 || f->id==V2_PERMISSION+1) &&
        f[1].id==f->id+1 && f[2].id==f->id+2) tx.width=3;
    tx.first=(FDCAN2->TXFQS>>16)&3;
    blocked=Peak;
    if (!fdcan_send_guarded(FDCAN_DRIVE_FD,f,tx.width,tx_allowed,&tx.slot) && blocked!=Peak)
        finish_tx(blocked,clock_micros(),FDCAN2->PSR);
#else
    const uint32_t slot=1u<<((FDCAN2->TXFQS>>16)&3);
    if (fdcan_send(FDCAN_DRIVE_FD,&tx.frames[tx.next])) tx.slot=slot;
#endif
}
static bool tx_complete()
{
    if (tx.count) {
        const uint32_t now=clock_micros();
        if (now-tx.last>tx.gap) tx.gap=now-tx.last;
        finish_tx(NextTick,now,FDCAN2->PSR);
    }
    const bool ok=!tx.failed;
    tx.failed=false;
    return ok;
}
static bool can3(uint16_t id,const void *data,uint8_t len)
{
    if (id==V2_ESTOP) abort_batch();
    if (!tx.count) {
        tx.started=tx.last=clock_micros();
        tx.gap=tx.command=0;
        if (id==V2_TRAJECTORY+1 && len==sizeof(drive_v2_trajectory_t))
            memcpy(&tx.command,static_cast<const uint8_t *>(data)+16,4);
    }
    const uint32_t psr=FDCAN2->PSR;
    if (tx.count>=7 || len>64 || (psr&(1u<<7))) {
        finish_tx(psr&(1u<<7) ? BusOff : Enqueue,clock_micros(),psr,id);
        return false;
    }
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
    if (!boot) for (;;) {}
    watchdog_start();
    hse_clock=run128(true);
    if (!clock_ok()) {
        // Only HSI16 with reset dividers is usable for diagnostics.
        if ((RCC->CFGR&0x3ffc)!=4) for (;;) {}
        clock_init();
    }
    ina::init();
    if (!fdcan_init(FDCAN_DRIVE_FD,FDCAN_MODE_NORMAL) ||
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
        ,ina::snapshot,tx_complete,bus_off,ina::detail,poll_tx
    });
#ifdef DSD_CAN_RELAY
    controller=&app;
    clock_base=previous;
#endif
    for (;;) {
        app.poll_estop();
        poll_tx();
        for (auto &port:ina::ports) ina::poll(port,clock_millis());
        dsd_usb_poll();
        uint32_t now=clock_micros();
        us+=uint32_t(now-previous);
        previous=now;
#ifdef DSD_CAN_RELAY
        clock_base=now; time_base=us;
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
        poll_tx();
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
            next=dsd::central::next_control_us(next,us);
            app.tick(us);
#ifdef DSD_CAN_RELAY
            app.trace_work(clock_micros()-now);
#endif
            iwdg[0]=0xaaaa;
        }
#if defined(DSD_CAN_RELAY) && DSD_USE_TINYUSB
        poll_tx();
        if (us+uint32_t(clock_micros()-now)+750<next) app.poll_trace(us,usb_trace_write);
#endif
    }
}
