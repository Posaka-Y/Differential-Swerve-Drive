#include "swerve_plant.h"
#include "generated/robot_constants.h"
#include <algorithm>
#include <cmath>

namespace sil {
namespace {
const auto config = dsd::central::default_coordinator_config();

// Rounded lifted-axis fits from simulation/isaac_sim/float_calibration/parameters.json.
// In motor-mode units: raw current per rpm/s, raw per rpm, raw, ticks.
// Lumped passive loads, not a ground contact or tire slip model.
struct Load { double inertia, damping, friction, lag; };
constexpr Load steer[] = {{2.515, 0.174, 373, 10.30}, {2.889, 1.140, 343, 11.82}, {3.065, 0.361, 622, 11.62}};
constexpr Load drive[] = {{1.900, 0.345, 171, 11.88}, {2.164, 0.062, 175, 10.18}, {1.516, 6.296, 213, 6.78}};
constexpr double cross_inertia[] = {-0.645, -0.443, 0.584};

double advance(double &current, double command, double speed, Load load)
{
    current += (command - current) / load.lag;
    return (current - load.damping * speed - load.friction * std::tanh(speed)) / load.inertia;
}
}  // namespace

Plant::Plant(double start_angle, WheelFF mode) : ff(mode)
{
    for (auto &module : modules) {
        drive_rc_configure(&module.unit);
        auto &cfg = module.unit.controller.config;
        if (ff != WheelFF::Legacy) {
            // Central owns both ramps. Preserve current and motor envelopes.
            cfg.wheel_accel_rpm_per_s = cfg.steer_accel_rpm_per_s = 1e9f;
            if (ff == WheelFF::Off) cfg.drive_accel_ff_current_per_mode_rpm_per_s = 0;
        }
    }
    for (auto &wheel : wheels) wheel.angle_deg = start_angle;
}

void Plant::step(int i, Wheel target, double rate_dps, double accel_dps2, int32_t wheel_accel_rpm_milli_s)
{
    auto &m = modules[i];
    auto &wheel = wheels[i];
    auto &c = m.unit.controller;
    const unit_measurement_t measured{float(wheel.angle_deg), float(m.steer_mode + m.drive_mode),
                                      float(m.steer_mode - m.drive_mode)};
    // Same low-speed PI blend as drive_rc_step. Shared motor saturation
    // and wheel acceleration FF (difference of commands) live in the real PI.
    const float blend = std::min(1.0f, std::abs(float(target.rpm)) / 30);
    c.config.drive_mode_kp = 90 - 30 * blend;
    c.config.drive_mode_ki = 100 - 50 * blend;
    unit_controller_set_target(&c, target.rpm, target.angle_deg);
    unit_controller_set_steer_rate_ff_rpm(&c, rate_dps / 6);
    unit_controller_set_steer_accel_ff_rpm_per_s(&c, accel_dps2 / 6);
    if (ff == WheelFF::Analytic) {
        // Feed the pinned PI's difference input so its existing FF gain and
        // common saturation operate on the wire slope exactly once.
        c.drive_mode_target_previous = (target.rpm - dt*wheel_accel_rpm_milli_s/1000)/config.drive_ratio;
    }
    auto &out = m.unit.output;
    unit_controller_update(&c, &measured, dt, &out);

    const double common = (out.motor1_current + out.motor2_current) * 0.5;
    const double diff = (out.motor1_current - out.motor2_current) * 0.5;
    apply(i, common, diff);
}

void Plant::coast(int i)
{
    unit_controller_reset(&modules[i].unit.controller);
    apply(i, 0, 0);
}

void Plant::apply(int i, double common, double diff)
{
    auto &m = modules[i];
    auto &wheel = wheels[i];
    Load steering = steer[i], rolling = drive[i];
    steering.friction *= steer_friction;
    rolling.friction *= drive_friction;
    const double a = advance(m.steer_current, common, m.steer_mode, steering) / inertia;
    const double b = advance(m.drive_current, diff, m.drive_mode, rolling) / inertia
                   - cross_inertia[i] * a / drive[i].inertia;
    wheel.angle_deg += (m.steer_mode + 0.5 * dt * a) * config.steer_ratio * 6 * dt;
    m.steer_mode += dt * a;
    m.drive_mode += dt * b;
    wheel.rpm = m.drive_mode * config.drive_ratio;
}

void integrate(Pose &pose, const Wheels &wheels)
{
    double vx = 0, vy = 0, moment = 0, radius2 = 0;
    for (int i = 0; i < 3; ++i) {
        const auto &g = config.modules[i];
        const double v = wheels[i].rpm * 2 * pi * g.wheel_radius_m / 60;
        const double x = v * std::cos(wheels[i].angle_deg / deg);
        const double y = v * std::sin(wheels[i].angle_deg / deg);
        vx += x;
        vy += y;
        moment += g.x_m * y - g.y_m * x;
        radius2 += g.x_m * g.x_m + g.y_m * g.y_m;
    }
    integrate(pose, vx/3, vy/3, moment/radius2);
}

void integrate(Pose &pose, double vx, double vy, double omega)
{
    const double half = dt * omega / 2;
    const double scale = dt * (half == 0 ? 1 : std::sin(half) / half);
    const double c = std::cos(pose.yaw + half), s = std::sin(pose.yaw + half);
    pose.x += scale * (c * vx - s * vy);
    pose.y += scale * (s * vx + c * vy);
    pose.yaw += 2 * half;
}
}  // namespace sil
