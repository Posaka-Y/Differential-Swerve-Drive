#pragma once
/* Body-yaw feedback for manual driving, shared by the mini PC bridge and the
 * central MCU (Sim-to-Real: one implementation).
 *
 * Input is the F405 ODOM_STATE gyro-fused pose (yaw CCW positive). Callers
 * pass pose.valid=false when the sample is stale, invalid, wheel-only or
 * missing; every loop then returns no correction (open-loop fallback) and
 * never grants or withdraws drive permission.
 *
 * "Model" rpm is the tangential wheel speed of the in-place spin model
 * (+ = CCW under the radial posture model). Whether +model really turns the
 * body CCW is unknown until observed (the radial premise may be inverted), so
 * YawSignCheck confirms the sign before HeadingHold/SpinRate close the loop,
 * and disables them for the session on a confirmed mismatch.
 */
#include <stdint.h>

namespace dsd {
namespace central {

struct YawPose {
    bool valid;
    float yaw_deg;          // continuous (unwrapped) body yaw
    float yaw_rate_deg_s;
    uint64_t boot;          // generation: boot / frame_epoch / config_revision
    uint32_t epoch;
    uint32_t config;
};

struct YawFeedbackConfig {
    float rpm_per_rad_s;        // tangential wheel rpm per body rad/s
    // HeadingHold
    float hold_kp;              // 1/s
    float hold_ki;              // 1/s^2
    float hold_max_rate_rad_s;
    float hold_max_ratio;       // correction <= ratio * |travel| (bridge limit)
    float hold_min_travel_rpm;
    uint32_t hold_release_ms;
    float hold_diverge_deg;
    float hold_output_filter_tau_s;
    /* Inner yaw-rate loop: u = w_ref + kr*(w_ref - w_measured). The habit is a
     * yaw-RATE disturbance proportional to speed; this rejects it by 1/(1+kr)
     * without waiting for an angle error. 0 = off (original law). */
    float hold_rate_kr;
    /* Learned feedforward ratio (model yaw rpm per travel rpm): the integral's
     * share is moved into ff_ratio at this rate (1/s, bumpless), and ff_ratio
     * survives stops so the next leg starts already compensated. 0 = off. */
    float hold_ff_learn_per_s;
    float hold_ff_max_ratio;
    // SpinRate
    float spin_kp;
    float spin_ki;              // 1/s
    float spin_max_correction;  // fraction of |reference|
    float spin_min_rpm;
    // YawSignCheck
    float sign_min_rpm;
    float sign_min_rate_deg_s;
    uint32_t sign_hold_ms;
};

YawFeedbackConfig default_yaw_feedback_config();

struct YawSignState {
    int sign;               // +1/-1 once known, 0 while unknown
    bool failed;
    bool agree_active, disagree_active;
    uint32_t agree_since_ms, disagree_since_ms;
};

struct HeadingHoldState {
    bool has_target;
    float target_deg;
    uint64_t boot;
    uint32_t epoch, config;
    float integral;
    float filtered_rate_rad_s;
    float ff_ratio;         // learned yaw rpm / travel rpm; kept across release, cleared by reset
    bool idle_active;
    uint32_t idle_since_ms;
    bool disabled;          // latched for the session after divergence
    // diagnostics of the last step
    bool active;
    float error_deg;
    float rate_rad_s;
};

struct SpinRateState {
    float integral;
    int direction;
    bool active;
    float measured_rpm;
    float correction_rpm;
};

void reset_yaw_sign(YawSignState *state, int verified_sign);
bool yaw_sign_confirmed(const YawSignState &state);
/* applied_rpm: model tangential command; slowest_wheel_rpm: min |wheel| feedback. */
void update_yaw_sign(const YawFeedbackConfig &config, YawSignState *state, uint32_t now_ms,
                     float applied_rpm, float slowest_wheel_rpm, const YawPose &pose);

void reset_heading_hold(HeadingHoldState *state);
/* Drops the held yaw and integral, keeps the divergence latch. */
void release_heading_hold(HeadingHoldState *state);
/* Returns the model tangential yaw rpm to add to parallel steer. sign 0 = unknown (no correction). */
float step_heading_hold(const YawFeedbackConfig &config, HeadingHoldState *state, uint32_t now_ms,
                        float dt_s, float travel_rpm, const YawPose &pose, int sign,
                        const float *target_deg = nullptr);

void reset_spin_rate(SpinRateState *state);
/* Returns the corrected model tangential rpm for the in-place spin. */
float step_spin_rate(const YawFeedbackConfig &config, SpinRateState *state, float dt_s,
                     float reference_rpm, float slowest_wheel_rpm, const YawPose &pose, int sign);

}  // namespace central
}  // namespace dsd
