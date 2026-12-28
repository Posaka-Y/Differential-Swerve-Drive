#include "route_search.hpp"

#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstring>
#include <limits>
#include <mutex>
#include <thread>

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kDegToRad = kPi / 180.0;
constexpr double kTheta = -110.0 * kDegToRad;
constexpr double kLutScale = static_cast<double>(ROLLING_LUT_SIZE) / (2.0 * kPi);
constexpr double kStage[3] = {1.462, 2.481, -kPi * 0.5};
constexpr double kGateVel[3] = {0.12, 0.0, 0.0};
constexpr double kZero3[3] = {0.0, 0.0, 0.0};
constexpr double kTrenchEndPose[3] = {2.43, 2.481, -kPi * 0.5};

// rotate_left(PIVOTS) from diamond_planner.py: (-py, px)
constexpr double kWheelArm[3][2] = {
    {0.13498597, -0.23380231},
    {0.13498547, 0.23380261},
    {-0.26997150, 0.00000064},
};

constexpr int kArcSamples = 51;
constexpr int kReserveSamples = 33;
constexpr int kBlendSamples = 71;

constexpr int kNumShifts = 18;
constexpr double kShifts[kNumShifts][3] = {
    {0.0, 0.0, 0.0},
    {0.0, 0.0, 0.26},
    {0.0, 0.0, -0.26},
    {-0.10, 0.10, -0.25},
    {0.11, 0.0, 0.0},
    {0.0, 0.15, -0.20},
    {0.08, -0.075, 0.20},
    {0.03, 0.025, 0.12},
    {-0.10, 0.0, 0.15},
    {0.16, 0.10, -0.25},
    {-0.05, 0.12, 0.14},
    {0.06, -0.14, -0.24},
    {0.10, 0.10, 0.25},
    {-0.11, -0.055, -0.12},
    {0.02, 0.16, 0.32},
    {0.02, 0.18, -0.3},
    {-0.025, 0.02, -0.45},
    {0.12, -0.06, -0.28},
};

constexpr int kNumOutside = 27;
constexpr double kOutsideX[3] = {0.185, 0.21, 0.235};
constexpr double kOutsideY[3] = {-0.035, 0.015, 0.060};
constexpr double kOutsideH[3] = {-0.18, -0.02, 0.16};

struct TurnSpec {
    bool active;
    double duration;
    double pose[3];
    double vel[3];
};

constexpr TurnSpec kTurns[7] = {
    {false, 0.0, {0.0, 0.0, 0.0}, {0.0, 0.0, 0.0}},
    {true, 0.8, {1.245, 2.799, -0.558}, {-0.269, -0.257, -1.114}},
    {true, 0.9, {1.219, 2.793, -0.589}, {-0.281, -0.151, -1.066}},
    {false, 0.0, {0.0, 0.0, 0.0}, {0.0, 0.0, 0.0}},
    {true, 0.8, {1.245, 2.799, -0.558}, {-0.269, -0.257, -1.114}},
    {true, 1.8, {1.21, 2.308, -1.2}, {0.0, -0.51, -0.45}},
    {false, 0.0, {0.0, 0.0, 0.0}, {0.0, 0.0, 0.0}},
};

struct PrecomputedTables {
    double u[kBlendSamples];
    double b0[kBlendSamples][7];
    double b1[kBlendSamples][7];
    double b2[kBlendSamples][7];
    double bump0[kBlendSamples];
    double bump1[kBlendSamples];
    double bump2[kBlendSamples];
    double shift_norm[kNumShifts];
    double outside_shifts[kNumOutside][3];
    double outside_norm[kNumOutside];

