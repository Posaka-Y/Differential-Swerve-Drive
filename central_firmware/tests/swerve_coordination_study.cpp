// CPU experiment only. Reuse the V3 codec, ARM/permission handshake, and
// commit path in the SIL TU. Drive gain overrides are confined to this test.
#include "../sil/v3_isaac_bridge.cpp"
#include <array>
#include <cstdlib>
#include <complex>
#include <random>
#include <stdexcept>
#include <vector>
#include <string>

// Test-only V2 friction terms from 7a054209, before V3 current limiting.
// The V3 app still performs every check and supplies its own acceleration FF.
static int profile = 0;
#ifdef STUDY_WRAP_PI
extern "C" void __real_unit_controller_update(unit_controller_t *, const unit_measurement_t *,
                                              float, unit_control_output_t *);
extern "C" void __wrap_unit_controller_update(unit_controller_t *u, const unit_measurement_t *m,
                                              float dt, unit_control_output_t *o) {
    if (profile & 2) {
        const float w = u->target.target_wheel_rpm / DSD_DRIVE_DRIVE_RATIO;
        u->drive_accel_ff_current += 450 * w / (fabsf(w) + 3) + 6 * w;
        if (fabsf(u->drive_mode_filtered_rpm) <= u->config.drive_motion_threshold_rpm &&
            fabsf(w) > u->config.drive_motion_threshold_rpm)
            u->config.drive_mode_ki *= 8; // drive_tick refreshes Ki every ms
    }
    __real_unit_controller_update(u, m, dt, o);
}
#endif

