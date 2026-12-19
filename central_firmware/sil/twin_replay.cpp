// Private SIL target. Reuse the bridge's Sim, packet codec and CAN commit
// without changing its public trajectory-only ABI or the board build.
#include "v3_isaac_bridge.cpp"
#include "../tests/lifted_axis.h"

namespace {
// Axis::advance with configurable coefficients. The default 3x9 array
// is read from the calibration JSON, rounded as in lifted_axis.h.
void advance(Axis &a, const unit_control_output_t &o, const double *p, double mass, double friction) {
    a.is += (.5*(o.motor1_current+o.motor2_current)-a.is)/p[3];
    a.iw += (.5*(o.motor1_current-o.motor2_current)-a.iw)/p[7];
    const double ds = (a.is-friction*(p[1]*a.s+p[2]*std::tanh(a.s)))/(mass*p[0]);
    const double dw = (a.iw-friction*(p[5]*a.w+p[6]*std::tanh(a.w))-mass*p[8]*ds)/(mass*p[4]);
    a.angle += (a.s+.0005*ds)*.006*DSD_DRIVE_STEER_RATIO;
    a.s += .001*ds;
    a.w += .001*dw;
}

struct Replay : Sim {
    Axis axes[3]{};
    uint64_t now = 1000000;

    Replay(const float *positions) : Sim(positions, {}, 1, 1400) {}

    bool start() {
        if (!core.bind_source(2, 1)) return false;
        auto &safe = in.safety;
        safe.local_manual = safe.estop_ok = safe.configuration_ok = safe.drives_ok = true;
        for (int i=0; i<3; ++i) {
            axes[i].angle = front[i];
            in.wheels[i] = {0, 0, true};
        }
        if (!pad(now) || core.step(now, in).op.state != OperationState::Off) return false;
        now += 20000;
        host::TeleopInput press{packet+1, 0, host::Connected|host::Neutral|host::R1|host::Options, 0,0,0};
        if (!send(now, host::TELEOP_INPUT, &press, sizeof press)) return false;
        auto op = core.step(now, in).op;
        if (!op.prepare_requested) return false;
        epoch = safe.prepared_epoch = op.epoch;
        drive_io_t io{nullptr, [](void*,uint16_t,const void*,uint8_t){return true;},
                      [](void*,int16_t,int16_t){return true;}};
        for (int i=0; i<3; ++i) {
            auto &d = drive[i];
            drive_init(&d, io, i+1, i+10);
            drive_v2_request_t q{boot, epoch, d.session.node_boot, 1, 0};
            drive_rx(&d, now/1000, V2_PREPARE+d.id, &q, sizeof q);
            if (!d.prepared) return false;
        }
        for (int j=1; j<=3; ++j) {
            now += 5000;
            core.step(now, in);
            safe.motors_ready = true;
        }
        now += 5000;
        if (!pad(now)) return false;
        auto &ready = core.step(now, in);
        if (ready.op.state != OperationState::Ready || !commit(now, ready)) return false;
        for (auto &d : drive) {
            drive_tick(&d, now/1000, axes[d.id-1].sample());
            auto q = d.session;
            q.flags = 1;
            drive_rx(&d, now/1000, V2_PERMISSION+d.id, &q, sizeof q);
        }
        for (int ms=1; ms<5; ++ms)
            for (auto &d : drive)
                drive_tick(&d, now/1000+ms, axes[d.id-1].sample());
        now += 5000;
        return true;
    }
};
}

extern "C" void *twin_create(const float *positions) {
    auto *r = new (std::nothrow) Replay(positions);
    if (r && r->start()) return r;
    delete r;
    return nullptr;
}
extern "C" void twin_destroy(Replay *r) { delete r; }

// One host period. Each ms yields three rows of (deg, rpm, I1, I2,
// steer target deg, wheel target rpm, physical deg, physical rpm).
extern "C" int twin_step(Replay *r, double vx, double mass, double friction, const double *loads, double *dst) {
    host::TeleopInput u{r->packet+1, 0, uint16_t(host::Connected|host::R1|(vx ? 0 : host::Neutral)),
                        float(vx), 0, 0};
    if (!r->send(r->now, host::TELEOP_INPUT, &u, sizeof u)) return 0;
    for (int j=0; j<20; ++j, r->now+=1000) {
        if (!(j%5)) {
            for (int i=0; i<3; ++i) {
                auto m = r->axes[i].sample();
                r->in.wheels[i] = {m.steer_deg-front[i], sign[i]*(m.rpm1-m.rpm2)*DSD_DRIVE_DRIVE_RATIO/38, true};
            }
            auto &out = r->core.step(r->now, r->in);
            if (!out.op.output_permitted || !r->commit(r->now, out)) return 0;
        }
        for (auto &d : r->drive) {
            auto &a = r->axes[d.id-1];
            auto m = a.sample();
            drive_tick(&d, r->now/1000, m);
            if (!d.permitted) return 0;
            *dst++ = m.steer_deg;
            *dst++ = (m.rpm1-m.rpm2)*DSD_DRIVE_DRIVE_RATIO/38;
            *dst++ = d.output.motor1_current;
            *dst++ = d.output.motor2_current;
            *dst++ = d.active.steer_mdeg*.001;
            *dst++ = d.active.wheel_rpm_milli*.001;
            *dst++ = a.angle;
            *dst++ = a.w*DSD_DRIVE_DRIVE_RATIO;
            advance(a, d.output, loads+9*(d.id-1), mass, friction);
            if (!std::isfinite(a.angle) || !(std::abs(a.s)+std::abs(a.w)<1700)) return 0;
        }
    }
    return 1;
}