    PrecomputedTables() {
        static constexpr double kBinom6[7] = {1.0, 6.0, 15.0, 20.0, 15.0, 6.0, 1.0};
        static constexpr double kBinom5[6] = {1.0, 5.0, 10.0, 10.0, 5.0, 1.0};
        static constexpr double kBinom4[5] = {1.0, 4.0, 6.0, 4.0, 1.0};

        for (int k = 0; k < kBlendSamples; ++k) {
            const double t = static_cast<double>(k) / static_cast<double>(kBlendSamples - 1);
            const double omt = 1.0 - t;
            u[k] = t;

            double tp[7], om[7];
            tp[0] = 1.0;
            om[0] = 1.0;
            for (int i = 1; i <= 6; ++i) {
                tp[i] = tp[i - 1] * t;
                om[i] = om[i - 1] * omt;
            }

            // Degree-6 Bernstein basis B_{i,6}(t)
            for (int i = 0; i <= 6; ++i) {
                b0[k][i] = kBinom6[i] * tp[i] * om[6 - i];
            }

            // First derivative d/du B_{i,6}(u) = 6 * (B_{i-1,5}(u) - B_{i,5}(u))
            double b5[6];
            for (int i = 0; i <= 5; ++i) {
                b5[i] = kBinom5[i] * tp[i] * om[5 - i];
            }
            for (int i = 0; i <= 6; ++i) {
                const double left = (i > 0) ? b5[i - 1] : 0.0;
                const double right = (i < 6) ? b5[i] : 0.0;
                b1[k][i] = 6.0 * (left - right);
            }

            // Second derivative d^2/du^2 B_{i,6}(u) = 30 * (B_{i-2,4} - 2 B_{i-1,4} + B_{i,4})
            double b4[5];
            for (int i = 0; i <= 4; ++i) {
                b4[i] = kBinom4[i] * tp[i] * om[4 - i];
            }
            for (int i = 0; i <= 6; ++i) {
                const double m2 = (i >= 2) ? b4[i - 2] : 0.0;
                const double m1 = (i >= 1 && i <= 5) ? b4[i - 1] : 0.0;
                const double m0 = (i <= 4) ? b4[i] : 0.0;
                b2[k][i] = 30.0 * (m2 - 2.0 * m1 + m0);
            }

            bump0[k] = 64.0 * tp[3] * om[3];
            bump1[k] = 192.0 * tp[2] * om[2] * (1.0 - 2.0 * t);
            bump2[k] = 64.0 * (6.0 * t - 36.0 * tp[2] + 60.0 * tp[3] - 30.0 * tp[4]);
        }

        for (int s = 0; s < kNumShifts; ++s) {
            shift_norm[s] = std::sqrt(
                kShifts[s][0] * kShifts[s][0] +
                kShifts[s][1] * kShifts[s][1] +
                kShifts[s][2] * kShifts[s][2]);
        }

        int idx = 0;
        for (int ix = 0; ix < 3; ++ix) {
            for (int iy = 0; iy < 3; ++iy) {
                for (int ih = 0; ih < 3; ++ih) {
                    outside_shifts[idx][0] = kOutsideX[ix];
                    outside_shifts[idx][1] = kOutsideY[iy];
                    outside_shifts[idx][2] = kOutsideH[ih];
                    outside_norm[idx] = std::sqrt(
                        kOutsideX[ix] * kOutsideX[ix] +
                        kOutsideY[iy] * kOutsideY[iy] +
                        kOutsideH[ih] * kOutsideH[ih]);
                    ++idx;
                }
            }
        }
    }
};

const PrecomputedTables& tables() {
    static const PrecomputedTables kTables;
    return kTables;
}

inline int lut_index(double angle) {
    // Matches np.rint(angle * scale).astype(int) % 1440
    const long idx = static_cast<long>(std::nearbyint(angle * kLutScale));
    int r = static_cast<int>(idx % ROLLING_LUT_SIZE);
    if (r < 0) {
        r += ROLLING_LUT_SIZE;
    }
    return r;
}

inline double round2(double x) {
    return std::nearbyint(x * 100.0) / 100.0;
}

// Construct degree-5 Bernstein control points for C2 Hermite on [start, stop].
inline void build_bpoly5(
    double start_t,
    double stop_t,
    const double a[3][3],
    const double b[3][3],
    double c[6][3]) {
    const double L = stop_t - start_t;
    const double L5 = L * 0.2;
    const double L2_20 = L * L * 0.05;
    for (int d = 0; d < 3; ++d) {
        c[0][d] = a[0][d];
        c[1][d] = a[0][d] + L5 * a[1][d];
        c[2][d] = a[0][d] + 2.0 * L5 * a[1][d] + L2_20 * a[2][d];
        c[5][d] = b[0][d];
        c[4][d] = b[0][d] - L5 * b[1][d];
        c[3][d] = b[0][d] - 2.0 * L5 * b[1][d] + L2_20 * b[2][d];
    }
}

// Construct degree-6 Bernstein control points matching approach.blend().
inline void build_blend6(
    double start_t,
    double stop_t,
    const double a[3][3],
    const double b[3][3],
    const double offset[3],
    double c6[7][3]) {
    double c5[6][3];
    build_bpoly5(start_t, stop_t, a, b, c5);
    for (int d = 0; d < 3; ++d) {
        c6[0][d] = c5[0][d];
        for (int k = 1; k <= 5; ++k) {
            const double w = static_cast<double>(k) / 6.0;
            c6[k][d] = w * c5[k - 1][d] + (1.0 - w) * c5[k][d];
        }
        c6[6][d] = c5[5][d];
        c6[3][d] += (64.0 / 20.0) * offset[d];
    }
}

// Evaluate degree-6 Bernstein curve and its 1st & 2nd derivatives at the 71 blend samples.
inline void eval_blend6_base(
    const double c6[7][3],
    double duration,
    double base_p[kBlendSamples][3],
    double base_v[kBlendSamples][3],
    double base_a[kBlendSamples][3]) {
    const auto& tbl = tables();
    const double inv_d = 1.0 / duration;
    const double inv_d2 = inv_d * inv_d;

    for (int k = 0; k < kBlendSamples; ++k) {
        for (int d = 0; d < 3; ++d) {
            double p = 0.0, v = 0.0, a = 0.0;
            for (int i = 0; i < 7; ++i) {
                const double ci = c6[i][d];
                p += tbl.b0[k][i] * ci;
                v += tbl.b1[k][i] * ci;
                a += tbl.b2[k][i] * ci;
            }
            base_p[k][d] = p;
            base_v[k][d] = v * inv_d;
            base_a[k][d] = a * inv_d2;
        }
    }
}

