/* Formal status transport, OUTPUT DISABLED. No C620 sends or enable handler.
 * DIP PC6/7/8 active-low, valid drive IDs 1..3 only. No fixed-ID fallback.
 * Debug words: magic, ms, id, init, AMT raw, AMT good, AMT bad, C620 RX,
 * status queued, queue reject, central RX, accepted commits, rejects,
 * central ECR, C620 ECR, ESTOP latch. */
#include "platform/amt22.h"
#include "platform/clock.h"
#include "platform/fdcan_fd_bench.h"
#include "platform/gpio.h"
#include "platform/stm32g4xx_min.h"
#include "protocol/drive_can.h"

volatile uint32_t unit_status_debug[16];
static drive_receiver_t receiver;
static drive_status_t status;
static drive_can_frame_t wire;
static uint32_t motor_rx_ms[2];
static int32_t motor_rpm[2];
static uint8_t motor_temperature[2];
static bool motor_seen[2];

static uint8_t read_unit_id(void) {
    for (unsigned pin=6;pin<=8;++pin) {
        GPIOC->MODER &= ~(3UL<<(pin*2));
        GPIOC->PUPDR = (GPIOC->PUPDR & ~(3UL<<(pin*2))) | (1UL<<(pin*2));
    }
    clock_delay_ms(10);
    return (uint8_t)((~GPIOC->IDR >> 6)&7);
}

int main(void) {
    clock_init(); board_io_init(); amt22_init();
    unit_status_debug[0]=0x474D5301;
    uint8_t id=read_unit_id(); unit_status_debug[2]=id;
    drive_receiver_init(&receiver,id);
    bool central_ok=false;
    if (drive_unit_id_valid(id))
        central_ok=fdcan_init(FDCAN_BUS_CENTRAL,FDCAN_MODE_NORMAL) && fdcan_filter_central_unit(id);
    bool c620_ok=fdcan_init(FDCAN_BUS_C620,FDCAN_MODE_NORMAL);
    unit_status_debug[3]=(central_ok?1U:0U)|(c620_ok?2U:0U);
    uint32_t last_amt=0,last_status=0,last_valid_amt=0;
    bool amt_ok=false;
    for (;;) {
        uint32_t now=clock_millis(); unit_status_debug[1]=now;
        drive_receiver_poll(&receiver,now*1000U);
        fdcan_frame_t frame;
        for (unsigned n=0;central_ok && n<3 && fdcan_receive(FDCAN_BUS_CENTRAL,&frame);++n) {
            ++unit_status_debug[10];
            wire.id=frame.id; wire.length=frame.dlc; wire.extended=frame.extended;
            wire.remote=frame.remote; wire.fd=frame.fd; wire.brs=frame.brs;
            for (unsigned i=0;i<frame.dlc;++i) wire.data[i]=frame.data[i];
            drive_rx_result_t result=drive_receiver_accept(&receiver,&wire,now*1000U);
            if (result==DRIVE_COMMITTED) ++unit_status_debug[11];
            if (result==DRIVE_REJECTED) ++unit_status_debug[12];
        }
        for (unsigned n=0;c620_ok && n<3 && fdcan_receive(FDCAN_BUS_C620,&frame);++n) {
            if (frame.extended || frame.remote || frame.fd || frame.dlc!=8 || frame.id<0x201 || frame.id>0x202) continue;
            unsigned i=frame.id-0x201;
            uint32_t rpm=((uint32_t)frame.data[2]<<8)|frame.data[3];
            motor_rpm[i]=(rpm<32768?(int32_t)rpm:(int32_t)rpm-65536)*1000;
            motor_temperature[i]=frame.data[6]; motor_rx_ms[i]=now; motor_seen[i]=true;
            ++unit_status_debug[7];
        }
        if (now-last_amt>=5) {
            last_amt=now; amt22_sample_t sample;
            amt_ok=amt22_read(&sample) && sample.check_bits_ok;
            unit_status_debug[4]=sample.raw;
            if (amt_ok) { last_valid_amt=now; ++unit_status_debug[5]; }
            else ++unit_status_debug[6];
        }
        if (central_ok && now-last_status>=5) {
            last_status=now;
            bool fresh0=motor_seen[0] && now-motor_rx_ms[0]<20;
            bool fresh1=motor_seen[1] && now-motor_rx_ms[1]<20;
            bool amt_fresh=amt_ok && now-last_valid_amt<20;
            status.sequence=receiver.active.sequence;
            status.unit_time_us=now*1000U;
            /* No calibrated unwrap/kinematic/control integration yet. */
            status.steer_mdeg=status.steer_rpm_milli=status.wheel_rpm_milli=INT32_MIN;
            status.motor1_rpm_milli=fresh0?motor_rpm[0]:INT32_MIN;
            status.motor2_rpm_milli=fresh1?motor_rpm[1]:INT32_MIN;
            status.steer_current=status.drive_current=status.steer_integral=status.drive_integral=INT16_MIN;
            status.bus_voltage_mv=UINT16_MAX;
            status.max_temperature_c=fresh0 && fresh1 ?
                (motor_temperature[0]>motor_temperature[1]?motor_temperature[0]:motor_temperature[1]):255;
            status.planned_scale=status.hard_scale=255;
            status.status_flags=(receiver.active_valid?2U:0U)|(fresh0&&fresh1?4U:0U)|(amt_fresh?8U:0U);
            status.error_flags=(!amt_fresh?1U:0U)|(!fresh0?4U:0U)|(!fresh1?8U:0U)|
                (!receiver.active_valid?16U:0U)|64U|(receiver.estop_latched?128U:0U)|
                (receiver.trajectory_missing?DRIVE_ERROR_TRAJECTORY_MISSING:0U);
            if (drive_encode_status(id,&status,&wire)) {
                frame.id=wire.id; frame.dlc=wire.length; frame.fd=wire.fd; frame.brs=wire.brs;
                frame.extended=false; frame.remote=false;
                for (unsigned i=0;i<wire.length;++i) frame.data[i]=wire.data[i];
                if (fdcan_send(FDCAN_BUS_CENTRAL,&frame)) ++unit_status_debug[8];
                else ++unit_status_debug[9];
            }
            unit_status_debug[13]=FDCAN1->ECR; unit_status_debug[14]=FDCAN2->ECR;
            unit_status_debug[15]=receiver.estop_latched;
        }
        /* Valid ID: count-coded bursts, invalid ID: continuous fast blink. */
        status_led_write(drive_unit_id_valid(id) ? now%2000 < id*200U && now%200<100 : now%200<100);
    }
}
