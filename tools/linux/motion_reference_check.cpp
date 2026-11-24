// Host-only, ideal prealigned wheels. Check every reference slice against core limits.
#include "control/swerve_coordinator.h"
#include "control/steer_trajectory.h"
#include <cassert>
#include <cmath>
#include <iostream>

using namespace dsd::central;

int main() {
    auto config = default_coordinator_config();
    auto steering = default_steer_trajectory_config();
    CoordinatorState state{};
    ModuleFeedback feedback[kDriveModuleCount]{};
    bool aligned[kDriveModuleCount]{};
    Twist2d twist{}, previous{};
    double t, last = 0;
    while (std::cin >> t >> twist.vx_mps >> twist.vy_mps >> twist.omega_rad_per_s) {
        double dt = t - last;
        TwistDerivative2d derivative{};
        if (dt > 0) {
            derivative.ax_mps2 = (twist.vx_mps - previous.vx_mps) / dt;
            derivative.ay_mps2 = (twist.vy_mps - previous.vy_mps) / dt;
            derivative.alpha_rad_per_s2 = (twist.omega_rad_per_s - previous.omega_rad_per_s) / dt;
        }
        CoordinatorOutput output{};
        assert(coordinate_twist(config, twist, derivative, feedback, &state, &output));
        assert(!output.limiting_active);
        for (int i = 0; i < kDriveModuleCount; ++i) {
            const auto &m = output.modules[i];
            assert(m.motor_budget_used_rpm <= config.planned_motor_rpm);
            assert(std::abs(m.steer_rate_deg_per_s) <= steering.max_rate_deg_per_s);
            if (aligned[i])
                assert(std::abs(m.steer_unwrapped_deg-feedback[i].steer_unwrapped_deg)
                       <= steering.max_rate_deg_per_s * dt + 1e-4);
            if (m.held_at_zero_speed) {
                assert(m.steer_unwrapped_deg == feedback[i].steer_unwrapped_deg);
                assert(m.wheel_rpm == 0);
            } else {
                aligned[i] = true;
            }
            feedback[i] = {m.steer_unwrapped_deg, m.wheel_rpm, true};
        }
        last = t;
        previous = twist;
    }
    assert(last > 0);
}