inline void eval_arc_point(
    const RollingCue& cue,
    double reach,
    double side,
    double angle_rad,
    double spin,
    double focus,
    double t,
    double out_p[3],
    double out_v[3],
    double out_a[3]) {
    const double theta = angle_rad - spin * (t - focus);
    const double ct = std::cos(theta);
    const double st = std::sin(theta);
    const double x = reach * ct - side * st;
    const double y = reach * st + side * ct;
    const double dt = t - cue.stamp;
    out_p[0] = cue.x + cue.vx * dt - x;
    out_p[1] = cue.y + cue.vy * dt - y;
    out_p[2] = theta - kTheta - kPi;

    out_v[0] = cue.vx - spin * y;
    out_v[1] = cue.vy + spin * x;
    out_v[2] = -spin;

    const double spin2 = spin * spin;
    out_a[0] = x * spin2;
    out_a[1] = y * spin2;
    out_a[2] = 0.0;
}

// Single-trajectory quality check matching search_route.quality() with early exits.
double eval_quality_single(
    int n,
    const double* t,
    const double (*pose)[3],
    const double (*vel)[3],
    const double (*acc)[3],
    const RollingCue* obstacles,
    int num_obstacles,
    int skip_obstacle_idx,
    bool carrying,
    const RollingFootprint& fp,
    double fp_max_radius) {
    double x_min = std::numeric_limits<double>::infinity();
    double x_max = -std::numeric_limits<double>::infinity();
    double y_min = std::numeric_limits<double>::infinity();
    double y_max = -std::numeric_limits<double>::infinity();
    double spd2_min = std::numeric_limits<double>::infinity();

    // Pass 1: fast scalar/kinematic & wall bounds with immediate exit
    for (int k = 0; k < n; ++k) {
        const double x = pose[k][0];
        const double y = pose[k][1];
        const double h = pose[k][2];
        const double vx = vel[k][0];
        const double vy = vel[k][1];
        const double wz = vel[k][2];
        const double ax = acc[k][0];
        const double ay = acc[k][1];
        const double az = acc[k][2];

        if (x < x_min) x_min = x;
        if (x > x_max) x_max = x;
        if (y < y_min) y_min = y;
        if (y > y_max) y_max = y;

        const double spd2 = vx * vx + vy * vy;
        if (spd2 >= 0.73 * 0.73) return std::numeric_limits<double>::infinity();
        if (spd2 < spd2_min) spd2_min = spd2;

        if (std::fabs(wz) >= 1.48) return std::numeric_limits<double>::infinity();
        if (ax * ax + ay * ay >= 0.90 * 0.90) return std::numeric_limits<double>::infinity();
        if (std::fabs(az) >= 2.8) return std::numeric_limits<double>::infinity();

        // Wall clearance using Footprint support LUT
        const int idx = lut_index(-h);
        const int idx_w = (idx + 720) % ROLLING_LUT_SIZE;
        const int idx_s = (idx + 1080) % ROLLING_LUT_SIZE;
        if (!(x > 0.056 + fp.support[idx_w] &&
              x < 1.944 - fp.support[idx] &&
              y > 0.056 + fp.support[idx_s])) {
            return std::numeric_limits<double>::infinity();
        }
    }

    double clear = x_min - 0.038;
    clear = std::fmin(clear, 1.962 - x_max);
    clear = std::fmin(clear, y_min - 0.038);
    clear = std::fmin(clear, 3.37 - y_max);
    if (!(clear > 0.393)) return std::numeric_limits<double>::infinity();
    const double speed_min = std::sqrt(spd2_min);
    if (carrying && !(speed_min > 0.066)) return std::numeric_limits<double>::infinity();

    // Pass 2: obstacle clearance (skip atan2/LUT whenever strictly outside circumscribed radius)
    for (int oi = 0; oi < num_obstacles; ++oi) {
        if (oi == skip_obstacle_idx) continue;
        const RollingCue& obs = obstacles[oi];
        const double conservative_lim = fp_max_radius + obs.margin;
        const double conservative_lim2 = conservative_lim * conservative_lim;
        double min_dist2 = std::numeric_limits<double>::infinity();
        for (int k = 0; k < n; ++k) {
            const double dt = t[k] - obs.stamp;
            const double dx = (obs.x + obs.vx * dt) - pose[k][0];
            const double dy = (obs.y + obs.vy * dt) - pose[k][1];
            const double dist2 = dx * dx + dy * dy;
            if (dist2 <= conservative_lim2) {
                const double dist = std::sqrt(dist2);
                const double dir = std::atan2(dy, dx) - pose[k][2];
                const int ridx = lut_index(dir);
                if (!(dist > fp.radius[ridx] + obs.margin)) {
                    return std::numeric_limits<double>::infinity();
                }
            }
            if (dist2 < min_dist2) min_dist2 = dist2;
        }
        clear = std::fmin(clear, std::sqrt(min_dist2) - 0.0325);
    }

    // Pass 3: wheel steering spin demand (diamond_planner.wheel_vectors)
    double demand = 0.0;
    for (int k = 0; k < n; ++k) {
        const double h = pose[k][2];
        const double ch = std::cos(h);
        const double sh = std::sin(h);
        const double vx = vel[k][0];
        const double vy = vel[k][1];
        const double wz = vel[k][2];
        const double ax = acc[k][0];
        const double ay = acc[k][1];
        const double az = acc[k][2];

        const double tx = ch * vx + sh * vy;
        const double ty = -sh * vx + ch * vy;
        const double dx = (ch * ax + sh * ay) + wz * ty;
        const double dy = (-sh * ax + ch * ay) - wz * tx;

        for (int w = 0; w < 3; ++w) {
            const double wx = tx + wz * kWheelArm[w][0];
            const double wy = ty + wz * kWheelArm[w][1];
            const double dwx = dx + az * kWheelArm[w][0];
            const double dwy = dy + az * kWheelArm[w][1];
            const double denom = std::fmax(wx * wx + wy * wy, 1e-10);
            const double spin = std::fabs(wx * dwy - wy * dwx) / denom;
            if (spin >= 8.0) return std::numeric_limits<double>::infinity();
            if (spin > demand) demand = spin;
        }
    }

    return 0.035 * demand - 1.2 * std::fmin(clear, 0.55) - 0.55 * std::fmin(speed_min, 0.14);
}

