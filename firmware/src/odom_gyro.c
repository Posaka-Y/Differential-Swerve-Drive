#include "odom_gyro.h"
#include <math.h>
/* Legacy replay accepts ages up to 50 ms inclusive. */
void odom_gyro_init(OdomGyro *s){*s=(OdomGyro){.stale_us=50001U};}
void odom_gyro_reset_gap(OdomGyro *s){
    if(s->pose.faults!=ODOM_GYRO_GAP)return;
    s->pose.faults=0;
    s->pose.vx_mm_s=s->pose.vy_mm_s=s->pose.yaw_rate=0;
    s->ready=0;
    s->integrated_us=s->last_gyro_us=0;
    s->rate=s->pending_angle=0;
}
static int advance(OdomGyro *s,uint64_t now){
    if(s->pose.faults)return 0;
    if(now<s->integrated_us || now-s->last_gyro_us>=s->stale_us){s->pose.faults|=ODOM_GYRO_GAP;return 0;}
    s->pending_angle+=s->rate*((now-s->integrated_us)*0.000001f);
    s->integrated_us=now;return 1;
}
void odom_gyro_sample(OdomGyro *s,uint64_t now,float rate,unsigned bias_valid){
    if(!bias_valid || s->pose.faults)return;
    if(!isfinite(rate)||fabsf(rate)>35.0f){s->pose.faults|=ODOM_GYRO_INPUT;return;}
    if(!s->ready){s->ready=1;s->integrated_us=s->last_gyro_us=now;s->rate=rate;return;}
    if(now<=s->last_gyro_us){s->pose.faults|=ODOM_GYRO_INPUT;return;}
    if(!advance(s,now))return;
    s->rate=rate;s->last_gyro_us=now;
}
void odom_gyro_wheels(OdomGyro *s,uint64_t now,const int32_t d[3],uint32_t dt,uint32_t faults,unsigned stationary){
    if(faults){s->pose.faults|=faults;return;}
    if(!s->ready || !advance(s,now))return;
    float angle=stationary?0:s->pending_angle;s->pending_angle=0;
    odom_step_yaw(&s->pose,d,dt,angle);
}
uint32_t odom_gyro_selftest(void){
    OdomGyro s;uint32_t errors=0;int32_t d[3]={0};
    odom_gyro_init(&s);odom_gyro_sample(&s,1000,1,0);odom_gyro_wheels(&s,2000,d,1000,0,0);
    if(s.ready||s.pose.yaw_rad!=0)errors|=1;
    odom_gyro_sample(&s,2000,1,1);odom_gyro_wheels(&s,3000,d,1000,0,0);
    if(fabsf(s.pose.yaw_rad-.001f)>.000001f||fabsf(s.pose.y_mm+.2f)>.00001f)errors|=2;
    odom_gyro_sample(&s,4000,2,1);odom_gyro_wheels(&s,4000,d,1000,0,0);
    if(fabsf(s.pose.yaw_rad-.002f)>.000001f)errors|=4; /* new rate cannot affect past */
    odom_gyro_wheels(&s,5000,d,1000,0,0);
    if(fabsf(s.pose.yaw_rad-.004f)>.000001f)errors|=8;
    float before=s.pose.yaw_rad;odom_gyro_wheels(&s,54001,d,1000,0,0);
    if(s.pose.faults!=ODOM_GYRO_GAP||s.pose.yaw_rad!=before)errors|=16;
    odom_gyro_sample(&s,55000,0,1);if(s.pose.faults!=ODOM_GYRO_GAP)errors|=32;
    odom_gyro_init(&s);odom_gyro_sample(&s,0,NAN,1);if(s.pose.faults!=ODOM_GYRO_INPUT)errors|=64;
    odom_gyro_init(&s);odom_gyro_sample(&s,1000,0,1);odom_gyro_wheels(&s,2000,d,1000,ODOM_JUMP,0);
    if(s.pose.faults!=ODOM_JUMP)errors|=128;
    return errors;
}
