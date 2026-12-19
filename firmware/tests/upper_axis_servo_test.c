/* Host test: gcc -std=c11 -Wall -Wextra -Iupper_body tests/upper_axis_servo_test.c upper_body/axis_servo.c -lm */
#include <assert.h>
#include <math.h>
#include <stdio.h>

#include "axis_servo.h"

/* Verbatim control law of upper_r_drive_f405 1b92d742 MODE_POS (without the C610 IO). */
static float legacy(float *integ, float *cmd, float target, float pos, float vel, unsigned lim)
{
    const float dt = 0.001f, imax = 2000.0f, kp_pos = 4.0f, kp_vel = 15.0f, ki = 80.0f, ff = 0.0f,
                vmax = 100.0f, slew = 15000.0f, min_mm = -400.0f, max_mm = 400.0f;
    float r_ref = target;
    if (r_ref < min_mm) r_ref = min_mm;
    if (r_ref > max_mm) r_ref = max_mm;
    float v_ref = (r_ref - pos) * kp_pos;
    if (v_ref > vmax) v_ref = vmax;
    if (v_ref < -vmax) v_ref = -vmax;
    if ((lim & 2U) && v_ref > 0.0f) v_ref = 0.0f;
    if ((lim & 1U) && v_ref < 0.0f) v_ref = 0.0f;
    float v_err = v_ref - vel;
    float i_cand = *integ + ki * v_err * dt;
    float raw = ff + i_cand + kp_vel * v_err, desired;
    if (raw > imax) { if (v_err < 0.0f) *integ = i_cand; desired = imax; }
    else if (raw < -imax) { if (v_err > 0.0f) *integ = i_cand; desired = -imax; }
    else { *integ = i_cand; desired = raw; }
    float step = slew * dt;
    if (desired > *cmd + step) *cmd += step;
    else if (desired < *cmd - step) *cmd -= step;
    else *cmd = desired;
    return *cmd;
}

/* Verbatim R position-mode law of the deployed upper_rzs_drive_f405 5c09dce8 (defaults). */
static float deployed_r(float *integ, float *cmd, float target, float pos, float vel, unsigned lim)
{
    const float dt = 0.001f, imax = 3000.0f, vmax = 350.0f, kp_pos = 5.0f, kp_vel = 10.0f, ki = 25.0f,
                ff = 0.0f, coul = 380.0f, slew = 20000.0f, min_mm = -400.0f, max_mm = 400.0f;
    float v_ref = 0.0f, desired;
    int in_deadband = 0;
    float ref = target;
    if (ref < min_mm) ref = min_mm;
    if (ref > max_mm) ref = max_mm;
    float err = ref - pos;
    if (fabsf(err) < 0.25f && fabsf(vel) < 6.0f) { v_ref = 0.0f; in_deadband = 1; }
    else { v_ref = err * kp_pos; if (v_ref > vmax) v_ref = vmax; if (v_ref < -vmax) v_ref = -vmax; }
    if ((lim & 2U) && v_ref > 0.0f) { v_ref = 0.0f; if (*integ > 0.0f) *integ = 0.0f; }
    if ((lim & 1U) && v_ref < 0.0f) { v_ref = 0.0f; if (*integ < 0.0f) *integ = 0.0f; }
    if (in_deadband) { *integ *= 0.95f; desired = ff + *integ; }
    else {
        float c = 0.0f;
        if (v_ref > 2.0f) c = coul; else if (v_ref < -2.0f) c = -coul;
        float v_err = v_ref - vel;
        float i_cand = *integ + ki * v_err * dt;
        float raw = ff + c + i_cand + kp_vel * v_err;
        if (raw > imax) { if (v_err < 0.0f) *integ = i_cand; desired = imax; }
        else if (raw < -imax) { if (v_err > 0.0f) *integ = i_cand; desired = -imax; }
        else { *integ = i_cand; desired = raw; }
    }
    if (desired > imax) desired = imax;
    if (desired < -imax) desired = -imax;
    float step = slew * dt, d = desired - *cmd;
    if (d > step) d = step;
    if (d < -step) d = -step;
    *cmd += d;
    /* 5c09dce8 zeroes the integral outright here; the core keeps only the same-sign reset. */
    if ((lim & 2U) && *cmd > 0.0f) { *cmd = 0.0f; if (*integ > 0.0f) *integ = 0.0f; }
    if ((lim & 1U) && *cmd < 0.0f) { *cmd = 0.0f; if (*integ < 0.0f) *integ = 0.0f; }
    return *cmd;
}

