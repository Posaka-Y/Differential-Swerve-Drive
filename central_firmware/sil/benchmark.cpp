#include "error_budget.h"
#include "control/central_rt_core.h"
#include <algorithm>
#include <cmath>
#include <complex>
#include <fstream>
#include <iomanip>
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

enum Controller { Baseline, Direct, Open, Feedback };
const char *names[] = {"baseline_current", "direct_ff_openloop", "central_v3_openloop", "central_v3_chunk_fb"};

// Fit odom-frame Hermite cubics at 20 ms knots. No future plant samples.
dsd::host::Segment segment(Route route, double t)
{
    constexpr double h = .020;
    const auto a = sample(route,t), b = sample(route,t+h);
    auto velocity = [](const Reference &r) {
        return std::polar(1.,r.pose.yaw)*XY(r.twist.vx_mps,r.twist.vy_mps);
    };
    const XY v = velocity(a), w = velocity(b);
    const XY mean = XY(b.pose.x-a.pose.x,b.pose.y-a.pose.y)/h;
    const XY acc = (6.*mean-4.*v-2.*w)/h, jerk = 6.*(v+w-2.*mean)/(h*h);
    return {20000, float(a.pose.x), float(v.real()), float(acc.real()), float(jerk.real()),
            float(a.pose.y), float(v.imag()), float(acc.imag()), float(jerk.imag()),
            float(a.pose.yaw), a.twist.omega_rad_per_s,
            float((b.twist.omega_rad_per_s-a.twist.omega_rad_per_s)/h)};
}

using namespace dsd::host;
class Link {
    CentralRtCore core;
    Decoder decoder;
    RtInputs in;
    uint16_t sequence = 0;
    uint32_t chunk = 0;
    bool stopped = false;
    static constexpr int64_t start = 2000000, hostOrigin = 7000000;
    int64_t offset = 0;
    Frame send(Type type, const void *data, size_t n, uint64_t rx)
    {
        Frame wire, reply;
        Packet p;
        if (!encode(type,++sequence,data,n,wire)) throw std::runtime_error("encode");
        for (size_t i = 0; i < wire.size; ++i)
            if (decoder.push(wire.bytes[i],p) && core.ingest(p,rx,rx+25,reply)) return reply;
        throw std::runtime_error("Central rejected frame");
    }
    void mode(Action action, uint64_t now)
    {
        ModeReq m{action, uint32_t(sequence+1)};
        send(MODE_REQ,&m,sizeof(m),now);
    }
    void heartbeat(uint64_t now)
    {
        TeleopInput pad{uint32_t(sequence+1),0,Connected|R1|Neutral,0,0,0};
        send(TELEOP_INPUT,&pad,sizeof(pad),now);
    }
public:
    explicit Link(Controller controller, float kp = 12)
        : core(1,controller == Feedback ? CentralFbConfig{kp,12,.5f,1} : CentralFbConfig{}) {}

    void prepare(int lag_ms, const Wheels &wheels)
    {
        core.bind_source(1,1);
        synchronize(lag_ms);
        auto &s = in.safety;
        s.estop_ok = s.configuration_ok = s.drives_ok = s.odometry_ok = s.motors_ready = true;
        for (int i = 0; i < 3; ++i) in.wheels[i] = {float(wheels[i].angle_deg),0,true};
        for (int k = -100; k < -50; k += 5) {
            const uint64_t now = start+k*1000;
            heartbeat(now);
            if (k == -95) mode(ARM,now);
            s.prepared_epoch = core.step(now,in).op.epoch;
        }
    }

    void synchronize(int lag_ms)
    {
        // Independent host clock epoch. The lagged exchange has 500 us
        // path asymmetry, so scheduling retains a measurable offset.
        const int64_t hostTx = hostOrigin-200000;
        TimeSyncReq req{uint64_t(hostTx*1000)};
        const auto reply = send(TIME_SYNC,&req,sizeof(req),start-200000+lag_ms*1000);
        TimeSyncResp sync{};
        Decoder host;
        Packet p;
        for (size_t i = 0; i < reply.size; ++i)
            if (host.push(reply.bytes[i],p) && p.read(sync)) {
                const int64_t hostRx = hostTx+2*lag_ms*1000+25+(lag_ms ? 500 : 0);
                offset = (int64_t(sync.central_rx_us+sync.central_tx_us)-int64_t(sync.host_tx_ns/1000)-hostRx)/2;
                return;
            }
        throw std::runtime_error("TIME_SYNC response");
    }

