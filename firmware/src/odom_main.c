#if defined(WAVE_WORKER) || defined(APP_UPDATE_WAVE)
#include "platform/update_wave.h"
#endif
#include "odometry.h"
#include "odom_quality.h"
#include "odom_gyro.h"
#include "sensor_codec.h"
#include "platform/odom_f405.h"
#include <math.h>
#ifdef ODOM_RELOCATED
#include "platform/odom_update.h"
__attribute__((used,section(".update_marker"))) const uint8_t odom_marker[16] = UPDATE_MARKER;
static odom_packet_t packet;
#endif
#ifdef ODOM_SWING_LOGGER
#include "swing_logger.h"
#endif
#ifndef ODOM_BUILD_TAG
#define ODOM_BUILD_TAG 0U
#endif
#define R(a) (*(volatile uint32_t *)(a))
#define ODOM_CONFIG_REVISION 6U
#define IMU_POLL_US 200U
#define IMU_WINDOW_US 20000U
#define IMU_MIN_SAMPLES 15U /* of ~20 at ODR 1kHz: thinner windows skip bias/quality */
#define GYRO_RAD_PER_LSB ((2000.0f/32768.0f)*(3.14159265358979323846f/180))
typedef struct{uint8_t block[68];unsigned length,index;uint32_t seq;uint64_t started;uint16_t id;} Stream;
static Stream streams[7];static Odometry pose;static OdomGyro fusion;
static int64_t raw_counts[3];static uint64_t last_encoder;
static uint32_t dropped,quality=2,imu_seq,stationary;
static float gyro_bias,residual;
static unsigned bias_valid;
static OdomQuality quality_state;
static uint64_t boot_id,last_imu;
static int16_t imu[7];
static uint64_t loop_now; /* this loop pass's clock: queue time for the send deadline */
static int32_t imu_sum[7];static uint32_t imu_count;static uint64_t imu_window_start,imu_time_sum;
static void publish(unsigned slot,uint8_t kind,unsigned n,uint64_t now,const uint8_t *p){
    Stream *s=&streams[slot];if(s->length)++dropped;
    /* now = capture time in the header; the 20ms send deadline starts at queueing. */
    s->seq++;s->length=sensor_block(s->block,kind,n,boot_id,s->seq,now,ODOM_CONFIG_REVISION,p);s->index=0;s->started=loop_now;
}
static void pose_payload(uint8_t *p){
    const Odometry *s=&fusion.pose;unsigned valid=fusion.ready&&!s->faults&&!pose.faults;
    float values[6]={s->x_mm*10,s->y_mm*10,s->yaw_rad*57295.779513f,s->vx_mm_s,s->vy_mm_s,s->yaw_rate*57295.779513f};
    for(unsigned i=0;i<6;++i)sensor_put32(p+i*4,!valid?(uint32_t)INT32_MIN:(uint32_t)(int32_t)lroundf(values[i]));
    sensor_put32(p+24,1U|8U|(fusion.ready?2U|4U:0)); /* nominal geometry stays degraded */
    sensor_put32(p+28,valid?63:0);
}
int main(void){
    odom_hw_init();odom_diag[4]=ODOM_BUILD_TAG;
#ifdef ODOM_SWING_LOGGER
    swing_init(ODOM_BUILD_TAG);
#endif
    odom_diag[5]=odom_selftest()|(odom_quality_selftest()<<8)|(sensor_codec_selftest()<<16)|(odom_gyro_selftest()<<24);
    if(odom_diag[5]){odom_diag[3]=0x53454c46;for(;;){}}
    boot_id=odom_hw_boot();odom_diag[11]=(uint32_t)boot_id;
    int imu_configured=odom_hw_imu_init();odom_diag[13]=(uint32_t)imu_configured;
    odom_init(&pose);odom_quality_init(&quality_state);odom_gyro_init(&fusion);uint16_t previous[3];odom_hw_counts(previous);
    odom_diag[40]=ODOM_CONFIG_REVISION;odom_diag[41]=20000;
    uint64_t previous_time=odom_hw_time(),last_publish=0,last_health=0,last_imu_poll=0,last_raw=0,last_ident=0,lease=0,last_imu_raw=0;
    uint32_t max_dt=0,rejected=0,last_tx_fail=0;int lease_active=0,raw_fast=0;
    for(unsigned i=0;i<7;++i)streams[i].id=(uint16_t)(0x304+i*0x10);
    for(;;){
        uint64_t now=odom_hw_time();loop_now=now;odom_diag[1]=(uint32_t)(now/1000);
        if(odom_diag[8]!=last_tx_fail){
            /* Drop partial blocks only: the lease still ends without a subscription. */
            last_tx_fail=odom_diag[8];
            for(unsigned i=0;i<7;++i)streams[i].length=0;
        }
        uint16_t id;uint8_t d[8];
        if(odom_hw_rx(&id,d) && id==0x6b4) {
            if(d[0]=='O' && d[1]=='D' && d[2]=='2' && (d[3]==1||d[3]==3)) {
                lease=now;lease_active=1;raw_fast=d[3]&2;
            }
#ifdef ODOM_RELOCATED
            if (odom_fragment(&packet,d,now)) {
#ifdef APP_UPDATE_WAVE
                wave_request(packet.data,ODOM_UID,4);
#endif
                if (update_boot_request(packet.data,ODOM_UID)) odom_reset();
            }
#endif
        }
        if(lease_active && now-lease>=500000){lease_active=0;odom_hw_tx_abort();for(unsigned i=0;i<7;++i)streams[i].length=0;}
        if(now-previous_time>=1000){
            uint16_t raw[3];int32_t delta[3];odom_hw_counts(raw);
#ifdef ODOM_SWING_LOGGER
            swing_wheels(now,raw);
#endif
            uint32_t dt=(uint32_t)(now-previous_time);previous_time=now;if(dt>max_dt)max_dt=dt;
            for(unsigned i=0;i<3;++i){delta[i]=(int16_t)(uint16_t)(raw[i]-previous[i]);previous[i]=raw[i];odom_diag[16+i]=raw[i];raw_counts[i]+=delta[i];}
            last_encoder=now;
            if(!odom_step(&pose,delta,dt))++rejected;
            odom_gyro_wheels(&fusion,now,delta,dt,pose.faults,odom_quality_stationary(&quality_state,raw_counts));
            odom_diag[2]++;odom_diag[12]=pose.faults;
            for(unsigned i=0;i<3;++i)odom_diag[19+i]=(uint32_t)pose.counts[i];
            float converted[3]={pose.x_mm,pose.y_mm,pose.yaw_rad};
            for(unsigned i=0;i<3;++i){union{float f;uint32_t u;}v={.f=converted[i]};odom_diag[22+i]=v.u;}
            R(0x40020018U)=now%1000000<200000?1U<<5:1U<<21;
            R(0x40020418U)=lease_active?1U<<10:1U<<26;
            R(0x40020418U)=(pose.faults||fusion.pose.faults)?1U<<11:1U<<27;
        }
        /* ICM-42688 runs at ODR 1kHz. Poll DATA_RDY often enough to take every
         * sample: the yaw integral uses each one (0.5ms hold instead of the old
         * 10ms ZOH lag and 25Hz aliasing), and the 20ms window mean feeds the
         * bias/quality logic and the published SI IMU. */
        if(now>=100000 && now-last_imu_poll>=IMU_POLL_US){
            last_imu_poll=now;
            if(imu_configured&&odom_hw_imu_read(imu)){
                last_imu=now;++imu_seq;
                for(unsigned i=0;i<7;++i){odom_diag[25+i]=(uint32_t)(int32_t)imu[i];imu_sum[i]+=imu[i];}
                imu_time_sum+=now-imu_window_start;++imu_count;
                if(imu[6]>=32760||imu[6]<=-32760)fusion.pose.faults|=ODOM_GYRO_INPUT;
                odom_gyro_sample(&fusion,now,-imu[6]*GYRO_RAD_PER_LSB-gyro_bias,bias_valid);
            }
        }
        if(imu_count && now-imu_window_start>=IMU_WINDOW_US){
            float mean[7];for(unsigned i=0;i<7;++i)mean[i]=(float)imu_sum[i]/imu_count;
            uint64_t captured=imu_window_start+imu_time_sum/imu_count; /* mean sample time */
            float gz=-mean[6]*GYRO_RAD_PER_LSB;
            float norm=(mean[1]*mean[1]+mean[2]*mean[2]+mean[3]*mean[3])/(2048.0f*2048.0f);
            if(imu_count>=IMU_MIN_SAMPLES){
                odom_quality_step(&quality_state,now,pose.yaw_rad,raw_counts,gz,norm,pose.faults);
                gyro_bias=quality_state.bias;bias_valid=quality_state.bias_valid;
            }
            stationary=quality_state.stationary_samples;residual=quality_state.residual;
            quality=2U|(bias_valid?4U:0U)|(quality_state.inconsistent?8U:0U)|(quality_state.stationary_valid?16U:0U);
            odom_diag[42]=quality_state.residual_valid;
            if(lease_active){
                uint8_t p[32];
                for(unsigned i=0;i<3;++i)sensor_put32(p+i*4,(uint32_t)(int32_t)lroundf(mean[4+i]*GYRO_RAD_PER_LSB*1000000));
                for(unsigned i=0;i<3;++i)sensor_put32(p+12+i*4,(uint32_t)(int32_t)lroundf(mean[1+i]*(9.80665f/2048)*1000000));
                sensor_put16(p+24,(uint16_t)(int16_t)lroundf((25+mean[0]/132.48f)*100));
                sensor_put16(p+26,1);sensor_put32(p+28,127);publish(1,2,32,captured,p);
                /* Bit-exact registers of the latest sample: default10Hz, optional diagnostic50Hz. */
                if(now-last_imu_raw>=(raw_fast?20000U:100000U)){
                    last_imu_raw=now;
                    for(unsigned i=0;i<7;++i)sensor_put16(p+i*2,(uint16_t)imu[i]);
                    sensor_put16(p+14,2000);sensor_put16(p+16,16);sensor_put16(p+18,127);
                    sensor_put32(p+20,imu_seq);publish(6,7,24,last_imu,p);
                }
            }
            for(unsigned i=0;i<7;++i)imu_sum[i]=0;
            imu_count=0;imu_time_sum=0;imu_window_start=now;
        }
        if(!imu_count && now-imu_window_start>=IMU_WINDOW_US)imu_window_start=now;
#ifdef ODOM_SWING_LOGGER
        swing_poll(now,last_imu,imu_seq,imu,pose.faults|fusion.pose.faults);
#endif
        if(lease_active && now-last_publish>=10000){uint8_t p[32];last_publish=now;pose_payload(p);publish(0,1,32,last_encoder,p);}
        if(lease_active && now-last_health>=100000){
            uint8_t p[32];last_health=now;int fresh_imu=last_imu&&now-last_imu<=50000;
            sensor_put32(p,(pose.faults?0:7)|(fresh_imu?8:0)|16);
            sensor_put32(p+4,(pose.faults?1:0)|((!fresh_imu||(fusion.pose.faults&(ODOM_GYRO_GAP|ODOM_GYRO_INPUT)))?2:0)|(dropped?16:0));
            sensor_put16(p+8,0xffff);sensor_put16(p+10,fresh_imu?(uint16_t)(int16_t)lroundf((25+imu[0]/132.48f)*100):0x8000);
            sensor_put32(p+12,dropped);publish(2,3,16,now,p);
            sensor_put32(p,quality|((pose.faults||fusion.pose.faults)?1U:0U));sensor_put32(p+4,max_dt);sensor_put32(p+8,rejected);
            sensor_put32(p+12,fresh_imu&&quality_state.residual_valid?(uint32_t)(int32_t)lroundf(residual*1000000):(uint32_t)INT32_MIN);
            sensor_put32(p+16,bias_valid?(uint32_t)(int32_t)lroundf(gyro_bias*1000000):(uint32_t)INT32_MIN);
            sensor_put32(p+20,stationary);publish(5,6,24,now,p);
        }
        if(lease_active && now-last_raw>=20000){uint8_t p[24];last_raw=now;for(unsigned i=0;i<3;++i)sensor_put64(p+i*8,(uint64_t)raw_counts[i]);publish(4,5,24,last_encoder,p);}
        for(unsigned i=0;i<7;++i){Stream *s=&streams[i];if(!s->length)continue;
            if(now-s->started>=20000){s->length=0;++dropped;continue;}
            sensor_fragment(s->block,s->length,s->index,s->seq,d);
            if(odom_hw_tx(s->id,d)){if(++s->index>=(s->length+4)/5)s->length=0;}break;
        }
        if(lease_active&&now-last_ident>=1000000){sensor_put32(d,ODOM_BUILD_TAG);d[4]=2;d[5]=ODOM_CONFIG_REVISION;d[6]=(uint8_t)odom_diag[14];d[7]=(uint8_t)odom_diag[5];if(odom_hw_tx(0x6c4,d))last_ident=now;}
        odom_diag[32]=dropped;odom_diag[33]=quality;odom_diag[34]=max_dt;odom_diag[35]=imu_seq;odom_diag[36]=stationary;odom_diag[37]=lease_active;
        odom_diag[43]=fusion.ready;odom_diag[44]=fusion.pose.faults;
        odom_diag[46]=quality_state.stationary_valid;
        odom_diag[45]=last_imu?(uint32_t)(now-last_imu):0xffffffffU;
    }
}
