#include "rigid_body.h"
#include <cmath>

namespace sil {
void integrate(Pose &pose, const Wheels &wheels, const dsd::central::CoordinatorConfig &geometry)
{
    double vx = 0, vy = 0, moment = 0, radius2 = 0;
    for (int i = 0; i < 3; ++i) {
        const auto &g = geometry.modules[i];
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