    // 50 Hz planner, 40 ms lead and 60 ms overlapping horizon. Deliver
    // only at the first control tick after the simulated USB arrival.
    const RtOutput &step(Scenario scenario, int k, int lag, Pose estimate, const Wheels &wheels,
                         const FusionOutput *fusion = nullptr)
    {
        const uint64_t now = start+k*1000;
        if (k%20 == 0) heartbeat(now);
        const int jitter = scenario.lag_ms ? int(chunk%5)-2 : 0;
        if (!stopped && k >= int(chunk)*20-40+lag+jitter) {
            const int t = chunk*20;
            TrajectoryChunk c{};
            c.chunk_seq = ++chunk;
            c.epoch = in.safety.prepared_epoch;
            c.t0_us = hostOrigin+offset+t*1000;
            c.segment_count = 3;
            for (int i = 0; i < 3; ++i) c.segments[i] = segment(scenario.route,(t+i*20)*dt);
            if (c.t0_us >= now) send(TRAJECTORY_CHUNK,&c,c.size(),now);
        }
        if (!k) mode(RUN_TRAJ,now);
        in.pose = {float(estimate.x),float(estimate.y),float(estimate.yaw)};
        for (int i = 0; i < 3; ++i) in.wheels[i] = {float(wheels[i].angle_deg),float(wheels[i].rpm),true};
        if (fusion) {
            in.twist = fusion->twist;
            in.degraded_flags = fusion->degraded_flags;
        }
        const auto &rt = core.step(now,in);
        if (k >= 0 && !rt.op.track_operator) stopped = true;
        return rt;
    }
    // Score the reference actually in the queue, including clock skew and
    // polynomial error. With no executable chunk the reference stops advancing.
    Pose scheduled_pose(int k, Pose last) const
    {
        TrajectoryRef r;
        if (!core.reference_at(start+k*1000,r)) return last;
        return {r.pose.x,r.pose.y,r.pose.yaw};
    }
};

struct Injection {
    int latency_ms, jitter_ms;
    double bias_mm, noise_mm;
};

// Ideal sensors synthesized from the simulated motion, independent of the
// planned trajectory. Sample at the 50 Hz wheel rate and dead reckon between ticks.
constexpr int freeze_start = 3360, freeze_end = freeze_start+200; // centred on the 6.913 s path
struct Freeze {
    CentralFusion fusion;
    FusionOutput output{};
    Pose last{};
    double vx = 0, vy = 0, omega = 0;
    int detected = 0, recovered = 0;
    explicit Freeze(bool bridge) {
        FusionConfig cfg;
        cfg.allow_degraded_override = bridge;
        fusion = CentralFusion(cfg);
        FusionInput zero{};
        zero.imu_valid = zero.odom_valid = true;
        fusion.step(zero);
    }
    void update(int ms, Pose motion, Pose &estimate) {
        if (ms%20) {
            const auto &v = output.twist;
            integrate(estimate,v.vx_mps,v.vy_mps,v.omega_rad_per_s);
            return;
        }
        constexpr double h = .020;
        const double w = (motion.yaw-last.yaw)/h, alpha = (w-omega)/h;
        const XY v = XY(motion.x-last.x,motion.y-last.y)*std::polar(1/h,-.5*(motion.yaw+last.yaw));
        const XY lever(DSD_ODOMETRY_IMU_LINK_XYZ_M_0,DSD_ODOMETRY_IMU_LINK_XYZ_M_1);
        const XY a = (v-XY(vx,vy))/h + left*w*v + (left*alpha-w*w)*lever;
        FusionInput s{};
        s.time_us = ms*1000;
        s.odom_valid = s.imu_valid = true;
        s.j4 = ms > freeze_start && ms <= freeze_end ? 0 : v.imag()+w*DSD_ODOMETRY_J4_X_M;
        s.j5 = v.real()-w*DSD_ODOMETRY_J5_Y_M;
        s.j6 = v.real()-w*DSD_ODOMETRY_J6_Y_M;
        s.accel[0] = a.real()*DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_0_0
                   + a.imag()*DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_1_0;
        s.accel[1] = a.real()*DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_0_1
                   + a.imag()*DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_1_1;
        s.gz = w*DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_2_2;
        output = fusion.step(s);
        if (!detected && (output.degraded_flags & J4_INCONSISTENT)) detected = ms;
        if (detected && !output.degraded_flags && !recovered) recovered = ms;
        estimate = {output.pose.x,output.pose.y,output.pose.yaw};
        last = motion;
        vx = v.real();
        vy = v.imag();
        omega = w;
    }
};

