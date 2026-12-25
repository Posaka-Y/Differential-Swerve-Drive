#pragma once
#include "control/swerve_coordinator.h"

namespace dsd { namespace central {
struct Pose2d { float x, y, yaw; };
enum FusionFlag : uint16_t { J4_INCONSISTENT = 1, PAIR_INCONSISTENT = 2,
                             J4_BRIDGED = 4, // only valid together with J4_INCONSISTENT
                             CLOCK_DEGRADED = 0x4000, // crystal lost, running on HSI
                             ESTIMATOR_FATAL = 0x8000 };
struct FusionConfig {
    bool allow_degraded_override = false;
    uint32_t max_degraded_ms = 300;
    bool guarded_j4 = false; // production: lateral only, requires corroborating FK
    static FusionConfig j4_bridge() {
        FusionConfig c;
        c.allow_degraded_override = c.guarded_j4 = true;
        return c;
    }
};
struct FusionInput {
    uint64_t time_us;
    float j4, j5, j6; // signed rolling speeds (m/s), synchronised at interval midpoint
    float accel[3], gz; // stationary reference removed, sensor axes, m/s² and rad/s
    bool odom_valid, imu_valid;
    Twist2d fk;
    bool fk_valid;
};
struct FusionOutput {
    Pose2d pose;
    Twist2d twist;
    float residuals[3]; // lateral delta-v (m/s), differential travel (m), FK speed error (m/s)
    uint16_t degraded_flags;
};

// One sample per fresh wheel interval (50..200 Hz). Hold the last estimate on transient loss. No automatic restart after fatal.
class CentralFusion {
public:
    explicit CentralFusion(FusionConfig config = {}) : config_(config) {}
    const FusionOutput &step(const FusionInput &in, bool running = true);
    void gap() { out_.degraded_flags |= ESTIMATOR_FATAL; healthy_ = 0; }
    bool heal();
private:
    unsigned bad_ = 0, healthy_ = 0;
    uint64_t observed_ = 0;
    struct Sample {
        uint64_t time;
        float vx, vy, omega, ax, ay, pair;
        float fk_y; // NaN if unavailable
        float dt, dx, dy; // IMU increments at centre, before rotating-frame correction
    };
    static constexpr unsigned capacity = 43;
    Sample history_[capacity]{};
    unsigned head_ = 0, size_ = 0, good_ = 0;
    Sample &past(unsigned n) { return history_[(head_+capacity-n)%capacity]; }
    FusionConfig config_;
    FusionOutput out_{};
    float last_lat_ = 0;
    uint64_t since_ = 0, agreement_since_ = 0;
    uint64_t recovered_ = 0, frozen_since_ = 0;
    unsigned rebounds_ = 0, rejected_ = 0;
    void monitor(bool running);
    bool bridge_lateral(const Sample &prev, Sample &next);
    void predict(const Sample &prev, const Sample &next);
};
} }
