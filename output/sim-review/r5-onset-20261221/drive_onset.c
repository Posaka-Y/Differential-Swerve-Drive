// Host only. Link libcanonical_drive.a with -Wl,--wrap=unit_controller_update.
// Isolate the PI schedule without changing the release sources.
#include "drive_v3_app.h"
#include <stdio.h>
#include <assert.h>
#include <math.h>
static int old_pi;
void __real_unit_controller_update(unit_controller_t*,const unit_measurement_t*,float,unit_control_output_t*);
void __wrap_unit_controller_update(unit_controller_t *u,const unit_measurement_t *m,float dt,unit_control_output_t *out){
    float b=fminf(1,fabsf(u->target.target_wheel_rpm)/30);
    assert(fabsf(u->config.drive_mode_kp-(30+30*b))<.01f);
    assert(fabsf(u->config.drive_mode_ki-(20+30*b))<.01f);
    if(old_pi&1) u->config.drive_mode_kp=90-30*b;
    if(old_pi&2) u->config.drive_mode_ki=100-50*b;
    __real_unit_controller_update(u,m,dt,out);
}
static bool send(void *ctx,uint16_t id,const void *data,uint8_t len){return true;}
static bool current(void *ctx,int16_t a,int16_t b){return true;}
static void run(int stiction,int pi,double goal,double ramp,int ff){
    old_pi=pi;
    drive_app_t a;
    drive_init(&a,(drive_io_t){NULL,send,current},1,2);
    drive_sample_t m={.calibrated=true,.amt_ok=true,.motors_ok=true,.rotor_updated={true,true}};
    drive_v2_request_t q={1,1,2,1,0};
    drive_rx(&a,0,V2_PREPARE+1,&q,sizeof q);
    drive_v2_commit_t c={1,1,0,0};
    drive_v2_trajectory_t t={.central_boot=1,.epoch=1,.duration_us=5000};
    double history[6]={0},effort[2]={0},angle=0,rpm=0,peak=0,peak_u=0;
    int first=-1;
    // Same delay and friction model as test_speed_step in drive_v3_app_test.c.
    for(int ms=0;ms<=655;ms++){
        int n=ms-300;
        if(ms%5==0){
            t.sequence=++c.sequence;
            double w=n<0?0:fmin(goal,(n/5+1)*ramp*.005);
            t.wheel_rpm_milli=lround(w*1000);
            t.wheel_accel_rpm_milli_s=(ff && n>=0 && w<goal)?lround(ramp*1000):0;
            drive_rx(&a,ms,V2_TRAJECTORY+1,&t,sizeof t);
            drive_rx(&a,ms,V2_COMMIT,&c,sizeof c);
            if(!ms){q.flags=1;drive_rx(&a,ms,V2_PERMISSION+1,&q,sizeof q);}
        }
        m.rpm1=lround(history[ms%6]);m.rpm2=-m.rpm1;
        history[ms%6]=rpm*(3591./187);
        m.rotor[0]=lround(angle*8192)&8191;m.rotor[1]=(-m.rotor[0])&8191;
        drive_tick(&a,ms,m);
        assert(a.permitted && !a.errors);
        double effort_cmd=(a.output.motor1_current-a.output.motor2_current)*.5;
        double u=effort[ms%2];effort[ms%2]=effort_cmd;
        double next=rpm+.001*(u-2*rpm-copysign(190,rpm==0?u:rpm))/2.5;
        if((rpm==0 && fabs(u)<=stiction)||(rpm*next<0 && fabs(u)<=190)) next=0;
        angle+=(rpm+next)*.5*(3591./187)/60000;
        rpm=next;
        if(n>=0){
            peak=fmax(peak,rpm*32/11); peak_u=fmax(peak_u,fabs(effort_cmd));
            if(first<0 && m.rpm1*32./11/(3591./187)>=5)first=n;
        }
    }
    printf("%d %d %.2f %.0f %d %.0f %.3f %d %.2f %.2f\n",stiction,pi,goal,ramp,ff,peak_u,peak_u/819.2,first,peak,m.rpm1*32./11/(3591./187));
}
int main(void){
    puts("threshold PI target ramp FF peak_raw peak_A first5_ms peak_rpm sensed355_rpm");
    for(int s=350;s<=500;s+=10){
        for(int pi=0;pi<=3;pi++)run(s,pi,18.364,200,0);
        run(s,0,18.364,200,1);
        run(s,0,40.4,200,0);
        run(s,0,40.4,587.65,1);
    }
}