// Evaluate best_blend over shifts (SHIFTS or OUTSIDE) using zero heap allocations.
bool best_blend_cpp(
    double start_t,
    double stop_t,
    double c6[7][3],
    const RollingCue* obstacles,
    int num_obstacles,
    int skip_obstacle_idx,
    bool carrying,
    const RollingFootprint& fp,
    double fp_max_radius,
    bool use_outside,
    int* out_shift_idx,
    double* out_score) {
    const auto& tbl = tables();
    const double duration = stop_t - start_t;
    const double inv_d = 1.0 / duration;
    const double inv_d2 = inv_d * inv_d;

    double t[kBlendSamples];
    for (int k = 0; k < kBlendSamples; ++k) {
        t[k] = start_t + tbl.u[k] * duration;
    }

    double base_p[kBlendSamples][3];
    double base_v[kBlendSamples][3];
    double base_a[kBlendSamples][3];
    eval_blend6_base(c6, duration, base_p, base_v, base_a);

    const int nshifts = use_outside ? kNumOutside : kNumShifts;
    const double (*shifts)[3] = use_outside ? tbl.outside_shifts : kShifts;
    const double* norms = use_outside ? tbl.outside_norm : tbl.shift_norm;

    double best_score = std::numeric_limits<double>::infinity();
    int best_idx = -1;

    double p[kBlendSamples][3];
    double v[kBlendSamples][3];
    double a[kBlendSamples][3];

    for (int s = 0; s < nshifts; ++s) {
        const double sx = shifts[s][0];
        const double sy = shifts[s][1];
        const double sh = shifts[s][2];
        const bool nonzero = (sx != 0.0 || sy != 0.0 || sh != 0.0);

        const double (*use_p)[3] = base_p;
        const double (*use_v)[3] = base_v;
        const double (*use_a)[3] = base_a;

        if (nonzero) {
            for (int k = 0; k < kBlendSamples; ++k) {
                const double b0 = tbl.bump0[k];
                const double b1 = tbl.bump1[k] * inv_d;
                const double b2 = tbl.bump2[k] * inv_d2;
                p[k][0] = base_p[k][0] + b0 * sx;
                p[k][1] = base_p[k][1] + b0 * sy;
                p[k][2] = base_p[k][2] + b0 * sh;
                v[k][0] = base_v[k][0] + b1 * sx;
                v[k][1] = base_v[k][1] + b1 * sy;
                v[k][2] = base_v[k][2] + b1 * sh;
                a[k][0] = base_a[k][0] + b2 * sx;
                a[k][1] = base_a[k][1] + b2 * sy;
                a[k][2] = base_a[k][2] + b2 * sh;
            }
            use_p = p;
            use_v = v;
            use_a = a;
        }

        const double q = eval_quality_single(
            kBlendSamples, t, use_p, use_v, use_a, obstacles, num_obstacles, skip_obstacle_idx, carrying, fp,
            fp_max_radius);
        if (std::isfinite(q)) {
            const double total = q + 0.05 * norms[s];
            if (total < best_score) {
                best_score = total;
                best_idx = s;
            }
        }
    }

    if (best_idx < 0) {
        return false;
    }

    for (int d = 0; d < 3; ++d) {
        c6[3][d] += (64.0 / 20.0) * shifts[best_idx][d];
    }
    *out_shift_idx = best_idx;
    *out_score = best_score;
    return true;
}

