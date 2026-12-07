/* Closed-loop drive-mode simulation of the RC profile against a Coulomb +
 * viscous plant (motor-output rpm, C620 raw current). Plants are rough fits
 * of 2026-11-15/16 logs: ground (dev10 r01) vs floating bench. The point is
 * the relative change from the dev10 profile, not absolute accuracy. */
#include "control/drive_rc.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

typedef struct { float j, stat, kin, visc; } plant_t;   /* raw per (mode rpm/s), raw, raw, raw/mode rpm */
typedef struct { float t50, t90, overshoot_wheel_rpm, final_err; } result_t;

static result_t run(const plant_t *p, int dev10, float wheel_target, float seconds) {
    static drive_closed_t c;
    drive_rc_configure(&c);
    if (dev10) {
        c.controller.config.drive_coulomb_ff_current = 0;
        c.controller.config.drive_viscous_ff_current_per_mode_rpm = 0;
        c.controller.config.drive_accel_ff_current_per_mode_rpm_per_s = 0;
        c.controller.config.drive_onset_integral_clamp_current = 400;
        c.controller.config.drive_stuck_ki_multiplier = 0;
    }
    unit_controller_reset(&c.controller);
    float w = 0;  /* drive-mode rpm (motor output) */
    result_t r = {-1, -1, 0, 0};
    const float ratio = 32.0f / 11.0f, dt = .001f;
    for (int k = 0; k < (int)(seconds / dt); ++k) {
        float blend = fminf(fabsf(wheel_target) / 30, 1);  /* same RC gain blend */
        c.controller.config.drive_mode_kp = 90 - 30 * blend;
        c.controller.config.drive_mode_ki = 100 - 50 * blend;
        unit_controller_set_target(&c.controller, wheel_target, 0);
        unit_measurement_t m = {.steer_deg = 0, .motor1_rpm = w, .motor2_rpm = -w};
        unit_controller_update(&c.controller, &m, dt, &c.output);
        float i = (c.output.motor1_current - c.output.motor2_current) * .5f;
        float fr;
        if (fabsf(w) < .5f) {                       /* stuck: static friction holds */
            if (fabsf(i) <= p->stat) { w = 0; fr = i; } else fr = (i > 0 ? 1 : -1) * p->kin;
        } else fr = (w > 0 ? 1 : -1) * p->kin + p->visc * w;
        if (fabsf(w) >= .5f || fabsf(i) > p->stat) w += (i - fr) / p->j * dt;
        float wheel = w * ratio, tt = (k + 1) * dt;
        if (r.t50 < 0 && wheel >= .5f * wheel_target) r.t50 = tt;
        if (r.t90 < 0 && wheel >= .9f * wheel_target) r.t90 = tt;
        if (wheel - wheel_target > r.overshoot_wheel_rpm) r.overshoot_wheel_rpm = wheel - wheel_target;
        r.final_err = wheel_target - wheel;
    }
    return r;
}

int main(void) {
    const plant_t ground = {8, 1600, 1300, 15}, floating = {2.5f, 300, 200, 1};
    const float targets[] = {15, 30, 66, 136};
    for (unsigned n = 0; n < 4; ++n) {
        float tg = targets[n];
        result_t g10 = run(&ground, 1, tg, 4), g11 = run(&ground, 0, tg, 4);
        result_t f10 = run(&floating, 1, tg, 4), f11 = run(&floating, 0, tg, 4);
        printf("target %5.1f  ground t50 dev10 %.2fs dev11 %.2fs | t90 %.2f/%.2f | ground overshoot %.1f | floating overshoot %.1f/%.1f rpm t90 %.2f/%.2f\n",
               tg, g10.t50, g11.t50, g10.t90, g11.t90, g11.overshoot_wheel_rpm, f10.overshoot_wheel_rpm, f11.overshoot_wheel_rpm, f10.t90, f11.t90);
        /* Ground: dev11 reaches half speed within 0.5s at every target and is faster than dev10. */
        fflush(stdout); assert(g11.t50 > 0 && g11.t50 < .5f);
        assert(g10.t50 < 0 || g11.t50 < g10.t50);
        assert(fabsf(g11.final_err) < .05f * tg + 1);
        /* Floating: FF sized for ground must not run away: overshoot bounded, still settles. */
        assert(f11.overshoot_wheel_rpm < .25f * tg + 10);
        assert(g11.overshoot_wheel_rpm < .25f * tg + 10);
        assert(fabsf(f11.final_err) < .05f * tg + 1);
    }
    puts("drive_ff_sim_test PASS: ground breakaway faster than dev10, floating overshoot bounded");
    return 0;
}
