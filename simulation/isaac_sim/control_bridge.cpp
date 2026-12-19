#include <algorithm>
#include <cstddef>
#include <cmath>
#include <cstdint>
#include <new>

#include "control/swerve_coordinator.h"
#include "control/yaw_feedback.h"

void dsd_sim_configure_rc_geometry(void *context, const dsd::central::CoordinatorConfig &config);

extern "C" {
#include "control/drive_rc.h"

void *rc_create(uint64_t boot);
void rc_destroy(void *context);
void rc_seed(void *context, const float angles[3]);
int rc_targets(void *context, float vx, float vy, float omega,
               const float feedback[6], float dt, float out[12]);
}

namespace {

using namespace dsd::central;

constexpr float kCentralPeriod = 0.005f;
constexpr float kUnitPeriod = 0.001f;
constexpr unsigned kUnitTicksPerCentralTick = 5;
constexpr float kRpmPerRadSec = 60.0f / 6.28318530718f;
constexpr float kManualWheelCapRpm = 600.0f;

struct Control {
    CoordinatorConfig config = default_coordinator_config();
    void *rc = nullptr;
    float targets[4 * kDriveModuleCount]{};
    drive_closed_t units[kDriveModuleCount]{};
    YawFeedbackConfig yaw_config = default_yaw_feedback_config();
    HeadingHoldState heading{};
    SpinRateState spin{};
    float rpm_per_mps = 0.0f;
    float wheel_kp_scale = 1.0f;
    float wheel_ki_scale = 1.0f;
    float wheel_coulomb_ff = 0.0f;
    float wheel_viscous_ff = 0.0f;
    float wheel_cap_rpm = kManualWheelCapRpm;
    uint32_t now_ms = 0;

    unsigned ticks = 0;
    ~Control() { if (rc) rc_destroy(rc); }
};

void step_unit(Control &control, int i, const float *target, const float *feedback,
               std::int16_t *currents)
{
    const float steer_motor_rpm = feedback[1] / control.config.steer_ratio;
    const float drive_motor_rpm = feedback[2] / control.config.drive_ratio;
    const unit_measurement_t measurement{feedback[0], steer_motor_rpm + drive_motor_rpm,
                                         steer_motor_rpm - drive_motor_rpm};
    auto &unit = control.units[i].controller;
    const float error = std::remainder(target[0] - measurement.steer_deg, 360.0f);
    const float wheel_rpm = target[3] * drive_rc_alignment_scale(error);
    // Same per-sample gain blend as drive_rc_step. Targets are supplied directly.
    const float blend = std::min(std::fabs(wheel_rpm) / 30.0f, 1.0f);
    unit.config.drive_mode_kp = (90.0f - 30.0f * blend) * control.wheel_kp_scale;
    unit.config.drive_mode_ki = (100.0f - 50.0f * blend) * control.wheel_ki_scale;
    unit_controller_set_target(&unit, wheel_rpm, target[0]);
    unit_controller_set_steer_rate_ff_rpm(&unit, target[1] / 6.0f);
    unit_controller_set_steer_accel_ff_rpm_per_s(&unit, target[2] / 6.0f);
    unit_control_output_t output{};
    unit_controller_update(&unit, &measurement, kUnitPeriod, &output);
    currents[0] = output.motor1_current;
    currents[1] = output.motor2_current;
}

}  // namespace

