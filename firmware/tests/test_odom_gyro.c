#include "odom_gyro.h"
#include "odom_quality.h"
#include <stdio.h>
#include <assert.h>
#include <math.h>
#include <inttypes.h>

typedef struct {uint64_t t,imu;int64_t c[3];int v[7];unsigned flags,seq,reserved;} Row;
static int row(FILE *f,Row *r){
    char b[1024];if(!fgets(b,sizeof b,f))return 0;
    return sscanf(b,"%"SCNu64",%"SCNu64",%"SCNd64",%"SCNd64",%"SCNd64",%d,%d,%d,%d,%d,%d,%d,%u,%u,%u",
        &r->t,&r->imu,&r->c[0],&r->c[1],&r->c[2],&r->v[0],&r->v[1],&r->v[2],&r->v[3],&r->v[4],&r->v[5],&r->v[6],&r->flags,&r->seq,&r->reserved)==15?1:-1;
}
static float gyro(const Row *r){return -r->v[6]*(2000.f/32768.f)*(.0174532925199433f);}
static void sample(OdomQuality *q,OdomGyro *s,const Row *r,const int64_t counts[3]){
    float norm=((float)r->v[1]*r->v[1]+(float)r->v[2]*r->v[2]+(float)r->v[3]*r->v[3])/(2048.f*2048.f);
    float yaw=-(float)(counts[1]+counts[2])*(58.f*3.141592653589793f/8192.f)/160.f;
    odom_quality_step(q,r->imu,yaw,counts,gyro(r),norm,0);
    odom_gyro_sample(s,r->imu,gyro(r)-q->bias,q->bias_valid);
}
static int stationary_drift(void){
    OdomGyro s;OdomQuality q;odom_gyro_init(&s);odom_quality_init(&q);
    int64_t counts[3]={0};int32_t prev[3]={0};const double mm=58*3.141592653589793/8192;
    for(unsigned i=1;i<=101000;++i){
        double motion=i>100000?(i-100000)*.001:0;
        int32_t cur[3]={(int32_t)llround(-2*motion/mm),(int32_t)llround(-.8*motion/mm),(int32_t)llround(-.8*motion/mm)},d[3];
        for(unsigned j=0;j<3;++j){d[j]=cur[j]-prev[j];prev[j]=cur[j];counts[j]=cur[j];}
        odom_gyro_wheels(&s,i*1000U,d,1000,0,odom_quality_stationary(&q,counts));
        if(i%20==0){
            float raw=.006f+i*.00000001f+(i>100000?.01f:0);
            odom_quality_step(&q,i*1000U,(float)(.01*motion),counts,raw,1,0);
            odom_gyro_sample(&s,i*1000U,raw-q.bias,q.bias_valid);
        }
        if(i==100000&&(s.pose.yaw_rad!=0||s.pose.y_mm!=0||!q.stationary_valid))return 1;
    }
    /* 100s thermal bias ramp must not accumulate pose. A subsequent .01rad/s
     * turn must release the hold after <=2 counts, not be learned as bias. */
    return s.pose.faults||fabsf(s.pose.yaw_rad-.01f)>.001f||q.stationary_valid;
}
static int trajectory(void){
    OdomGyro s;odom_gyro_init(&s);odom_gyro_sample(&s,0,1,1);
    int32_t prev[3]={0};const double mm=58*3.141592653589793/8192;
    for(unsigned i=1;i<=1000;++i){
        double t=i*.001;int32_t cur[3]={(int32_t)llround(-250*t/mm),(int32_t)llround(-172*t/mm),(int32_t)llround(28*t/mm)},d[3];
        for(unsigned j=0;j<3;++j){d[j]=cur[j]-prev[j];prev[j]=cur[j];}
        odom_gyro_wheels(&s,i*1000U,d,1000,0,0);
        if(i%20==0)odom_gyro_sample(&s,i*1000U,1,1);
    }
    /* Wheel yaw would be .9rad, but gyro yaw must also remove 200*1 from J4. */
    double x=100*sin(1)-50*(1-cos(1)),y=100*(1-cos(1))+50*sin(1);
    return s.pose.faults||fabs(s.pose.yaw_rad-1)>.0001||fabs(s.pose.x_mm-x)>.06||fabs(s.pose.y_mm-y)>.06;
}
static int distant_origin(void){
    Odometry s;odom_init(&s);s.x_mm=10000;
    int32_t d[3]={0,-2,2};
    for(unsigned i=0;i<22480;++i)if(!odom_step(&s,d,1000))return 1;
    double expected=10000+22480*2*(58.0*3.141592653589793/8192);
    if(fabs(s.x_mm-expected)>.01)return 2;
    odom_init(&s);s.yaw_rad=30;d[0]=d[1]=d[2]=0;
    for(unsigned i=0;i<25000;++i)if(!odom_step_yaw(&s,d,1000,.00002f))return 3;
    return fabs(s.yaw_rad-30.5)>.00001;
}
static int bias_history(void){
    OdomQuality q;odom_quality_init(&q);int64_t counts[3]={0};
    for(unsigned i=1;i<=1500;++i)odom_quality_step(&q,i*20000U,0,counts,.006f,1,0);
    counts[0]=10;odom_quality_step(&q,30020000,0,counts,.05f,1,0);
    if(q.stationary_valid||q.bias_windows!=15)return 1;
    for(unsigned i=1502;i<=1601;++i)odom_quality_step(&q,i*20000U,0,counts,.007f,1,0);
    return !q.stationary_valid||fabsf(q.bias-(.006f+.001f/15))>.000001f;
}
int main(int argc,char **argv){
    OdomGyro g;
    odom_gyro_init(&g);
    g.stale_us=10000;
    odom_gyro_sample(&g,1000,1,1);
    odom_gyro_sample(&g,10999,1,1);
    assert(!g.pose.faults);
    odom_gyro_sample(&g,20999,1,1);
    assert(g.pose.faults==ODOM_GYRO_GAP);
    odom_gyro_reset_gap(&g);
    assert(!g.ready && !g.pending_angle && !g.pose.faults);
    odom_gyro_sample(&g,30000,1,1);
    assert(g.ready && g.integrated_us==30000);
    odom_gyro_sample(&g,31000,NAN,1);
    odom_gyro_reset_gap(&g);
    assert(g.pose.faults==ODOM_GYRO_INPUT);
    uint32_t a=odom_gyro_selftest(),b=odom_selftest(),c=odom_quality_selftest();int traj=trajectory(),rest=stationary_drift();
    printf("{\"gyro_selftest\":%u,\"wheel_selftest\":%u,\"quality_selftest\":%u,\"trajectory\":%d,\"stationary_drift\":%d}\n",a,b,c,traj,rest);
    int far=distant_origin();printf("{\"distant_origin\":%d}\n",far);
    int history=bias_history();printf("{\"bias_history\":%d}\n",history);
    if(a||b||c||traj||rest||far||history)return 1;
    if(argc==1)return 0;
    if(argc!=4)return 2;
    FILE *f=fopen(argv[1],"r");if(!f)return 3;
    char header[1024];if(!fgets(header,sizeof header,f))return 4;
    Row r;OdomQuality quality;odom_quality_init(&quality);uint64_t previous_imu=0;
    int status;
    while((status=row(f,&r))>0){
        if(r.flags!=1)return 5;
        if(r.imu<=previous_imu)continue;
        previous_imu=r.imu;
        float norm=((float)r.v[1]*r.v[1]+(float)r.v[2]*r.v[2]+(float)r.v[3]*r.v[3])/(2048.f*2048.f);
        odom_quality_step(&quality,r.t,0,r.c,gyro(&r),norm,0);
    }
    fclose(f);if(status<0||!quality.bias_valid)return 6;
    f=fopen(argv[2],"r");FILE *out=fopen(argv[3],"wx");if(!f||!out)return 7;
    if(!fgets(header,sizeof header,f)||row(f,&r)!=1)return 8;
    OdomGyro fusion;odom_gyro_init(&fusion);sample(&quality,&fusion,&r,r.c);
    fprintf(out,"encoder_us,x_mm,y_mm,yaw_rad,faults\n%"PRIu64",0,0,0,0\n",r.t);
    Row prev=r;int64_t prev_count[3];for(unsigned j=0;j<3;++j)prev_count[j]=r.c[j];
    previous_imu=r.imu;
    while((status=row(f,&r))>0){
        if(r.flags!=1||r.t<=prev.t)return 9;
        uint64_t span=r.t-prev.t,last=prev.t;unsigned n=(unsigned)((span+999)/1000);
        for(unsigned i=1;i<=n;++i){
            uint64_t t=prev.t+span*i/n;
            /* Logger stores latest wheel and latest IMU independently. The
             * preceding row's IMU can be up to one wheel tick newer than its
             * encoder timestamp; deliver that deferred event first. */
            if(prev.imu>previous_imu&&prev.imu<=t){
                if(prev.imu<last)return 10;
                int64_t c[3];for(unsigned j=0;j<3;++j)c[j]=prev.c[j]+llround((r.c[j]-prev.c[j])*(double)(prev.imu-prev.t)/span);
                sample(&quality,&fusion,&prev,c);previous_imu=prev.imu;
            }
            if(r.imu>previous_imu&&r.imu<=t){
                if(r.imu<last)return 10;
                int64_t c[3];for(unsigned j=0;j<3;++j)c[j]=prev.c[j]+llround((r.c[j]-prev.c[j])*(double)(r.imu-prev.t)/span);
                sample(&quality,&fusion,&r,c);previous_imu=r.imu;
            }
            int32_t d[3];
            for(unsigned j=0;j<3;++j){int64_t cur=prev.c[j]+llround((r.c[j]-prev.c[j])*(double)(t-prev.t)/span);d[j]=(int32_t)(cur-prev_count[j]);prev_count[j]=cur;}
            odom_gyro_wheels(&fusion,t,d,(uint32_t)(t-last),0,odom_quality_stationary(&quality,prev_count));last=t;
        }
        fprintf(out,"%"PRIu64",%.9g,%.9g,%.9g,%u\n",r.t,fusion.pose.x_mm,fusion.pose.y_mm,fusion.pose.yaw_rad,fusion.pose.faults);
        if(fusion.pose.faults)return 11;
        prev=r;
    }
    fclose(f);fclose(out);
    printf("{\"bias_degps\":%.6f,\"replay_faults\":%u,\"phase\":\"1ms wheel counts interpolated; recorded IMU timestamps; not bit-exact live phase\"}\n",quality.bias*57.295779513f,fusion.pose.faults);
    return status<0?12:0;
}
