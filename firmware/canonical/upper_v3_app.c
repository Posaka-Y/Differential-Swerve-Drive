#include "upper_v3_app.h"
#include "generated/robot_constants.h"
#include <stddef.h>
#include <math.h>

static const axis_servo_params z = {
    .dt_s=.001f,.out_max=2000,.slew_per_s=12000,.ff_const=340,
    .kp_pos=4,.kp_vel=18,.ki_vel=60,.vmax_mm_s=35,.limit_clamp=1,.limit_hold=340,
    .min_mm=1000*DSD_UPPER_BODY_URDF_LIMITS_Z_M_0,.max_mm=1000*DSD_UPPER_BODY_URDF_LIMITS_Z_M_1
};
static const axis_servo_params r = {
    .dt_s=.001f,.out_max=3000,.slew_per_s=20000,.kp_pos=5,.kp_vel=100,.ki_vel=25,
    .vmax_mm_s=35,.limit_clamp=1,.min_mm=1000*DSD_UPPER_BODY_URDF_LIMITS_R_M_0,
    .max_mm=1000*DSD_UPPER_BODY_URDF_LIMITS_R_M_1
};

bool upper_app_init(upper_app_t *a, upper_io_t io, int16_t floor)
{
    *a=(upper_app_t){.io=io};
    return upper_init(&a->core,floor);
}

static void inhibit(upper_app_t *a, upper_feedback_t m)
{
    bool released=!a->fresh && !a->core.home_held;
    a->fresh=false;
    a->output=upper_step(&a->core,NULL,m);
    if (released) a->core.home_held=false;
    axis_servo_reset(&a->z,m.z_01mm*.1f);
    axis_servo_reset(&a->r,m.r_01mm*.1f);
    a->io.actuate(false,0,0,0);
}

bool upper_rx(upper_app_t *a, uint32_t ms, uint16_t id, const uint8_t *data, uint8_t dlc)
{
    can1_payload_t p;
    if (id!=CAN1_UPPER_GOAL || !can1_decode(id,data,dlc,&p)) return false;
    if ((p.goal.flags & ~(CAN1_ENABLE|CAN1_HOME)) || !(p.goal.flags & CAN1_ENABLE) ||
        p.goal.gripper_cmd>CAN1_GRIP_OPEN) {
        inhibit(a,(upper_feedback_t){0});
        // An explicit disabled goal releases HOME. A timeout or ESTOP does not.
        if (!p.goal.flags) a->core.home_held=false;
        return false;
    }
    if (a->fresh && loss_stage(LOSS_UPPER_GOAL,ms-a->received)==LINK_STOP)
        inhibit(a,(upper_feedback_t){0});
    a->goal=p.goal;
    a->fresh=true;
    a->received=ms;
    return true;
}

void upper_tick(upper_app_t *a, uint32_t ms, upper_feedback_t m, float vz, float vr, bool valid)
{
    const uint8_t limits=m.limits;
    const bool measured=valid && isfinite(vz) && isfinite(vr);
    const loss_stage_t fb=loss_sample(&a->feedback,LOSS_UPPER_FEEDBACK,ms,measured);
    const loss_stage_t goal=loss_stage(LOSS_UPPER_GOAL,ms-a->received);
    if (fb==LINK_STOP || (a->last && loss_stage(LOSS_UPPER_FEEDBACK,ms-a->last)==LINK_STOP) ||
        !a->fresh || goal==LINK_STOP ||
        (a->core.homing && ms-a->homing_start>=45000) ||
        ((limits&5)==5) || ((limits&10)==10)) inhibit(a,m);
    else if (!measured) {
        if (fb==LINK_BRAKE) a->io.actuate(true,0,0,a->output.pulse_us);
        return;
    } else if (ms%10==0 && goal==LINK_OK) {
        bool was_homing=a->core.homing;
        a->output=upper_step(&a->core,&a->goal,m);
        if (!was_homing && a->core.homing) a->homing_start=ms;
    }
    a->last=ms;
    upper_output_t *o=&a->output;
    if (o->enabled) {
        bool home=(o->state.state_guard & ~UPPER_GUARD)==UPPER_HOMING;
        // Before the switches establish absolute origins, seek by velocity.
        int mode=home ? AXIS_SERVO_VEL : AXIS_SERVO_POS;
        float tz=o->z_01mm*.1f, tr=o->r_01mm*.1f;
        if (home) {
            tz=tr=0;
            if (!(o->state.state_guard & UPPER_GUARD)) {
                if (a->core.phase==0) tz=z.vmax_mm_s;
                if (a->core.phase==1) tr=-r.vmax_mm_s;
                if (a->core.phase==2 && (limits&UPPER_R_MIN)) tz=-z.vmax_mm_s;
            }
        }
        if (goal==LINK_BRAKE) { mode=AXIS_SERVO_VEL; tz=tr=0; }
        float up=axis_servo_step(&z,&a->z,mode,tz,m.z_01mm*.1f,vz,
                                 ((limits&UPPER_Z_MIN)?1:0)|((limits&UPPER_Z_MAX)?2:0));
        float out=axis_servo_step(&r,&a->r,mode,tr,m.r_01mm*.1f,vr,
                                  ((limits&UPPER_R_MIN)?1:0)|((limits&UPPER_R_MAX)?2:0));
        if ((o->state.state_guard&UPPER_GUARD) && out>0) a->r.cmd=out=0;
        if (home && a->core.phase==2 && !(limits&UPPER_R_MIN) && up<0) a->z.cmd=up=0;
        a->io.actuate(true,lroundf(up),lroundf(out),home ? 0 : o->pulse_us);
    } else if (a->fresh) a->io.actuate(false,0,0,0);
    if (ms%20==0) {
        can1_payload_t p={.state=o->state};
        uint8_t data[8];
        if (!can1_encode(CAN1_UPPER_STATE,&p,data) || !a->io.send(CAN1_UPPER_STATE,data)) ++a->drops;
    }
}