// All module arrays are in the order supplied by the simulator. Feedback is
// steer position in degrees and steer/wheel rate in rpm. Outputs are C620 raw.
extern "C" void *dsd_sim_create(const float *geometry)
{
    for (int i = 0; i < kDriveModuleCount; ++i) {
        const float *module = geometry + 3 * i;
        if (!std::isfinite(module[0]) || !std::isfinite(module[1]) ||
            !std::isfinite(module[2]) || module[2] <= 0.0f) {
            return nullptr;
        }
    }
    auto *control = new (std::nothrow) Control;
    if (!control) {
        return nullptr;
    }
    control->yaw_config.rpm_per_rad_s = 0.0f;
    for (int i = 0; i < kDriveModuleCount; ++i) {
        const float *module = geometry + 3 * i;
        control->config.modules[i] = {geometry[3 * i], geometry[3 * i + 1], geometry[3 * i + 2]};
        drive_rc_configure(&control->units[i]);
        control->rpm_per_mps += kRpmPerRadSec / module[2] / kDriveModuleCount;
        control->yaw_config.rpm_per_rad_s +=
            std::hypot(module[0], module[1]) * kRpmPerRadSec / module[2] / kDriveModuleCount;
    }
    control->wheel_coulomb_ff = control->units[0].controller.config.drive_coulomb_ff_current;
    control->wheel_viscous_ff = control->units[0].controller.config.drive_viscous_ff_current_per_mode_rpm;
    try {
        control->rc = rc_create(1);
    } catch (const std::bad_alloc &) {
        delete control;
        return nullptr;
    }
    control->config.planned_motor_rpm = control->units[0].controller.config.motor_max_rpm;
    dsd_sim_configure_rc_geometry(control->rc, control->config);
    return control;
}

extern "C" void dsd_sim_destroy(void *handle)
{
    delete static_cast<Control *>(handle);
}

extern "C" void dsd_sim_axis_limits(const void *handle, float *limits_rpm)
{
    const auto &control = *static_cast<const Control *>(handle);
    const auto &unit = control.units[0].controller.config;
    limits_rpm[0] = unit.steer_max_rpm;
    limits_rpm[1] = unit.motor_max_rpm * control.config.drive_ratio;
}

extern "C" bool dsd_sim_step(void *handle, const float *command, const float *feedback,
                             const float *yaw_deg_and_rate, std::int16_t *currents)
{
    std::fill_n(currents, 2 * kDriveModuleCount, 0);
    for (int i = 0; i < 3; ++i) {
        if (!std::isfinite(command[i])) {
            return false;
        }
    }
    for (int i = 0; i < 3 * kDriveModuleCount; ++i) {
        if (!std::isfinite(feedback[i])) {
            return false;
        }
    }
    auto &control = *static_cast<Control *>(handle);
    if (control.ticks == 0) {
        Twist2d twist{command[0], command[1], command[2]};
        // PhysX supplies the pose in the same +Z/CCW convention as the model.
        // The real RC path takes that estimate from the F405 instead.
        const YawPose pose{std::isfinite(yaw_deg_and_rate[0]) && std::isfinite(yaw_deg_and_rate[1]),
                           yaw_deg_and_rate[0], yaw_deg_and_rate[1], 1, 0, 0};
        constexpr int kSimYawSign = 1;
        const float travel_mps = std::hypot(twist.vx_mps, twist.vy_mps);
        if (twist.omega_rad_per_s == 0.0f) {
            reset_spin_rate(&control.spin);
            const float correction = step_heading_hold(
                control.yaw_config, &control.heading, control.now_ms, kCentralPeriod,
                travel_mps * control.rpm_per_mps, pose, kSimYawSign);
            twist.omega_rad_per_s = correction / control.yaw_config.rpm_per_rad_s;
        } else {
            release_heading_hold(&control.heading);
            if (travel_mps < control.config.zero_speed_epsilon_mps) {
                float slowest_rpm = std::fabs(feedback[2]);
                for (int i = 1; i < kDriveModuleCount; ++i) {
                    slowest_rpm = std::min(slowest_rpm, std::fabs(feedback[3 * i + 2]));
                }
                const float reference = twist.omega_rad_per_s * control.yaw_config.rpm_per_rad_s;
                const float corrected = step_spin_rate(
                    control.yaw_config, &control.spin, kCentralPeriod, reference,
                    slowest_rpm, pose, kSimYawSign);
                twist.omega_rad_per_s = corrected / control.yaw_config.rpm_per_rad_s;
            } else {
                reset_spin_rate(&control.spin);
            }
        }
        float measured[2 * kDriveModuleCount];
        for (int i = 0; i < kDriveModuleCount; ++i) {
            measured[i] = feedback[3 * i];
            measured[kDriveModuleCount + i] = feedback[3 * i + 2];
        }
        if (control.now_ms == 0) {
            rc_seed(control.rc, measured);
        }
        if (!rc_targets(control.rc, twist.vx_mps, twist.vy_mps, twist.omega_rad_per_s,
                        measured, kCentralPeriod, control.targets)) {
            return false;
        }
        const float cap_rpm = control.wheel_cap_rpm;
        float peak_rpm = cap_rpm;
        for (int i = 0; i < kDriveModuleCount; ++i) {
            peak_rpm = std::max(peak_rpm, std::fabs(control.targets[4 * i + 3]));
        }
        for (int i = 0; i < kDriveModuleCount; ++i) {
            control.targets[4 * i + 3] *= cap_rpm / peak_rpm;
        }
    }
    for (int i = 0; i < kDriveModuleCount; ++i) {
        step_unit(control, i, control.targets + 4 * i, feedback + 3 * i, currents + 2 * i);
    }
    ++control.now_ms;
    control.ticks = (control.ticks + 1) % kUnitTicksPerCentralTick;
    return true;
}

