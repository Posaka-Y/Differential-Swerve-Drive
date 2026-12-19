#pragma once

#include "control/swerve_coordinator.h"
extern "C" {
#include "control/drive_rc.h"
}

namespace sil {

constexpr double dt = 0.001, pi = 3.141592653589793, deg = 180 / pi;
struct Pose { double x, y, yaw; };
struct Wheel { double angle_deg, rpm; };
using Wheels = Wheel[dsd::central::kDriveModuleCount];

struct Module {
    drive_closed_t unit;
    double steer_current, drive_current, steer_mode, drive_mode;
};

enum class WheelFF { Legacy, Off, Analytic };
struct Plant {
    WheelFF ff;
    // Passive load multipliers for offline sensitivity runs only.
    double steer_friction = 1, drive_friction = 1, inertia = 1;
    Module modules[3]{};
    Wheels wheels{};
    Pose pose{};
    explicit Plant(double start_angle, WheelFF ff = WheelFF::Legacy);
    void coast(int i);
    void step(int i, Wheel target, double rate_dps, double accel_dps2,
              int32_t wheel_accel_rpm_milli_s = 0);
private:
    void apply(int i, double common, double diff);
};

// Equal-weight least squares for a ring centered on base_link.
void integrate(Pose &pose, const Wheels &wheels);
void integrate(Pose &pose, double vx, double vy, double omega);

}  // namespace sil
