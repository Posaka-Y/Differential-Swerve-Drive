#include "drive_v3_app.h"
#include "platform/amt22.h"
#include "platform/calibration_flash.h"
#include "platform/clock.h"
#include "platform/drive_jig_boot.h"
#include "platform/fdcan_fd_bench.h"
#include "platform/gpio.h"
#include "platform/stm32g4xx_min.h"
#include <string.h>

static bool send(void *ctx, uint16_t id, const void *data, uint8_t len)
{
    (void)ctx;
    fdcan_frame_t f = {.id=id,.fd=true,.brs=true,.dlc=len};
    memcpy(f.data,data,len);
    return fdcan_send(FDCAN_BUS_CENTRAL,&f);
}

static bool current(void *ctx, int16_t m1, int16_t m2)
{
    (void)ctx;
    // Cancel any previous demand before the next current sample.
    if (FDCAN2->TXBRP) FDCAN2->TXBCR=7;
    fdcan_frame_t f = {.id=0x200,.dlc=8,.data={(uint16_t)m1>>8,m1,(uint16_t)m2>>8,m2}};
    return fdcan_send(FDCAN_BUS_C620,&f);
}

int main(void)
{
    static drive_app_t app;
    clock_init();
    board_io_init();
    amt22_init();
    calibration_flash_init();
    calibration_flash_status_t cal = calibration_flash_status();
    GPIOC->MODER &= ~(63u<<12);
    GPIOC->PUPDR = (GPIOC->PUPDR & ~(63u<<12)) | (21u<<12);
    clock_delay_ms(10);
    uint8_t id = (~GPIOC->IDR>>6)&7;
    uint64_t boot = drive_jig_next_boot();
    if (id<1 || id>3 || !boot || !fdcan_init(FDCAN_BUS_CENTRAL,FDCAN_MODE_NORMAL) ||
        !fdcan_init(FDCAN_BUS_C620,FDCAN_MODE_NORMAL)) for (;;) {}
    drive_init(&app,(drive_io_t){NULL,send,current},id,boot);
    drive_sample_t m = {.calibrated=cal.calibrated && !cal.crc_error};
    uint16_t previous = cal.zero_position_counts;
    int32_t angle = 0;
    uint32_t last = clock_millis(), motor[2]={0};
    bool seen[2]={false};
    for (;;) {
        uint32_t ms = clock_millis();
        fdcan_frame_t f;
        if (fdcan_receive(FDCAN_BUS_CENTRAL,&f) && !f.extended && !f.remote &&
            (f.id==V2_ESTOP || (f.fd && f.brs))) drive_rx(&app,ms,f.id,f.data,f.dlc);
        if (fdcan_receive(FDCAN_BUS_C620,&f) && !f.extended && !f.remote && !f.fd &&
            f.dlc==8 && (f.id==0x201 || f.id==0x202)) {
            unsigned i=f.id-0x201;
            int16_t rpm=(uint16_t)f.data[2]<<8|f.data[3];
            if (i) m.rpm2=rpm; else m.rpm1=rpm;
            motor[i]=ms;
            seen[i]=f.data[6]<80;
        }
        if (ms==last) continue;
        last=ms;
        amt22_sample_t s;
        m.amt_ok=amt22_read(&s) && s.check_bits_ok;
        if (m.amt_ok) {
            int delta=(s.position-previous+4096)%4096;
            angle+=delta>=2048 ? delta-4096 : delta;
            previous=s.position;
            m.steer_deg=angle*(360.f/4096);
        }
        m.motors_ok=seen[0] && seen[1] && ms-motor[0]<20 && ms-motor[1]<20;
        for (unsigned i=0;i<2;i++) {
            fdcan_registers_t *bus=i ? FDCAN2 : FDCAN1;
            uint32_t psr=bus->PSR;
            m.bus[i].tec=bus->ECR&255;
            m.bus[i].passive=psr&(1<<5);
            m.bus[i].off=psr&(1<<7);
        }
        drive_tick(&app,ms,m);
    }
}
