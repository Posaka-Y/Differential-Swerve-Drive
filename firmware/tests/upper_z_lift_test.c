#include "z_lift.h"
#include <assert.h>
#include <stdio.h>

static void run(float mass, float drag, float load, float effective_mass, bool report)
{
    ZLift lift={0};
    unsigned origin=32767, stamp=0;
    assert(z_travel_update(&lift.travel,origin,stamp));
    float height=0, velocity=0, peak_speed=0;
    LiftResult result=LIFT_RUN;
    unsigned i=0;
    for (; i<LIFT_TICKS && result==LIFT_RUN; ++i) {
        float torque=lift.effort;
        for (unsigned sub=0;sub<4;++sub) {
            float kd=LIFT_KD_CODE*5.f/4095;
            float applied=torque-kd*(velocity/.015279f+200.f/4095);
            float force=applied*.90f/.015279f-mass*9.80665f-load;
            /* Simulate a short stick/slip near the first measured plateau. */
            if (load<0 && height>=.0013f && height<.00131f && torque<.73f) velocity=0;
            else velocity=fmaxf(0,velocity+.001f*(force-drag*velocity)/effective_mass);
            height+=.001f*velocity;
        }
        peak_speed=fmaxf(peak_speed,velocity);
        uint16_t raw=(uint16_t)(origin-(int)lroundf(height*3348164.46f));
        stamp+=4000;
        result=lift_feedback(&lift,raw,stamp);
        assert(lift.effort>=0 && lift.effort<=.85001f && lift.effort-torque<.00241f);
        if (report) printf("%u,%.6f,%.6f,%.6f\n",stamp,height*1000,velocity*1000,torque);
    }
    fprintf(stderr,"mass %.2f drag %.2f load %.2f effective %.2f result %d cycles %u travel %.3f mm peak %.3f mm/s\n",
            mass,drag,load,effective_mass,result,i,height*1000,peak_speed*1000);
    assert(result==LIFT_SETTLED && fabsf(height-.010f)<.00011f);
}

int main(void)
{
    puts("time_us,simulated_height_mm,simulated_speed_mm_s,command_nm");
    run(3.751846f,6,0,3.751846f,true);
    run(3.751846f,15,6,8,false);
    run(3.751846f,6,-4,6,false);
    run(3.751846f,6,0,14,false);
    ZLift z={0};
    assert(z_travel_update(&z.travel,32767,0));
    for (unsigned i=1;i<600;++i) {
        LiftResult result=lift_feedback(&z,32767,i*4000);
        if (result==LIFT_STUCK) break;
        assert(result==LIFT_RUN && i<599);
    }
    assert(lift_feedback(&z,32767,z.travel.stamp_us+12000)==LIFT_ENCODER);
    z=(ZLift){0};
    assert(z_travel_update(&z.travel,32767,0));
    assert(lift_feedback(&z,32500,4000)==LIFT_SPEED);
    assert(lift_feedback(&z,33000,8000)==LIFT_REVERSE);
}
