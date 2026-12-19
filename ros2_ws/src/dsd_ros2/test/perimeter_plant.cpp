// CPU-only. Reuse the identified joint dynamics, signs and body FK of study 2.
// No STUDY_WRAP_PI or controller/coordination overrides. Call the V3 bridge ABI.
#define main unused_study_main
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wreturn-type"
#include "../../../../central_firmware/tests/swerve_coordination_study.cpp"
#pragma GCC diagnostic pop
#undef main

namespace {
struct Plant {
    Sim sim;
    Axis axes[3]{};
    Conditions conditions;
    Z position{};
    double heading = 0;
    static constexpr float angles[3] = {150, 270, 30};
    Plant(float kp, float ky, float cap) : sim(angles, {kp, ky, .5f, 1}, 1, cap) {}
};
}

extern "C" {
void *plant_new(float kp, float ky, float friction, float inertia, float cap, float direction) {
    auto *p = new Plant(kp, ky, cap);
    p->conditions.friction = friction;
    p->conditions.inertia = inertia;
    float init[3];
    for (int i = 0; i < 3; i++) {
        p->axes[i].angle = direction;
        init[i] = direction + front[i];
    }
    if (v3_sim_arm_and_seed(&p->sim, 0, init)) return p;
    delete p;
    return nullptr;
}
void plant_free(Plant *p) { delete p; }

int plant_chunk(Plant *p, uint64_t now, const char *data, unsigned size) {
    return p->sim.send(now + preroll, host::TRAJECTORY_CHUNK, data, size);
}

int plant_reference(Plant *p, int ms, double *out) {
    TrajectoryRef r{};
    if (!p->sim.core.reference_at(preroll + ms * 1000, r)) return 0;
    out[0] = r.pose.x;
    out[1] = r.pose.y;
    out[2] = r.pose.yaw;
    out[3] = hypot(r.twist.vx_mps, r.twist.vy_mps) + R * fabs(r.twist.omega_rad_per_s);
    return 1;
}

int plant_tick(Plant *p, int ms, const double *odom, double *truth) {
    auto &s = p->sim;
    float angles[3], a[3], b[3], cmd[3];
    int16_t currents[6];
    Z u[3];
    for (int i = 0; i < 3; ++i) {
        auto &m = p->axes[i];
        angles[i] = m.angle + front[i];
        a[i] = 19 * (m.a + m.b);
        b[i] = 19 * (m.a - m.b);
    }
    if (!v3_sim_step_1ms(&s, ms * 1000, odom[0], odom[1], odom[2], 0, 0, 0,
                         angles, a, b, currents, cmd))
        return 0;
    for (int i = 0; i < 3; ++i) {
        auto &m = p->axes[i];
        m.apply(i, s.drive[i].output, p->conditions);
        u[i] = std::polar(1., m.angle / deg) * (sign[i] * m.b * cfg.drive_ratio / rpm);
    }
    const auto motion = fit(u);
    p->position += motion.v * std::polar(.001, p->heading + motion.w * .0005);
    p->heading += motion.w * .001;
    truth[0] = real(p->position);
    truth[1] = imag(p->position);
    truth[2] = p->heading;
    return 1;
}
}
