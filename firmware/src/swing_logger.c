#include "swing_logger.h"
_Static_assert(sizeof(SwingControl)==64, "control ABI");
_Static_assert(sizeof(SwingRecord)==64, "record ABI");
volatile SwingControl swing_control __attribute__((section(".swing_control")));
volatile SwingRecord swing_records[SWING_CAPACITY];
static uint16_t previous[3];
static int64_t cumulative[3];
static uint64_t encoder_time, next_sample;
static uint32_t period, limit, last_command;
static unsigned initialized;
void swing_init(uint32_t tag){
    swing_control.magic=0x31475753U; /* SWG1 */
    swing_control.version=1;swing_control.capacity=SWING_CAPACITY;
    swing_control.period_us=20000;swing_control.limit=SWING_CAPACITY;
    swing_control.build_tag=tag;swing_control.record_bytes=sizeof(SwingRecord);
}
void swing_wheels(uint64_t sample_us,const uint16_t raw[3]){
    for(unsigned i=0;i<3;++i){
        if(initialized)cumulative[i]+=(int16_t)(uint16_t)(raw[i]-previous[i]);
        previous[i]=raw[i];
    }
    initialized=1;encoder_time=sample_us;
}
void swing_poll(uint64_t now,uint64_t imu_us,uint32_t seq,const int16_t imu[7],uint32_t faults){
    uint32_t cmd=swing_control.command;
    if(cmd!=last_command){
        last_command=cmd;
        if(!cmd)return;
        if(cmd==2){if(swing_control.state==1)swing_control.state=2;return;}
        if(cmd!=1 || swing_control.state==1){return;}
        period=swing_control.period_us;limit=swing_control.limit;
        if(period<20000 || period>1000000 || !limit || limit>SWING_CAPACITY){swing_control.state=3;return;}
        swing_control.count=0;swing_control.missed=0;
        next_sample=now+period;swing_control.state=1;
    }
    if(swing_control.state!=1 || now<next_sample)return;
    uint32_t skipped=(uint32_t)((now-next_sample)/period);
    swing_control.missed+=skipped;next_sample+=(uint64_t)(skipped+1)*period;
    volatile SwingRecord *r=&swing_records[swing_control.count];
    r->encoder_us=encoder_time;r->imu_us=imu_us;
    for(unsigned i=0;i<3;++i)r->counts[i]=cumulative[i];
    for(unsigned i=0;i<7;++i)r->imu[i]=imu[i];
    r->flags=(imu_us && now-imu_us<=40000?1U:0U)|(faults?2U:0U);
    r->imu_sequence=seq;r->reserved=0;
    __asm volatile("dmb" ::: "memory");
    ++swing_control.count;
    if(swing_control.count>=limit)swing_control.state=2;
}
