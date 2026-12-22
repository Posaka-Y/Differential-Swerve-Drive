/* Bench-validated shared unit controller on the custom carrier and FD link. */
#include "platform/amt22.h"
#include "platform/clock.h"
#include "platform/calibration_flash.h"
#include "platform/drive_jig_boot.h"
#include "platform/fdcan_fd_bench.h"
#include "platform/gpio.h"
#include "platform/stm32g4xx_min.h"
#include "control/drive_closed.h"
#include "control/can_fault_policy.h"
#include "protocol/drive_v2.h"
#include "protocol/drive_ident.h"
#include "sensor_codec.h"
#ifndef DRIVE_BUILD_TAG
#define DRIVE_BUILD_TAG 0U
#endif
volatile uint32_t drive_closed_debug[40] __attribute__((section(".diagnostic")));
static drive_closed_t jog;
static uint64_t boot;
static uint8_t uid;
static uint16_t raw, previous_raw;
static int32_t angle;
static bool angle_seen, amt_ok, lease, estop, bus_fault;
static uint32_t amt_at, lease_at, host_sequence, state_sequence, diag_sequence;
static int16_t rpm[2], current[2], issued[2];
static uint8_t temp[2];
static uint16_t rotor[2];
static uint32_t ident_sequence;
static uint32_t motor_at[2];
static bool motor_seen[2];
static uint16_t last_period_us=65535;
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
    drive_closed_stop(&jog,reason);issued[0]=issued[1]=0;
    FDCAN2->TXBCR=7; /* cancel queued nonzero frames before zeros */
}
static void fault(uint32_t n) {
    drive_closed_debug[3]=n;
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
    if(f->id==0x620U+uid&&f->dlc==32){
        uint32_t seq=get32(f->data+12);drive_jog_inputs_t in=inputs(now);
        bool ok=get64(f->data)==boot&&get32(f->data+8)==jog.sequence&&
            get64(f->data+24)==0&&(seq==host_sequence||seq==jog.last_update_sequence)&&
            drive_closed_retarget(&jog,now,seq,(int32_t)get32(f->data+16),
                (int32_t)get32(f->data+20),&in);
        uint8_t reply[20]={0};sensor_put64(reply,boot);sensor_put32(reply+8,jog.sequence);
        sensor_put32(reply+12,seq);reply[16]=ok?1:0;(void)send(0x630+uid,reply,20);return;
    }
    if(f->id==0x650U+uid&&f->dlc==16){
        bool ok=get64(f->data)==boot&&get32(f->data+8)==host_sequence&&inputs(now).link&&
            !f->data[13]&&!f->data[14]&&!f->data[15]&&drive_closed_configure(&jog,f->data[12]);
        uint8_t reply[16]={0};sensor_put64(reply,boot);reply[8]=jog.profile;reply[9]=ok?1:0;
        (void)send(0x640+uid,reply,16);return;
    }
    if(f->id==0x6a0U+uid&&f->dlc==8&&f->data[0]=='J'&&f->data[1]=='G'&&f->data[2]=='1'&&f->data[3]==1){
        uint32_t seq=get32(f->data+4);
        if(seq>host_sequence){host_sequence=seq;lease_at=now;lease=true;}
    }
    if(f->id==0x660U+uid&&f->dlc==32){
        uint32_t seq=get32(f->data+8);drive_jog_inputs_t in=inputs(now);
        if(get64(f->data)==boot&&seq==host_sequence&&get64(f->data+24)==0&&
           drive_closed_start(&jog,now,seq,(int32_t)get32(f->data+12),
               (int32_t)get32(f->data+16),get32(f->data+20),&in))
            ++drive_closed_debug[14];
        else ++drive_closed_debug[15];
    }
}
static void sample(uint32_t now){
    amt22_sample_t s={0};amt_ok=amt22_read(&s)&&s.check_bits_ok;
    if(!amt_ok){++drive_closed_debug[13];return;}
    raw=s.position;amt_at=now;++drive_closed_debug[8];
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
            .steer_rate_mdeg_s=fresh(0,now)&&fresh(1,now)?(int32_t)(((float)rpm[0]+rpm[1])*.5f/19.0f*(8.0f/11.0f)*6000.0f):INT32_MIN,
            .wheel_rpm_milli=fresh(0,now)&&fresh(1,now)?(int32_t)(((float)rpm[0]-rpm[1])*.5f/19.0f*(32.0f/11.0f)*1000.0f):INT32_MIN,
            .motor1_rpm_milli=fresh(0,now)?(int32_t)rpm[0]*1000:INT32_MIN,
            .motor2_rpm_milli=fresh(1,now)?(int32_t)rpm[1]*1000:INT32_MIN,
            .flags=(jog.active?1:0)|(amt_ok?4:0)|(fresh(0,now)?8:0)|(fresh(1,now)?16:0)|(calibration_flash_status().calibrated?32:0)|(estop?64:0),
            .validity=(fresh(0,now)&&fresh(1,now)?6:0)|(amt_ok&&angle_seen?1:0)|(fresh(0,now)?8:0)|(fresh(1,now)?16:0),
            .errors=(!amt_ok?1:0)|(!in.bus_ok?2048:0)};
        uint8_t d[64];drive_v2_encode_state(&s,d);if(!send(0x2b0+uid,d,64))abort_output(JOG_BUS);
    }else{
        uint8_t d[64]={0};sensor_put64(d+16,boot);sensor_put32(d+24,++diag_sequence);sensor_put32(d+28,now*1000U);
        sensor_put16(d+32,(int16_t)(((int32_t)issued[0]+issued[1])/2));sensor_put16(d+34,(int16_t)(((int32_t)issued[0]-issued[1])/2));
        for(unsigned i=0;i<2;++i)sensor_put16(d+36+2*i,fresh(i,now)?(uint16_t)current[i]:0x8000);
        sensor_put16(d+40,(int16_t)jog.output.steer_mode_integral);sensor_put16(d+42,(int16_t)jog.output.drive_mode_integral);sensor_put16(d+44,65535);
        d[46]=fresh(0,now)&&fresh(1,now)?(temp[0]>temp[1]?temp[0]:temp[1]):255;d[47]=d[48]=255;
        sensor_put16(d+50,amt_ok&&now-amt_at<65?(uint16_t)((now-amt_at)*1000):65535);
        for(unsigned i=0;i<2;++i)sensor_put16(d+52+i*2,fresh(i,now)?(uint16_t)((now-motor_at[i])*1000):65535);
        sensor_put16(d+56,last_period_us);sensor_put32(d+60,3U|48U|(fresh(0,now)?4:0)|(fresh(1,now)?8:0)|(d[46]!=255?128:0)|(amt_ok?1024:0)|(last_period_us!=65535?8192:0));
        if(!send(0x2d0+uid,d,64))abort_output(JOG_BUS);
        uint8_t j[16]={0};sensor_put64(j,boot);sensor_put32(j+8,jog.sequence);j[12]=jog.reason;j[13]=jog.used;j[14]=3;j[15]=jog.active;
        if(!send(0x690+uid,j,16))abort_output(JOG_BUS);
    }
}
static void identification(uint32_t now){
    bool f0=fresh(0,now),f1=fresh(1,now),af=amt_ok&&now-amt_at<10;
    bool calibrated=calibration_flash_status().calibrated;
    drive_ident_t s={.boot=boot,.sequence=++ident_sequence,.time_us=now*1000U,
        .steer_ref=jog.active?(int32_t)(jog.steer_reference_deg*1000):INT32_MIN,
        .steer_rate_ff=jog.active?(int32_t)(jog.controller.target.steer_rate_ff_rpm*6000):INT32_MIN,
        .steer_accel_ff=jog.active?(int32_t)(jog.controller.target.steer_accel_ff_rpm_per_s*6000):INT32_MIN,
        .wheel_ref=jog.active?(int32_t)(jog.controller.target.target_wheel_rpm*1000):INT32_MIN,
        .steer_actual=af&&calibrated&&angle_seen?(int32_t)((int64_t)angle*360000/4096):INT32_MIN,
        .rpm1=f0?rpm[0]:INT16_MIN,.rpm2=f1?rpm[1]:INT16_MIN,
        .cmd1=issued[0],.cmd2=issued[1],.feedback1=f0?current[0]:INT16_MIN,.feedback2=f1?current[1]:INT16_MIN,
        .rotor1=f0&&rotor[0]<=8191?rotor[0]:65535,.rotor2=f1&&rotor[1]<=8191?rotor[1]:65535,
        .amt=af?raw:65535,.temperature1=f0?temp[0]:255,.temperature2=f1?temp[1]:255,
        .period_ms=last_period_us!=65535?(uint8_t)(last_period_us/1000):255,
        .flags=(jog.active?1:0)|(af?2:0)|(f0?4:0)|(f1?8:0)|(calibrated?16:0)|(jog.active?32:0)|(angle_seen?64:0),
        .age1_ms=motor_seen[0]&&now-motor_at[0]<255?(uint8_t)(now-motor_at[0]):255,
        .age2_ms=motor_seen[1]&&now-motor_at[1]<255?(uint8_t)(now-motor_at[1]):255,
        .wheel_accel_ref=jog.active?(int32_t)(jog.wheel_accel_reference*1000):INT32_MIN};
    uint8_t d[64];drive_ident_encode(&s,d);
    if(!send(0x2f0+uid,d,64))++drive_closed_debug[26]; /* optional log; sequence exposes gaps */
}
int main(void){
    clock_init();board_io_init();amt22_init();drive_closed_init(&jog);drive_closed_debug[0]=0x44434c31;drive_closed_debug[4]=DRIVE_BUILD_TAG;
    drive_closed_debug[5]=drive_closed_selftest()|(drive_v2_selftest()<<8)|(sensor_codec_selftest()<<16)|(drive_ident_selftest()<<24);
    if(drive_closed_debug[5])fault(1);
    calibration_flash_init();boot=drive_jig_next_boot();if(!boot)fault(2);drive_closed_debug[6]=(uint32_t)boot;
    for(unsigned p=6;p<=8;++p){GPIOC->MODER&=~(3U<<(p*2));GPIOC->PUPDR=(GPIOC->PUPDR&~(3U<<(p*2)))|(1U<<(p*2));}
    clock_delay_ms(10);uid=(uint8_t)((~GPIOC->IDR>>6)&7);drive_closed_debug[2]=uid;
    if(uid<1||uid>3)fault(3);
    if(!fdcan_init(FDCAN_BUS_CENTRAL,FDCAN_MODE_NORMAL)||!fdcan_init(FDCAN_BUS_C620,FDCAN_MODE_NORMAL))fault(4);
    if(!watchdog_start())fault(5);
    uint32_t tick=clock_millis(),state_at=0,diag_at=0,info_at=0,info_attempt_at=0,last_tick=tick,ident_at=UINT32_MAX;
    can_fault_policy_t bus[2]={0};bool emit_boot=false;
    for(;;){
        uint32_t now=clock_millis();drive_closed_debug[1]=now;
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
            drive_closed_debug[28+i]=bus[i].transient_tec_events;
        }
        if(bus_fault&&jog.active)abort_output(JOG_BUS);
        if(lease&&now-lease_at>=JOG_LEASE_MS){lease=false;if(jog.active)abort_output(JOG_LINK);}
        fdcan_frame_t f;
        for(unsigned n=0;n<3&&fdcan_receive(FDCAN_BUS_CENTRAL,&f);++n)receive(&f,now);
        for(unsigned n=0;n<3&&fdcan_receive(FDCAN_BUS_C620,&f);++n){
            if(f.extended||f.remote||f.fd||f.dlc!=8||f.id<0x201||f.id>0x202)continue;
            unsigned i=f.id-0x201;rotor[i]=(uint16_t)f.data[0]<<8|f.data[1];rpm[i]=(int16_t)((uint16_t)f.data[2]<<8|f.data[3]);current[i]=(int16_t)((uint16_t)f.data[4]<<8|f.data[5]);temp[i]=f.data[6];motor_at[i]=now;motor_seen[i]=true;++drive_closed_debug[12];
        }
        if(now!=tick){
            uint32_t period=now-tick;tick=now;
            if(period>drive_closed_debug[25])drive_closed_debug[25]=period;
            sample(now);now=clock_millis();drive_jog_inputs_t in=inputs(now);
            bool was=jog.active;drive_closed_step(&jog,now,period,&in,&issued[0],&issued[1]);
            last_period_us=jog.active?(uint16_t)(period*1000):65535;
            if(was&&!jog.active)FDCAN2->TXBCR=7;
            /* Zeros also sent while idle; never transmit other motors' demand. */
            fdcan_frame_t out={.id=0x200,.dlc=8};
            for(unsigned i=0;i<2;++i){out.data[2*i]=(uint16_t)issued[i]>>8;out.data[2*i+1]=(uint8_t)issued[i];}
            if(!fdcan_send(FDCAN_BUS_C620,&out))abort_output(JOG_BUS);
        }
        if(lease&&now-state_at>=5){state_at=now;telemetry(now,false);}
        if(lease&&now%5==2&&now!=ident_at){ident_at=now;identification(now);}
        if(lease&&now-diag_at>=20){diag_at=now;telemetry(now,true);}
        if(lease&&now-info_at>=100&&now-info_attempt_at>=1){
            info_attempt_at=now;uint8_t d[8];bool accepted;
            if(emit_boot){sensor_put64(d,boot);accepted=send(0x6e0+uid,d,8);}
            else{sensor_put32(d,DRIVE_BUILD_TAG);sensor_put16(d+4,raw);d[6]=uid;d[7]=calibration_flash_status().calibrated?2:0;accepted=send(0x6d0+uid,d,8);}
            /* A full three-entry TX FIFO can coincide with STATE/IDENT/DIAG.
             * Retry metadata next tick; do not discard it for another100ms. */
            if(accepted){info_at=now;emit_boot=!emit_boot;}
        }
        drive_closed_debug[7]=raw;drive_closed_debug[16]=calibration_flash_status().zero_position_counts;
        drive_closed_debug[17]=calibration_flash_status().sequence;drive_closed_debug[18]=FDCAN1->ECR;drive_closed_debug[19]=FDCAN2->ECR;
        drive_closed_debug[20]=jog.reason;drive_closed_debug[21]=jog.used;drive_closed_debug[22]=jog.active;
        drive_closed_debug[23]=(uint16_t)issued[0];drive_closed_debug[24]=(uint16_t)issued[1];
        status_led_write(jog.active||now%1000<100);
    }
}
