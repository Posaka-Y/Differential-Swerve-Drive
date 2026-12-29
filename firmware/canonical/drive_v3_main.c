#include "drive_v3_app.h"
#include "control/c620_rpm_guard.h"
#include "platform/run128.h"
#include "platform/amt22.h"
#include "platform/calibration_flash.h"
#include "platform/clock.h"
#include "platform/drive_jig_boot.h"
#include "platform/fdcan_fd_bench.h"
#include "platform/gpio.h"
#include "platform/stm32g4xx_min.h"
#include <string.h>
#ifdef DSD_DRIVE_CAN_APP
#include "generated/robot_constants.h"
#include "platform/can_application.h"
#include "protocol/upd1.h"
#include "sensor_codec.h"
#include "fullrate_drive.h"
static DriveCapture capture;
static int16_t raw_rpm[2], last_cmd[2];
static bool enqueued;
#endif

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
    if (FDCAN2->TXBRP) {
        FDCAN2->TXBCR=7;
        const uint32_t start = clock_micros();
        while (FDCAN2->TXBRP)
            if (clock_micros()-start >= 180) return false;
    }
    fdcan_frame_t f = {.id=0x200,.dlc=8,.data={(uint16_t)m1>>8,m1,(uint16_t)m2>>8,m2}};
    bool ok=fdcan_send(FDCAN_BUS_C620,&f);
#ifdef DSD_DRIVE_CAN_APP
    last_cmd[0]=m1;
    last_cmd[1]=m2;
    enqueued=ok;
#endif
    return ok;
}

#ifdef DSD_DRIVE_CAN_APP
static int16_t raw_current(float value)
{
    return !isfinite(value) ? INT16_MIN : (int16_t)lroundf(fminf(32767,fmaxf(-32767,value)));
}
static uint16_t sat16(uint32_t v) { return v>65535 ? 65535 : (uint16_t)v; }
static uint32_t cycles(void) { return *(volatile uint32_t *)0xe0001004; }

static void trace_drive(const drive_app_t *a,const drive_sample_t *m,uint32_t ms,
                        const uint32_t motor[2],uint32_t start,uint32_t period)
{
    v3_drive_trace_t t={0};
    const unit_control_output_t *o=&a->output;
    const unit_controller_t *c=&a->controller;
    t.ms=ms; t.applied=a->active.sequence;
    t.target_deg=c->target.target_steer_deg;
    t.target_rpm=c->target.target_wheel_rpm;
    t.bus=(capture.rpm_event ? 128u : 0u) | 64u |
        ((capture.burst.missed || capture.log.missed) ? 16u : 0u) |
        ((capture.burst.discontinuities || capture.log.gaps) ? 32u : 0u);
    for (unsigned i=0;i<2;i++) {
        t.demand[i]=last_cmd[i]; t.feedback[i]=m->actual_current[i];
        t.rotor_angle[i]=m->rotor[i]; t.rotor_rpm[i]=raw_rpm[i];
        t.temperature[i]=a->temperature[i];
        t.age[i]=ms-motor[i]>255 ? 255 : ms-motor[i];
        t.tec[i]=m->bus[i].tec;
        t.rec[i]=((i ? FDCAN2 : FDCAN1)->ECR>>8)&127;
        t.bus|=((m->bus[i].off?1:0)|(m->bus[i].passive?2:0))<<(2*i);
    }
    t.steer_p=raw_current(o->scheduled_steer_mode_kp*(o->steer_mode_target_rpm-c->steer_mode_filtered_rpm));
    t.steer_i=raw_current(o->steer_mode_integral);
    t.steer_accel_ff=raw_current(o->steer_accel_ff_current);
    t.drive_p=raw_current(c->config.drive_mode_kp*(o->drive_mode_target_rpm-c->drive_mode_filtered_rpm));
    t.drive_i=raw_current(o->drive_mode_integral);
    t.drive_accel_ff=raw_current(c->drive_accel_ff_current);
    t.flags=a->permitted | (m->motors_ok<<1) | (m->amt_ok<<2) | (a->braking<<3) |
        (o->limiting_active<<4) | (o->torque_scaling_active<<5) |
        (a->motor_stale<<6) | (a->c620_recovering<<7);
    t.errors=(uint16_t)a->errors; t.missed=capture.missed; t.tx_fail=capture.failed;
    t.period_us=sat16(period); t.work_us=sat16((cycles()-start)/128);
    if (send(NULL,V3_DRIVE_TRACE+a->id,&t,sizeof t)) capture.rpm_event=false;
    else if (capture.missed<UINT16_MAX) ++capture.missed;
}
#endif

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
    const bool fast_ready=run128(false);