int main(void)
{
    axis_servo_params p = {.dt_s = 0.001f, .out_max = 2000.0f, .slew_per_s = 15000.0f, .ff_const = 0.0f,
                           .kp_pos = 4.0f, .kp_vel = 15.0f, .ki_vel = 80.0f, .vmax_mm_s = 100.0f,
                           .accel_mm_s2 = 0.0f, .coulomb = 0.0f, .coulomb_band_mm_s = 1.0f, .ka = 5.0f,
                           .min_mm = -400.0f, .max_mm = 400.0f};
    axis_servo_state s;
    axis_servo_reset(&s, 0.0f);
    float integ = 0.0f, cmd = 0.0f, pos = 0.0f, vel = 0.0f;
    for (int k = 0; k < 3000; ++k) {
        float target = k < 1500 ? 120.0f : -30.0f;
        unsigned lim = (k % 700) < 5 ? 1U : 0U;
        float a = legacy(&integ, &cmd, target, pos, vel, lim);
        float b = axis_servo_step(&p, &s, AXIS_SERVO_POS, target, pos, vel, lim);
        assert(a == b);
        vel += 0.001f * (a * 0.05f - 2.0f * vel); /* crude plant only to vary the inputs */
        pos += 0.001f * vel;
    }

    /* Deployed 5c09dce8 R law: deadband hold, step Coulomb above 2 mm/s, limit clamp. */
    {
        axis_servo_params d = {.dt_s = 0.001f, .out_max = 3000.0f, .slew_per_s = 20000.0f, .kp_pos = 5.0f,
                               .kp_vel = 10.0f, .ki_vel = 25.0f, .vmax_mm_s = 350.0f, .coulomb = 380.0f,
                               .coulomb_min_mm_s = 2.0f, .deadband_mm = 0.25f, .deadband_vel_mm_s = 6.0f,
                               .deadband_decay = 0.95f, .limit_clamp = 1, .min_mm = -400.0f, .max_mm = 400.0f};
        axis_servo_state ds;
        axis_servo_reset(&ds, 0.0f);
        float di = 0.0f, dc = 0.0f, x = 0.0f, xv = 0.0f;
        for (int k = 0; k < 6000; ++k) {
            float target = k < 2000 ? 150.0f : (k < 4000 ? 150.2f : -20.0f);
            unsigned lim = (k > 5000 && x < -10.0f) ? 1U : 0U;
            float a = deployed_r(&di, &dc, target, x, xv, lim);
            float b = axis_servo_step(&d, &ds, AXIS_SERVO_POS, target, x, xv, lim);
            assert(fabsf(a - b) < 1e-3f);
            xv += 0.001f * (a * 0.04f - 3.0f * xv - (xv > 0.0f ? 8.0f : (xv < 0.0f ? -8.0f : 0.0f)));
            x += 0.001f * xv;
        }
    }

    /* Profile: reference reaches the goal without overshoot and respects vmax/accel. */
    p.accel_mm_s2 = 1000.0f;
    p.vmax_mm_s = 300.0f;
    axis_servo_reset(&s, 10.0f);
    float prev = 10.0f, peak = 0.0f;
    for (int k = 0; k < 3000; ++k) {
        axis_servo_step(&p, &s, AXIS_SERVO_PROFILE, 200.0f, s.ref_mm, s.ref_vel, 0U);
        assert(s.ref_mm >= prev - 1e-4f && s.ref_mm <= 200.0f + 1e-4f);
        assert(fabsf(s.ref_vel) <= 300.0f + 1e-3f);
        peak = fmaxf(peak, s.ref_vel);
        prev = s.ref_mm;
    }
    assert(s.ref_mm == 200.0f && s.ref_vel == 0.0f && peak > 150.0f);

    /* Coulomb term follows the velocity reference sign and saturates at the band. */
    p.coulomb = 300.0f;
    p.coulomb_band_mm_s = 10.0f;
    p.kp_vel = p.ki_vel = 0.0f;
    p.slew_per_s = 1e9f;
    axis_servo_reset(&s, 0.0f);
    assert(fabsf(axis_servo_step(&p, &s, AXIS_SERVO_VEL, 50.0f, 0.0f, 0.0f, 0U) - 300.0f) < 1e-3f);
    assert(fabsf(axis_servo_step(&p, &s, AXIS_SERVO_VEL, -5.0f, 0.0f, 0.0f, 0U) + 150.0f) < 1e-3f);
    assert(axis_servo_step(&p, &s, AXIS_SERVO_VEL, -5.0f, 0.0f, 0.0f, 1U) == 0.0f); /* min end blocks */
    assert((s.flags & AXIS_SERVO_FLAG_LIMIT_CLAMP) != 0U);

    /* Effort mode: clamping, slew limiting, and directional limit blocks. */
    p.out_max = 1000.0f;
    p.slew_per_s = 50000.0f; /* 50 units per 1 ms step */
    p.limit_clamp = 1;
    p.limit_hold = 0.0f;
    axis_servo_reset(&s, 25.0f);
    float eff = axis_servo_step(&p, &s, AXIS_SERVO_EFFORT, 1500.0f, 25.0f, 0.0f, 0U);
    assert(fabsf(eff - 50.0f) < 1e-4f);
    assert((s.flags & (AXIS_SERVO_FLAG_OUT_SAT | AXIS_SERVO_FLAG_SLEW_LIM)) ==
           (AXIS_SERVO_FLAG_OUT_SAT | AXIS_SERVO_FLAG_SLEW_LIM));
    eff = axis_servo_step(&p, &s, AXIS_SERVO_EFFORT, 100.0f, 25.0f, 0.0f, 2U);
    assert(fabsf(eff - 0.0f) < 1e-4f);
    assert((s.flags & AXIS_SERVO_FLAG_LIMIT_CLAMP) != 0U);

    /* Bumpless VEL -> PROFILE transition starts ref_mm at current pos_mm. */
    p.vmax_mm_s = 300.0f;
    p.accel_mm_s2 = 1000.0f;
    p.kp_pos = 4.0f;
    p.kp_vel = 15.0f;
    p.ki_vel = 80.0f;
    p.coulomb = 0.0f;
    p.deadband_mm = 0.5f;
    p.deadband_vel_mm_s = 5.0f;
    p.deadband_decay = 0.95f;
    axis_servo_reset(&s, 10.0f);
    axis_servo_step(&p, &s, AXIS_SERVO_VEL, 50.0f, 150.0f, 20.0f, 0U);
    assert(fabsf(s.ref_mm - 150.0f) < 1e-4f);
    axis_servo_step(&p, &s, AXIS_SERVO_PROFILE, 200.0f, 150.0f, 0.0f, 0U);
    assert(s.ref_mm >= 150.0f && s.ref_mm < 150.1f);

    /* Hold flag in deadband and zero-accel profile safety (no NaN). */
    p.accel_mm_s2 = 0.0f;
    axis_servo_reset(&s, 100.0f);
    float out_hold = axis_servo_step(&p, &s, AXIS_SERVO_PROFILE, 100.1f, 100.0f, 0.0f, 0U);
    assert(!isnan(out_hold));
    assert((s.flags & AXIS_SERVO_FLAG_HOLD) != 0U);

    /* Isolate the R inertia term in both directions. Its sign must reverse
     * during braking, and neither slew nor the end switch may be bypassed. */
    axis_servo_params inertia = {
        .dt_s = .001f, .out_max = 3000, .slew_per_s = 20000,
        .accel_mm_s2 = 500, .ka = 1.1f, .vmax_mm_s = 350,
        .min_mm = 0, .max_mm = 370, .limit_clamp = 1,
    };
    for (int sign = -1; sign <= 1; sign += 2) {
        axis_servo_reset(&s, 170);
        float goal = 170 + sign * 50;
        float high = 0, low = 0;
        for (int k = 0; k < 800; ++k) {
            float before = s.cmd;
            float cmd = axis_servo_step(&inertia, &s, AXIS_SERVO_PROFILE, goal,
                                        s.ref_mm, s.ref_vel, 0);
            assert(fabsf(cmd - before) <= 20.001f);
            high = fmaxf(high, sign * cmd);
            low = fminf(low, sign * cmd);
        }
        assert(s.ref_mm == goal && s.cmd == 0);
        assert(fabsf(high - 550) < .1f && fabsf(low + 550) < .1f);
        axis_servo_reset(&s, 170);
        unsigned end = sign > 0 ? 2U : 1U;
        assert(axis_servo_step(&inertia, &s, AXIS_SERVO_PROFILE, goal, 170, 0, end) == 0);
        assert(s.flags & AXIS_SERVO_FLAG_LIMIT_CLAMP);
    }

    puts("upper_axis_servo_test: ok");
    return 0;
}
