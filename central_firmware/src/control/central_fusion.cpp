#include "control/central_fusion.h"
#include <math.h>

namespace dsd { namespace central {
namespace {
constexpr float rx = DSD_ODOMETRY_IMU_LINK_XYZ_M_0, ry = DSD_ODOMETRY_IMU_LINK_XYZ_M_1;
constexpr float span = DSD_ODOMETRY_J6_Y_M - DSD_ODOMETRY_J5_Y_M;
bool sustained(float a, float b, float threshold)
{
    return a*b > 0 && fabsf(a) > threshold && fabsf(b) > threshold;
}

void advance(Pose2d &pose, float vx, float vy, float yaw, float dt)
{
    const float c = cosf(yaw), s = sinf(yaw);
    pose.x += (c*vx-s*vy)*dt;
    pose.y += (s*vx+c*vy)*dt;
}
}

// Trapezoidal integration of dv/dt = a_body - omega x v. During
// bridging, use the predicted velocity on both sides, never the failed wheel.
void CentralFusion::predict(const Sample &p, const Sample &s)
{
    auto &v = out_.twist;
    const float k = .5f*s.dt*p.omega, h = .5f*s.dt*s.omega;
    const float x = v.vx_mps+s.dx+k*v.vy_mps, y = v.vy_mps+s.dy-k*v.vx_mps;
    v.vx_mps = (x+h*y)/(1+h*h);
    v.vy_mps = (y-h*x)/(1+h*h);
}

// Keep the independent J5/J6 estimate and pair monitor intact. Replace only
// contaminated lateral endpoints so they cannot echo at the other window edge.
bool CentralFusion::bridge_lateral(const Sample &p, Sample &s)
{
    auto &v = out_.twist;
    const float accel = .5f*s.dt*(p.ay+s.ay);
    float vy = v.vy_mps+s.dy-.5f*s.dt*(p.omega*p.vx+s.omega*s.vx);
    // A single impact enters two trapezoids. Reject an implausible impulse
    // only when FK also contradicts it. Keep the angular lever-arm correction.
    if (fabsf(accel) > .09f && fabsf(vy-s.fk_y) > .09f) {
        if (++rejected_ > 2) return false; // at most one spike, spanning two intervals
        vy -= accel;
        s.dy -= accel; // the same impulse must not survive in the monitor window
    }
    if (!isfinite(s.fk_y) || fabsf(s.fk_y-vy) > .16f) return false;
    v.vx_mps = s.vx;
    s.vy = v.vy_mps = vy+.25f*(s.fk_y-vy);
    return true;
}

void CentralFusion::monitor(bool running)
{
    const auto &s = past(0);
    float lat = 0, pair = 0, dv = 0;
    unsigned anchor = 0;
    // Config 6: two adjacent estimates of delta-v over ~100 ms,
    // and signed J5-J6 travel unexplained by gyro over ~200 ms.
    for (unsigned n = 0; n < size_; ++n) {
        const auto &p = past(n);
        if (n+1 < size_) {
            const auto &prev = past(n+1);
            dv += p.dy-.5f*p.dt*(p.omega*p.vx+prev.omega*prev.vx);
        }
        pair += p.pair*p.dt;
        // Stop at the nearest whole interval.
        const float age = (s.time-p.time)*1e-6f + 1.5f*p.dt;
        if (!anchor && n+1 < size_ && age >= .1f) {
            anchor = n+1;
            lat = s.vy-past(anchor).vy-dv;
        }
        if (age >= .2f) break;
    }
    auto &r = out_.residuals;
    const float smooth = (lat+last_lat_)*.5f;
    last_lat_ = lat;
    uint16_t flags = 0;
    if (sustained(smooth,r[0],.16f)) flags |= J4_INCONSISTENT;
    if (sustained(pair,r[1],.025f)) flags |= PAIR_INCONSISTENT;
    r[0] = smooth;
    r[1] = pair;

    if (!config_.allow_degraded_override) {
        out_.degraded_flags = flags;
        return;
    }
    if (config_.guarded_j4) {
        if (out_.degraded_flags & J4_BRIDGED) {
            if (flags & PAIR_INCONSISTENT) out_.degraded_flags |= PAIR_INCONSISTENT | ESTIMATOR_FATAL;
            return;
        }
        out_.degraded_flags = flags;
        if (!running || flags != J4_INCONSISTENT) return;
        if (recovered_ && s.time-recovered_ < 100000) {
            gap();
            return;
        }
        out_.degraded_flags |= J4_BRIDGED;
        rejected_ = rebounds_ = good_ = 0;
    } else {
        if (out_.degraded_flags || !flags) return;
        out_.degraded_flags = flags;
    }
    since_ = s.time;
    // Reconstruct velocity from before the detection delay. Correct only
    // increments already published, then integrate the current one in step().
    if (flags & PAIR_INCONSISTENT) {
        anchor = size_-1;
        while (anchor && s.time-past(anchor-1).time >= 200000) --anchor;
    }
    auto &v = out_.twist;
    v.vx_mps = past(anchor).vx;
    v.vy_mps = past(anchor).vy;
    float yaw = out_.pose.yaw;
    for (unsigned i = 1; i < anchor; ++i) yaw -= past(i).omega*past(i).dt;
    Pose2d corrected = out_.pose;
    for (unsigned i = anchor; i > 1; --i) {
        auto &p = past(i-1);
        const float raw_y = p.vy;
        if (config_.guarded_j4) {
            if (!bridge_lateral(past(i),p)) {
                gap();
                return;
            }
        } else predict(past(i),p);
        advance(corrected,v.vx_mps-p.vx,v.vy_mps-raw_y,yaw+.5f*p.omega*p.dt,p.dt);
        yaw += p.omega*p.dt;
    }
    out_.pose = corrected;
}

bool CentralFusion::heal()
{
    if (!(out_.degraded_flags & ESTIMATOR_FATAL) || healthy_ < 5) return false;
    // Keep the published pose. Do not integrate across an unobserved interval.
    size_ = good_ = healthy_ = bad_ = 0;
    recovered_ = frozen_since_ = 0;
    last_lat_ = 0;
    out_.twist = {};
    out_.degraded_flags = 0;
    for (auto &r : out_.residuals) r = 0;
    return true;
}

const FusionOutput &CentralFusion::step(const FusionInput &in, bool running)
{
    auto &flags = out_.degraded_flags;
    // DEM-style consecutive PREFAILED/PREPASSED runs. The gap deadline
    // is independent of sample count and invalidates prior healing evidence.
    if (size_ && in.time_us > observed_ && in.time_us-observed_ > 50000) gap();
    const bool ordered = !size_ || in.time_us > observed_;
    if (ordered) observed_ = in.time_us;
    const auto &fk = in.fk;
    const bool blend = in.fk_valid && isfinite(fk.vx_mps) && isfinite(fk.vy_mps)
                    && isfinite(fk.omega_rad_per_s);
    // Invalid samples and FK loss must never extend an existing deadline.
    const uint32_t limit_ms = config_.max_degraded_ms < 300 ? config_.max_degraded_ms : 300;
    if ((flags & J4_BRIDGED) && !(flags & ESTIMATOR_FATAL) &&
        (!blend || observed_-since_ > uint64_t(limit_ms)*1000)) {
        gap();
        return out_;
    }
    const auto &p = past(0);
    const float *a = in.accel;
    if (!in.imu_valid || !in.odom_valid || !isfinite(in.gz) || !isfinite(a[0]) ||
        !isfinite(a[1]) || !isfinite(a[2]) || !isfinite(in.j4) || !isfinite(in.j5) ||
        !isfinite(in.j6) || !ordered) {
        good_ = healthy_ = 0;
        if (bad_ < 3) ++bad_;
        if (bad_ == 3 || (size_ && observed_-p.time > 50000)) gap();
        return out_;
    }
    bad_ = 0;
    if (size_ && in.time_us-p.time > 50000 && !(flags & ESTIMATOR_FATAL)) gap();
    if (flags & ESTIMATOR_FATAL) {
        if (healthy_ < 5) ++healthy_;
        return out_;
    }
    const float w = in.gz*DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_2_2;
    const float vx = .5f*(in.j5+in.j6+(DSD_ODOMETRY_J5_Y_M+DSD_ODOMETRY_J6_Y_M)*w);
    const float vy = in.j4-DSD_ODOMETRY_J4_X_M*w;
    const float ax = DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_0_0*a[0]
                   + DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_0_1*a[1]
                   + DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_0_2*a[2];
    const float ay = DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_1_0*a[0]
                   + DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_1_1*a[1]
                   + DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_1_2*a[2];
    const float dt = size_ ? (in.time_us-p.time)*1e-6f : 0;
    // Body derivative = a_imu + w² r - alpha x r - w x v.
    // Integrate alpha exactly as delta-omega, avoiding gyro differentiation.
    head_ = (head_+1)%capacity;
    auto &s = history_[head_];
    s = {in.time_us,vx,vy,w,ax+w*w*rx,ay+w*w*ry,
         in.j5-in.j6-span*w,NAN,dt,0,0};
    if (size_) {
        s.dx = .5f*dt*(p.ax+s.ax)+(w-p.omega)*ry;
        s.dy = .5f*dt*(p.ay+s.ay)-(w-p.omega)*rx;
    }
    if (size_ < capacity) ++size_;
    out_.residuals[2] = blend ? hypotf(vx-fk.vx_mps,vy-fk.vy_mps) : 0;
    if (blend) s.fk_y = fk.vy_mps;
    // A counter already frozen at launch can miss the delta-v threshold
    // throughout a slow ramp. Compare at the wheel, including the yaw lever.
    if (config_.guarded_j4 && running && blend && in.j4 == 0 &&
        fabsf(s.fk_y+DSD_ODOMETRY_J4_X_M*w) > .16f) {
        if (!frozen_since_) frozen_since_ = s.time;
        if (s.time-frozen_since_ > uint64_t(limit_ms)*1000) {
            flags |= J4_INCONSISTENT;
            gap();
            return out_;
        }
    } else frozen_since_ = 0;
    monitor(running);
    if (flags & ESTIMATOR_FATAL) return out_;
    auto &v = out_.twist;
    const bool bridging = config_.guarded_j4 ? (flags & J4_BRIDGED) != 0
                                            : flags && config_.allow_degraded_override;
    if (bridging) {
        if (!config_.guarded_j4 && s.time-since_ > uint64_t(config_.max_degraded_ms)*1000) {
            flags |= ESTIMATOR_FATAL;
            return out_;
        }
        if (config_.guarded_j4) {
            if (!bridge_lateral(p,s)) {
                gap();
                return out_;
            }
            const bool agree = in.j4 != 0 && fabsf(vy-v.vy_mps) < .09f && fabsf(s.pair) < .12f;
            if (!agree && good_ && ++rebounds_ > 1) {
                gap();
                return out_;
            }
            // A brief landing can agree for several samples before a second
            // bounce. Keep 0x0005 and the original deadline throughout.
            // After the one allowed interruption, use the original 3 samples:
            // another interruption or early recurrence is fatal either way.
            if (agree && !good_) agreement_since_ = s.time;
            good_ = agree ? good_+1 : 0;
            if (good_ >= 3 && (rebounds_ || s.time-agreement_since_ >= 50000)) {
                recovered_ = s.time;
                flags = good_ = 0;
                last_lat_ = out_.residuals[0] = 0;
                s.vy = vy;
            }
        } else {
            predict(p,s);
            if (blend) {
                v.vx_mps += .25f*(fk.vx_mps-v.vx_mps);
                v.vy_mps += .25f*(fk.vy_mps-v.vy_mps);
            }
            // A frozen counter can agree briefly at a velocity reversal.
            const bool rolling = !(flags & J4_INCONSISTENT) || in.j4 != 0;
            const bool agree = rolling && hypotf(vx-v.vx_mps,vy-v.vy_mps) < .09f && fabsf(s.pair) < .12f;
            good_ = agree ? good_+1 : 0;
            if (good_ >= 2) {
                flags = good_ = 0;
                size_ = 1;
                s.dt = last_lat_ = out_.residuals[0] = out_.residuals[1] = 0;
            }
        }
    }
    if (!flags || !bridging) v = {vx,vy,w};
    v.omega_rad_per_s = w;
    advance(out_.pose,v.vx_mps,v.vy_mps,out_.pose.yaw+.5f*w*dt,dt);
    out_.pose.yaw += w*dt;
    return out_;
}
} }
