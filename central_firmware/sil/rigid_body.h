#pragma once
#include "control/swerve_coordinator.h"

namespace sil {
constexpr double dt = 0.001, pi = 3.141592653589793, deg = 180 / pi;
struct Pose { double x, y, yaw; };
struct Wheel { double angle_deg, rpm; };
using Wheels = Wheel[dsd::central::kDriveModuleCount];

// Equal-weight least squares for a ring centered on base_link.
void integrate(Pose &pose, const Wheels &wheels);
void integrate(Pose &pose, const Wheels &wheels, const dsd::central::CoordinatorConfig &geometry);
void integrate(Pose &pose, double vx, double vy, double omega);

}  // namespace sil
