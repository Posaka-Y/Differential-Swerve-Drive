#include "error_budget.h"
#include <algorithm>
#include <cmath>
#include <complex>
#include <fstream>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>

extern "C" {
void *rc_create(uint64_t boot);
void rc_destroy(void *);
void rc_seed(void *, const float angles[3]);
int rc_targets(void *, float vx, float vy, float omega, const float feedback[6], float dt, float out[12]);
}

namespace {
using namespace sil;
using namespace dsd::central;
using XY = std::complex<double>;
const XY left(0, 1);

struct Reference {
    Pose pose;
    Twist2d twist;
    TwistDerivative2d derivative;
};

// Quintic velocity transition, with exact integral and derivatives.
struct Ramp { double integral, value, rate, accel; };
Ramp ramp(double t, double duration)
{
    const double u = std::min(1., std::max(0., t / duration)), v = 1 - u;
    return {duration*u*u*u*u*(2.5 - 3*u + u*u) + std::max(0., t-duration),
            u*u*u*(10 - 15*u + 6*u*u), 30*u*u*v*v/duration, 60*u*v*(1-2*u)/(duration*duration)};
}

// cross20 geometry (tools/linux/figure_eight_speed.py). Smooth the four
// curvature jumps over 0.4 m by matching position and its first two derivatives.
const double r = 0.8, separation = 4.25 - 2*r;
const double arc = r * (pi - std::acos(2*r / separation));
const double line = std::sqrt(separation*separation - 4*r*r);
const double length = 4*arc + 2*line;
struct Path { XY p, tangent, curvature; };

Path circle(double s, double center, double sign)
{
    const XY normal = std::polar(1., sign*s/r);
    return {center + r*normal, sign*left*normal, -normal/r};
}

Path eight(double s)
{
    // Reflection about the x axis traverses the second half in reverse.
    if (s > length/2) {
        const auto a = eight(length-s);
        return {std::conj(a.p), -std::conj(a.tangent), std::conj(a.curvature)};
    }
    const auto join = circle(arc, -r, 1);
    const Path straight{join.p + (s-arc)*join.tangent, join.tangent, 0};
    const bool near = s < arc + line/2;
    const Path curve = near ? circle(s, -r, 1) : circle(s-length/2+pi*r, -r-separation, -1);
    const auto w = ramp((near ? s-arc : arc+line-s) + 0.2, 0.4);
    const XY dp = straight.p - curve.p, dv = straight.tangent - curve.tangent;
    const double dw = near ? w.rate : -w.rate;
    return {curve.p + w.value*dp, curve.tangent + w.value*dv + dw*dp,
            (1-w.value)*curve.curvature + 2*dw*dv + w.accel*dp};
}

enum Route { Straight, Eight, Corner };
struct Scenario { const char *name; Route route; int lag_ms; };
const Scenario scenarios[] = {{"straight_accel_decel", Straight, 0}, {"figure8_2mps", Eight, 0},
                              {"sharp_corner_blend", Corner, 0}, {"figure8_2mps_jitter10ms", Eight, 10}};

double duration(Route route) { return route == Eight ? length/2 + 1.25 : 4; }

Reference sample(Route route, double t)
{
    const auto up = ramp(t, 1.25), down = ramp(t-duration(route)+1.25, 1.25);
    const double s = 2*(up.integral-down.integral), v = 2*(up.value-down.value);
    const double a = 2*(up.rate-down.rate);
    XY pos = s, vel = v, acc = a;
    double yaw = 0, omega = 0, alpha = 0;
    if (route == Eight) {
        const auto path = eight(s);
        pos = path.p;
        vel = path.tangent*v;
        acc = path.tangent*a + path.curvature*v*v;
    } else if (route == Corner) {
        const auto turn = ramp(t-1.6, 0.8);
        pos += (left-1.) * (2*(turn.integral-down.integral));
        vel += (left-1.) * (2*(turn.value-down.value));
        acc += (left-1.) * (2*(turn.rate-down.rate));
        yaw = pi/4*turn.value;
        omega = pi/4*turn.rate;
        alpha = pi/4*turn.accel;
    }
    // Body derivative includes rotation of the coordinate basis.
    vel *= std::polar(1., -yaw);
    acc = acc*std::polar(1., -yaw) - left*omega*vel;
    return {{pos.real(), pos.imag(), yaw}, {float(vel.real()), float(vel.imag()), float(omega)},
            {float(acc.real()), float(acc.imag()), float(alpha)}};
}

// One 200 Hz frame per module: angle, angular rate, angular acceleration,
// wheel rpm. A null bridge selects direct FF, which also supplies wheel slope.
void allocate(Route route, double t, bool first, const Wheels &wheels, void *bridge,
              CoordinatorState &state, float frame[12], float wheel_accel[3])
{
    static const auto config = default_coordinator_config();
    const auto ref = sample(route, t);
    ModuleFeedback feedback[3];
    float raw[6];
    for (int i = 0; i < 3; ++i) {
        raw[i] = wheels[i].angle_deg;
        raw[i+3] = wheels[i].rpm;
        feedback[i] = {raw[i], raw[i+3], true};
    }
    if (bridge) {
        if (first) rc_seed(bridge, raw);
        const auto &v = ref.twist;
        if (!rc_targets(bridge, v.vx_mps, v.vy_mps, v.omega_rad_per_s, raw, 5*dt, frame))
            throw std::runtime_error("RC bridge rejected reference");
    } else {
        // An analytic chunk supplies a second rate sample for steer acceleration.
        const auto next = sample(route, t+5*dt);
        CoordinatorOutput now, end;
        if (!coordinate_twist(config, ref.twist, ref.derivative, feedback, &state, &now))
            throw std::runtime_error("IK rejected reference");
        auto preview = state;
        if (!coordinate_twist(config, next.twist, next.derivative, feedback, &preview, &end))
            throw std::runtime_error("IK rejected preview");
        for (int i = 0; i < 3; ++i) {
            const auto &m = now.modules[i];
            frame[4*i] = m.steer_unwrapped_deg;
            frame[4*i+1] = m.steer_rate_deg_per_s;
            frame[4*i+2] = m.held_at_zero_speed || end.modules[i].held_at_zero_speed ? 0 :
                (end.modules[i].steer_rate_deg_per_s - m.steer_rate_deg_per_s)/(5*dt);
            frame[4*i+3] = m.wheel_rpm;
            wheel_accel[i] = m.wheel_accel_rpm_per_s;
        }
    }
}

struct Injection {
    int latency_ms, jitter_ms;
    double bias_mm, noise_mm;
};

Budget run(Scenario scenario, bool direct, Injection injection = {})
{
    CoordinatorState state{};
    Plant plant(scenario.route == Eight ? 90 : 0);
    std::unique_ptr<void, decltype(&rc_destroy)> bridge(direct ? nullptr : rc_create(1), rc_destroy);
    Budget result;
    Pose commanded{}, delayed{}, offset{};
    float frame[12]{}, wheel_accel[3]{};
    uint32_t seed = 42;
    auto noise = [&]() {
        seed = 1664525u * seed + 1013904223u;
        return (double(seed) / 2147483648. - 1);
    };
    int lag = 0;
    const int ticks = int(std::ceil(duration(scenario.route)*1000)) + 500
                    + injection.latency_ms + injection.jitter_ms;
    for (int k = 0; k < ticks; ++k) {
        if (k % 5 == 0) {
            lag = std::max(0, scenario.lag_ms + injection.latency_ms + int(std::round(injection.jitter_ms*noise())));
            const double t = (k-lag)*dt;
            // Stitch delayed pose increments across timestamp changes. A
            // jitter step changes the sampled twist, never teleports the robot.
            if (injection.jitter_ms) {
                const Pose origin = sample(scenario.route, t).pose;
                offset.yaw = delayed.yaw - origin.yaw;
                const XY shift = XY(delayed.x, delayed.y) - std::polar(1., offset.yaw)*XY(origin.x, origin.y);
                offset.x = shift.real();
                offset.y = shift.imag();
            }
            allocate(scenario.route, t, k == 0, plant.wheels, bridge.get(), state, frame, wheel_accel);
        }

        // Baseline holds rc_targets as in control_bridge.cpp. Direct FF
        // samples the segment at each 1 ms interval midpoint.
        const double h = direct ? (k%5 + 0.5)*dt : 0;
        Wheels targets, actual;
        for (int i = 0; i < 3; ++i) {
            const float *f = frame + 4*i;
            auto &target = targets[i];
            target = {f[0] + h*(f[1] + h*f[2]/2), f[3] + h*wheel_accel[i]};
            const auto before = plant.wheels[i];
            if (!direct) target.rpm *= drive_rc_alignment_scale(target.angle_deg-before.angle_deg);
            plant.step(i, target, f[1]+h*f[2], f[2]);
            const auto &after = plant.wheels[i];
            actual[i] = {(before.angle_deg+after.angle_deg)/2, (before.rpm+after.rpm)/2};
        }
        integrate(commanded, targets);
        integrate(plant.pose, actual);
        Pose estimate = plant.pose;
        estimate.x += (injection.bias_mm + injection.noise_mm*noise())/1000;
        estimate.y += injection.noise_mm*noise()/1000;
        const auto ideal = sample(scenario.route, (k+1)*dt).pose;
        const auto p = sample(scenario.route, (k+1-lag)*dt).pose;
        const XY xy = XY(offset.x, offset.y) + std::polar(1., offset.yaw)*XY(p.x, p.y);
        delayed = {xy.real(), xy.imag(), offset.yaw+p.yaw};
        result.score(ideal, delayed, commanded, plant.pose, estimate, targets, actual);
    }
    return result;
}

void check(bool ok, const char *message)
{
    if (!ok) throw std::runtime_error(message);
}

void verify(Scenario scenario, bool direct, const Budget &b)
{
    std::ostringstream first, second;
    b.print(first, "", "", true);
    run(scenario, direct).print(second, "", "", true);
    check(first.str() == second.str(), "non-deterministic scores");
    check(b.estimation.peak == 0 && b.timing.peak < 21 && b.total.peak < 1000 &&
          b.heading.peak < 30 && b.steer.rms() < 15 && b.wheel.rms() < 150, "SIL sanity bounds");
    if (direct) check(b.allocation.peak < 0.1, "FF integration drift");
    check(scenario.lag_ms ? b.timing.peak > 19 : b.timing.peak == 0, "timestamp error");
}
}  // namespace

