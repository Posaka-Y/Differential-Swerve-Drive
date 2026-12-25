#include "control/central_fusion.h"
#include <cassert>
#include <cmath>
#include <initializer_list>

using namespace dsd::central;

namespace {
constexpr auto bridged = J4_INCONSISTENT | J4_BRIDGED;

struct Run {
    CentralFusion fusion;
    FusionInput s{};
    explicit Run(FusionConfig cfg = FusionConfig::j4_bridge()) : fusion(cfg) {
        s.odom_valid = s.imu_valid = s.fk_valid = true;
        s.j5 = s.j6 = 1;
        s.fk = {1,.6f,0};
        for (int i = 0; i < 25; ++i) step(.6f);
    }
    const FusionOutput &step(float j4, bool running = true) {
        s.time_us += 10000;
        s.j4 = j4;
        return fusion.step(s,running);
    }
    void drop() {
        assert(!step(0).degraded_flags);
        assert(step(0).degraded_flags == bridged);
    }
};

void guarded_bridge()
{
    // A 10 ms deficit or 200 ms lift, then one short opposite landing impulse.
    for (int duration : {1,20}) {
        Run r;
        for (int i = 0; i < duration; ++i) r.step(0);
        assert(r.step(.6f).degraded_flags == bridged);
        assert(r.step(.95f).degraded_flags == bridged);
        for (int i = 1; i <= 20; ++i) {
            const auto &o = r.step(.6f);
            assert(o.degraded_flags == (i < 3 ? bridged : 0));
            assert(std::abs(o.twist.vy_mps-.6f) < 1e-5f);
            assert(std::abs(o.pose.y-(r.s.time_us-10000)*.6e-6f) < 1e-5f);
        }
    }
    Run lost;
    lost.drop();
    for (int i=1; i<30; ++i) assert(lost.step(0).degraded_flags == bridged);
    assert(lost.step(0).degraded_flags & ESTIMATOR_FATAL);
    assert(lost.step(.6f).degraded_flags & ESTIMATOR_FATAL);

    Run deadline;
    deadline.drop();
    for (int i=1; i<=30; ++i) assert(deadline.step(.1f).degraded_flags == bridged);
    deadline.s.imu_valid = false; // no grace from an invalid sample at expiry
    assert(deadline.step(.1f).degraded_flags & ESTIMATOR_FATAL);

    CentralFusion slow(FusionConfig::j4_bridge());
    FusionInput zero{};
    zero.odom_valid = zero.imu_valid = zero.fk_valid = true;
    zero.accel[0] = 1.f;
    for (int i=1; i<=60; ++i) {
        zero.time_us = i*10000;
        zero.fk.vy_mps = i*.01f;
        const auto &o = slow.step(zero);
        if (i == 60) assert(o.degraded_flags & ESTIMATOR_FATAL);
    }

    Run wire;
    wire.drop();
    wire.s.odom_valid = false;
    for (int i=1; i<=3; ++i)
        assert(bool(wire.step(0).degraded_flags & ESTIMATOR_FATAL) == (i==3));

    Run chatter;
    chatter.drop();
    for (float j : {.6f,0.f,.6f}) assert(chatter.step(j).degraded_flags == bridged);
    assert(chatter.step(0).degraded_flags & ESTIMATOR_FATAL);

    for (int i=0; i<32; ++i)
        assert(chatter.step(i%2 ? .6f : 0).degraded_flags & ESTIMATOR_FATAL);

    // 30 ms dropout, 30 ms contact, 40 ms dropout. No zero flag or
    // position jump between bounces, then ordinary three-sample recovery.
    Run twice;
    twice.drop();
    for (float j : {0.f,.6f,.6f,.6f,0.f,0.f,0.f,0.f,.6f,.6f}) {
        const auto &o = twice.step(j);
        assert(o.degraded_flags == bridged);
        assert(std::abs(o.pose.y-(twice.s.time_us-10000)*.6e-6f) < 1e-5f);
    }
    assert(!twice.step(.6f).degraded_flags);
    for (int i=0; i<20; ++i) assert(!twice.step(.6f).degraded_flags);

    // The second bounce cannot buy another 300 ms, even with a longer
    // configured limit. Nonzero values keep the frozen-wheel guard separate.
    auto cfg = FusionConfig::j4_bridge();
    cfg.max_degraded_ms = 500;
    Run budget(cfg);
    budget.drop();
    for (int i=1; i<=30; ++i)
        assert(budget.step(i <= 3 ? .6f : .1f).degraded_flags == bridged);
    assert(budget.step(.1f).degraded_flags & ESTIMATOR_FATAL);

    // The span is measured in time, independent of sensor rate.
    Run fast;
    fast.drop();
    for (int i=0; i<=10; ++i) {
        fast.s.time_us -= 5000; // 200 Hz
        assert(fast.step(.6f).degraded_flags == (i < 10 ? bridged : 0));
    }

    Run repeat;
    repeat.drop();
    for (int i=0; i<5; ++i) assert(repeat.step(.6f).degraded_flags == bridged);
    assert(!repeat.step(.6f).degraded_flags);
    repeat.step(0);
    assert(repeat.step(0).degraded_flags == (ESTIMATOR_FATAL | J4_INCONSISTENT));

    Run impact;
    impact.drop();
    impact.s.accel[0] = 32; // IMU X is lateral in base_link
    impact.s.accel[1] = -32;
    impact.step(0);
    impact.s.accel[0] = impact.s.accel[1] = 0;
    for (int i=0; i<20; ++i) {
        const auto &o = impact.step(.6f);
        assert(o.degraded_flags == (i < 5 ? bridged : 0));
        assert(o.twist.vx_mps == 1 && std::abs(o.twist.vy_mps-.6f) < 1e-5f);
    }

    Run broken_imu;
    broken_imu.drop();
    broken_imu.s.accel[0] = 32;
    for (int i=0; i<2; ++i) broken_imu.step(0);
    assert(broken_imu.step(0).degraded_flags & ESTIMATOR_FATAL);

    Run fk;
    fk.drop();
    fk.s.fk.vy_mps = -.6f;
    assert(fk.step(0).degraded_flags & ESTIMATOR_FATAL);
    for (bool imu : {true,false}) {
        Run stale;
        stale.drop();
        for (int i=0; i<3; ++i) assert(stale.step(.6f).degraded_flags == bridged);
        stale.s.fk_valid = false;
        stale.s.imu_valid = imu;
        assert(stale.step(.6f).degraded_flags & ESTIMATOR_FATAL);
    }
    Run mismatch;
    mismatch.drop();
    mismatch.s.fk.vy_mps += .161f;
    assert(mismatch.step(.6f).degraded_flags & ESTIMATOR_FATAL);
    Run missing;
    missing.s.fk_valid = false;
    missing.step(0);
    assert(missing.step(0).degraded_flags & ESTIMATOR_FATAL);

    Run pair;
    pair.drop();
    pair.s.j5 = 0;
    for (int i=0; i<3; ++i) pair.step(0);
    const auto flags = pair.step(0).degraded_flags;
    assert((flags & PAIR_INCONSISTENT) && (flags & ESTIMATOR_FATAL));
    Run probe;
    probe.step(0, false);
    assert(probe.step(0, false).degraded_flags == J4_INCONSISTENT);
}
}

int main()
{
    guarded_bridge();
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
