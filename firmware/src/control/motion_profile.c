#include "control/motion_profile.h"
#include <math.h>
float motion_profile_duration(float distance,float velocity,float acceleration) {
    float d=fabsf(distance);
    float tv=1.875f*d/velocity;
    float ta=sqrtf(5.773503f*d/acceleration);
    float duration=tv>ta?tv:ta;
    return duration>.2f?duration:.2f;
}
motion_sample_t motion_profile_sample(float start,float delta,float duration,float elapsed) {
    if(elapsed<=0)return (motion_sample_t){start,0,0};
    if(elapsed>=duration)return (motion_sample_t){start+delta,0,0};
    float u=elapsed/duration,u2=u*u,u3=u2*u;
    return (motion_sample_t){
        start+delta*u3*(10+u*(-15+6*u)),
        delta/duration*30*u2*(1-u)*(1-u),
        delta/(duration*duration)*60*u*(1-u)*(1-2*u)};
}
uint32_t motion_profile_selftest(void) {
    for(int sign=-1;sign<=1;sign+=2){
        float d=sign*90.0f,t=motion_profile_duration(d,360,2250);
        motion_sample_t previous=motion_profile_sample(23,d,t,0);
        for(unsigned i=0;i<=100;++i){
            motion_sample_t s=motion_profile_sample(23,d,t,t*i/100);
            if(!isfinite(s.position)||fabsf(s.velocity)>360.01f||fabsf(s.acceleration)>2250.1f)return 1;
            if(sign*(s.position-previous.position)<-.001f)return 2;
            previous=s;
        }
        motion_sample_t end=motion_profile_sample(23,d,t,t+1);
        if(fabsf(end.position-(23+d))>.001f||end.velocity||end.acceleration)return 3;
    }
    return 0;
}