#ifndef DSD_DRIVE_CAN_APP
    if (!fast_ready) for (;;) {}
#endif
    if (id<1 || id>3 || !boot || !fdcan_init(FDCAN_BUS_CENTRAL,FDCAN_MODE_NORMAL) ||
        !fdcan_init(FDCAN_BUS_C620,FDCAN_MODE_NORMAL)) for (;;) {}
    drive_init(&app,(drive_io_t){NULL,send,current},id,boot);
#ifdef DSD_DRIVE_CAN_APP
    if (!fdcan_filter_drive_v3(id)) for (;;) {}
    uint32_t selftest=drive_v2_selftest() | (sensor_codec_selftest()<<8);
    if (!fast_ready) selftest |= 0x80000000u; // Preserve update access with output disabled.
    uint32_t last_info=0,previous_cycles=cycles();
    drive_watchdog_start();
#endif
    drive_sample_t m = {.calibrated=cal.calibrated && !cal.crc_error};
    uint16_t previous = cal.zero_position_counts;
    int32_t angle = 0;
    uint32_t last = clock_millis(), motor[2]={0};
    bool seen[2]={false}, unsafe=false;
    c620_rpm_guard_t guard[2]={0};
    for (;;) {
        uint32_t ms = clock_millis();
        fdcan_frame_t f;
        unsigned budget=8;
        while (budget-- && fdcan_receive(FDCAN_BUS_C620,&f)) {
            if (f.extended || f.remote || f.fd || f.dlc!=8 ||
                (f.id!=0x201 && f.id!=0x202)) continue;
            unsigned i=f.id-0x201;
            m.rotor[i]=(uint16_t)f.data[0]<<8|f.data[1];
            int16_t rpm=(uint16_t)f.data[2]<<8|f.data[3];
#ifdef DSD_DRIVE_CAN_APP
            raw_rpm[i]=rpm; // capture even a frame held back by the RPM guard
#endif
            m.actual_current[i]=(uint16_t)f.data[4]<<8|f.data[5];
            m.rotor_updated[i]=true;
            app.temperature[i]=f.data[6];
            // A later frame in this batch must not hide an unsafe sample.
            unsafe |= app.temperature[i]>=80 || rpm_guard_abs(rpm)>=10000;
            if (!c620_rpm_accept(&guard[i],ms,m.rotor[i],rpm,
                                 app.permitted && app.controller.profiled)) {
#ifdef DSD_DRIVE_CAN_APP
                if (capture.capturing) capture.rpm_event=true;
#endif
                continue;
            }
            if (i) m.rpm2=rpm; else m.rpm1=rpm;
            motor[i]=ms;
            seen[i]=app.temperature[i]<80;
        }
        budget=8;
        while (budget-- && fdcan_receive(FDCAN_BUS_CENTRAL,&f)) {
            if (f.extended || f.remote || (f.id!=V2_ESTOP && !(f.fd && f.brs))) continue;
#ifdef DSD_DRIVE_CAN_APP
            if (f.id==0x5c0) {
                if (!selftest) capture_request(&capture,&app,f.data,f.dlc);
                continue;
            }
            /* Same CAN ID as PREPARE. Consume every UPD1 packet here, even a rejected BOOT. */
            if (f.id==(uint32_t)UPD1_DRIVE_REQUEST+id && f.dlc==32 && !memcmp(f.data+28,"UPD1",4)) {
                if (upd1_boot(f.data,DSD_APP_UID) && drive_update_idle(&app) &&
                    ms-motor[0]>=500 && ms-motor[1]>=500 && !FDCAN2->TXBRP) can_app_reset();
            } else if (!selftest || f.id==V2_ESTOP)
#endif
                drive_rx(&app,ms,f.id,f.data,f.dlc);
        }
        if (ms==last) continue;
        last=ms;
#ifdef DSD_DRIVE_CAN_APP
        const uint32_t start=cycles(),period=(start-previous_cycles)/128;
        previous_cycles=start;
#endif
        amt22_sample_t s;
        m.amt_ok=amt22_read(&s) && s.check_bits_ok;
        if (m.amt_ok) {
            int delta=(s.position-previous+4096)%4096;
            angle+=delta>=2048 ? delta-4096 : delta;
            previous=s.position;
            m.steer_deg=angle*(360.f/4096);
        }
        m.motors_ok=!unsafe && seen[0] && seen[1] && ms-motor[0]<20 && ms-motor[1]<20;
        unsafe=false;
        app.motor_stale=ms-motor[0]>=8 || ms-motor[1]>=8;
        for (unsigned i=0;i<2;i++) {
            fdcan_registers_t *bus=i ? FDCAN2 : FDCAN1;
            uint32_t psr=bus->PSR;
            m.bus[i].tec=bus->ECR&255;
            m.bus[i].passive=psr&(1<<5);
            m.bus[i].off=psr&(1<<7);
        }
#ifdef DSD_DRIVE_CAN_APP
        enqueued=false;
#endif
        drive_tick(&app,ms,m);
#ifdef DSD_DRIVE_CAN_APP
        capture_tick(&capture,&app,ms,&m,raw_rpm,last_cmd,enqueued);
#endif
        m.rotor_updated[0]=m.rotor_updated[1]=false;
#ifdef DSD_DRIVE_CAN_APP
        if (ms-last_info>=250 && ms%5!=0) {
            uint8_t hello[32]={0};
            sensor_put64(hello,boot);
            sensor_put32(hello+8,dsd_app_build_tag);
            sensor_put32(hello+12,3);
            sensor_put32(hello+16,DSD_ROBOT_CONSTANTS_HASH);
            hello[20]=id;
            hello[21]=m.calibrated | (m.amt_ok<<1) | (drive_update_idle(&app)<<2);
            sensor_put32(hello+24,selftest);
            if (send(NULL,UPD1_DRIVE_HELLO+id,hello,sizeof hello)) last_info=ms;
        }
        // At most one best-effort frame; never wait behind control traffic.
        unsigned slot=ms%5;
        FullLog *log=&capture.log;
        if ((log->used || log->ending || log->tail_size) && slot>=1 && slot<=3 &&
            ms!=last_info && !FDCAN1->TXBRP &&
            (slot==1u+id%3 || log->used>=2 || log->tail_size || log->ending))
            full_poll(log,id,send);
        else if (ms!=last_info && !FDCAN1->TXBRP && slot>=1 && slot<=3 && capture.burst.size) {
            current_burst_t *b=&capture.burst;
            if (send(NULL,BURST_DATA+id,&b->fifo[b->head],sizeof(current_block_t))) {
                b->head=(b->head+1)%BURST_QUEUE;
                --b->size;
            }
        } else if (slot==4 && (capture.rpm_event ||
                   (capture.capturing && ms%20==4u+5u*(id-1u)))) {
            if (ms!=last_info && !FDCAN1->TXBRP) trace_drive(&app,&m,ms,motor,start,period);
            else if (capture.missed<UINT16_MAX) ++capture.missed;
        }
        drive_watchdog_feed();
#endif
    }
}
