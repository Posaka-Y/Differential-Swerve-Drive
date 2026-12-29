#include "odometry.h"
#include <math.h>
#include "../../central_firmware/include/generated/robot_constants.h"
#define PI 3.14159265358979323846f
static const float mm_count=(1000.f*DSD_ODOMETRY_WHEEL_DIAMETER_M)*PI/DSD_ODOMETRY_COUNTS_PER_REV;
static const float lever_mm=1000.f*DSD_ODOMETRY_J4_X_M;
static const float track_mm=1000.f*(DSD_ODOMETRY_J6_Y_M-DSD_ODOMETRY_J5_Y_M);
static void add(float *sum,float *error,float increment){
    float y=increment-*error,t=*sum+y;*error=(t-*sum)-y;*sum=t;
}
void odom_init(Odometry *s) {
    volatile uint8_t *p=(volatile uint8_t *)s;
    for(unsigned i=0;i<sizeof(*s);++i)p[i]=0;
}
/* Integrate constant body twist with SE(2), including transverse wheel lever arm. */
static void integrate_yaw(Odometry *s,float left,float right,float transverse,float dt,float a) {
    float dx=(left+right)*0.5f;
    float dy=transverse-lever_mm*a;
    float sinc,cosc;
    if(fabsf(a)<0.001f){float a2=a*a;sinc=1-a2/6+a2*a2/120;cosc=a*(0.5f-a2/24+a2*a2/720);}
    else{sinc=sinf(a)/a;cosc=(1-cosf(a))/a;}
    float lx=sinc*dx-cosc*dy,ly=cosc*dx+sinc*dy;
    float c=cosf(s->yaw_rad),sn=sinf(s->yaw_rad);
    add(&s->x_mm,&s->sum_error[0],c*lx-sn*ly);
    add(&s->y_mm,&s->sum_error[1],sn*lx+c*ly);
    add(&s->yaw_rad,&s->sum_error[2],a);
    s->vx_mm_s=dx/dt;s->vy_mm_s=dy/dt;s->yaw_rate=a/dt;
}
static void integrate(Odometry *s,float left,float right,float transverse,float dt) {
    integrate_yaw(s,left,right,transverse,dt,(right-left)/track_mm);
}
static int step(Odometry *s,const int32_t d[3],uint32_t dt_us,int supplied,float angle) {
    if(s->faults)return 0;
    /* 16-bit timers must be sampled before half wrap; enforce <=5ms. */
    if(dt_us<500 || dt_us>5000){s->faults|=ODOM_TIMING;return 0;}
    /* AMT102 at 2048PPR: 7500rpm = 1,024,000 x4 counts/s.
       This is a generous hardware plausibility ceiling, not robot speed tuning. */
    int32_t limit=(int32_t)((1024U*dt_us+999U)/1000U)+2;
    for(unsigned i=0;i<3;++i)if(d[i]>limit || d[i]<-limit){s->faults|=ODOM_JUMP;return 0;}
    for(unsigned i=0;i<3;++i)s->counts[i]+=d[i];
    /* J6 forward+, J5 forward-, J4 right turn+ => lateral left-. */
    if(supplied && !isfinite(angle)){s->faults|=ODOM_RANGE;return 0;}
    float left=DSD_ODOMETRY_J6_COUNT_SIGN*d[2]*mm_count;
    float right=DSD_ODOMETRY_J5_COUNT_SIGN*d[1]*mm_count;
    float transverse=DSD_ODOMETRY_J4_COUNT_SIGN*d[0]*mm_count;
    integrate_yaw(s,left,right,transverse,dt_us*0.000001f,supplied?angle:(right-left)/track_mm);
    if(!isfinite(s->x_mm)||!isfinite(s->y_mm)||!isfinite(s->yaw_rad)||
       fabsf(s->x_mm)>200000000 || fabsf(s->y_mm)>200000000 || fabsf(s->yaw_rad)>30000){s->faults|=ODOM_RANGE;return 0;}
    return 1;
}
int odom_step(Odometry *s,const int32_t d[3],uint32_t dt_us){return step(s,d,dt_us,0,0);}
int odom_step_yaw(Odometry *s,const int32_t d[3],uint32_t dt_us,float angle){return step(s,d,dt_us,1,angle);}
uint32_t odom_selftest(void) {
    Odometry s;uint32_t errors=0;int32_t d[3]={0,-10,10};
    odom_init(&s);if(!odom_step(&s,d,1000)||fabsf(s.x_mm-10*mm_count)>0.0001f||fabsf(s.y_mm)>0.0001f)errors|=1;
    odom_init(&s);d[0]=-10;d[1]=d[2]=0;
    if(!odom_step(&s,d,1000)||fabsf(s.y_mm-10*mm_count)>0.0001f||fabsf(s.x_mm)>0.0001f)errors|=2;
    /* Pure rotation: left=-80*a, right=80*a, transverse=200*a. */
    odom_init(&s);integrate(&s,-8,8,20,0.01f);
    if(fabsf(s.yaw_rad-0.1f)>0.00001f||fabsf(s.x_mm)>0.0001f||fabsf(s.y_mm)>0.0001f)errors|=4;
    odom_init(&s);integrate(&s,100-80*PI/2,100+80*PI/2,200*PI/2,1);
    if(fabsf(s.x_mm-200/PI)>0.001f||fabsf(s.y_mm-200/PI)>0.001f)errors|=8;
    odom_init(&s);d[0]=2000;d[1]=d[2]=0;
    if(odom_step(&s,d,1000)||s.faults!=ODOM_JUMP||s.x_mm!=0||s.y_mm!=0)errors|=16;
    odom_init(&s);d[0]=0;if(odom_step(&s,d,5001)||s.faults!=ODOM_TIMING)errors|=32;
    odom_init(&s);d[0]=0;d[1]=10;d[2]=-10;
    if(!odom_step(&s,d,1000)||s.x_mm>=0)errors|=64;
    return errors;
}