// Drive the STM32 cores with targets from the mini PC's parallel-steer bridge.
extern "C" bool dsd_sim_step_module_targets(void *handle, const float *targets,
                                            const float *feedback, std::int16_t *currents)
{
    std::fill_n(currents, 2 * kDriveModuleCount, 0);
    if (!std::all_of(targets, targets + 4 * kDriveModuleCount, [](float x) { return std::isfinite(x); }) ||
        !std::all_of(feedback, feedback + 3 * kDriveModuleCount, [](float x) { return std::isfinite(x); })) {
        return false;
    }
    auto &control = *static_cast<Control *>(handle);
    for (int i = 0; i < kDriveModuleCount; ++i) {
        step_unit(control, i, targets + 4 * i, feedback + 3 * i, currents + 2 * i);
    }
    return true;
}

extern "C" void dsd_sim_step_batch(void *const *handles, std::size_t count,
                                   const float *commands, const float *feedback,
                                   const float *yaw, std::int16_t *currents, std::uint8_t *valid)
{
    for (std::size_t i = 0; i < count; ++i) {
        valid[i] = dsd_sim_step(handles[i], commands + 3 * i, feedback + 9 * i,
                                yaw + 2 * i, currents + 6 * i);
    }
}

// Host-only steering bench. All values are absolute firmware gains.
extern "C" void dsd_sim_get_steer_tuning(const void *handle, float *gains)
{
    const auto &config = static_cast<const Control *>(handle)->units[0].controller.config;
    gains[0] = config.angle_kp_rpm_per_deg;
    gains[1] = config.moving_angle_kp_rpm_per_deg;
    gains[2] = config.steer_mode_kp;
    gains[3] = config.steer_mode_ki;
    gains[4] = config.steer_decel_ff_current_per_mode_rpm_per_s;
    gains[5] = config.steer_brake_kp_multiplier;
    gains[6] = config.steer_accel_ff_current_per_mode_rpm_per_s;
    gains[7] = 1.0f;
    gains[8] = config.steer_friction_ff_current;
}

extern "C" bool dsd_sim_set_steer_tuning(void *handle, const float *gains)
{
    // Search envelope for angle P, moving P, rate P/I, braking FF, braking P
    // multiplier, acceleration FF, the 60+ rpm P multiplier and friction FF.
    constexpr float limits[] = {10.0f, 5.0f, 250.0f, 200.0f, 3.0f, 2.0f, 3.0f, 1.4f, 400.0f};
    for (std::size_t i = 0; i < sizeof(limits) / sizeof(limits[0]); ++i) {
        if (!std::isfinite(gains[i]) || gains[i] < 0.0f || gains[i] > limits[i]) {
            return false;
        }
    }
    const float fast_rate_kp = gains[2] * gains[7];
    if (gains[7] < 0.6f || fast_rate_kp > limits[2]) {
        return false;
    }
    auto &control = *static_cast<Control *>(handle);
    for (auto &unit : control.units) {
        auto &controller = unit.controller;
        auto &config = controller.config;
        config.angle_kp_rpm_per_deg = gains[0];
        config.moving_angle_kp_rpm_per_deg = gains[1];
        config.steer_mode_kp = gains[2];
        config.steer_mode_ki = gains[3];
        config.steer_decel_ff_current_per_mode_rpm_per_s = gains[4];
        config.steer_brake_kp_multiplier = gains[5];
        config.steer_accel_ff_current_per_mode_rpm_per_s = gains[6];
        config.steer_friction_ff_current = gains[8];
        unit_controller_set_uniform_steer_gain_schedule(&controller);
        // The firmware interpolates from the 0 rpm knot to 60 rpm.
        for (uint8_t knot = 1; knot < UNIT_STEER_GAIN_KNOT_COUNT; ++knot) {
            unit_controller_set_steer_gain_knot(&controller, knot, fast_rate_kp,
                config.steer_mode_ki, config.steer_accel_ff_current_per_mode_rpm_per_s,
                config.steer_decel_ff_current_per_mode_rpm_per_s, config.steer_mode_backcalc_gain);
        }
        unit_controller_set_uniform_steer_brake_kp_schedule(&controller);
        unit_controller_reset(&controller);
    }
    return true;
}

