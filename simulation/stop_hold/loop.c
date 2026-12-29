// Reconstruct the initial stop, then close both feedback paths. Host only.
#include "control/c620_rpm_guard.h"
#include "drive_v3_app.h"
#include "plant.h"
#include <stddef.h>

static bool frame(void *ctx, uint16_t id, const void *bytes, uint8_t n) {
    (void)ctx;
    (void)id;
    (void)bytes;
    (void)n;
    return true;
}
static bool current(void *ctx, int16_t m1, int16_t m2) {
    (void)ctx;
    (void)m1;
    (void)m2;
    return true;
}

// obs: target angle, AMT angle, steer I, drive I, M1/M2 counts, M1/M2 command.
// p: static limits, initial preload, modulation, phase, external drive, bias,
//    relaxation time, inertia, kinetic ratio, stiffness, current lag in ticks.
//    Then timed drive, timed steer, start tick, and ramp duration (zero = step).
int run_hold(int id, int n, const double *obs, const double *p, const double *noise,
             double y[][23]) {
    drive_app_t a;
    drive_init(&a, (drive_io_t){NULL, frame, current}, id, 2);
    drive_v2_request_t req = {1, 1, 2, 1, 0};
    drive_rx(&a, 0, V2_PREPARE + id, &req, sizeof req);
    hold_shaft_t m[2];
    c620_rpm_guard_t guard[2] = {0};
    const double step = 360. / 4096;
    double hist[2][5] = {{0}}, angle = obs[1];
    for (int j = 0; j < 2; j++) {
        m[j] = hold_shaft_init(obs[4 + j] * 360 / 8192, p[2 + j], p[j]);
        m[j].current = obs[6 + j];
        m[j].modulation = p[4];
        m[j].phase_rad = p[5];
        m[j].external_raw = (j ? -1 : 1) * p[6];
        m[j].tau_s = p[8];
        m[j].inertia = p[9];
        m[j].kinetic_ratio = p[10];
        m[j].stiffness = p[11];
        m[j].current_ticks = p[12];
    }
    for (int k = 0; k < n; k++) {
        if (k % 5 == 0) {
            unsigned seq = k / 5 + 1;
            drive_v2_trajectory_t tr = {.central_boot = 1,
                                        .epoch = 1,
                                        .sequence = seq,
                                        .duration_us = 5000,
                                        .steer_mdeg = lround(obs[0] * 1000)};
            drive_v2_commit_t c = {1, 1, seq, k * 1000u};
            drive_rx(&a, k, V2_TRAJECTORY + id, &tr, sizeof tr);
            drive_rx(&a, k, V2_COMMIT, &c, sizeof c);
            if (!k) {
                req.flags = 1;
                drive_rx(&a, 0, V2_PERMISSION + id, &req, sizeof req);
                a.controller.steer_mode_integral = obs[2];
                a.controller.drive_mode_integral = obs[3];
            }
            if (a.active.sequence != seq)
                return 1;
        }
        bool fresh = true;
        int16_t rpm[2];
        for (int j = 0; j < 2; j++) {
            static const int weight[] = {5, 8, 9, 8, 5};
            double sum = 0;
            for (int l = 0; l < 5; l++)
                sum += hist[j][(k + 4 - l) % 5] * weight[l];
            int16_t raw = lround(sum * 19 / 35);
            uint16_t enc = (uint16_t)lround(m[j].rotor_deg * 8192 / 360) & 8191;
            if (c620_rpm_accept(&guard[j], k, enc, raw, k != 0))
                a.motor[j].good_ms = k;
            else
                fresh = false;
            rpm[j] = guard[j].rpm;
        }
        drive_sample_t measurement = {.steer_deg = step * round((angle + noise[k]) / step),
                                      .rpm1 = rpm[0],
                                      .rpm2 = rpm[1],
                                      .amt_ok = true,
                                      .calibrated = true,
                                      .motors_ok = true};
#ifdef DSD_SIL_HOLD
        a.controller.hold_permitted = fresh && a.permitted && !a.braking && !a.rejoin;
        a.controller.hold_bias_raw = p[7];
#endif
        drive_tick(&a, k, measurement);
        if (!a.permitted || a.errors || a.braking || a.rejoin)
            return 2;
        unit_control_output_t *o = &a.output;
        double *row = y[k];
        row[0] = (rpm[0] - rpm[1]) * 16. / 11 / 19;
        row[1] = angle - obs[0];
        row[2] = o->motor1_current;
        row[3] = o->motor2_current;
        row[4] = m[0].rotor_deg - obs[4] * 360 / 8192;
        row[5] = m[1].rotor_deg - obs[5] * 360 / 8192;
        row[6] = o->steer_mode_integral;
        row[7] = o->drive_mode_integral;
        row[8] = 0;
#ifdef DSD_SIL_HOLD
        row[8] = a.controller.hold.active;
#endif
        row[9] = (m[0].rpm - m[1].rpm) * 16. / 11;
        row[10] = !fresh;
        row[11] = o->torque_scaling_active;
        row[12] = o->angle_error_deg;
        row[13] = o->steer_mode_current_unsaturated;
        row[14] = o->scheduled_steer_mode_kp *
                  (o->steer_mode_target_rpm - a.controller.steer_mode_filtered_rpm);
        row[15] = o->drive_mode_current;
        double load = k < p[15] ? 0 : p[16] == 0 ? 1 : fmin(1., (k - p[15]) / p[16]);
        for (int j = 0; j < 2; j++) {
            m[j].external_raw = (j ? -1 : 1) * (p[6] + load * p[13]) +
                                a.controller.config.steer_motor_sign * load * p[14];
            row[16 + j] = m[j].external_raw;
            row[18 + j] = m[j].preload;
            row[20 + j] = hold_shaft_limit(&m[j]);
            if (fabs(row[2 + j]) > 4000 || !isfinite(angle))
                return 3;
            double prev = m[j].rpm;
            hist[j][k % 5] = .5 * (prev + hold_shaft_step(&m[j], row[2 + j]));
            angle += .003 * hist[j][k % 5] * 8 / 11;
        }
        row[22] = m[1].current;
    }
    drive_rx(&a, n, V2_ESTOP, NULL, 0);
    return a.permitted || a.output.motor1_current || a.output.motor2_current ? 4 : 0;
}
