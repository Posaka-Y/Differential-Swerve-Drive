#pragma once
#include "control/central_rt_core.h"
#include <algorithm>
#include <complex>

namespace sil {
// Evaluation only. Reduce the speed along travel by at most 20%.
// Keep the original position, lateral acceleration and yaw references.
inline std::complex<double> brake_velocity(const dsd::central::TrajectoryRef &r, double lead,
                                           const dsd::central::Twist2d *measured=nullptr)
{
    std::complex<double> v(r.twist.vx_mps, r.twist.vy_mps);
    std::complex<double> a(r.derivative.ax_mps2, r.derivative.ay_mps2);
    const double dot = (a*std::conj(v)).real();
    if (dot >= 0 || lead == 0) return v;
    if (measured) {
        // Ramp from zero to full compensation across 0..0.1 m/s overspeed.
        const std::complex<double> actual(measured->vx_mps,measured->vy_mps);
        const double excess = ((actual-v)*std::conj(v)).real()/std::abs(v);
        lead *= std::clamp(excess/.1,0.,1.);
    }
    v *= 1 - std::min(lead*-dot/std::norm(v), .2);
    return v;
}
}