bool clear_bpoly5_internal(
    const double c5[6][3],
    double start_t,
    double end_t,
    const RollingCue* obstacles,
    int num_obstacles,
    int skip_obstacle_idx,
    const RollingFootprint& fp) {
    static constexpr double kBinom5[6] = {1.0, 5.0, 10.0, 10.0, 5.0, 1.0};
    const double span = end_t - start_t;
    const int n = 1 + static_cast<int>(std::ceil(span / 0.03));
    const double inv_nm1 = (n > 1) ? (1.0 / static_cast<double>(n - 1)) : 0.0;

    for (int k = 0; k < n; ++k) {
        const double u = static_cast<double>(k) * inv_nm1;
        const double omt = 1.0 - u;
        const double tk = start_t + u * span;

        double tp[6], om[6];
        tp[0] = 1.0;
        om[0] = 1.0;
        for (int i = 1; i <= 5; ++i) {
            tp[i] = tp[i - 1] * u;
            om[i] = om[i - 1] * omt;
        }

        double px = 0.0, py = 0.0, ph = 0.0;
        for (int i = 0; i <= 5; ++i) {
            const double w = kBinom5[i] * tp[i] * om[5 - i];
            px += w * c5[i][0];
            py += w * c5[i][1];
            ph += w * c5[i][2];
        }

        for (int oi = 0; oi < num_obstacles; ++oi) {
            if (oi == skip_obstacle_idx) continue;
            const RollingCue& obs = obstacles[oi];
            const double dt = tk - obs.stamp;
            const double dx = (obs.x + obs.vx * dt) - px;
            const double dy = (obs.y + obs.vy * dt) - py;
            const double dist = std::sqrt(dx * dx + dy * dy);
            const double dir = std::atan2(dy, dx) - ph;
            if (dist <= fp.radius[lut_index(dir)] + obs.margin) {
                return false;
            }
        }
    }
    return true;
}

}  // namespace

