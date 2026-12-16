#pragma once
#include "z_travel.h"
#include <math.h>

/* Supported, empty Z commissioning only. Relative motion, upward positive.
 * Torque output in the DM command field. No encoder or motor zero writes. */
enum { LIFT_TICKS=1250, LIFT_MAX_MNM=850, LIFT_KD_CODE=262 };
typedef enum { LIFT_RUN, LIFT_SETTLED, LIFT_REVERSE, LIFT_SPEED,
               LIFT_DISTANCE, LIFT_STUCK, LIFT_ENCODER } LiftResult;

typedef struct {
    ZTravel travel;
    float velocity, integral, effort, peak, previous_target;
    unsigned settled, saturated;
    bool sweep;
    unsigned stage;
} ZLift;

static inline LiftResult lift_feedback(ZLift *lift, uint16_t raw, uint32_t now)
{
    const uint32_t dt_us=now-lift->travel.stamp_us;
    float previous=z_travel_mm(&lift->travel);
    if (!lift->travel.initialized || dt_us<1000 || dt_us>8000 ||
        !z_travel_update(&lift->travel,raw,now)) return LIFT_ENCODER;
    float height=z_travel_mm(&lift->travel);
    float dt=dt_us*1e-6f;
    float speed=(height-previous)/dt;
    if (height < -.05f || height<lift->peak-.15f) return LIFT_REVERSE;
    if (height>10.5f) return LIFT_DISTANCE;
    if (fabsf(speed)>12.f) return LIFT_SPEED;
    lift->peak=fmaxf(lift->peak,height);
    lift->velocity+=.5f*(speed-lift->velocity);
    const float remaining=10.f-height;
    /* PI on speed, taper the reference over the last millimetre. Ramp
     * upward effort from zero and allow immediate unloading on acceleration. */
    float cruise=5.f;
    if (lift->sweep) {
        if (height>=7.f) lift->stage=2;
        else if (height>=3.f && !lift->stage) lift->stage=1;
        const float speeds[]={4.f,5.f,4.5f};
        cruise=speeds[lift->stage];
    }
    float target=fminf(cruise,fmaxf(0.f,remaining*5.f));
    float error=target-lift->velocity;
    float limit=LIFT_MAX_MNM*.001f;
    float change=.6f*dt;
    float upper=fminf(limit,lift->effort+change);
    /* Release the torque needed to overcome damping as the speed request falls. */
    float release=fmaxf(0,lift->previous_target-target)*(LIFT_KD_CODE*5.f/4095)/15.279f;
    lift->previous_target=target;
    float candidate=fminf(limit,fmaxf(0,lift->integral-release+.105f*error*dt));
    float demand=candidate+.006f*error;
    if (demand>upper && error>0) candidate=fmaxf(lift->integral,upper-.006f*error);
    lift->integral=candidate;
    lift->effort=fminf(upper,fmaxf(0.f,demand));
    lift->saturated=(lift->effort>=limit-.001f && fabsf(lift->velocity)<.2f)
                    ? lift->saturated+1 : 0;
    if (lift->saturated>=50) return LIFT_STUCK;
    lift->settled=(fabsf(remaining)<=.10f && fabsf(lift->velocity)<.5f)
                  ? lift->settled+1 : 0;
    return lift->settled>=30 ? LIFT_SETTLED : LIFT_RUN;
}