struct Stress {
    float kp;
    int delay_ms, gap_ms;
    double friction, inertia, cap;
    int saturated_ms = 0;
    Pose history[51]{};
};

Budget run(Scenario scenario, Controller controller, Injection injection = {}, Freeze *fault = nullptr, Stress *stress = nullptr)
{
    const bool direct = controller != Baseline, v3 = controller >= Open;
    CoordinatorState state{};
    Link link(controller, stress ? stress->kp : 12);
    RtOutput rt{};
    Pose estimate{}, corrected{}, nominal{};
    Plant plant(scenario.route == Eight ? 90 : 0, controller == Feedback ? WheelFF::Analytic :
                v3 ? WheelFF::Off : WheelFF::Legacy);
    if (stress) {
        plant.drive_friction = plant.steer_friction = stress->friction;
        plant.inertia = stress->inertia;
        for (auto &m : plant.modules) m.unit.controller.config.current_limit *= stress->cap;
    }
    if (v3) {
        link.prepare(scenario.lag_ms,plant.wheels);
        for (int k = -50; k < 0; k += 5)
            link.step(scenario,k,scenario.lag_ms+injection.latency_ms,estimate,plant.wheels);
    }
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
            if (injection.jitter_ms && !v3) {
                const Pose origin = sample(scenario.route, t).pose;
                offset.yaw = delayed.yaw - origin.yaw;
                const XY shift = XY(delayed.x, delayed.y) - std::polar(1., offset.yaw)*XY(origin.x, origin.y);
                offset.x = shift.real();
                offset.y = shift.imag();
            }
            if (v3) {
                rt = link.step(scenario,k,lag,estimate,plant.wheels,fault ? &fault->output : nullptr);
                if (!rt.state.applied_chunk_seq && !injection.latency_ms && !injection.jitter_ms)
                    throw std::runtime_error("missing scheduled chunk");
                for (int i = 0; i < 3; ++i) {
                    const auto &m = rt.allocation.modules[i];
                    frame[4*i] = m.steer_unwrapped_deg;
                    frame[4*i+1] = m.steer_rate_deg_per_s;
                    frame[4*i+2] = rt.steer_accel_dps2[i];
                    frame[4*i+3] = m.wheel_rpm;
                    wheel_accel[i] = m.wheel_accel_rpm_per_s;
                }
            } else allocate(scenario.route, t, k == 0, plant.wheels, bridge.get(), state, frame, wheel_accel);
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
            plant.step(i, target, f[1]+h*f[2], f[2], std::lround(wheel_accel[i]*1000));
            const auto &after = plant.wheels[i];
            actual[i] = {(before.angle_deg+after.angle_deg)/2, (before.rpm+after.rpm)/2};
        }
        integrate(commanded, targets);
        integrate(plant.pose, actual);
        if (stress) {
            // Sensor sample-and-hold upstream of the ideal pose interface.
            // No simulated transport watchdog or recovery policy.
            const int ms = k+1, onset = int(duration(scenario.route)*500);
            stress->history[ms%51] = plant.pose;
            if (ms < onset || ms >= onset + stress->gap_ms)
                estimate = stress->history[(ms+51-stress->delay_ms)%51];
            for (const auto &m : plant.modules) {
                if (m.unit.output.torque_scaling_active) {
                    ++stress->saturated_ms;
                    break;
                }
            }
        } else if (fault) fault->update(k+1,plant.pose,estimate);
        else estimate = plant.pose;
        estimate.x += (injection.bias_mm + injection.noise_mm*noise())/1000;
        estimate.y += injection.noise_mm*noise()/1000;
        const auto ideal = sample(scenario.route, (k+1)*dt).pose;
        if (v3) {
            if (rt.state.applied_chunk_seq) delayed = link.scheduled_pose(k+1, delayed);
        } else {
            const auto p = sample(scenario.route, (k+1-lag)*dt).pose;
            const XY xy = XY(offset.x, offset.y) + std::polar(1., offset.yaw)*XY(p.x, p.y);
            delayed = {xy.real(), xy.imag(), offset.yaw+p.yaw};
        }
        // Remove only the intentional SE(2) correction from allocation
        // error. Envelope, interpolation and IK errors remain visible.
        Pose expected = delayed;
        if (controller == Feedback) {
            auto advance = [&](Pose &pose, Twist2d v) {
                const auto &a = rt.derivative;
                integrate(pose,v.vx_mps+h*a.ax_mps2,v.vy_mps+h*a.ay_mps2,
                          v.omega_rad_per_s+h*a.alpha_rad_per_s2);
            };
            advance(nominal,rt.reference.twist);
            advance(corrected,rt.command);
            expected.x += corrected.x-nominal.x;
            expected.y += corrected.y-nominal.y;
        }
        result.score(ideal, delayed, expected, commanded, plant.pose, estimate, targets, actual);
    }
    return result;
}

