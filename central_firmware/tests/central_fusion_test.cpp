#include "control/central_fusion.h"
#include <cassert>
#include <cmath>

using namespace dsd::central;

int main()
{
    FusionConfig cfg;
    cfg.allow_degraded_override = true;
    FusionInput s{};
    s.odom_valid = s.imu_valid = true;
    s.j4 = .6f;
    s.j5 = s.j6 = 1;
    CentralFusion shadow, active(cfg), permanent(cfg), slip(cfg);
    for (unsigned k = 0; k < 50; ++k) {
        s.time_us = k*20000;
        FusionInput broken = s;
        if (k >= 15) broken.j4 = 0;
        const auto &p = permanent.step(broken);
        if (k == 32) assert(p.degraded_flags & ESTIMATOR_FATAL);
        if (k >= 25) broken = s;
        const auto &a = active.step(broken);
        const auto &b = shadow.step(broken);
        if (k < 15 || k >= 27) assert(!a.degraded_flags);
        if (k >= 17 && k < 25) assert(a.degraded_flags == J4_INCONSISTENT);
        if (k == 17) assert(b.degraded_flags == J4_INCONSISTENT);
        if (k == 30) {
            assert(std::abs(a.pose.y-.36f)<1e-5f && std::abs(b.pose.y-.24f)<1e-5f);
            assert(b.degraded_flags == J4_INCONSISTENT); // return edge still in 100 ms window
        }
        if (k >= 32) assert(!b.degraded_flags);
        broken = s;
        broken.fk_valid = true;
        broken.fk = {1,.6f,0};
        if (k >= 15 && k < 25) broken.j5 = .5f;
        const auto &f = slip.step(broken);
        if (k == 23) assert(f.degraded_flags == PAIR_INCONSISTENT && f.residuals[2] == .25f);
        if (k >= 27) assert(!f.degraded_flags && std::abs(f.pose.x-k*.02f)<1e-5f);
    }
    s.time_us += 20000;
    s.imu_valid = false;
    assert(!active.step(s).degraded_flags);
    s.time_us += 20000;
    s.imu_valid = true;
    assert(!active.step(s).degraded_flags);
    s.imu_valid=false;
    for (int n=1;n<=3;n++) {
        s.time_us+=10000;
        assert(bool(active.step(s).degraded_flags & ESTIMATOR_FATAL)==(n==3));
    }
    s.imu_valid=true;
    for (int n=1;n<=5;n++) {
        s.time_us+=10000;
        assert(active.step(s).degraded_flags & ESTIMATOR_FATAL);
        assert(active.heal()==(n==5));
    }
    s.time_us+=10000;
    assert(!active.step(s).degraded_flags);

    // A still-frozen J4 must not be cleared as lateral speed crosses zero.
    CentralFusion reversal(cfg);
    for (unsigned k = 0; k < 50; ++k) {
        s.time_us = k*20000;
        s.j4 = k < 15 ? .9f-.04f*k : 0;
        s.accel[0] = -2.f;
        const auto &o = reversal.step(s);
        if (k >= 18) assert(o.degraded_flags & J4_INCONSISTENT);
    }

    // Stationary centre with increasing yaw.
    CentralFusion turn(cfg);
    for (unsigned k = 0; k < 60; ++k) {
        const float w = .04f*k;
        s.time_us = k*20000;
        s.gz = w*DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_2_2;
        s.accel[0] = 2*DSD_ODOMETRY_IMU_LINK_XYZ_M_0;
        s.accel[1] = -w*w*DSD_ODOMETRY_IMU_LINK_XYZ_M_0;
        s.j4 = w*DSD_ODOMETRY_J4_X_M;
        s.j5 = -w*DSD_ODOMETRY_J5_Y_M;
        s.j6 = -w*DSD_ODOMETRY_J6_Y_M;
        const auto &o = turn.step(s);
        assert(!o.degraded_flags && std::abs(o.residuals[0]) < 1e-5f && std::abs(o.residuals[1]) < 1e-5f);
    }
}
