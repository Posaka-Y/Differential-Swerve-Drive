#include "config/unit_control_defaults.h"

/* Unchanged, bench-validated main.c defaults from 2026-07-31. */
const unit_controller_config_t unit_controller_bench_defaults = {
        .motor_max_rpm = 469.0f,
        /* Rescaled x4 on 2026-07-08 when STEER_RATIO was corrected 2/11->8/11
         * (values are true steer-axis rpm now); physical behavior identical
         * to the tuned 10rpm/150 set: 90deg step <0.5deg in ~0.7-0.9s. */
        /* 40->60rpm commissioning stage accepted 26/26 across wheel=0/265,
         * absolute-angle boundary and 90deg tests on 2026-07-31. */
        .steer_max_rpm = 60.0f,
        .steer_min_rpm = 0.0f,
        .steer_accel_rpm_per_s = 600.0f,
        /* 4000 + drive Kp=30 + current_limit 4000: 0->500rpm rise 0.41s,
         * full +-500 reversal 0.51s, steer held <1.2deg, current peak
         * ~3700, temp 29C (2026-07-08, user-approved limit raise). */
        .wheel_accel_rpm_per_s = 4000.0f,
        .angle_kp_rpm_per_deg = 4.0f,
        .moving_angle_kp_rpm_per_deg = 1.0f,
        .angle_deadband_deg = 0.3f,
        /* High-rate STATUS-based repeat test selected 120/50 with a 2ms
         * measured-mode filter. 11/12 moves met the 0.5deg dwell criterion;
         * the remaining cold/static-friction case ended at 0.088deg but
         * entered the band too late. This is the best current gain-only
         * package; see auto-tune/2026-07-30T17-31-36Z.
         *
         * 2026-07-31: a wheel=0 outer-loop-disabled step/PRBS grid found
         * Kp=60/Ki=100 gives a cleaner isolated mode-velocity step response
         * (0% overshoot vs 34% for Kp=120 at Ki=0). Tried it as the new
         * default and flashed it, but a same-day closed-loop A/B via
         * unit_web_ui.py's production profile + MOTION_SETTLED (the metric
         * that actually matters) showed it REGRESSES real 90deg convergence:
         * ~1.8-3.7s (one 6s+ non-convergence) vs 120/50's steady ~1.1-1.2s
         * over 6 trials each. Lower Kp slows the inner loop's response to
         * the outer angle-P loop's velocity commands enough to hurt final
         * approach/settling, which the open-loop mode-step test can't see.
         * Reverted to 120/50. Lesson: validate any inner-loop candidate
         * against the full closed-loop MOTION_SETTLED metric before
         * adopting it, not just the isolated step/PRBS response. */
        .steer_mode_kp = 120.0f,
        .steer_mode_ki = 50.0f,
        .steer_brake_kp_multiplier = 1.0f,
        /* Kp=20 also trims the integral-floor overspeed bias at 25rpm to
         * ~+8% with no stick (see CONTROL_LOOP_TUNING.md 2026-07-08). */
        .drive_mode_kp = 30.0f,
        .drive_mode_ki = 20.0f,
        /* Enabled only after saturation A/B. Zero exactly preserves the
         * adopted conditional-integration controller. */
        .steer_mode_backcalc_gain = 0.0f,
        .drive_mode_backcalc_gain = 0.0f,
        /* Above worst-case breakaway (~850-950 raw, 2026-07-05/06 measurements) so the
         * integral can still defeat static friction, below current_limit so a
         * stuck-phase charge cannot release as a full-limit jump. */
        .mode_integral_limit = 1200.0f,
        .mode_rpm_filter_tau_s = 0.002f,
        .steer_schedule_filter_tau_s = 0.010f,
        /* Complementary observer: motor-mode velocity is the high-frequency
         * predictor, AMT22 angle corrects drift over 50ms. The estimated rate
         * schedules friction FF; angle feedback and settled checks stay raw. */
        .steer_observer_correction_tau_s = 0.050f,
        /* Raised 2000->4000 (~4.9A, M3508 rated 10A continuous) with user
         * approval 2026-07-08; acceleration peaks reach ~3700 with temps
         * steady at 29C on the bench. SET_CONFIG ceiling is 6000. */
        .current_limit = 4000.0f,
        .steer_motor_sign = 1.0f,
        /* Measured inertial FF gain at the adopted high-acceleration profile;
         * reduces braking overshoot without reaching the current clamp. */
        .steer_accel_ff_current_per_mode_rpm_per_s = 0.5f,
        .steer_decel_ff_current_per_mode_rpm_per_s = 0.5f,
        /* 2026-07-31: tapered to 0 above WHEEL_LOW_SPEED_TRANSITION_RPM=30 in
         * unit_controller.c, so this only assists the wheel=0/near-0 case
         * (the stick-slip stall diagnosis and A/B in firmware/PROGRESS.md).
         * A flat (non-tapered) 200-300 fixed the wheel=0 stall too but
         * regressed wheel=265rpm convergence 1.1-1.4s -> 2.4-4.0s; with the
         * taper wheel=265/600rpm A/B showed no regression (1.18-1.44s). */
        .steer_friction_ff_current = 200.0f,
        .steer_position_friction_gain = 1.0f, /* Legacy defaults; repaired bench overrides0. */
        /* Full breakaway assist at rest, linearly removed by 10 axis rpm.
         * A/B on 2026-07-31 cut wheel=0 mean settle 0.956->0.757s and
         * worst 2.040->0.975s without changing wheel>=30rpm behavior. */
        .steer_friction_ff_fade_axis_rpm = 10.0f,
        /* Kinetic-friction FF stays disabled (0); integral floor and motion
         * threshold are 2026-07-07 measured values (kinetic friction ~200 raw). */
        .drive_kinetic_ff_current = 0.0f,
        .drive_integral_floor_current = 200.0f,
        .drive_motion_threshold_rpm = 5.0f,
        /* 400: rides through local friction snags (breakaway up to ~950 raw)
         * while cutting the 850->200 breakaway kick; 250 re-sticks at snag
         * angles (2026-07-08 bench A/B, 25rpm 3/3 stuck-free). */
        .drive_onset_integral_clamp_current = 400.0f,
    };