void check(bool ok, const char *message)
{
    if (!ok) throw std::runtime_error(message);
}

void verify(Scenario scenario, Controller controller, const Budget &b)
{
    std::ostringstream first, second;
    b.print(first, "", "", true);
    run(scenario, controller).print(second, "", "", true);
    check(first.str() == second.str(), "non-deterministic scores");
    check(b.estimation.peak == 0 && b.timing.peak < 21 && b.total.peak < 1000 &&
          b.heading.peak < 30 && b.steer.rms() < 15 && b.wheel.rms() < 150, "SIL sanity bounds");
    if (controller == Direct) check(b.allocation.peak < 0.1, "FF integration drift");
    if (controller >= Open) {
        check(b.timing.rms() < 1 && b.allocation.rms() < 1, "scheduled FF error");
        if (controller == Feedback && scenario.lag_ms)
            check(b.total.rms() < 20 && b.heading.rms() < 1.5, "closed-loop tracking");
    } else check(scenario.lag_ms ? b.timing.peak > 19 : b.timing.peak == 0, "timestamp error");
}
// One row per simulation. No file access, no interaction with the nightly runner.
void stress_batch()
{
    int route;
    while (std::cin >> route) {
        Stress s{};
        check((std::cin >> s.kp >> s.delay_ms >> s.gap_ms >> s.friction >> s.inertia >> s.cap)
              && (route == Eight || route == Corner) && s.kp >= 2 && s.kp <= 12
              && s.delay_ms >= 0 && s.delay_ms <= 50 && s.gap_ms >= 0 && s.gap_ms <= 200
              && s.friction >= 1 && s.friction <= 2 && s.inertia >= 1 && s.inertia <= 2
              && s.cap >= .4 && s.cap <= 1, "invalid stress case");
        const auto b = run(scenarios[route], Feedback, {}, nullptr, &s);
        std::cout << std::setprecision(12) << b.total.rms() << ' ' << b.total.peak << ' '
                  << b.heading.peak << ' ' << s.saturated_ms << ' ' << b.timing.rms() << ' '
                  << b.estimation.rms() << ' ' << b.allocation.rms() << ' ' << b.tracking.rms()
                  << std::endl;
    }
    check(std::cin.eof(), "invalid route");
}

void replay()
{
    Plant plant(0);
    check((std::cin >> plant.drive_friction) && plant.drive_friction >= 1
          && plant.drive_friction <= 4, "invalid load");
    for (int i = 0; i < 3; ++i) {
        auto &w = plant.wheels[i];
        check(bool(std::cin >> w.angle_deg >> w.rpm), "missing initial state");
        plant.modules[i].drive_mode = w.rpm / DSD_DRIVE_DRIVE_RATIO;
    }
    // Sample every 20 ms immediately before applying that tick's command.
    double angle, rate, accel, rpm;
    std::cout << std::setprecision(10);
    for (int k = 0; ; ++k) {
        std::cin >> std::ws;
        if (std::cin.eof()) break;
        for (int i = 0; i < 3; ++i) {
            check(bool(std::cin >> angle >> rate >> accel >> rpm), "incomplete target");
            const auto &w = plant.wheels[i];
            if (k%20 == 0) std::cout << w.angle_deg << ' ' << w.rpm << (i == 2 ? '\n' : ' ');
            plant.step(i, {angle, rpm}, rate, accel);
        }
    }
}
}  // namespace