int main(int argc, char **argv) try
{
    const bool test = argc == 2 && std::string(argv[1]) == "--test";
    std::ofstream json;
    Injection injection{};
    int arg = 1;
    if (argc >= 6 && std::string(argv[1]) == "--inject") {
        auto &i = injection;
        std::istringstream args(std::string(argv[2])+" "+argv[3]+" "+argv[4]+" "+argv[5]);
        check((args >> i.latency_ms >> i.jitter_ms >> i.bias_mm >> i.noise_mm) && args.eof()
              && i.latency_ms >= 0 && i.jitter_ms >= 0 && i.noise_mm >= 0
              && i.latency_ms <= 1000 && i.jitter_ms <= 1000, "invalid injection");
        arg = 6;
    }
    if (argc == arg+2 && std::string(argv[arg]) == "--json") {
        json.exceptions(std::ios::failbit | std::ios::badbit);
        json.open(argv[arg+1]);
        json << "{\"constants_hash\":" << DSD_ROBOT_CONSTANTS_HASH
             << ",\"extra_ms\":" << injection.latency_ms << ",\"jitter_ms\":" << injection.jitter_ms
             << ",\"x_bias_mm\":" << injection.bias_mm << ",\"noise_mm\":" << injection.noise_mm
             << ",\"results\":[\n";
    } else if (argc != arg && !test) {
        throw std::runtime_error("usage: swerve_sil [--inject EXTRA_MS JITTER_MS X_BIAS_MM NOISE_MM] [--json PATH] | --test");
    }
    std::cout << "Position RMS/max (mm) and axis RMS (deg, deg, rpm)\n"
                 "scenario                 controller               timing          estimation        allocation"
                 "        tracking           total         yaw   steer   wheel\n";
    bool first = true;
    for (auto scenario : scenarios) {
        double baseline = 0;
        for (bool direct : {false, true}) {
            const auto b = run(scenario, direct, injection);
            const char *name = direct ? "direct_ff_openloop" : "baseline_current";
            b.print(std::cout, scenario.name, name, false);
            if (json.is_open()) {
                if (!first) json << ",\n";
                b.print(json, scenario.name, name, true);
                first = false;
            }
            if (!direct) baseline = b.allocation.rms();
            if (test) {
                verify(scenario, direct, b);
                if (direct && scenario.route == Eight)
                    check(b.allocation.rms() < baseline, "direct FF must reduce figure-eight distortion");
            }
        }
    }
    if (json.is_open()) {
        json << "\n]}\n";
        json.close();
    }
    if (test) {
        const auto b = run(scenarios[3], true, {0, 2, 5, 1});
        check(b.estimation.rms() > 4 && b.estimation.rms() < 6 && b.timing.peak > 19 && b.allocation.peak < 0.1, "injection");
    }
    return 0;
} catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 1;
}
