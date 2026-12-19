// CPU experiment only. Reuse the V3 codec, ARM/permission handshake, and
// commit path in the SIL TU so no policy switch enters production firmware.
#include "../sil/v3_isaac_bridge.cpp"
#include <array>
#include <complex>
#include <random>
#include <stdexcept>
#include <vector>
#include <string>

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

enum Route { Eight, Spin, Stop };
enum Policy { Base, Cosine, Common, Weighted, Speed, Both, Local, LocalSpeed };
struct Sample {
    Z p, v, a;
    double yaw, w, alpha;
};

struct Path {
    Route route;
    int side;
    double spin;
    double duration() const { return route == Eight ? 1 + pi * 1.6 * sqrt(2.) : route == Spin ? 4 : 2; }
    Sample at(double t, double s = 1) const {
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
        double db = step(drive[i], diff, .5 * (o.motor1_current - o.motor2_current), b) -
                    cross[i] * da / (drive[i].inertia * p.inertia);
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
    sim.core = CentralRtCore(boot, {}, config);
    Axis ax[3]{};
    float init[3];
    auto start = path.at(.001);
    for (int i = 0; i < 3; ++i) {
        ax[i].angle = arg(start.v + J * arm(i) * start.w) * deg + p.initial * (i == 0   ? 1
                                                                               : i == 1 ? -.5
                                                                                        : .25);
        init[i] = float(ax[i].angle + front[i]);
    }
    check(v3_sim_arm_and_seed(&sim, 0, init));
    double s = path.factor(policy, p.budget);
    if (policy >= Local && path.route == Spin)
        path.plan(p.budget, policy == Local);
    double duration = path.time.empty() ? path.duration() / s : path.time.back();
    int end = int(ceil(duration * 1000 / 5)) * 5;
    std::vector<Z> curve;
    if (path.route == Eight)
        for (int i = 0; i <= 1000; ++i)
            curve.push_back(path.at(i * path.duration() / 1000).p);
    std::mt19937 rng(seed);
    std::vector<std::array<ModuleFeedback, 3>> history;
    Vec g{1, 1, 1}, previous{};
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
            check(d.permitted);
            m.apply(i, d.output, p);
            u[i] = std::polar(1., m.angle / deg) * (sign[i] * m.b * cfg.drive_ratio / rpm);
        }
        auto motion = fit(u);
        for (int i = 0; i < 3; ++i)
            L += norm(u[i] - motion.wheel(i)) / 3;
        T += norm(motion.v - target.v) + pow(R * (motion.w - target.w), 2);
        pos += motion.v * std::polar(.001, yaw + motion.w * .0005);
        yaw += motion.w * .001;
        if (ms % 5 == 4)
            D = std::max(D, normal(curve, pos));
        if (ms >= end && path.route == Stop)
            stop = std::max(stop, abs(pos - brake));
    }
    if (policy == Local && path.route == Spin) {
        check(peakMotor <= p.budget && maxRate <= 540 && maxAccel <= 3600 && sat == 0);
    }
    printf("%d,%d,%d,%.2f,%.4f,%.4f,%.4f,%.3f,%.3f,%d,%d,%.3f,%.2f,%.3f,%.3f,%.3f,%.3f\n", path.route,
           seed, policy, p.budget, D * 1000, 1000 * sqrt(L / (finish + 200)),
           1000 * sqrt(T / (finish + 200)), finish * .001, stop * 1000, sat, limited, maxRate, maxAccel,
           peakMotor, path.side * path.spin, abs(pos - path.at(path.duration()).p) * 1000,
           (yaw - path.at(path.duration()).yaw) * deg);
}
} // namespace

int main(int argc, char **argv) {
    ModuleFeedback sample[] = {{0, 0, true}, {30, 0, true}, {-60, 0, true}};
    CoordinatorOutput out{};
    CoordinatorState ik{};
    check(coordinate_twist(cfg, {2, 0, 0}, {}, sample, &ik, &out));
    auto ls = gains(Weighted, sample, out);
    check(fabs(2 * ls[0] - 1.55784) < .0001 && fabs(2 * ls[1] - 1.20219) < .0001 &&
          fabs(2 * ls[2] - .87918) < .0001);
    const std::string suite = argc > 1 ? argv[1] : "main";
    check(suite == "main" || suite == "holdout" || suite == "challenge");
    puts("route,seed,policy,budget,D,L,T,time,stop,sat,motor,rate,accel,peak,spin,end_mm,yaw_deg");
    for (int route = 0; route < 3; ++route)
        for (int seed = 0; seed <= 24; ++seed) {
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
            if (suite == "holdout") {
                side = seed % 4 < 2 ? 1 : -1;
                spin = seed % 4 == 1 || seed % 4 == 2 ? 4.9 : 5.1;
            }
            if (suite == "challenge") {
                p = {};
                p.initial = 75;
                spin = 4.35;
            }
            for (int k = 0; k <= LocalSpeed; ++k)
                run({Route(route), side, spin, {}, {}}, Policy(k), p, seed);
        }
}
