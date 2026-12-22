// Offline 200 Hz interface for the identified servo and planar contact bench.
#include "control/central_rt_core.h"
#include "control/drive_installation.h"
#include "identified_response.h"
#include "tire_contact.h"

namespace {
using namespace dsd::central;
struct Bench {
    sil::Wheels wheels{};
    sil::IdentifiedResponse response;
    sil::TireConfig tires;
    sil::Chassis chassis;
    sil::Pose pose{};
    CoordinatorConfig geometry = installed_geometry();
    CoordinatorState ik{};
};
} // namespace

extern "C" void *step3_create(const double *p, double yaw) {
    try {
        Bench b;
        b.pose.yaw = yaw;
        for (auto &w : b.wheels)
            w.angle_deg = 90;
        b.response.reset(b.wheels, p);
        b.tires = {p[24], p[25], p[26], p[27], p[28], p[29], p[30]};
        b.tires.validate();
        return new Bench(b);
    } catch (...) {
        return nullptr;
    }
}
extern "C" void step3_destroy(Bench *b) { delete b; }

// Current feedforward, time-matched preview feedback. No trajectory or motor I/O.
extern "C" int step3_tick(Bench *b, const double *u, double *y) {
    auto &c = b->chassis;
    RtInputs in{};
    in.pose = {float(u[0]), float(u[1]), float(u[2])};
    in.twist = {float(u[3]), float(u[4]), float(u[5])};
    TrajectoryRef preview{};
    preview.pose = {float(u[6]), float(u[7]), float(u[8])};
    preview.twist = {float(u[9]), float(u[10]), 0};
    const auto corr = trajectory_correction(trajectory_feedback, preview, in);
    Twist2d cmd{float(u[11]) + corr.vx_mps, float(u[12]) + corr.vy_mps, corr.omega_rad_per_s};
    TwistDerivative2d acc{float(u[13]), float(u[14]), 0};
    CoordinatorOutput out{};
    for (int i = 0; i < 3; ++i) {
        const auto &w = b->wheels[i];
        in.wheels[i] = installed[i].to_body({float(w.angle_deg), float(w.rpm), true});
    }
    if (!coordinate_twist(b->geometry, cmd, acc, in.wheels, &b->ik, &out, .005f))
        return 0;
    ModuleTarget local[3]{};
    sil::Wheels target{}, actual{};
    for (int i = 0; i < 3; ++i) {
        const auto &m = out.modules[i];
        local[i] = installed[i].to_local(m);
        target[i] = {m.steer_unwrapped_deg, m.wheel_rpm};
    }
    b->response.command(b->wheels, local);
    for (unsigned ms = 0; ms < 5; ++ms) {
        b->response.sample(ms, b->wheels);
        for (int i = 0; i < 3; ++i)
            actual[i] = {b->wheels[i].angle_deg + installed[i].position_deg, b->wheels[i].rpm};
        c.step(b->pose, actual, b->geometry, b->tires);
    }
    sil::Pose a{}, w{};
    sil::integrate(a, target, b->geometry);
    sil::integrate(w, actual, b->geometry);
    y[0] = b->pose.x;
    y[1] = b->pose.y;
    y[2] = b->pose.yaw;
    y[3] = c.vx;
    y[4] = c.vy;
    y[5] = c.omega;
    y[6] = std::hypot(a.x / sil::dt - cmd.vx_mps, a.y / sil::dt - cmd.vy_mps);
    y[7] = std::hypot(w.x - a.x, w.y - a.y) / sil::dt;
    y[8] = std::hypot(w.x / sil::dt - c.vx, w.y / sil::dt - c.vy);
    return 1;
}