namespace {
using Z = std::complex<double>;
using Vec = std::array<double, 3>;
constexpr double pi = 3.141592653589793, deg = 180 / pi, R = DSD_DRIVE_MODULE_RADIUS_M;
constexpr double rpm = 60 / (2 * pi * DSD_DRIVE_WHEEL_RADIUS_M);
constexpr Z J{0, 1};
const auto cfg = default_coordinator_config();
Z arm(int i) { return {cfg.modules[i].x_m, cfg.modules[i].y_m}; }
double dot(Z a, Z b) { return real(conj(a) * b); }
void check(bool ok) {
    if (!ok)
        throw std::runtime_error("coordination check");
}

float option(const char *key, float fallback = 0) {
    const char *value = std::getenv(key);
    return value ? std::stof(value) : fallback;
}
enum Route { Eight, Spin, Stop, Circle, Ellipse, Field };
enum Policy { Base, Cosine, Common, Weighted, Speed, Both, Local, LocalSpeed };
struct Sample {
    Z p, v, a;
    double yaw, w, alpha;
};

// Competition planner poses at 10 ms, in metres and continuous radians.
// Interpolate sampled velocities just as for proportional translation/yaw.
std::vector<Sample> field;
void readField() {
    double x, y, yaw;
    while (scanf("%lf%lf%lf", &x, &y, &yaw) == 3)
        field.push_back({{x, y}, {}, {}, yaw, 0, 0});
    check(feof(stdin) && field.size() >= 3);
    for (size_t i = 1; i + 1 < field.size(); ++i) {
        field[i].v = (field[i + 1].p - field[i - 1].p) * 50.;
        field[i].w = (field[i + 1].yaw - field[i - 1].yaw) * 50.;
    }
}
struct Path {
    Route route;
    int side;
    double spin;
    double duration() const {
        if (route == Field) return (field.size() - 1) * .01;
        if (route == Circle || route == Ellipse) return 1 + 1.6 * pi;
        if (route == Eight) return 1 + pi * 1.6 * sqrt(2.);
        return route == Spin ? 4 : 2;
    }
    Sample at(double t, double s = 1) const {
        if (route == Field) {
            if (t >= duration()) return field.back();
            const int i = std::max(0, int(floor(100 * t + 1e-8)));
            auto b = field[i];
            if (i + 1 < int(field.size())) {
                b.a = (field[i + 1].v - b.v) * 100.;
                b.alpha = (field[i + 1].w - b.w) * 100.;
            }
            return b;
        }
        // Integrated half-cosine speed ramps of nominal length one second.
        auto ramp = [](double x) -> Vec {
            if (x <= 0)
                return {};
            if (x >= 1)
                return {x - .5, 1, 0};
            return {.5 * (x - sin(pi * x) / pi), .5 * (1 - cos(pi * x)), .5 * pi * sin(pi * x)};
        };
        auto up = ramp(t * s), down = route == Stop ? Vec{} : ramp(t * s - duration() + 1);
        double l = up[0] - down[0], v = (up[1] - down[1]) * s, a = (up[2] - down[2]) * s * s;
        if (route == Ellipse) {
            double q = l * 1.25;
            Z d{1.6 * cos(q), side * sin(q)}, dd{-1.6 * sin(q), side * cos(q)};
            return {{1.6 * sin(q), side * (1 - cos(q))}, d * (1.25 * v),
                    d * (1.25 * a) + dd * (1.5625 * v * v), 0, 0, 0};
        }
        if (route == Circle) {
            Z tangent = std::polar(1., side * l / 1.6 * 2);
            return {-J * (tangent - 1.) * (1.6 * side), 2 * v * tangent,
                    (2 * a + J * (side * 2.5 * v * v)) * tangent, 0, 0, 0};
        }
        if (route != Eight) {
            double k = route == Spin ? spin * side : 0;
            return {2 * l, 2 * v, 2 * a, k * l, k * v, k * a};
        }
        double k = 2 / (1.6 * sqrt(2.)), q = k * l;
        Z p{1.6 * sin(q), side * .8 * sin(2 * q)}, d{1.6 * cos(q), side * 1.6 * cos(2 * q)};
        Z dd{-1.6 * sin(q), -side * 3.2 * sin(2 * q)};
        return {p, d * k * v, d * k * a + dd * k * k * v * v, 0, 0, 0};
    }
    // Full-path constant time dilation. No change of a committed timestamp.
    double factor(Policy policy, double budget) const {
        if (policy < Speed || policy >= Local || route == Stop)
            return 1;
        Vec previous{};
        double ratio = 1;
        for (int k = 0; k <= ceil(duration() * 1000); ++k) {
            auto b = at(k * .001);
            Z v = b.v * std::polar(1., -b.yaw), a = b.a * std::polar(1., -b.yaw) - J * b.w * v;
            for (int i = 0; i < 3; ++i) {
                Z u = v + J * arm(i) * b.w, du = a + J * arm(i) * b.alpha;
                double rate = abs(u) > 1e-9 ? dot(J * u, du) / norm(u) : 0;
                double m = abs(u) * rpm / cfg.drive_ratio + fabs(rate) * deg / 6 / cfg.steer_ratio;
                ratio = std::max({ratio, m / budget, fabs(rate) * deg / 540});
                if (policy == Both)
                    ratio = std::max(ratio, sqrt(fabs(rate - previous[i]) * 1000 * deg / 3600));
                previous[i] = rate;
            }
        }
        return 1 / ratio;
    }
    // Project the admissible (x_k,x_{k+1}) strip backwards, then take the
    // fastest reachable successor. x=(d tau/dt)^2. For the spin path the
    // translational acceleration bound follows from the yaw bound.
    std::vector<double> speed, time;
    void plan(float budget, bool steerAccel) {
        constexpr double h = .001;
        const int n = int(lround(duration() / h));
        struct Knot {
            Vec rate{};
            double yawRate = 0;
        };
        std::vector<Knot> knots(n + 1);
        std::vector<double> upper(n + 1, 1.);
        for (int k = 0; k <= n; ++k) {
            auto b = at(k * h);
            auto &z = knots[k];
            z.yawRate = b.w;
            Z v = b.v * std::polar(1., -b.yaw);
            for (int i = 0; i < 3; ++i) {
                Z u = v + J * arm(i) * b.w;
                // The derivative of the common speed factor is parallel to u.
                double r = abs(u) > 1e-9 ? dot(J * u, -J * b.w * v) / norm(u) : 0;
                z.rate[i] = r;
                double m = abs(u) * rpm / cfg.drive_ratio + fabs(r) * deg / 6 / cfg.steer_ratio;
                double q = std::max({1., m / (.995 * budget), fabs(r) * deg / (.995 * 540)});
                upper[k] = std::min(upper[k], 1 / (q * q));
            }
        }
        auto next = [&](int k, double x) {
            double lo = 0, hi = upper[k + 1];
            auto restrict = [&](double r, double t, double limit) {
                // |r*(y-x)/(2h)+(t-r)*x/h| <= limit
                double b = (t - r) * x / h;
                if (fabs(r) < 1e-10) {
                    if (fabs(b) > limit)
                        hi = -1;
                    return;
                }
                double mid = x - 2 * h * b / r, half = 2 * h * limit / fabs(r);
                lo = std::max(lo, mid - half);
                hi = std::min(hi, mid + half);
            };
            auto &u = knots[k], &v = knots[k + 1];
            if (steerAccel)
                for (int i = 0; i < 3; ++i)
                    restrict(u.rate[i], v.rate[i], .98 * 3600 / deg);
            restrict(u.yawRate, v.yawRate, 8);
            return lo <= hi ? hi : -1.;
        };
        for (int k = n - 1; k >= 0; --k) {
            double lo = 0, hi = upper[k];
            if (next(k, hi) >= 0)
                continue;
            for (int j = 0; j < 42; ++j) {
                double mid = .5 * (lo + hi);
                if (next(k, mid) >= 0)
                    lo = mid;
                else
                    hi = mid;
            }
            upper[k] = lo;
        }
        double x = upper[0];
        time.push_back(0);
        speed.push_back(sqrt(x));
        for (int k = 0; k < n; ++k) {
            x = next(k, x);
            check(x > 0);
            speed.push_back(sqrt(x));
            time.push_back(time.back() + 2 * h / (speed[k] + speed[k + 1]));
        }
    }
    Sample sample(double t, double s) const {
        if (time.empty())
            return at(t, s);
        if (t >= time.back())
            return at(duration());
        auto i = std::upper_bound(time.begin(), time.end(), t) - time.begin() - 1;
        double d = t - time[i], a = (speed[i + 1] - speed[i]) / (time[i + 1] - time[i]);
        double q = speed[i] + a * d;
        auto b = at(i * .001 + d * (speed[i] + .5 * d * a));
        b.a = q * q * b.a + a * b.v;
        b.alpha = q * q * b.alpha + a * b.w;
        b.v *= q;
        b.w *= q;
        return b;
    }
    host::Segment segment(double t, double s, unsigned us) const {
        auto b = sample(t, s);
        Z jerk = (at(t + .0001, s).a - at(t - .0001, s).a) / .0002;
        // Equal polynomial order for proportional translation and yaw.
        // A differing truncation order spuriously rotates near-stationary wheels.
        if (route == Spin) {
            auto next = sample(t + .01, s);
            b.a = (next.v - b.v) / .01;
            b.alpha = (next.w - b.w) / .01;
            jerk = {};
        }
        if (route == Field) jerk = {};
        return {us,
                float(real(b.p)),
                float(real(b.v)),
                float(real(b.a)),
                float(real(jerk)),
                float(imag(b.p)),
                float(imag(b.v)),
                float(imag(b.a)),
                float(imag(jerk)),
                float(b.yaw),
                float(b.w),
                float(b.alpha)};
    }
};

struct Motion {
    Z v{};
    double w = 0;
    Z wheel(int i) const { return v + J * arm(i) * w; }
};
Motion fit(const Z u[3]) {
    Motion m;
    for (int i = 0; i < 3; ++i) {
        m.v += u[i] / 3.;
        m.w += dot(J * arm(i), u[i]) / (3 * R * R);
    }
    return m;
}

Vec gains(Policy policy, const ModuleFeedback f[3], const CoordinatorOutput &out) {
    if (policy == Base || policy >= Speed)
        return {1, 1, 1};
    Z e[3];
    Vec hi{}, b{}, g{};
    for (int i = 0; i < 3; ++i) {
        auto &m = out.modules[i];
        e[i] = std::polar(1., f[i].steer_unwrapped_deg / deg) * (m.wheel_rpm < 0 ? -1. : 1.);
        hi[i] = fabs(m.wheel_rpm);
        double c = cos((m.steer_unwrapped_deg - f[i].steer_unwrapped_deg) / deg);
        b[i] = hi[i] * c;
        g[i] = std::max(0., c);
    }
    if (policy == Common)
        g.fill(*std::min_element(g.begin(), g.end()));
    if (policy == Weighted) {
        for (int k = 0; k < 16; ++k) {
            Z u[3];
            for (int i = 0; i < 3; ++i)
                u[i] = e[i] * hi[i] * g[i];
            auto m = fit(u);
            for (int i = 0; i < 3; ++i)
                g[i] = hi[i] ? std::clamp((b[i] + dot(e[i], m.wheel(i))) / (2 * hi[i]), 0., 1.) : 0;
        }
    }
    return g;
}

// Same lifted-axis fit, coupling direction and update order as sil/swerve_plant.cpp.
// That TU links the archived V2 controller. Keep the plant separate from that ABI.
struct Load {
    double inertia, damping, friction, lag;
};
constexpr Load steer[] = {
    {2.515, .174, 373, 10.30}, {2.889, 1.140, 343, 11.82}, {3.065, .361, 622, 11.62}};
constexpr Load drive[] = {
    {1.900, .345, 171, 11.88}, {2.164, .062, 175, 10.18}, {1.516, 6.296, 213, 6.78}};
constexpr double cross[] = {-.645, -.443, .584};
struct Conditions {
    int lag = 0, missing = 0;
    double load = 0, wheelMass = 1;
    double friction = 1, inertia = 1, initial = 0;
    float budget = cfg.planned_motor_rpm;
};
struct Axis {
    double angle = 0, a = 0, b = 0, common = 0, diff = 0;
    void apply(int i, const unit_control_output_t &o, const Conditions &p) {
        auto step = [&](Load l, double &current, double cmd, double speed) {
            current += (cmd - current) / l.lag;
            return (current - l.damping * speed - p.friction * l.friction * tanh(speed)) /
                   (l.inertia * p.inertia);
        };
        double da = step(steer[i], common, .5 * (o.motor1_current + o.motor2_current), a);
        auto wheel = drive[i];
        // Interpolate to an independent ground-load stress point (1300 raw
        // breakaway, 1800 at 100 wheel rpm). Not an identified contact model.
        wheel.friction += p.load * (1300 - wheel.friction);
        wheel.damping += p.load * (5 * cfg.drive_ratio - wheel.damping);
        double db = (step(wheel, diff, .5 * (o.motor1_current - o.motor2_current), b) -
                     cross[i] * da / (drive[i].inertia * p.inertia)) / p.wheelMass;
        angle += .006 * cfg.steer_ratio * (a + .0005 * da);
        a += .001 * da;
        b += .001 * db;
    }
};

double normal(const std::vector<Z> &curve, Z p) {
    // Closest chord (ties at a crossing give the same distance).
    if (curve.empty())
        return fabs(imag(p));
    double best = 1e9;
    for (size_t i = 1; i < curve.size(); ++i) {
        Z d = curve[i] - curve[i - 1], x = p - curve[i - 1];
        best = std::min(best, norm(x - d * std::clamp(dot(d, x) / norm(d), 0., 1.)));
    }
    return sqrt(best);
}

void run(Path path, Policy policy, Conditions p, int seed) {
    const float angles[] = {150, 270, 30};
    Sim sim(angles, {}, 1, 1400);
    auto config = cfg;
    config.planned_motor_rpm = p.budget;
    config.reversal = ReversalPolicy(int(option("REV")));
    const float kp = option("KP"), ky = option("KY");
    sim.core = CentralRtCore(boot, {kp, ky, .5f, 1}, config);
    Axis ax[3]{};
    float init[3];
    auto start = path.at(path.route == Field ? .01 : .001);
    for (int i = 0; i < 3; ++i) {
        ax[i].angle = arg(start.v + J * arm(i) * start.w) * deg + p.initial * (i == 0   ? 1
                                                                               : i == 1 ? -.5
                                                                                        : .25);
        init[i] = float(ax[i].angle + front[i]);
    }
    check(v3_sim_arm_and_seed(&sim, 0, init));
    for (auto &d : sim.drive) {
        auto &u = d.controller;
        if (profile & 1) {
            u.config.angle_kp_rpm_per_deg = 5.5f;
            u.config.moving_angle_kp_rpm_per_deg = 4.9f;
            u.config.steer_position_friction_gain = 0;
            for (auto &k : u.steer_gain_knots) {
                k.mode_kp = k.speed_rpm ? 92 * 1.4f : 92;
                k.accel_ff_gain = k.decel_ff_gain = 1;
                k.brake_kp_multiplier = 1.35f;
            }
        }
        if (profile & 2)
            u.config.drive_integral_floor_current = 0;
    }
    double s = path.factor(policy, p.budget);
    if (policy >= Local && path.route == Spin)
        path.plan(p.budget, policy == Local);
    double duration = path.time.empty() ? path.duration() / s : path.time.back();
    int end = int(ceil(duration * 1000 / 5)) * 5;
    std::vector<Z> curve;
    if (path.route == Field)
        for (const auto &b : field)
            curve.push_back(b.p);
    if (path.route == Eight || path.route == Ellipse)
        for (int i = 0; i <= 1000; ++i)
            curve.push_back(path.at(i * path.duration() / 1000).p);
    std::mt19937 rng(seed);
    std::vector<std::array<ModuleFeedback, 3>> history;
    Vec g{1, 1, 1}, previous{}, lastAngle{};
    for (int i = 0; i < 3; ++i)
        lastAngle[i] = ax[i].angle;
    int hard = 0, current = 0, trip = -1, errors = 0, steerLimit = 0;
    Vec lastInterpolated = lastAngle;
    double jump1ms = 0, u3Before = NAN, u3Actual = NAN, u3Observed = NAN;
    int midCurrent = 0, midSteer = 0;
    const int poseLag = int(option("POSE_LAG"));
    check(poseLag >= 0 && poseLag <= 40);
    std::vector<Pose2d> poseHistory;
    double jump = 0, error = 0, actualPeak = 0;
    double D = 0, L = 0, T = 0, yaw = 0, stop = 0, maxRate = 0, maxAccel = 0, peakMotor = 0;
    int sat = 0, limited = 0, finish = end;
    int last = 0;
    Motion target;
    Z pos{}, brake{};
    for (int ms = 0; ms < finish + 200; ++ms) {
        uint64_t now = preroll + ms * 1000;
        std::array<ModuleFeedback, 3> measured;
        for (int i = 0; i < 3; ++i)
            measured[i] = {float(ax[i].angle), float(sign[i] * ax[i].b * cfg.drive_ratio), true};
        history.push_back(measured);
        poseHistory.push_back({float(real(pos)), float(imag(pos)), float(yaw)});
        if (ms % 5 == 0) {
            if (ms % 20 == 0 && (path.route != Stop || ms <= end - 60)) {
                host::TrajectoryChunk chunk{uint32_t(2 + ms / 20), sim.epoch, now, 3, {}};
                for (int j = 0; j < 3; ++j)
                    chunk.segments[j] = path.segment(.001 * (ms + 10 * j), s, j == 2 ? 40000 : 10000);
                check(sim.send(now, host::TRAJECTORY_CHUNK, &chunk, chunk.size()));
            }
            if (ms == 0 || int(rng() % 100) >= p.missing || ms - last + p.lag >= 25) {
                last = ms;
                std::copy_n(history[std::max(0, ms - p.lag)].begin(), 3, sim.in.wheels);
            }
            sim.in.pose = poseHistory[std::max(0, ms - poseLag)];
            if (path.route == Eight && ms == 8000) u3Before = measured[2].wheel_rpm;
            if (path.route == Eight && ms == 8040) {
                u3Actual = measured[2].wheel_rpm;
                u3Observed = sim.in.wheels[2].wheel_rpm;
            }
            check(sim.pad(now));
            auto out = sim.core.step(now, sim.in);
            bool stopping = path.route == Stop && ms >= end;
            check(out.op.state == (stopping ? OperationState::Stopping : OperationState::Running));
            if (ms == end)
                brake = pos;
            if (stopping && out.command.vx_mps > 0)
                finish = ms + 5;
            if (!stopping)
                g = gains(policy, sim.in.wheels, out.allocation);
            target = {{out.command.vx_mps, out.command.vy_mps}, out.command.omega_rad_per_s};
            bool clipped = out.allocation.limiting_active;
            for (int i = 0; i < 3; ++i) {
                auto &m = out.allocation.modules[i];
                jump = std::max(jump, fabs(m.steer_unwrapped_deg - lastAngle[i]));
                lastAngle[i] = m.steer_unwrapped_deg;
                m.wheel_rpm *= g[i];
                m.wheel_accel_rpm_per_s *= g[i];
                if (!stopping) {
                    double rate = m.steer_rate_deg_per_s;
                    for (double dt : {0., .005}) {
                        double wheel = fabs(m.wheel_rpm + dt * m.wheel_accel_rpm_per_s);
                        double steerDps = fabs(rate + dt * out.steer_accel_dps2[i]);
                        peakMotor = std::max(peakMotor, wheel / config.drive_ratio +
                                                            steerDps / 6 / config.steer_ratio);
                    }
                    maxRate = std::max(maxRate, fabs(rate));
                    maxAccel = std::max(maxAccel, fabs(rate - previous[i]) * 200);
                    clipped |= fabs(rate) >= 539.999 || fabs(rate - previous[i]) > 18.001;
                    previous[i] = rate;
                }
            }
            sat += clipped && !stopping;
            limited += out.allocation.limiting_active && !stopping;
            check(sim.commit(now, out));
        }
        Z u[3];
        for (int i = 0; i < 3; ++i) {
            auto &d = sim.drive[i];
            auto &m = ax[i];
            drive_tick(&d, now / 1000,
                       {float(m.angle + front[i]),
                        int16_t(lround(19 * (m.a + m.b))),
                        int16_t(lround(19 * (m.a - m.b))),
                        true,
                        true,
                        true,
                        {}});
            double t = .001 * (ms % 5);
            auto &r = d.active;
            double steer = .001 * (r.steer_mdeg + t * (r.steer_rate_mdeg_s + .5 * t * r.steer_accel_mdeg_s2));
            error = std::max(error, fabs(steer - m.angle - front[i]));
            jump1ms = std::max(jump1ms, fabs(steer - front[i] - lastInterpolated[i]));
            lastInterpolated[i] = steer - front[i];
            if (!d.permitted) {
                trip = ms;
                errors = d.errors;
                break;
            }
            steerLimit += fabs(d.output.steer_rpm_command) >= 89.999;
            if (ms >= 500 && ms < end - 500) {
                midCurrent += d.output.torque_scaling_active;
                midSteer += fabs(d.output.steer_rpm_command) >= 89.999;
            }
            hard += d.output.limiting_active;
            current += d.output.torque_scaling_active;
            actualPeak = std::max(actualPeak, fabs(m.a) + fabs(m.b));
            m.apply(i, d.output, p);
            u[i] = std::polar(1., m.angle / deg) * (sign[i] * m.b * cfg.drive_ratio / rpm);
        }
        if (trip >= 0)
            break;
        auto motion = fit(u);
        for (int i = 0; i < 3; ++i)
            L += norm(u[i] - motion.wheel(i)) / 3;
        T += norm(motion.v - target.v) + pow(R * (motion.w - target.w), 2);
        pos += motion.v * std::polar(.001, yaw + motion.w * .0005);
        yaw += motion.w * .001;
        if (ms % 5 == 4)
            D = std::max(D, path.route == Circle ? fabs(abs(pos - J * (path.side * 1.6)) - 1.6)
                                                 : normal(curve, pos));
        if (ms >= end && path.route == Stop)
            stop = std::max(stop, abs(pos - brake));
    }
    if (profile & 1)
        check(sim.drive[0].controller.config.moving_angle_kp_rpm_per_deg == 4.9f);
    if (kp == 0 && ky == 0 && !profile && config.reversal == ReversalPolicy::Legacy &&
        policy == Local && path.route == Spin) {
        check(peakMotor <= p.budget && maxRate <= 540 && maxAccel <= 3600 && sat == 0);
    }
    if (trip >= 0) {
        D = L = T = stop = yaw = NAN;
        pos = NAN;
    }
    printf("%d,%d,%d,%.2f,%.4f,%.4f,%.4f,%.3f,%.3f,%d,%d,%.3f,%.2f,%.3f,%.3f,%.3f,%.3f,"
           "%d,%d,%.4f,%.4f,%d,%d,%.2f,%d,%d,%.2f,%.2f,%d,%.2f,%.2f,%d,%.4f,"
           "%d,%d,%d,%.2f,%.2f,%.2f\n", path.route,
           seed, policy, p.budget, D * 1000, 1000 * sqrt(L / (finish + 200)),
           1000 * sqrt(T / (finish + 200)), finish * .001, stop * 1000, sat, limited, maxRate, maxAccel,
           peakMotor, path.side * path.spin, abs(pos - path.at(path.duration()).p) * 1000,
           (yaw - path.at(path.duration()).yaw) * deg, trip, errors, jump, error,
           hard, current, actualPeak, int(config.reversal), profile, kp, ky, p.lag, p.load, p.wheelMass,
           steerLimit, jump1ms, midCurrent, midSteer, poseLag, u3Before, u3Actual, u3Observed);
}
} // namespace

