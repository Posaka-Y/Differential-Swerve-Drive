/* Finite, one-shot commissioning pulses. Not a production RUN endpoint. */
#include "platform/amt22.h"
#include "platform/clock.h"
#include "platform/calibration_flash.h"
#include "platform/drive_jig_boot.h"
#include "platform/fdcan_fd_bench.h"
#include "platform/gpio.h"
#include "platform/stm32g4xx_min.h"
#include "control/drive_jog.h"
#include "control/can_fault_policy.h"
#include "protocol/drive_v2.h"
#include "sensor_codec.h"
#ifndef DRIVE_BUILD_TAG
#define DRIVE_BUILD_TAG 0U
#endif
volatile uint32_t drive_jog_debug[40] __attribute__((section(".diagnostic")));
static drive_jog_t jog;
static uint64_t boot;
static uint8_t uid;
static uint16_t raw, previous_raw;
static int32_t angle;
static bool angle_seen, amt_ok, lease, estop, bus_fault;
static uint32_t amt_at, lease_at, host_sequence, state_sequence, diag_sequence;
static int16_t rpm[2], current[2], issued[2];
static uint8_t temp[2];
static uint32_t motor_at[2];
static bool motor_seen[2];
/* ST CMSIS stm32g474xx.h / LL IWDG: KR, PR, RLR, SR, WINR. */
static volatile uint32_t *const watchdog=(volatile uint32_t *)0x40003000U;
static bool watchdog_start(void) {
    watchdog[0]=0xcccc; watchdog[0]=0x5555;
    watchdog[1]=0; watchdog[2]=799; /* ~100ms at nominal LSI32kHz; not calibrated */
    uint32_t at=clock_millis();
    while(watchdog[3]) if(clock_millis()-at>=20)return false;
    watchdog[0]=0xaaaa; return true;
}
static void abort_output(uint8_t reason) {
    drive_jog_stop(&jog,reason);issued[0]=issued[1]=0;
    FDCAN2->TXBCR=7; /* cancel queued nonzero frames before zeros */
}
static void fault(uint32_t n) {
    drive_jog_debug[3]=n;
    /* No watchdog reload: reset into output-disabled boot. */
    for(;;){}
}
void HardFault_Handler(void){fault(0xbadfa017);}
void MemManage_Handler(void){fault(0xbadfa018);}
void BusFault_Handler(void){fault(0xbadfa019);}
void UsageFault_Handler(void){fault(0xbadfa01a);}
static uint64_t get64(const uint8_t *p){uint64_t v=0;for(unsigned i=0;i<8;++i)v|=(uint64_t)p[i]<<(8*i);return v;}
static uint32_t get32(const uint8_t *p){return (uint32_t)p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24;}
static bool fresh(unsigned i,uint32_t now){return motor_seen[i]&&now-motor_at[i]<20;}
static drive_jog_inputs_t inputs(uint32_t now) {
    calibration_flash_status_t c=calibration_flash_status();
    return (drive_jog_inputs_t){
        .link=lease&&now-lease_at<JOG_LEASE_MS&&!estop,
        .sensors=amt_ok&&now-amt_at<10&&angle_seen&&c.calibrated&&!c.crc_error&&fresh(0,now)&&fresh(1,now)&&temp[0]<60&&temp[1]<60,
        .bus_ok=!bus_fault&&!(FDCAN1->PSR&0x80)&&!(FDCAN2->PSR&0x80),
        .rpm1=rpm[0],.rpm2=rpm[1],.angle_counts=angle};
}
static bool send(uint16_t id,const uint8_t *d,unsigned n) {
    fdcan_frame_t f={.id=id,.dlc=(uint8_t)n,.fd=true,.brs=true};
    for(unsigned i=0;i<n;++i)f.data[i]=d[i];
    return fdcan_send(FDCAN_BUS_CENTRAL,&f);
}
static void receive(const fdcan_frame_t *f,uint32_t now) {
    if(f->extended||f->remote)return;
    if(f->id==0x010||f->id==0x680U+uid){estop=true;abort_output(JOG_STOP);return;}
    if(!f->fd||!f->brs)return;
    if(f->id==0x6a0U+uid&&f->dlc==8&&f->data[0]=='J'&&f->data[1]=='G'&&f->data[2]=='1'&&f->data[3]==1){
        uint32_t seq=get32(f->data+4);
        if(seq>host_sequence){host_sequence=seq;lease_at=now;lease=true;}
    }
    if(f->id==0x670U+uid&&f->dlc==16){
        uint32_t seq=get32(f->data+8);
        int16_t demand=(int16_t)((uint16_t)f->data[12]|(uint16_t)f->data[13]<<8);
        drive_jog_inputs_t in=inputs(now);
        if(get64(f->data)==boot&&seq==host_sequence&&
           drive_jog_start(&jog,now,seq,f->data[14],demand,(uint32_t)f->data[15]*10,&in))
            ++drive_jog_debug[14];
        else ++drive_jog_debug[15];
    }
}
static void sample(uint32_t now){
    amt22_sample_t s={0};amt_ok=amt22_read(&s)&&s.check_bits_ok;
    if(!amt_ok){++drive_jog_debug[13];return;}
    raw=s.position;amt_at=now;++drive_jog_debug[8];
    calibration_flash_status_t c=calibration_flash_status();
    if(!c.calibrated)return;
    int32_t d=(raw-(angle_seen?previous_raw:c.zero_position_counts)+4096)%4096;
    if(d>=2048)d-=4096;
    if(angle_seen)angle+=d;else angle=d;
    previous_raw=raw;angle_seen=true;
}
static void telemetry(uint32_t now,bool diagnostic){
    drive_jog_inputs_t in=inputs(now);
    if(!diagnostic){
        drive_v2_state_t s={.node_boot=boot,.sequence=++state_sequence,.time_us=now*1000U,
            .steer_mdeg=amt_ok&&angle_seen?(int32_t)((int64_t)angle*360000/4096):INT32_MIN,
            .steer_rate_mdeg_s=INT32_MIN,.wheel_rpm_milli=INT32_MIN,
            .motor1_rpm_milli=fresh(0,now)?(int32_t)rpm[0]*1000:INT32_MIN,
            .motor2_rpm_milli=fresh(1,now)?(int32_t)rpm[1]*1000:INT32_MIN,
            .flags=(jog.active?1:0)|(amt_ok?4:0)|(fresh(0,now)?8:0)|(fresh(1,now)?16:0)|(calibration_flash_status().calibrated?32:0)|(estop?64:0),
            .validity=(amt_ok&&angle_seen?1:0)|(fresh(0,now)?8:0)|(fresh(1,now)?16:0),
            .errors=(!amt_ok?1:0)|(!in.bus_ok?2048:0)};
        uint8_t d[64];drive_v2_encode_state(&s,d);if(!send(0x2b0+uid,d,64))abort_output(JOG_BUS);
    }else{
        uint8_t d[64]={0};sensor_put64(d+16,boot);sensor_put32(d+24,++diag_sequence);sensor_put32(d+28,now*1000U);
        sensor_put16(d+32,jog.mode==2?issued[0]:0);sensor_put16(d+34,jog.mode==1?issued[0]:0);
        for(unsigned i=0;i<2;++i)sensor_put16(d+36+2*i,fresh(i,now)?(uint16_t)current[i]:0x8000);
        sensor_put16(d+40,0x8000);sensor_put16(d+42,0x8000);sensor_put16(d+44,65535);
        d[46]=fresh(0,now)&&fresh(1,now)?(temp[0]>temp[1]?temp[0]:temp[1]):255;d[47]=d[48]=255;
        sensor_put16(d+50,amt_ok&&now-amt_at<65?(uint16_t)((now-amt_at)*1000):65535);
        for(unsigned i=0;i<2;++i)sensor_put16(d+52+i*2,fresh(i,now)?(uint16_t)((now-motor_at[i])*1000):65535);
        sensor_put16(d+56,1000);sensor_put32(d+60,3U|(fresh(0,now)?4:0)|(fresh(1,now)?8:0)|(d[46]!=255?128:0)|(amt_ok?1024:0)|8192);
        if(!send(0x2d0+uid,d,64))abort_output(JOG_BUS);
        uint8_t j[16]={0};sensor_put64(j,boot);sensor_put32(j+8,jog.sequence);j[12]=jog.reason;j[13]=jog.used;j[14]=jog.mode;j[15]=jog.active;
        if(!send(0x690+uid,j,16))abort_output(JOG_BUS);
    }
}
int main(void){
    clock_init();board_io_init();amt22_init();drive_jog_debug[0]=0x444a4f31;drive_jog_debug[4]=DRIVE_BUILD_TAG;
    drive_jog_debug[5]=drive_jog_selftest()|(drive_v2_selftest()<<8)|(sensor_codec_selftest()<<16);
    if(drive_jog_debug[5])fault(1);
    calibration_flash_init();boot=drive_jig_next_boot();if(!boot)fault(2);drive_jog_debug[6]=(uint32_t)boot;
    for(unsigned p=6;p<=8;++p){GPIOC->MODER&=~(3U<<(p*2));GPIOC->PUPDR=(GPIOC->PUPDR&~(3U<<(p*2)))|(1U<<(p*2));}
    clock_delay_ms(10);uid=(uint8_t)((~GPIOC->IDR>>6)&7);drive_jog_debug[2]=uid;
    if(uid<1||uid>3)fault(3);
    if(!fdcan_init(FDCAN_BUS_CENTRAL,FDCAN_MODE_NORMAL)||!fdcan_init(FDCAN_BUS_C620,FDCAN_MODE_NORMAL))fault(4);
    if(!watchdog_start())fault(5);
    uint32_t tick=clock_millis(),state_at=0,diag_at=0,info_at=0,last_tick=tick;
    can_fault_policy_t bus[2]={0};bool emit_boot=false;
    for(;;){
        uint32_t now=clock_millis();drive_jog_debug[1]=now;
        /* Feed only as the SysTick clock advances; a stuck clock must reset. */
        if(now!=last_tick){watchdog[0]=0xaaaa;last_tick=now;}
        bus_fault=false;
        for(unsigned i=0;i<2;++i){
            fdcan_registers_t *r=i?FDCAN2:FDCAN1;
            const uint32_t psr=r->PSR;
            const bool lost=(r->IR&(1U<<3))!=0;
            bus_fault |= can_fault_step(&bus[i],&can_fault_defaults,now,(uint8_t)r->ECR,
                              (psr&(1U<<5))!=0,(psr&(1U<<7))!=0,false)||lost;
            if(lost)r->IR=1U<<3;
            drive_jog_debug[28+i]=bus[i].transient_tec_events;
        }
        if(bus_fault&&jog.active)abort_output(JOG_BUS);
        if(lease&&now-lease_at>=JOG_LEASE_MS){lease=false;if(jog.active)abort_output(JOG_LINK);}
        fdcan_frame_t f;
        for(unsigned n=0;n<3&&fdcan_receive(FDCAN_BUS_CENTRAL,&f);++n)receive(&f,now);
        for(unsigned n=0;n<3&&fdcan_receive(FDCAN_BUS_C620,&f);++n){
            if(f.extended||f.remote||f.fd||f.dlc!=8||f.id<0x201||f.id>0x202)continue;
            unsigned i=f.id-0x201;rpm[i]=(int16_t)((uint16_t)f.data[2]<<8|f.data[3]);current[i]=(int16_t)((uint16_t)f.data[4]<<8|f.data[5]);temp[i]=f.data[6];motor_at[i]=now;motor_seen[i]=true;++drive_jog_debug[12];
        }
        if(now!=tick){
            if(now-tick>5&&jog.active)abort_output(JOG_TIMING);
            tick=now;
            sample(now);now=clock_millis();drive_jog_inputs_t in=inputs(now);
            bool was=jog.active;drive_jog_step(&jog,now,&in,&issued[0],&issued[1]);
            if(was&&!jog.active)FDCAN2->TXBCR=7;
            /* Zeros also sent while idle; never transmit other motors' demand. */
            fdcan_frame_t out={.id=0x200,.dlc=8};
            for(unsigned i=0;i<2;++i){out.data[2*i]=(uint16_t)issued[i]>>8;out.data[2*i+1]=(uint8_t)issued[i];}
            if(!fdcan_send(FDCAN_BUS_C620,&out))abort_output(JOG_BUS);
        }
        if(lease&&now-state_at>=5){state_at=now;telemetry(now,false);}
        if(lease&&now-diag_at>=20){diag_at=now;telemetry(now,true);}
        if(lease&&now-info_at>=100){
            info_at=now;uint8_t d[8];
            if(emit_boot){sensor_put64(d,boot);send(0x6e0+uid,d,8);}
            else{sensor_put32(d,DRIVE_BUILD_TAG);sensor_put16(d+4,raw);d[6]=uid;d[7]=calibration_flash_status().calibrated?2:0;send(0x6d0+uid,d,8);}
            emit_boot=!emit_boot;
        }
        drive_jog_debug[7]=raw;drive_jog_debug[16]=calibration_flash_status().zero_position_counts;
        drive_jog_debug[17]=calibration_flash_status().sequence;drive_jog_debug[18]=FDCAN1->ECR;drive_jog_debug[19]=FDCAN2->ECR;
        drive_jog_debug[20]=jog.reason;drive_jog_debug[21]=jog.used;drive_jog_debug[22]=jog.active;
        drive_jog_debug[23]=(uint16_t)issued[0];drive_jog_debug[24]=(uint16_t)issued[1];
        status_led_write(jog.active||now%1000<100);
    }
}
