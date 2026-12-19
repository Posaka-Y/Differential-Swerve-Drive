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

static bool estop_ok() { return (GPIOC->IDR&5)==4; } // PC0 EST_OK_N, PC2 USB fault_N
static void coil(bool on) { GPIOC->BSRR=on && estop_ok() ? 2 : 2u<<16; }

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
    board_io_init();
    coil(false);
    GPIOC->MODER=(GPIOC->MODER&~63u)|4u;
    GPIOC->PUPDR=(GPIOC->PUPDR&~63u)|1u;
    uint64_t boot=drive_jig_next_boot();
    if (!boot || !fdcan_init(FDCAN_DRIVE_FD,FDCAN_MODE_NORMAL) ||
        !fdcan_init(FDCAN_SENSOR_CLASSIC,FDCAN_MODE_NORMAL)) for (;;) {}
    dsd_usb_init();
    static dsd::central::CentralApp app(boot,{usb_read,usb_write,can1,can3,estop_ok,coil});
    uint64_t us=0, next=0;
    uint32_t previous=clock_micros();
    for (;;) {
        app.poll_estop();
        dsd_usb_poll();
        uint32_t now=clock_micros();
        us+=uint32_t(now-previous);
        previous=now;
        app.poll_host(us);
        fdcan_frame_t f;
        for (int i=0;i<3;i++) {
            if (fdcan_receive(FDCAN_DRIVE_FD,&f) && !f.extended && !f.remote && f.fd && f.brs)
                app.can3_rx(us,f.id,f.data,f.dlc);
            if (fdcan_receive(FDCAN_SENSOR_CLASSIC,&f) && !f.extended && !f.remote && !f.fd)
                app.can1_rx(us,f.id,f.data,f.dlc);
        }
        if (us>=next) {
            next=us+5000;
            app.tick(us);
        }
    }
}
