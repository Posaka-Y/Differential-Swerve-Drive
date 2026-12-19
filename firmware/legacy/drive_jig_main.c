/* Commissioning only: CAN FD v2 readout and jig zero storage.
 * No control loop, no enable/trajectory handler, C620 TX blocked in driver.
 */
#include "platform/amt22.h"
#include "platform/clock.h"
#include "platform/calibration_flash.h"
#include "platform/drive_jig_boot.h"
#include "platform/fdcan_fd_bench.h"
#include "platform/gpio.h"
#include "platform/stm32g4xx_min.h"
#include "config/jig_zero.h"
#include "config/steer_calibration.h"
#include "protocol/drive_v2.h"
#include "sensor_codec.h"
#ifndef DRIVE_BUILD_TAG
#define DRIVE_BUILD_TAG 0U
#endif
volatile uint32_t drive_jig_debug[40] __attribute__((section(".diagnostic")));
static jig_zero_window_t zero_window;
static uint16_t raw_position;
static uint32_t amt_at,amt_good,amt_bad;
static bool amt_valid;
static uint64_t boot_id;
static uint8_t unit_id;
static uint32_t motor_at[2];static int16_t motor_rpm[2],motor_current[2];static uint8_t motor_temp[2];static bool motor_seen[2];
static bool lease,armed,saved,estop,save_failed;
static uint32_t lease_at,armed_at,state_sequence,diag_sequence;
static uint16_t armed_zero;
static int32_t steer_continuous;static uint16_t previous_raw;static bool angle_initialized;
static uint64_t get64(const uint8_t *p){uint64_t v=0;for(unsigned i=0;i<8;++i)v|=(uint64_t)p[i]<<(8*i);return v;}
static void fault(uint32_t code){drive_jig_debug[3]=code;for(;;){}}
void HardFault_Handler(void){fault(0xbadfa017U);}void MemManage_Handler(void){fault(0xbadfa018U);}void BusFault_Handler(void){fault(0xbadfa019U);}void UsageFault_Handler(void){fault(0xbadfa01aU);}
static bool send_frame(uint16_t id,const uint8_t *data,unsigned n){
    fdcan_frame_t f={.id=id,.dlc=(uint8_t)n,.fd=true,.brs=true};for(unsigned i=0;i<n;++i)f.data[i]=data[i];
    bool ok=fdcan_send(FDCAN_BUS_CENTRAL,&f);if(ok)++drive_jig_debug[10];else ++drive_jig_debug[11];return ok;
}
static bool motor_fresh(unsigned i,uint32_t now){return motor_seen[i]&&now-motor_at[i]<20;}
static bool stable_zero(uint32_t now,uint16_t *zero){
    if(!amt_valid||now-amt_at>=20)return false;
    for(unsigned i=0;i<2;++i)if(motor_fresh(i,now)&&(motor_rpm[i]>19||motor_rpm[i]<-19))return false;
    return jig_zero_candidate(&zero_window,now,zero);
}
static void result(uint8_t code){
    uint8_t d[8];calibration_flash_status_t c=calibration_flash_status();
    sensor_put16(d,c.calibrated?c.zero_position_counts:65535);sensor_put16(d+2,amt_valid?raw_position:65535);
    d[4]=(uint8_t)((c.calibrated?1:0)|(c.crc_error?2:0)|(c.page_full?4:0)|(armed?8:0)|(saved?16:0));d[5]=code;sensor_put16(d+6,(uint16_t)c.sequence);send_frame(0x6f0+unit_id,d,8);
}
static void handle(const fdcan_frame_t *f,uint32_t now){
    if(f->extended||f->remote)return;
    if(f->id==0x010){estop=true;return;}
    if(!f->fd||!f->brs||f->dlc!=8)return;
    if(f->id==0x6a0U+unit_id&&f->data[0]=='J'&&f->data[1]=='G'&&f->data[2]=='1'&&f->data[3]==1){lease=true;lease_at=now;return;}
    if(f->id!=0x6b0U+unit_id&&f->id!=0x6c0U+unit_id)return;
    calibration_flash_status_t c=calibration_flash_status();uint16_t candidate=0;
    if(!lease||get64(f->data)!=boot_id||saved||c.crc_error||c.page_full||!stable_zero(now,&candidate)){++drive_jig_debug[15];result(1);return;}
    if(f->id==0x6b0U+unit_id){armed=true;armed_at=now;armed_zero=candidate;result(0);return;}
    int32_t delta=(candidate-armed_zero+4096)%4096;if(delta>=2048)delta-=4096;
    if(!armed||now-armed_at>=500||delta>1||delta<-1){armed=false;++drive_jig_debug[15];result(2);return;}
    armed=false;saved=true; /* consume before Flash operation; no retries this boot */
    bool ok=calibration_flash_save_zero(armed_zero);save_failed=!ok;
    angle_initialized=false;result(ok?0:3);drive_jig_debug[14]=ok?1:2;
}
static void sample_angle(uint32_t now){
    amt22_sample_t sample={0};amt_valid=amt22_read(&sample)&&sample.check_bits_ok;
    jig_zero_push(&zero_window,sample.position,now,amt_valid);
    if(!amt_valid){++amt_bad;angle_initialized=false;return;}
    raw_position=sample.position;amt_at=now;++amt_good;
    calibration_flash_status_t c=calibration_flash_status();
    if(!c.calibrated){angle_initialized=false;return;}
    if(!angle_initialized){int32_t d=(raw_position-c.zero_position_counts+4096)%4096;if(d>=2048)d-=4096;steer_continuous=d;angle_initialized=true;}
    else{int32_t d=(raw_position-previous_raw+4096)%4096;if(d>=2048)d-=4096;steer_continuous+=d;}
    previous_raw=raw_position;
}
static void send_state(uint32_t now){
    calibration_flash_status_t c=calibration_flash_status();bool af=amt_valid&&now-amt_at<20,f0=motor_fresh(0,now),f1=motor_fresh(1,now);
    drive_v2_state_t s={.node_boot=boot_id,.sequence=++state_sequence,.time_us=now*1000U,
        .steer_mdeg=af&&c.calibrated&&angle_initialized?(int32_t)((int64_t)steer_continuous*360000/4096):INT32_MIN,
        .steer_rate_mdeg_s=INT32_MIN,.wheel_rpm_milli=INT32_MIN,
        .motor1_rpm_milli=f0?(int32_t)motor_rpm[0]*1000:INT32_MIN,.motor2_rpm_milli=f1?(int32_t)motor_rpm[1]*1000:INT32_MIN,
        .flags=(af?4:0)|(f0?8:0)|(f1?16:0)|(c.calibrated?32:0)|(estop?64:0),
        .validity=(af&&c.calibrated&&angle_initialized?1:0)|(f0?8:0)|(f1?16:0),
        .errors=(af?0:1)|(c.crc_error?256:0)|(save_failed?128:0)};
    uint8_t d[64];drive_v2_encode_state(&s,d);send_frame(0x2b0+unit_id,d,64);
}
static void send_diagnostics(uint32_t now){
    uint8_t d[64]={0};sensor_put64(d+16,boot_id);sensor_put32(d+24,++diag_sequence);sensor_put32(d+28,now*1000U);
    sensor_put16(d+32,0);sensor_put16(d+34,0); /* guaranteed no issued current */
    sensor_put16(d+36,motor_fresh(0,now)?(uint16_t)motor_current[0]:0x8000);sensor_put16(d+38,motor_fresh(1,now)?(uint16_t)motor_current[1]:0x8000);
    sensor_put16(d+40,0x8000);sensor_put16(d+42,0x8000);sensor_put16(d+44,0xffff);
    d[46]=motor_fresh(0,now)&&motor_fresh(1,now)?(motor_temp[0]>motor_temp[1]?motor_temp[0]:motor_temp[1]):255;d[47]=d[48]=255;
    sensor_put16(d+50,amt_valid&&now-amt_at<65?(uint16_t)((now-amt_at)*1000):65535);
    for(unsigned i=0;i<2;++i)sensor_put16(d+52+i*2,motor_seen[i]&&now-motor_at[i]<65?(uint16_t)((now-motor_at[i])*1000):65535);
    sensor_put16(d+56,65535);sensor_put16(d+58,0);sensor_put32(d+60,3U|(motor_fresh(0,now)?4:0)|(motor_fresh(1,now)?8:0)|(d[46]!=255?128:0)|(amt_valid?1024:0));
    send_frame(0x2d0+unit_id,d,64);
}
int main(void){
    clock_init();board_io_init();amt22_init();drive_jig_debug[0]=0x444a4731;drive_jig_debug[4]=DRIVE_BUILD_TAG;
    drive_jig_debug[5]=drive_v2_selftest()|(jig_zero_selftest()<<8)|(sensor_codec_selftest()<<16);if(drive_jig_debug[5])fault(1);
    calibration_flash_init();boot_id=drive_jig_next_boot();if(!boot_id)fault(2);drive_jig_debug[6]=(uint32_t)boot_id;
    for(unsigned p=6;p<=8;++p){GPIOC->MODER&=~(3U<<(p*2));GPIOC->PUPDR=(GPIOC->PUPDR&~(3U<<(p*2)))|(1U<<(p*2));}
    clock_delay_ms(10);unit_id=(uint8_t)((~GPIOC->IDR>>6)&7);drive_jig_debug[2]=unit_id;
    if(unit_id<1||unit_id>3)fault(3);
    if(!fdcan_init(FDCAN_BUS_CENTRAL,FDCAN_MODE_NORMAL)||!fdcan_init(FDCAN_BUS_C620,FDCAN_MODE_NORMAL))fault(4);
    uint32_t last_sample=0,last_state=0,last_diag=0,last_info=0;uint8_t old_tec=0;bool emit_boot=false;
    for(;;){
        uint32_t now=clock_millis();drive_jig_debug[1]=now;
        uint8_t tec=(uint8_t)FDCAN1->ECR;if(tec>old_tec){lease=false;armed=false;FDCAN1->TXBCR=7;}old_tec=tec;
        if(lease&&now-lease_at>=500){lease=false;armed=false;FDCAN1->TXBCR=7;}
        if(armed&&now-armed_at>=500)armed=false;
        fdcan_frame_t f;
        for(unsigned n=0;n<3&&fdcan_receive(FDCAN_BUS_CENTRAL,&f);++n){++drive_jig_debug[9];handle(&f,now);}
        for(unsigned n=0;n<3&&fdcan_receive(FDCAN_BUS_C620,&f);++n){
            if(f.extended||f.remote||f.fd||f.dlc!=8||f.id<0x201||f.id>0x202)continue;
            unsigned i=f.id-0x201;motor_rpm[i]=(int16_t)((uint16_t)f.data[2]<<8|f.data[3]);motor_current[i]=(int16_t)((uint16_t)f.data[4]<<8|f.data[5]);motor_temp[i]=f.data[6];motor_at[i]=now;motor_seen[i]=true;++drive_jig_debug[12];
        }
        if(now-last_sample>=5){last_sample=now;sample_angle(now);}
        if(lease&&now-last_state>=5){last_state=now;send_state(now);}
        if(lease&&now-last_diag>=50){last_diag=now;send_diagnostics(now);}
        if(lease&&now-last_info>=100){last_info=now;uint8_t d[8];
            if(emit_boot){sensor_put64(d,boot_id);send_frame(0x6e0+unit_id,d,8);}
            else{sensor_put32(d,DRIVE_BUILD_TAG);sensor_put16(d+4,amt_valid?raw_position:65535);d[6]=unit_id;uint16_t z;
                d[7]=(stable_zero(now,&z)?1:0)|(calibration_flash_status().calibrated?2:0);send_frame(0x6d0+unit_id,d,8);}
            emit_boot=!emit_boot;
        }
        calibration_flash_status_t c=calibration_flash_status();drive_jig_debug[7]=raw_position;drive_jig_debug[8]=amt_good;drive_jig_debug[13]=amt_bad;drive_jig_debug[16]=c.calibrated?c.zero_position_counts:65535;drive_jig_debug[17]=c.sequence;drive_jig_debug[18]=FDCAN1->ECR;drive_jig_debug[19]=FDCAN2->TXBRP;drive_jig_debug[20]=lease;drive_jig_debug[21]=c.crc_error;drive_jig_debug[22]=c.page_full;
        status_led_write(now%2000<unit_id*200U&&now%200<100);
    }
}