int main(int argc, char **argv) {
    ModuleFeedback sample[] = {{0, 0, true}, {30, 0, true}, {-60, 0, true}};
    CoordinatorOutput out{};
    CoordinatorState ik{};
    auto instant = cfg; // allocation check without the target slew of the default
    instant.reversal = ReversalPolicy::Legacy;
    check(coordinate_twist(instant, {2, 0, 0}, {}, sample, &ik, &out));
    auto ls = gains(Weighted, sample, out);
    check(fabs(2 * ls[0] - 1.55784) < .0001 && fabs(2 * ls[1] - 1.20219) < .0001 &&
          fabs(2 * ls[2] - .87918) < .0001);
    const std::string suite = argc > 1 ? argv[1] : "main";
    profile = int(option("V2"));
    check(profile >= 0 && profile <= 3 && option("REV") >= 0 && option("REV") <= 2);
#ifndef STUDY_WRAP_PI
    check(!(profile & 2));
#endif
    const bool blind = suite == "blind";
    const bool fresh = suite == "fresh" || blind;
    const bool competition = suite == "field";
    if (competition) readField();
    check(competition || fresh || suite == "main" || suite == "holdout" || suite == "challenge");
    puts("route,seed,policy,budget,D,L,T,time,stop,sat,motor,rate,accel,peak,spin,end_mm,yaw_deg,"
         "trip,errors,jump,error,hard,current,actual,rev,v2,kp,ky,lag,load,mass,steer_limit,jump_1ms,"
         "mid_current,mid_steer,pose_lag,u3_8000,u3_8040,u3_observed");
    const int lastRoute = competition ? Field : blind ? Ellipse : fresh ? Circle : Stop;
    const int lastSeed = blind ? 80 : fresh ? 48 : competition ? 12 : 24;
    const int policy = int(option("POLICY", competition ? 0 : -1));
    check(policy >= -1 && policy <= LocalSpeed && (!competition || policy == 0));
    for (int route = competition ? int(Field) : 0; route <= lastRoute; ++route)
        for (int seed = blind ? 49 : fresh ? 25 : 0; seed <= lastSeed; ++seed) {
            if (suite == "main" && seed > 12)
                continue;
            if (suite == "holdout" && (route != Spin || seed <= 12))
                continue;
            if (suite == "challenge" && (route != Spin || seed != 1))
                continue;
            Conditions p;
            if (seed > 0) {
                std::mt19937 rng(7123 + seed);
                p.lag = rng() % 16;
                p.missing = 15;
                p.friction = .7 + .01 * (rng() % 61);
                p.inertia = .8 + .01 * (rng() % 41);
                p.initial = int(rng() % 61) - 30;
                if (seed % 2 == 0)
                    p.budget = 300;
            }
            int side = seed ? -1 : 1;
            double spin = 5;
            if (fresh || suite == "holdout") {
                side = seed % 4 < 2 ? 1 : -1;
                spin = seed % 4 == 1 || seed % 4 == 2 ? 4.9 : 5.1;
            }
            if (suite == "challenge") {
                p = {};
                p.initial = 75;
                spin = 4.35;
            }
            if (option("ROUTE", -1) >= 0 && route != int(option("ROUTE")))
                continue;
            p.load = option("LOAD");
            p.wheelMass = option("MASS", 1);
            p.lag = int(option("LAG", p.lag));
            check(p.lag >= 0 && p.lag < 25 && p.wheelMass > 0 && p.load >= 0 && p.load <= 1);
            if (blind) {
                spin = 4.65 + .1 * (seed % 6);
                side = seed % 3 ? -1 : 1;
            }
            if (competition)
                p.budget = cfg.planned_motor_rpm;
            for (int k = std::max(0, policy); k <= (policy < 0 ? int(LocalSpeed) : policy); ++k)
                run({Route(route), side, spin, {}, {}}, Policy(k), p, seed);
        }
}
