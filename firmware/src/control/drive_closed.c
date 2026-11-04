#include "control/drive_closed.h"
#include "config/unit_control_defaults.h"
#include "control/motion_profile.h"
#include <math.h>

void drive_closed_init(drive_closed_t *s) {
    *s=(drive_closed_t){0};
    unit_controller_init(&s->controller,&unit_controller_bench_defaults);
    (void)drive_closed_configure(s,11);
}
bool drive_closed_configure(drive_closed_t *s,uint8_t profile) {
    if(s->used||s->active||profile>11)return false;
    unit_controller_init(&s->controller,&unit_controller_bench_defaults);
    s->profile=profile;
    s->controller.config.steer_position_friction_gain=0; /* Mechanical snag repaired. */
    if(profile>=2&&profile<=4){
        s->controller.config.steer_brake_kp_multiplier=2;
        s->controller.config.steer_decel_ff_current_per_mode_rpm_per_s=2.5f;
    }
    if(profile>=3)s->controller.config.drive_mode_ki=100;
    if(profile==4){
        s->controller.config.drive_mode_ki=50;
        s->controller.config.drive_integral_floor_current=0;
    }
    if(profile>=6)s->controller.config.steer_decel_ff_current_per_mode_rpm_per_s=1.0f;
    if(profile==7)s->controller.config.steer_brake_kp_multiplier=1.5f;
    if(profile>=8){
        s->controller.config.drive_integral_floor_current=0;
        s->controller.config.drive_mode_kp=profile==10?90:60;
        s->controller.config.drive_mode_ki=profile==8?50:100;
    }
    if(profile==11){s->controller.config.drive_mode_kp=90;s->controller.config.drive_mode_ki=100;}
    unit_controller_set_uniform_steer_gain_schedule(&s->controller);
    unit_controller_set_uniform_steer_brake_kp_schedule(&s->controller);
    return true;
}
void drive_closed_stop(drive_closed_t *s,uint8_t reason) {
    s->active=false;s->used=true;s->reason=reason;
    unit_controller_reset(&s->controller);
    s->output=(unit_control_output_t){0};
}
bool drive_closed_start(drive_closed_t *s,uint32_t now,uint32_t seq,
                        int32_t wheel,int32_t delta,uint32_t duration,
                        const drive_jog_inputs_t *in) {
    if(s->used||!seq||wheel < -600000||wheel > 600000||delta < -90000||delta > 90000||
       duration<1500||duration>90000||!in->link||!in->sensors||!in->bus_ok||
       in->rpm1 < -19||in->rpm1>19||in->rpm2 < -19||in->rpm2>19)return false;
    float steer_duration=motion_profile_duration((float)delta/1000,360,2250);
    float wheel_duration=motion_profile_duration((float)wheel/1000,300,1500);
    uint32_t stop_window=1000;
    if(s->profile){
        uint32_t wheel_ms=(uint32_t)ceilf(wheel_duration*1000);
        if(wheel_ms>stop_window)stop_window=wheel_ms;
        if(duration<=stop_window||(float)(duration-stop_window)*.001f<wheel_duration||
           (float)(duration-stop_window)*.001f<steer_duration)return false;
    }
    s->used=s->active=true;s->reason=JOG_ACTIVE;s->sequence=seq;
    s->started=now;s->duration=duration;s->wheel_rpm=(float)wheel/1000.0f;
    s->segment_started=now;s->last_update_sequence=seq;
    s->last_update_wheel=wheel;s->last_update_angle=delta;s->wheel_start_rpm=0;
    /* Fresh measured angle, with a relative goal. No jump to Flash zero. */
    s->steer_target_deg=(float)in->angle_counts*360.0f/4096.0f+(float)delta/1000.0f;
    s->steer_start_deg=(float)in->angle_counts*360.0f/4096.0f;
    s->origin_steer_deg=s->steer_start_deg;
    s->steer_delta_deg=(float)delta/1000.0f;
    s->steer_duration=steer_duration;s->wheel_duration=wheel_duration;
    s->stop_window_ms=stop_window;
    unit_controller_reset(&s->controller);
    unit_controller_set_target(&s->controller,s->wheel_rpm,s->steer_target_deg);
    return true;
}
bool drive_closed_retarget(drive_closed_t *s,uint32_t now,uint32_t seq,
                          int32_t wheel,int32_t offset,const drive_jog_inputs_t *in) {
    if(!s->active||!in->link||!in->sensors||!in->bus_ok||!seq||
       wheel < -600000||wheel>600000||offset < -90000||offset>90000)return false;
    if(seq==s->last_update_sequence)
        return wheel==s->last_update_wheel&&offset==s->last_update_angle;
    if(seq<s->last_update_sequence)return false;
    uint32_t elapsed=now-s->started;
    float segment=(float)(now-s->segment_started)*.001f;
    if(segment<s->steer_duration||segment<s->wheel_duration||
       elapsed>=s->duration-s->stop_window_ms)return false;
    float next_wheel=(float)wheel/1000.0f;
    float next_angle=s->origin_steer_deg+(float)offset/1000.0f;
    float wheel_t=motion_profile_duration(next_wheel-s->wheel_rpm,300,1500);
    float steer_t=motion_profile_duration(next_angle-s->steer_target_deg,360,2250);
    uint32_t stop_ms=s->profile?(uint32_t)ceilf(motion_profile_duration(next_wheel,300,1500)*1000):1000;
    if(stop_ms<1000)stop_ms=1000;
    uint32_t remaining=s->duration-elapsed;
    if(remaining<=stop_ms||(float)(remaining-stop_ms)*.001f<wheel_t||
       (float)(remaining-stop_ms)*.001f<steer_t)return false;
    /* Previous references are at rest: keep P/I states and join continuously.
     * The run start/deadline and one-shot latch are never renewed by updates. */
    s->wheel_start_rpm=s->wheel_rpm;s->wheel_rpm=next_wheel;s->wheel_duration=wheel_t;
    s->steer_start_deg=s->steer_target_deg;s->steer_target_deg=next_angle;
    s->steer_delta_deg=next_angle-s->steer_start_deg;s->steer_duration=steer_t;
    s->stop_window_ms=stop_ms;s->segment_started=now;s->last_update_sequence=seq;
    s->last_update_wheel=wheel;s->last_update_angle=offset;
    return true;
}
void drive_closed_step(drive_closed_t *s,uint32_t now,uint32_t period,
                       const drive_jog_inputs_t *in,int16_t *m1,int16_t *m2) {
    *m1=*m2=0;if(!s->active)return;
    uint32_t elapsed=now-s->started;
    uint32_t segment_elapsed=now-s->segment_started;
    if(!in->link)drive_closed_stop(s,JOG_LINK);
    else if(!in->sensors)drive_closed_stop(s,JOG_SENSOR);
    else if(!in->bus_ok)drive_closed_stop(s,JOG_BUS);
    else if(in->rpm1<=-6000||in->rpm1>=6000||in->rpm2<=-6000||in->rpm2>=6000)
        drive_closed_stop(s,JOG_SPEED);
    else if(!period||period>5)drive_closed_stop(s,JOG_TIMING);
    else if(elapsed>=s->duration)drive_closed_stop(s,JOG_DONE);
    if(!s->active)return;
    unit_measurement_t measurement={
        .steer_deg=(float)in->angle_counts*360.0f/4096.0f,
        .motor1_rpm=(float)in->rpm1/19.0f,
        .motor2_rpm=(float)in->rpm2/19.0f};
    /* Reserve at least one second, extended when the complete ramp needs it. */
    float wheel=elapsed>=s->duration-s->stop_window_ms?0.0f:s->wheel_rpm;
    float steer=s->steer_target_deg,rate=0,accel=0,wheel_accel=0;
    if(s->profile){
        motion_sample_t angle=motion_profile_sample(s->steer_start_deg,s->steer_delta_deg,
            s->steer_duration,(float)segment_elapsed*.001f);
        steer=angle.position;rate=angle.velocity/6.0f;accel=angle.acceleration/6.0f;
        bool stopping=elapsed>=s->duration-s->stop_window_ms;
        float wheel_t=stopping?motion_profile_duration(s->wheel_rpm,300,1500):s->wheel_duration;
        motion_sample_t speed=motion_profile_sample(stopping?s->wheel_rpm:s->wheel_start_rpm,
            stopping?-s->wheel_rpm:s->wheel_rpm-s->wheel_start_rpm,wheel_t,
            (float)(stopping?elapsed-(s->duration-s->stop_window_ms):segment_elapsed)*.001f);
        wheel=speed.position;
        wheel_accel=speed.velocity;
    }
    s->steer_reference_deg=steer;s->wheel_accel_reference=wheel_accel;
    unit_controller_set_target(&s->controller,wheel,steer);
    if(s->profile==11){
        float blend=fabsf(wheel)/30.0f;if(blend>1)blend=1;
        /* Bumpless: change future P/I gains, never rewrite stored integrals.
         * Profiled reference makes this schedule continuous through start/stop. */
        s->controller.config.drive_mode_kp=90-30*blend;
        s->controller.config.drive_mode_ki=100-50*blend;
    }
    unit_controller_set_steer_rate_ff_rpm(&s->controller,rate);
    unit_controller_set_steer_accel_ff_rpm_per_s(&s->controller,accel);
    unit_controller_update(&s->controller,&measurement,(float)period*.001f,&s->output);
    if(!isfinite(s->output.angle_error_deg)||fabsf(s->output.angle_error_deg)>120.0f){
        drive_closed_stop(s,JOG_ANGLE);return;
    }
    *m1=s->output.motor1_current;*m2=s->output.motor2_current;
}
uint32_t drive_closed_selftest(void) {
    if(motion_profile_selftest())return 20;
    drive_closed_t s;drive_closed_init(&s);
    drive_jog_inputs_t in={true,true,true,0,0,-242};int16_t a,b;
    if(drive_closed_start(&s,0,1,600001,0,4000,&in))return 1;
    if(drive_closed_start(&s,0,1,0,90001,4000,&in))return 2;
    if(drive_closed_start(&s,0,1,300000,0,1500,&in))return 23;
    if(!drive_closed_start(&s,UINT32_MAX-999,1,30000,45000,4000,&in))return 3;
    if(drive_closed_configure(&s,0))return 21;
    if(fabsf(s.steer_target_deg-(45.0f-242.0f*360.0f/4096.0f))>.0001f)return 4;
    const uint32_t times[]={0,1,2,2998,2999,3000,3998,3999};
    for(unsigned n=0;n<sizeof(times)/sizeof(times[0]);++n){
        drive_closed_step(&s,(UINT32_MAX-999)+times[n],1,&in,&a,&b);
        if(a < -4000||a>4000||b < -4000||b>4000)return 5;
    }
    drive_closed_step(&s,3000,1,&in,&a,&b);
    if(a||b||s.active||s.reason!=JOG_DONE)return 6;
    if(drive_closed_start(&s,3001,2,0,0,4000,&in))return 7;
    for(unsigned k=0;k<4;++k){
        drive_closed_init(&s);in=(drive_jog_inputs_t){true,true,true,0,0,0};
        if(!drive_closed_start(&s,0,1,30000,0,4000,&in))return 8;
        if(k==0)in.link=false;
        if(k==1)in.sensors=false;
        if(k==2)in.bus_ok=false;
        if(k==3)in.rpm1=6000;
        drive_closed_step(&s,1,1,&in,&a,&b);if(a||b||s.active)return 9+k;
        in=(drive_jog_inputs_t){true,true,true,0,0,0};
        drive_closed_step(&s,2,1,&in,&a,&b);if(a||b||s.active)return 13+k;
    }
    drive_closed_t other;drive_closed_init(&s);drive_closed_init(&other);
    drive_closed_configure(&s,0);drive_closed_configure(&other,0);
    s.controller.config.steer_position_friction_gain=1;
    other.controller.config.steer_position_friction_gain=1;
    in=(drive_jog_inputs_t){true,true,true,0,0,2276};
    drive_closed_start(&s,0,1,0,10000,4000,&in);
    drive_closed_step(&s,1,1,&in,&a,&b);
    int16_t c,d;in.angle_counts-=4096;
    drive_closed_start(&other,0,1,0,10000,4000,&in);
    drive_closed_step(&other,1,1,&in,&c,&d);
    if(a!=c||b!=d)return 22;
    drive_closed_init(&s);in=(drive_jog_inputs_t){true,true,true,0,0,0};
    if(!drive_closed_start(&s,0,1,300000,90000,4000,&in))return 24;
    if(s.stop_window_ms<1875)return 25;
    drive_closed_step(&s,3999,1,&in,&a,&b);
    if(fabsf(s.controller.target.target_wheel_rpm)>.01f)return 26;
    drive_closed_init(&s);
    if(!drive_closed_start(&s,0,1,30000,0,4000,&in))return 27;
    drive_closed_step(&s,0,1,&in,&a,&b);
    if(s.controller.config.drive_mode_kp!=90||s.controller.config.drive_mode_ki!=100)return 28;
    drive_closed_step(&s,1000,1,&in,&a,&b);
    if(s.controller.config.drive_mode_kp!=60||s.controller.config.drive_mode_ki!=50)return 29;
    float integral=s.controller.drive_mode_integral;
    drive_closed_step(&s,3999,1,&in,&a,&b);
    if(fabsf(s.controller.drive_mode_integral-integral)>.0001f)return 30;
    drive_closed_init(&s);
    if(s.controller.config.steer_position_friction_gain!=0)return 39;
    if(!drive_closed_start(&s,0,100,60000,0,90000,&in))return 31;
    if(drive_closed_retarget(&s,10,101,150000,45000,&in))return 32;
    if(!drive_closed_retarget(&s,3000,101,150000,45000,&in))return 33;
    if(s.started||s.duration!=90000||s.segment_started!=3000)return 34;
    if(!drive_closed_retarget(&s,3100,101,150000,45000,&in)||s.segment_started!=3000)return 35;
    if(drive_closed_retarget(&s,3100,101,150001,45000,&in))return 36;
    if(drive_closed_retarget(&s,89000,102,0,0,&in))return 37;
    drive_closed_stop(&s,JOG_STOP);
    if(drive_closed_retarget(&s,90000,103,0,0,&in))return 38;
    return 0;
}