extern "C" {

int rolling_footprint_clear_bpoly5(
    const double c[6][3],
    double start_t,
    double end_t,
    const RollingCue* obstacles,
    int32_t num_obstacles,
    const RollingFootprint* footprint) {
    if (!c || !footprint || num_obstacles < 0) return 0;
    return clear_bpoly5_internal(c, start_t, end_t, obstacles, num_obstacles, -1, *footprint) ? 1 : 0;
}

int rolling_route_choose(
    const RollingSearchRequest* req,
    const RollingFootprint* footprint,
    RollingSearchResult* out) {
    if (!req || !footprint || !out) return -1;
    const auto t0 = std::chrono::steady_clock::now();

    std::memset(out, 0, sizeof(*out));
    out->found = 0;
    out->candidate_index = -1;
    out->track_index = -1;
    out->turn_index = -1;
    out->via_shift_index = -1;
    out->entry_shift_index = -1;
    out->finish_shift_index = -1;
    out->cost = std::numeric_limits<double>::infinity();

    const int ncand = req->num_candidates;
    const int nobs = req->num_obstacles;
    if (ncand <= 0 || ncand > ROLLING_MAX_TRACKS || nobs < 0 || nobs > ROLLING_MAX_OBSTACLES) {
        const auto t1 = std::chrono::steady_clock::now();
        out->solve_us = std::chrono::duration<double, std::micro>(t1 - t0).count();
        return 0;
    }

    // Filter candidates at t = 6.0 (matching search_route.choose)
    int good_idx[ROLLING_MAX_TRACKS];
    int ngood = 0;
    for (int i = 0; i < ncand; ++i) {
        const RollingCue& cue = req->candidates[i].cue;
        const double dt6 = 6.0 - cue.stamp;
        const double x6 = cue.x + cue.vx * dt6;
        const double y6 = cue.y + cue.vy * dt6;
        if (0.100 < x6 && x6 < 1.88 && 0.100 < y6 && y6 < 2.42) {
            good_idx[ngood++] = i;
        }
    }
    if (ngood == 0) {
        const auto t1 = std::chrono::steady_clock::now();
        out->solve_us = std::chrono::duration<double, std::micro>(t1 - t0).count();
        return 0;
    }

    static constexpr double kAnglesMain[10] = {-77, -54, -93, -34, -108, -18, -125, -65, -145, -72};
    static constexpr double kRatesMain[5] = {0.34, 0.245, 0.45, -0.28, -0.225};

    static constexpr double kAnglesExt[13] = {-112, -105, -97, -87, -130, -140, -38, -24, -15, -154, -125, -118, -146};
    static constexpr double kRatesExt[8] = {0.17, -0.174, 0.2, -0.2, -0.29, 0.25, 0.28, 0.32};

    static constexpr double kAnglesOut[9] = {-77, -85, -93, -97, -101, -105, -112, -120, -125};
    static constexpr double kRatesOut[6] = {0.225, 0.245, 0.275, 0.32, -0.225, -0.28};

    double gate_state[3][3];
    double trench_end_state[3][3];
    for (int d = 0; d < 3; ++d) {
        gate_state[0][d] = kStage[d];
        gate_state[1][d] = kGateVel[d];
        gate_state[2][d] = 0.0;
        trench_end_state[0][d] = kTrenchEndPose[d];
        trench_end_state[1][d] = 0.0;
        trench_end_state[2][d] = 0.0;
    }

    double fp_max_radius = 0.0;
    for (int i = 0; i < ROLLING_LUT_SIZE; ++i) {
        if (footprint->radius[i] > fp_max_radius) fp_max_radius = footprint->radius[i];
    }

    // Cache turn[1] via blend since index 1 and index 4 share it
    bool turn1_computed = false;
    bool turn1_valid = false;
    double turn1_via_c[7][3];
    int turn1_via_shift = -1;

    double arc_t[kArcSamples];
    double arc_p[kArcSamples][3];
    double arc_v[kArcSamples][3];
    double arc_a[kArcSamples][3];

    for (int turn_index = 0; turn_index < 7; ++turn_index) {
        const bool outside = (turn_index == 6);
        const TurnSpec& turn = kTurns[turn_index];

        double via_c[7][3];
        double via_end_t = req->scan_end;
        double via_end_state[3][3];
        int via_shift_idx = -1;

        if (turn.active) {
            via_end_t = req->scan_end + turn.duration;
            for (int d = 0; d < 3; ++d) {
                via_end_state[0][d] = turn.pose[d];
                via_end_state[1][d] = turn.vel[d];
                via_end_state[2][d] = 0.0;
            }
            if (turn_index == 4 && turn1_computed) {
                if (!turn1_valid) continue;
                std::memcpy(via_c, turn1_via_c, sizeof(via_c));
                via_shift_idx = turn1_via_shift;
            } else {
                build_blend6(req->scan_end, via_end_t, req->scan_end_state, via_end_state, kZero3, via_c);
                double via_score = 0.0;
                const bool ok = best_blend_cpp(
                    req->scan_end, via_end_t, via_c, req->obstacles, nobs, -1, false, *footprint,
                    fp_max_radius, false, &via_shift_idx, &via_score);
                if (turn_index == 1) {
                    turn1_computed = true;
                    turn1_valid = ok;
                    if (ok) {
                        std::memcpy(turn1_via_c, via_c, sizeof(via_c));
                        turn1_via_shift = via_shift_idx;
                    }
                }
                if (!ok) continue;
            }
        }

        const double* angles = nullptr;
        const double* rates = nullptr;
        int n_angles = 0;
        int n_rates = 0;
        if (outside) {
            angles = kAnglesOut;
            n_angles = 9;
            rates = kRatesOut;
            n_rates = 6;
        } else if (turn_index < 3) {
            angles = kAnglesMain;
            n_angles = 10;
            rates = kRatesMain;
            n_rates = 5;
        } else {
            angles = kAnglesExt;
            n_angles = req->reserve_motion ? 13 : 10;
            rates = kRatesExt;
            n_rates = req->reserve_motion ? 8 : 5;
        }

        const double u_start = turn.active ? via_end_t : req->scan_end;
        const double (*first_state)[3] = turn.active ? via_end_state : req->scan_end_state;

        for (int gi = 0; gi < ngood; ++gi) {
            const int ci = good_idx[gi];
            const RollingCandidate& cand = req->candidates[ci];
            const RollingCue& cue = cand.cue;
            const double y5 = cue.y + cue.vy * (5.0 - cue.stamp);

            if (outside) {
                if (cue.vy <= 0.005 || y5 < 1.35) continue;
            }

            const double away = std::fmax(0.0, 1.8 - y5);
            const double focus = round2(turn.active ? (5.60 + 1.36 * away) : (4.95 + 1.55 * away));
            const double exit_t = round2(focus + 3.20);
            const double gate = round2(exit_t + 4.10 + 1.30 * away);
            const double end_t = round2(gate + 2.85);

            // Target bounds and obstacle proximity check (independent of angle/spin!)
            const double dt_step = (exit_t - focus) / static_cast<double>(kArcSamples - 1);
            bool target_ok = true;
            for (int k = 0; k < kArcSamples; ++k) {
                const double tk = focus + static_cast<double>(k) * dt_step;
                arc_t[k] = tk;
                const double dtc = tk - cue.stamp;
                const double tx = cue.x + cue.vx * dtc;
                const double ty = cue.y + cue.vy * dtc;
                if (tx < 0.104 || ty < 0.104 || tx > 1.86 || ty > 2.48) {
                    target_ok = false;
                    break;
                }
            }
            if (!target_ok) continue;

            for (int oi = 0; oi < nobs && target_ok; ++oi) {
                if (oi == cand.obstacle_index) continue;
                const RollingCue& obs = req->obstacles[oi];
                const double lim = 0.11 + obs.margin;
                const double lim2 = lim * lim;
                for (int k = 0; k < kArcSamples; ++k) {
                    const double tk = arc_t[k];
                    const double tx = cue.x + cue.vx * (tk - cue.stamp);
                    const double ty = cue.y + cue.vy * (tk - cue.stamp);
                    const double ox = obs.x + obs.vx * (tk - obs.stamp);
                    const double oy = obs.y + obs.vy * (tk - obs.stamp);
                    const double dx = tx - ox;
                    const double dy = ty - oy;
                    if (dx * dx + dy * dy < lim2) {
                        target_ok = false;
                        break;
                    }
                }
            }
            if (!target_ok) continue;

            // Trench segment is also independent of angle/spin!
            double trench_c[6][3];
            build_bpoly5(gate, end_t, gate_state, trench_end_state, trench_c);
            const bool trench_ok = clear_bpoly5_internal(
                trench_c, gate, end_t, req->obstacles, nobs, cand.obstacle_index, *footprint);
            if (!trench_ok) continue;

            const double entry_offset[3] = {
                turn.active ? 0.0 : -0.06,
                turn.active ? 0.04 : -0.02,
                std::fmin(0.35, 0.16 * away),
            };
            static constexpr double kFinishOffset[3] = {0.035, -0.035, 0.27};

            for (int ai = 0; ai < n_angles; ++ai) {
                const double angle_deg = angles[ai];
                const double angle_rad = angle_deg * kDegToRad;

                for (int ri = 0; ri < n_rates; ++ri) {
                    const double spin = rates[ri];

                    if (req->reserve_motion) {
                        double travel = 0.0;
                        double prev_x = 0.0, prev_y = 0.0;
                        const double rdt = (exit_t - focus) / static_cast<double>(kReserveSamples - 1);
                        for (int k = 0; k < kReserveSamples; ++k) {
                            const double tk = focus + static_cast<double>(k) * rdt;
                            double p3[3], v3[3], a3[3];
                            eval_arc_point(cue, req->reach, req->side, angle_rad, spin, focus, tk, p3, v3, a3);
                            if (k > 0) {
                                const double dx = p3[0] - prev_x;
                                const double dy = p3[1] - prev_y;
                                travel += std::sqrt(dx * dx + dy * dy);
                            }
                            prev_x = p3[0];
                            prev_y = p3[1];
                        }
                        if (travel < 0.30) continue;
                    }

                    // Evaluate arc trajectory
                    for (int k = 0; k < kArcSamples; ++k) {
                        eval_arc_point(
                            cue, req->reach, req->side, angle_rad, spin, focus, arc_t[k],
                            arc_p[k], arc_v[k], arc_a[k]);
                    }

                    const double arc_score = eval_quality_single(
                        kArcSamples, arc_t, arc_p, arc_v, arc_a,
                        req->obstacles, nobs, cand.obstacle_index, true, *footprint, fp_max_radius);
                    if (!std::isfinite(arc_score)) continue;

                    // Connect entry and finish blends
                    double at_start[3][3], at_end[3][3];
                    for (int d = 0; d < 3; ++d) {
                        at_start[0][d] = arc_p[0][d];
                        at_start[1][d] = arc_v[0][d];
                        at_start[2][d] = arc_a[0][d];
                        at_end[0][d] = arc_p[kArcSamples - 1][d];
                        at_end[1][d] = arc_v[kArcSamples - 1][d];
                        at_end[2][d] = arc_a[kArcSamples - 1][d];
                    }

                    double entry_c[7][3];
                    build_blend6(u_start, focus, first_state, at_start, entry_offset, entry_c);
                    int entry_shift_idx = -1;
                    double score_in = 0.0;
                    if (!best_blend_cpp(
                            u_start, focus, entry_c, req->obstacles, nobs, -1, false, *footprint,
                            fp_max_radius, outside, &entry_shift_idx, &score_in)) {
                        continue;
                    }

                    double finish_c[7][3];
                    build_blend6(exit_t, gate, at_end, gate_state, kFinishOffset, finish_c);
                    int finish_shift_idx = -1;
                    double score_out = 0.0;
                    if (!best_blend_cpp(
                            exit_t, gate, finish_c, req->obstacles, nobs, cand.obstacle_index, true, *footprint,
                            fp_max_radius, false, &finish_shift_idx, &score_out)) {
                        continue;
                    }

                    const double total_cost =
                        gate + score_in + arc_score + score_out + cand.sigma_v * 180.0 + cue.rms * 35.0;
                    if (!out->found || total_cost < out->cost) {
                        out->found = 1;
                        out->candidate_index = ci;
                        out->track_index = cand.track_index;
                        out->turn_index = turn_index;
                        out->has_via = turn.active ? 1 : 0;
                        out->outside = outside ? 1 : 0;
                        out->via_shift_index = via_shift_idx;
                        out->entry_shift_index = entry_shift_idx;
                        out->finish_shift_index = finish_shift_idx;
                        out->angle_deg = angle_deg;
                        out->spin = spin;
                        out->cost = total_cost;
                        out->away = away;
                        out->focus = focus;
                        out->exit_t = exit_t;
                        out->gate = gate;
                        out->end_t = end_t;
                        out->via_end_t = via_end_t;
                        if (turn.active) {
                            std::memcpy(out->via_c, via_c, sizeof(via_c));
                        }
                        std::memcpy(out->entry_c, entry_c, sizeof(entry_c));
                        std::memcpy(out->finish_c, finish_c, sizeof(finish_c));
                        std::memcpy(out->trench_c, trench_c, sizeof(trench_c));
                    }
                }
            }
        }

        if (out->found) {
            break;
        }
    }

    const auto t1 = std::chrono::steady_clock::now();
    out->solve_us = std::chrono::duration<double, std::micro>(t1 - t0).count();
    return 0;
}

}  // extern "C"