// Each module target contains angle, rate, acceleration and wheel speed in
// degrees, deg/s, deg/s² and rpm. Bypass the central coordinator for this bench.
extern "C" void dsd_sim_unit_step_batch(void *const *handles, std::size_t count,
                                       const float *targets, const float *feedback,
                                       std::int16_t *currents)
{
    for (std::size_t lane = 0; lane < count; ++lane) {
        auto &control = *static_cast<Control *>(handles[lane]);
        for (int i = 0; i < kDriveModuleCount; ++i) {
            const auto module = lane * kDriveModuleCount + i;
            step_unit(control, i, targets + 4 * module, feedback + 3 * module, currents + 2 * module);
        }
    }
}

// Expose the full motor-speed envelope only to the fixed-base simulator bench.
extern "C" void dsd_sim_enable_full_envelope(void *handle)
{
    auto &control = *static_cast<Control *>(handle);
    for (auto &unit : control.units) {
        auto &config = unit.controller.config;
        config.steer_max_rpm = config.motor_max_rpm * control.config.steer_ratio;
    }
}

extern "C" bool dsd_sim_set_wheel_cap_rpm(void *handle, float max_rpm)
{
    if (!handle || !std::isfinite(max_rpm) || !(max_rpm > 0.0f)) {
        return false;
    }
    auto &control = *static_cast<Control *>(handle);
    const float motor_limit_rpm =
        control.units[0].controller.config.motor_max_rpm * control.config.drive_ratio;
    control.wheel_cap_rpm = std::min(max_rpm, motor_limit_rpm);
    return true;
}

extern "C" bool dsd_sim_configure_wheel_bench(void *handle, float kp_scale, float ki_scale,
                                               float steady_ff_scale, float backcalc)
{
    if (!std::isfinite(kp_scale) || !(kp_scale > 0 && kp_scale <= 2) ||
        !std::isfinite(ki_scale) || !(ki_scale > 0 && ki_scale <= 4) ||
        !std::isfinite(steady_ff_scale) || !(steady_ff_scale >= 0 && steady_ff_scale <= 2) ||
        !std::isfinite(backcalc) || !(backcalc >= 0 && backcalc <= 30)) {
        return false;
    }
    auto &control = *static_cast<Control *>(handle);
    control.wheel_kp_scale = kp_scale;
    control.wheel_ki_scale = ki_scale;
    for (auto &unit : control.units) {
        auto &config = unit.controller.config;
        config.drive_coulomb_ff_current = control.wheel_coulomb_ff * steady_ff_scale;
        config.drive_viscous_ff_current_per_mode_rpm = control.wheel_viscous_ff * steady_ff_scale;
        config.drive_mode_backcalc_gain = backcalc;
    }
    return true;
}

#ifndef DSD_DRIVE_PROFILE_NAME
#define DSD_DRIVE_PROFILE_NAME "unknown"
#endif
// Drive firmware profile compiled into this library (see CMakeLists.txt DSD_DRIVE_PROFILE).
extern "C" const char *dsd_sim_drive_profile(void)
{
    return DSD_DRIVE_PROFILE_NAME;
}