int main(int argc, char **argv) try
{
    if (argc == 2 && std::string(argv[1]) == "--stress") { stress_batch(); return 0; }
    if (argc == 2 && std::string(argv[1]) == "--replay") { replay(); return 0; }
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
                 "scenario                 controller                  timing          estimation        allocation"
                 "        tracking           total         yaw   steer   wheel\n";
    bool first = true;
    for (auto scenario : scenarios) {
        double baseline = 0;
        for (auto controller : {Baseline, Direct, Open, Feedback}) {
            const auto b = run(scenario, controller, injection);
            const char *name = names[controller];
            b.print(std::cout, scenario.name, name, false);
            if (json.is_open()) {
                if (!first) json << ",\n";
                b.print(json, scenario.name, name, true);
                first = false;
            }
            if (controller == Baseline) baseline = b.allocation.rms();
            if (test) {
                verify(scenario, controller, b);
                if (controller == Direct && scenario.route == Eight)
                    check(b.allocation.rms() < baseline, "direct FF must reduce figure-eight distortion");
            }
        }
    }
    if (arg == 1) {
        const Scenario fault{"figure8_2mps_j4_fault200ms",Eight,0};
        Freeze shadow(false), bridge(true);
        const auto raw = run(fault,Feedback,{},&shadow);
        const auto fused = run(fault,Feedback,{},&bridge);
        raw.print(std::cout,fault.name," shadow_only",false);
        fused.print(std::cout,fault.name," degraded_bridge",false);
        std::cout << "J4 detection " << bridge.detected << " ms, recovery " << bridge.recovered << " ms\n";
        if (json.is_open()) {
            json << ",\n";
            raw.print(json,fault.name,"shadow_only",true);
            json << ",\n";
            fused.print(json,fault.name,"degraded_bridge",true);
        }
        if (test) {
            check(bridge.detected > freeze_start && bridge.detected < freeze_end && shadow.detected == bridge.detected &&
                  bridge.recovered > freeze_end && bridge.recovered <= freeze_end+50 && !bridge.output.degraded_flags,
                  "J4 detection and recovery");
            check(fused.estimation.rms() < raw.estimation.rms()*.1 && fused.total.rms() < raw.total.rms()*.25,
                  "degraded bridge tracking");
        }
    }
    if (json.is_open()) {
        json << "\n]}\n";
        json.close();
    }
    if (test) {
        Stress nominal{};
        nominal.kp = 12;
        nominal.friction = nominal.inertia = nominal.cap = 1;
        const auto base = run(scenarios[1], Feedback);
        const auto stress = run(scenarios[1], Feedback, {}, nullptr, &nominal);
        check(base.total.rms() == stress.total.rms() && stress.estimation.peak == 0,
              "zero disturbance changed baseline");
        nominal.delay_ms = 50;
        nominal.gap_ms = 200;
        check(run(scenarios[1], Feedback, {}, nullptr, &nominal).estimation.peak > 100,
              "pose sample-and-hold missing");
        Plant off(0,WheelFF::Off), on(0,WheelFF::Analytic);
        off.step(0,{0,0},0,0,1000000);
        on.step(0,{0,0},0,0,1000000);
        const auto &unit = on.modules[0].unit;
        const float gain = unit.controller.config.drive_accel_ff_current_per_mode_rpm_per_s;
        check(off.modules[0].unit.output.drive_ff_current == 0 && gain > 0 &&
              std::abs(unit.output.drive_ff_current - gain*1000/DSD_DRIVE_DRIVE_RATIO) < .001,
              "wheel acceleration feedforward units");
        const auto b = run(scenarios[3], Direct, {0, 2, 5, 1});
        check(b.estimation.rms() > 4 && b.estimation.rms() < 6 && b.timing.peak > 19 && b.allocation.peak < 0.1, "injection");
    }
    return 0;
} catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 1;
}
