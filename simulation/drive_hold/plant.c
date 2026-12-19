// Offline plant for the DEV6 drive application. All I/O stays in memory.
#include "drive_v3_app.h"
#include <math.h>
#include <stddef.h>
#include <stdlib.h>

static bool send_frame(void *ctx, uint16_t id, const void *data, uint8_t len) {
    (void)ctx;
    (void)id;
    (void)data;
    (void)len;
    return true;
}
static bool current(void *ctx, int16_t a, int16_t b) {
    (void)ctx;
    (void)a;
    (void)b;
    return true;
}

// Independent post-reduction motor shafts, in rpm and current-command units.
// Static friction balances sub-threshold effort at zero velocity.
static double shaft(double w, double u, double inertia, double fs, double fc, double visc) {
    if (w == 0 && fabs(u) <= fs)
        return 0;
    double drag = copysign(fc, w == 0 ? u : w) + visc * w;
    double next = w + .001 * (u - drag) / inertia;
    if (next * w < 0 && fabs(u) <= fs)
        return 0;
    return next;
}

// Rows of ref are 5 ms V3 trajectory fields, without the network header.
// Noise is an angle error in degrees, repeated exactly across all variants.
int run_unit(int id, int count, const int32_t ref[][5], const double *noise, const double *p,
             double out[][16]) {
    const double step = 360. / 4096;
    double angle = ref[0][0] * .001 + p[6], w[2] = {0}, effort[2] = {0}, hist[2][5] = {{0}};
    drive_app_t a;
    drive_init(&a, (drive_io_t){NULL, send_frame, current}, id, 2);
    drive_v2_request_t req = {1, 1, 2, 1, 0};
    drive_rx(&a, 0, V2_PREPARE + id, &req, sizeof req);
    for (int ms = 0; ms < 5 * count; ms++) {
        if (ms % 5 == 0) {
            const int32_t *r = ref[ms / 5];
            const uint32_t seq = ms / 5 + 1;
            drive_v2_trajectory_t t = {1, 1, seq, 5000, r[0], r[1], r[2], r[3], r[4], 0};
            drive_v2_commit_t c = {1, 1, seq, ms * 1000u};
            drive_rx(&a, ms, V2_TRAJECTORY + id, &t, sizeof t);
            drive_rx(&a, ms, V2_COMMIT, &c, sizeof c);
            if (!ms) {
                req.flags = 1;
                drive_rx(&a, 0, V2_PERMISSION + id, &req, sizeof req);
            }
            if (a.active.sequence != seq)
                return 1;
        }
        // Equivalent 6-point slope FIR on the preceding five velocity intervals.
        int16_t rpm[2];
        for (int j = 0; j < 2; j++) {
            static const int weight[] = {5, 8, 9, 8, 5};
            double sum = 0;
            for (int k = 0; k < 5; k++)
                sum += weight[k] * hist[j][(ms + 4 - k) % 5];
            rpm[j] = lround(sum * 19 / 35);
            a.motor[j].good_ms = ms;
        }
        drive_sample_t m = {.steer_deg = step * round((angle + noise[ms]) / step),
                            .rpm1 = rpm[0],
                            .rpm2 = rpm[1],
                            .calibrated = true,
                            .amt_ok = true,
                            .motors_ok = true};
#if defined(DSD_SIL_REVERSAL_RELEASE) && !defined(DSD_USE_APP_PERMIT)
        // Only these nominal, unloaded trials qualify. No external command path.
        a.controller.reversal_permitted = a.permitted && !a.local_stop && !a.braking && !a.rejoin &&
                                          !a.errors && ms - a.committed_ms < 5;
#endif
#ifdef DSD_SIL_HOLD
        // No external force in this bench. A new permission is necessary every tick.
        a.controller.hold_permitted = a.permitted && !a.braking && !a.rejoin && !a.errors;
        a.controller.hold_bias_raw = 0;
#endif
        drive_tick(&a, ms, m);
        if (!a.permitted || a.errors || a.braking || a.rejoin)
            return 2;
        unit_control_output_t *o = &a.output;
        double d = (o->motor1_current - o->motor2_current) * .5;
        double s = (o->motor1_current + o->motor2_current) * .5;
        if (fabs(d) + fabs(s) > 4000.0 || !isfinite(angle))
            return 3;
        double *v = out[ms];
        v[0] = a.controller.target.target_wheel_rpm;
        v[1] = (w[0] - w[1]) * 16 / 11;
        v[2] = remainder(a.controller.target.target_steer_deg - angle, 360.);
        v[3] = s;
        v[4] = d;
        v[5] = a.controller.drive_mode_integral;
        v[6] = o->torque_scaling_active;
        v[7] = 0;
#ifdef DSD_SIL_REVERSAL_RELEASE
        v[7] = a.controller.reversal.delta_raw;
#endif
        v[8] = w[0];
        v[9] = w[1];
        v[10] = o->steer_mode_integral;
        v[11] = o->steer_mode_current_unsaturated;
        v[12] = o->steer_mode_current_applied;
        // Before shared scaling, remove the bounded steer PI and acceleration FF.
        const double steer_pi = o->scheduled_steer_mode_kp *
            (o->steer_mode_target_rpm - a.controller.steer_mode_filtered_rpm) + v[10];
        const double limit = a.controller.config.current_limit;
        v[13] = v[11] - o->steer_accel_ff_current -
            fmax(-limit, fmin(limit, steer_pi));
        for (int j = 0; j < 2; j++) {
            double scale = 1 + (j ? -p[5] : p[5]);
            effort[j] += ((j ? o->motor2_current : o->motor1_current) - effort[j]) / p[4];
            v[14 + j] = effort[j];
            w[j] = shaft(w[j], effort[j], p[0], p[1] * scale, p[2] * scale, p[3]);
            hist[j][ms % 5] = w[j];
        }
        angle += .003 * (w[0] + w[1]) * 8 / 11;
    }
    drive_rx(&a, count * 5, V2_ESTOP, NULL, 0);
    return a.permitted || a.output.motor1_current || a.output.motor2_current ? 4 : 0;
}