struct RollingAsyncPlanner {
    RollingFootprint footprint;

    // Single-slot lock-free handoff between 1 ms RT thread and background worker thread.
    // RT thread only touches atomics (never takes mutex in poll/submit!).
    RollingSearchRequest pending_req;
    uint64_t pending_id = 0;
    std::atomic<bool> req_ready{false};

    RollingSearchResult ready_res;
    uint64_t ready_id = 0;
    std::atomic<bool> res_ready{false};

    std::atomic<bool> stop_flag{false};
    std::mutex wake_mtx;
    std::condition_variable wake_cv;
    std::thread worker;

    explicit RollingAsyncPlanner(const RollingFootprint& fp) : footprint(fp) {
        worker = std::thread([this]() { run(); });
    }

    ~RollingAsyncPlanner() {
        stop_flag.store(true, std::memory_order_release);
        {
            std::lock_guard<std::mutex> lk(wake_mtx);
            wake_cv.notify_one();
        }
        if (worker.joinable()) {
            worker.join();
        }
    }

    void run() {
        while (!stop_flag.load(std::memory_order_acquire)) {
            if (!req_ready.load(std::memory_order_acquire)) {
                std::unique_lock<std::mutex> lk(wake_mtx);
                wake_cv.wait_for(lk, std::chrono::milliseconds(1), [this]() {
                    return req_ready.load(std::memory_order_acquire) ||
                           stop_flag.load(std::memory_order_acquire);
                });
                continue;
            }
            // Copy request locally so RT thread is never blocked.
            RollingSearchRequest local_req = pending_req;
            const uint64_t local_id = pending_id;
            req_ready.store(false, std::memory_order_release);

            RollingSearchResult local_res;
            rolling_route_choose(&local_req, &footprint, &local_res);

            // Wait only if previous result was not consumed yet (brief spin/yield).
            while (res_ready.load(std::memory_order_acquire) &&
                   !stop_flag.load(std::memory_order_acquire)) {
                std::this_thread::yield();
            }
            if (stop_flag.load(std::memory_order_acquire)) break;

            ready_res = local_res;
            ready_id = local_id;
            res_ready.store(true, std::memory_order_release);
        }
    }
};

