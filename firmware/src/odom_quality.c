#include "odom_quality.h"
#include <math.h>

/* Logged quiet gz SD ~0.045 deg/s; 0.15 is a conservative diagnostic
 * acquisition bound, not proof of physical rest or a sensor accuracy spec. */
#define BIAS_VARIANCE_MAX (0.002617993878f * 0.002617993878f)
#define WINDOW_US 100000U

void odom_quality_init(OdomQuality *s) {
    *s=(OdomQuality){0};
}
static void reset_stationary(OdomQuality *s,const int64_t counts[3]) {
    for(unsigned i=0;i<3;++i)s->stationary_origin[i]=counts[i];
    s->stationary_samples=0;s->stationary_us=0;s->bias_mean=0;s->bias_m2=0;
}
unsigned odom_quality_stationary(OdomQuality *s,const int64_t counts[3]){
    if(!s->stationary_valid)return 0;
    for(unsigned i=0;i<3;++i){int64_t d=counts[i]-s->stationary_origin[i];if(d>2||d<-2){s->stationary_valid=0;return 0;}}
    return 1;
}
void odom_quality_step(OdomQuality *s,uint64_t now,float yaw,
                       const int64_t counts[3],float gyro,float norm,uint32_t faults) {
    unsigned first=!s->initialized;
    if(first) {
        s->initialized=1;s->window_us=now;
        /* Replay may begin at an arbitrary clock offset. */
        if(now-s->last_us>50000) s->last_us=now;
        s->wheel_yaw_start=yaw;s->gyro_previous=gyro;
        reset_stationary(s,counts);
    }
    uint64_t gap=now-s->last_us;
    if((!first && !gap) || faults || !isfinite(gyro) || !isfinite(yaw) || gap>50000) {
        s->residual_valid=0;s->inconsistent=0;s->bad_windows=0;
        s->stationary_valid=0;
        s->window_us=now;s->wheel_yaw_start=yaw;s->gyro_integral=0;
        reset_stationary(s,counts);s->last_us=now;s->gyro_previous=gyro;
        return;
    }
    {
        unsigned still=norm>0.8f&&norm<1.2f&&fabsf(gyro)<0.1f;
        /* Once acquired, never relearn a large real rotation as bias. The
         * remaining very-slow all-wheel slip ambiguity needs external sensing. */
        if(s->bias_valid&&fabsf(gyro-s->bias)>0.0034906585f)still=0;
        for(unsigned i=0;i<3;++i) {
            int64_t d=counts[i]-s->stationary_origin[i];
            if(d>2||d<-2)still=0;
        }
        if(!still){s->stationary_valid=0;reset_stationary(s,counts);}
        else {
            /* Samples close intervals. At cold start infer the first period
             * from the next timestamp, independent of the boot time. */
            if(s->stationary_samples==1 && !s->stationary_us && s->last_us) s->stationary_us=gap;
            s->stationary_us+=gap;
            float delta=gyro-s->bias_mean;
            s->bias_mean+=delta/++s->stationary_samples;
            s->bias_m2+=delta*(gyro-s->bias_mean);
            if(s->stationary_us>=2000000U && s->stationary_samples>=50) {
                float mean=s->bias_mean;
                float variance=s->bias_m2/s->stationary_samples;
                if(variance<=BIAS_VARIANCE_MAX) {
                    /* Retain accepted bias history across movement; only the
                     * incomplete stationary window is discarded. Cap gives
                     * bounded EMA response to later temperature changes. */
                    if(s->bias_windows<15)++s->bias_windows;
                    s->bias+=(mean-s->bias)/s->bias_windows;
                    s->bias_valid=1;s->stationary_valid=1;
                }
                else {s->stationary_valid=0;}
                reset_stationary(s,counts); /* non-overlapping stationary windows */
            }
        }
    }
    if(!first) s->gyro_integral+=0.5f*(s->gyro_previous+gyro)*(gap*0.000001f);
    s->last_us=now;s->gyro_previous=gyro;
    uint64_t elapsed=now-s->window_us;
    if(elapsed>=WINDOW_US) {
        float dt=elapsed*0.000001f;
        float wheel=(yaw-s->wheel_yaw_start)/dt;
        float imu=s->gyro_integral/dt-s->bias;
        s->residual=wheel-imu;s->residual_valid=s->bias_valid;
        /* Windowed 100ms rates suppress 1ms encoder quantization. A large
         * discrepancy persisting for two windows is a suspicion, not a
         * diagnosis of roller transition/lift/slip. Nominal scale stays flagged. */
        float threshold=0.04f+0.35f*fmaxf(fabsf(wheel),fabsf(imu));
        if(s->bias_valid&&fabsf(s->residual)>threshold) {
            if(s->bad_windows<1000)++s->bad_windows;
        } else s->bad_windows=0;
        s->inconsistent=s->bad_windows>=2;
        s->window_us=now;s->wheel_yaw_start=yaw;s->gyro_integral=0;
    }
}
uint32_t odom_quality_selftest(void) {
    OdomQuality s;int64_t counts[3]={0};uint32_t errors=0;
    for(unsigned period=1000;period<=20000;period*=20) {
        odom_quality_init(&s);
        for(unsigned t=period;t<2000000;t+=period)
            odom_quality_step(&s,t,0,counts,0.006f,1,0);
        if(s.bias_valid)errors|=256;
        odom_quality_step(&s,2000000,0,counts,0.006f,1,0);
        if(!s.bias_valid || s.bias_windows!=1)errors|=512;
    }
    if(!s.bias_valid||fabsf(s.bias-0.006f)>0.00001f||s.inconsistent)errors|=1;
    for(unsigned i=101;i<=105;++i)odom_quality_step(&s,i*20000U,0,counts,1.006f,1,0);
    if(s.inconsistent)errors|=2;
    for(unsigned i=106;i<=115;++i)odom_quality_step(&s,i*20000U,0,counts,1.006f,1,0);
    if(!s.inconsistent)errors|=4;
    odom_quality_step(&s,2600000U,0,counts,0.006f,1,0);
    if(s.residual_valid||s.inconsistent)errors|=8;
    odom_quality_init(&s);
    for(unsigned i=1;i<=150;++i) {counts[0]=(int64_t)i;odom_quality_step(&s,i*20000U,0,counts,0.006f,1,0);}
    if(s.bias_valid)errors|=16; /* slow cumulative movement must not look stationary */
    odom_quality_init(&s);
    for(unsigned i=1;i<=110;++i)odom_quality_step(&s,i*20000U,0,counts,0.006f+(i%2?0.01f:-0.01f),1,0);
    if(s.bias_valid)errors|=32;
    odom_quality_init(&s);
    for(unsigned i=1;i<=200;++i)odom_quality_step(&s,i*20000U,0,counts,i<=100?0.006f:0.0062f,1,0);
    if(!s.stationary_valid||fabsf(s.bias-.0061f)>.000001f)errors|=64;
    counts[0]+=3;if(odom_quality_stationary(&s,counts))errors|=128;
    return errors;
}
