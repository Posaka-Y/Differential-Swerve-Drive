#include "control/yaw_feedback.h"

#include <math.h>

namespace dsd {
namespace central {
namespace {
const float kPi = 3.14159265358979f;
float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
float wrap_deg(float a) { return a - 360.0f * floorf((a + 180.0f) / 360.0f); }
bool finite3(float a, float b, float c) { return isfinite(a) && isfinite(b) && isfinite(c); }
}  // namespace

YawFeedbackConfig default_yaw_feedback_config()
{
    YawFeedbackConfig c = {};
    // Module ring radius 0.250 m, wheel radius 0.0325 m (swerve_coordinator.h).
    c.rpm_per_rad_s = 0.250f / 0.0325f * 60.0f / (2.0f * kPi);
    c.hold_kp = 3.0f;
    c.hold_ki = 1.0f;
    c.hold_max_rate_rad_s = 0.8f;
    c.hold_max_ratio = 0.2f;
    c.hold_min_travel_rpm = 40.0f;
    c.hold_release_ms = 500;
    c.hold_diverge_deg = 25.0f;
    c.hold_rate_kr = 0.0f;
    c.hold_ff_learn_per_s = 0.0f;
    c.hold_ff_max_ratio = 0.15f;
    c.spin_kp = 0.6f;
    c.spin_ki = 3.0f;
    c.spin_max_correction = 0.3f;
    c.spin_min_rpm = 30.0f;
    c.sign_min_rpm = 60.0f;
    c.sign_min_rate_deg_s = 15.0f;
    c.sign_hold_ms = 300;
    return c;
}

void reset_yaw_sign(YawSignState *s, int verified_sign)
{
    *s = YawSignState();
    s->sign = verified_sign > 0 ? 1 : (verified_sign < 0 ? -1 : 0);
}

bool yaw_sign_confirmed(const YawSignState &s) { return s.sign != 0 && !s.failed; }

void update_yaw_sign(const YawFeedbackConfig &c, YawSignState *s, uint32_t now_ms,
                     float applied_rpm, float slowest_wheel_rpm, const YawPose &pose)
{
    if (s->failed || !pose.valid || !finite3(applied_rpm, slowest_wheel_rpm, pose.yaw_rate_deg_s) ||
        fabsf(applied_rpm) < c.sign_min_rpm || slowest_wheel_rpm < 0.5f * fabsf(applied_rpm)) {
        s->agree_active = s->disagree_active = false;
        return;
    }
    if (fabsf(pose.yaw_rate_deg_s) < c.sign_min_rate_deg_s) return;
    const int observed = applied_rpm * pose.yaw_rate_deg_s > 0 ? 1 : -1;
    const int expected = s->sign != 0 ? s->sign : observed;
    if (observed == expected) {
        s->disagree_active = false;
        if (!s->agree_active) { s->agree_active = true; s->agree_since_ms = now_ms; }
        if (s->sign == 0 && now_ms - s->agree_since_ms >= c.sign_hold_ms) s->sign = observed;
    } else {
        s->agree_active = false;
        if (!s->disagree_active) { s->disagree_active = true; s->disagree_since_ms = now_ms; }
        if (now_ms - s->disagree_since_ms >= c.sign_hold_ms) s->failed = true;
    }
}

void reset_heading_hold(HeadingHoldState *s) { *s = HeadingHoldState(); }

void release_heading_hold(HeadingHoldState *s)
{
    s->has_target = false;
    s->integral = 0.0f;
    s->filtered_rate_rad_s = 0.0f;
    s->idle_active = false;
}

float step_heading_hold(const YawFeedbackConfig &c, HeadingHoldState *s, uint32_t now_ms,
                        float dt_s, float travel_rpm, const YawPose &pose, int sign, const float *target_deg)
{
    s->active = false;
    s->error_deg = 0.0f;
    s->rate_rad_s = 0.0f;
    if (s->disabled || sign == 0 || !isfinite(travel_rpm) || !isfinite(dt_s) || !(dt_s >= 0.0f)) {
        release_heading_hold(s);
        return 0.0f;
    }
    if (fabsf(travel_rpm) < c.hold_min_travel_rpm) {
        s->filtered_rate_rad_s = 0.0f;
        if (!s->idle_active) { s->idle_active = true; s->idle_since_ms = now_ms; }
        if (now_ms - s->idle_since_ms >= c.hold_release_ms) release_heading_hold(s);
        return 0.0f;
    }
    s->idle_active = false;
    // Short dropout keeps the target; no correction or integration on stale data.
    if (!pose.valid || !finite3(pose.yaw_deg, pose.yaw_rate_deg_s, target_deg ? *target_deg : 0.0f)) {
        s->filtered_rate_rad_s = 0.0f;
        return 0.0f;
    }
    if (!s->has_target || s->boot != pose.boot || s->epoch != pose.epoch || s->config != pose.config) {
        s->has_target = true;
        s->target_deg = pose.yaw_deg;
        s->boot = pose.boot;
        s->epoch = pose.epoch;
        s->config = pose.config;
        s->integral = 0.0f;
        s->filtered_rate_rad_s = 0.0f;
    }
    if (target_deg) s->target_deg = *target_deg;
    const float error_deg = wrap_deg(s->target_deg - pose.yaw_deg);
    if (fabsf(error_deg) >= c.hold_diverge_deg) {
        s->disabled = true;
        release_heading_hold(s);
        return 0.0f;
    }
    const float error = error_deg * kPi / 180.0f;
    const float sg = static_cast<float>(sign);
    // Outer angle PI -> body yaw-rate reference.
    const float w_ref = c.hold_kp * error + c.hold_ki * s->integral;
    // Inner rate loop on the measured (gyro-fused) yaw rate, plus learned feedforward.
    const float w_meas = pose.yaw_rate_deg_s * kPi / 180.0f;
    const float ff = sg * s->ff_ratio * travel_rpm / c.rpm_per_rad_s;
    float rate = w_ref + c.hold_rate_kr * (w_ref - w_meas) + ff;
    float limit = c.hold_max_ratio * fabsf(travel_rpm) / c.rpm_per_rad_s;
    if (limit > c.hold_max_rate_rad_s) limit = c.hold_max_rate_rad_s;
    const bool saturated = fabsf(rate) >= limit;
    if (!saturated) s->integral += error * dt_s;  // conditional integration (anti-windup)
    // Learning: move part of the integral's output into the persistent ratio
    // (total output unchanged), only near the target and unsaturated.
    if (c.hold_ff_learn_per_s > 0.0f && !saturated && fabsf(error_deg) < 0.5f && c.hold_ki > 0.0f) {
        float x = c.hold_ff_learn_per_s * dt_s;
        if (x > 1.0f) x = 1.0f;
        const float moved = x * c.hold_ki * s->integral * (1.0f + c.hold_rate_kr);   // body rad/s
        const float next = s->ff_ratio + sg * moved * c.rpm_per_rad_s / travel_rpm;
        if (fabsf(next) <= c.hold_ff_max_ratio) {
            s->ff_ratio = next;
            s->integral -= x * s->integral;
        }
    }
    rate = clampf(rate, -limit, limit);
    if (c.hold_output_filter_tau_s > 0.0f) {
        const float alpha = dt_s / (c.hold_output_filter_tau_s + dt_s);
        rate = clampf(s->filtered_rate_rad_s + alpha * (rate - s->filtered_rate_rad_s),
                      -limit, limit);
        s->filtered_rate_rad_s = rate;
    }
    s->active = true;
    s->error_deg = error_deg;
    s->rate_rad_s = rate;
    return static_cast<float>(sign) * rate * c.rpm_per_rad_s;
}

void reset_spin_rate(SpinRateState *s) { *s = SpinRateState(); }

float step_spin_rate(const YawFeedbackConfig &c, SpinRateState *s, float dt_s,
                     float reference_rpm, float slowest_wheel_rpm, const YawPose &pose, int sign)
{
    s->active = false;
    s->measured_rpm = 0.0f;
    s->correction_rpm = 0.0f;
    if (!isfinite(reference_rpm)) return reference_rpm;
    const int direction = (reference_rpm > 0) - (reference_rpm < 0);
    const bool small = fabsf(reference_rpm) < c.spin_min_rpm;
    if (direction != s->direction || small) s->integral = 0.0f;
    s->direction = direction;
    if (sign == 0 || small || !pose.valid || !finite3(pose.yaw_rate_deg_s, slowest_wheel_rpm, dt_s) ||
        !(dt_s >= 0.0f))
        return reference_rpm;
    // Posture not reached (bridge still holding wheels): no integration.
    if (slowest_wheel_rpm < 0.5f * fabsf(reference_rpm)) return reference_rpm;
    const float measured = static_cast<float>(sign) * pose.yaw_rate_deg_s * kPi / 180.0f * c.rpm_per_rad_s;
    const float error = reference_rpm - measured;
    const float limit = c.spin_max_correction * fabsf(reference_rpm);
    float correction = c.spin_kp * error + c.spin_ki * s->integral;
    if (fabsf(correction) < limit) s->integral += error * dt_s;
    correction = clampf(correction, -limit, limit);
    s->active = true;
    s->measured_rpm = measured;
    s->correction_rpm = correction;
    return reference_rpm + correction;
}

}  // namespace central
}  // namespace dsd