extern "C" {

RollingAsyncPlanner* rolling_async_create(const RollingFootprint* footprint) {
    if (!footprint) return nullptr;
    return new RollingAsyncPlanner(*footprint);
}

void rolling_async_destroy(RollingAsyncPlanner* planner) {
    delete planner;
}

int rolling_async_submit(
    RollingAsyncPlanner* planner,
    uint64_t request_id,
    const RollingSearchRequest* req) {
    if (!planner || !req) return 0;
    if (planner->req_ready.load(std::memory_order_acquire)) {
        return 0;  // Previous request still queued
    }
    planner->pending_req = *req;
    planner->pending_id = request_id;
    planner->req_ready.store(true, std::memory_order_release);
    // Notify without blocking RT thread (try_lock only)
    if (planner->wake_mtx.try_lock()) {
        planner->wake_cv.notify_one();
        planner->wake_mtx.unlock();
    }
    return 1;
}

int rolling_async_poll(
    RollingAsyncPlanner* planner,
    uint64_t* out_request_id,
    RollingSearchResult* out_result) {
    if (!planner || !out_result) return 0;
    if (!planner->res_ready.load(std::memory_order_acquire)) {
        return 0;
    }
    *out_result = planner->ready_res;
    if (out_request_id) {
        *out_request_id = planner->ready_id;
    }
    planner->res_ready.store(false, std::memory_order_release);
    return 1;
}

}  // extern "C"
