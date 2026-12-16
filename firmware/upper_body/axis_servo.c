#include "axis_servo.h"

#include <math.h>

static float clampf(float x, float lo, float hi)
{
    return x < lo ? lo : (x > hi ? hi : x);
}

void axis_servo_reset(axis_servo_state *s, float pos_mm)
{
    s->integral = 0.0f;
    s->cmd = 0.0f;
    s->ref_mm = pos_mm;
    s->ref_vel = 0.0f;
    s->ref_acc = 0.0f;
    s->v_ref = 0.0f;
}

/* Trapezoidal reference toward goal: accelerate at a, cruise at vmax, brake to stop at goal. */
static void profile_step(const axis_servo_params *p, axis_servo_state *s, float goal)
{
    float dt = p->dt_s, a = p->accel_mm_s2;
    float dist = goal - s->ref_mm;
    float brake = sqrtf(2.0f * a * fabsf(dist));
    float want = clampf(dist >= 0.0f ? brake : -brake, -p->vmax_mm_s, p->vmax_mm_s);
    float dv = a * dt;
    float prev = s->ref_vel;
    s->ref_vel = clampf(want, s->ref_vel - dv, s->ref_vel + dv);
    s->ref_acc = (s->ref_vel - prev) / dt;
    float next = s->ref_mm + s->ref_vel * dt;
    /* Snap when the step would cross the goal or the residual is below one accel step. */
    if ((goal - next) * dist <= 0.0f || (fabsf(dist) < 0.5f * dv * dt && fabsf(s->ref_vel) <= dv)) {
        s->ref_mm = goal;
        s->ref_vel = 0.0f;
        s->ref_acc = 0.0f;
    } else {
        s->ref_mm = next;
    }
}

float axis_servo_step(const axis_servo_params *p, axis_servo_state *s, int32_t mode,
                      float target, float pos_mm, float vel_mm_s, uint32_t limit_bits)
{
    float dt = p->dt_s, omax = p->out_max;
    float v_ref, afff = 0.0f;
    int hold = 0;
    if (mode == AXIS_SERVO_VEL) {
        v_ref = clampf(target, -p->vmax_mm_s, p->vmax_mm_s);
    } else {
        float goal = clampf(target, p->min_mm, p->max_mm);
        float vff = 0.0f, ref = goal;
        if (mode == AXIS_SERVO_PROFILE) {
            profile_step(p, s, goal);
            vff = s->ref_vel;
            ref = s->ref_mm;
            afff = p->ka * s->ref_acc;
        }
        float err = ref - pos_mm;
        if (vff == 0.0f && fabsf(err) < p->deadband_mm && fabsf(vel_mm_s) < p->deadband_vel_mm_s) {
            hold = 1;
            v_ref = 0.0f;
        } else {
            v_ref = clampf(vff + err * p->kp_pos, -p->vmax_mm_s, p->vmax_mm_s);
        }
    }
    if ((limit_bits & 2U) && v_ref > 0.0f) {
        v_ref = 0.0f;
        if (p->limit_clamp && s->integral > 0.0f) s->integral = 0.0f;
    }
    if ((limit_bits & 1U) && v_ref < 0.0f) {
        v_ref = 0.0f;
        if (p->limit_clamp && s->integral < 0.0f) s->integral = 0.0f;
    }
    s->v_ref = v_ref;

    float ff = p->ff_const + afff;
    float speed = fabsf(v_ref) - p->coulomb_min_mm_s;
    if (p->coulomb > 0.0f && speed > 0.0f) {
        float level = p->coulomb_band_mm_s > 0.0f ? clampf(speed / p->coulomb_band_mm_s, 0.0f, 1.0f) : 1.0f;
        ff += v_ref > 0.0f ? p->coulomb * level : -p->coulomb * level;
    }

    float v_err = v_ref - vel_mm_s;
    float i_cand = s->integral + p->ki_vel * v_err * dt;
    float raw = ff + i_cand + p->kp_vel * v_err;
    float desired;
    if (hold) {
        s->integral *= p->deadband_decay;
        desired = p->ff_const + s->integral;
    } else if (raw > omax) {
        if (v_err < 0.0f) s->integral = i_cand;
        desired = omax;
    } else if (raw < -omax) {
        if (v_err > 0.0f) s->integral = i_cand;
        desired = -omax;
    } else {
        s->integral = i_cand;
        desired = raw;
    }
    desired = clampf(desired, -omax, omax);
    float step = p->slew_per_s * dt;
    s->cmd = clampf(desired, s->cmd - step, s->cmd + step);
    if (p->limit_clamp) {
        if ((limit_bits & 2U) && s->cmd > p->limit_hold) {
            s->cmd = p->limit_hold;
            if (s->integral > 0.0f) s->integral = 0.0f;
        }
        if ((limit_bits & 1U) && s->cmd < 0.0f) {
            s->cmd = 0.0f;
            if (s->integral < 0.0f) s->integral = 0.0f;
        }
    }
    return s->cmd;
}
