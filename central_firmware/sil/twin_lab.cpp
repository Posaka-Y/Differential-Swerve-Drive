// Host-only adaptation of twin_replay's startup with observed steering.
// No lifted-axis integration. Sim supplies the real host and CAN codecs.
#include "v3_isaac_bridge.cpp"
#include "../tests/lifted_axis.h"

namespace {
struct Replay : Sim {
    Axis axes[3]{};
    uint64_t now = 1000000;

    Replay(const float *positions) : Sim(positions, {}, 1, 1400) {}

    bool start(const float *initial) {
        if (!core.bind_source(2, 1)) return false;
        auto &safe = in.safety;
        safe.local_manual = safe.estop_ok = safe.configuration_ok = safe.drives_ok = true;
        for (int i=0; i<3; ++i) {
            axes[i].angle = initial[i];
            in.wheels[i] = {initial[i]-front[i], 0, true};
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

extern "C" void *lab_create(const float *positions, const float *initial) {
    auto *r = new (std::nothrow) Replay(positions);
    if (r && r->start(initial)) return r;
    delete r;
    return nullptr;
}
extern "C" void lab_destroy(Replay *r) { delete r; }

// One millisecond. Feedback is field_lab's encoder-quantized [deg, steer rpm,
// wheel rpm] in raw module order. Output [I1,I2,target deg,target rpm].
extern "C" int lab_tick(Replay *r, double vx, const float *feedback, float *dst) {
    const auto ms = (r->now - 1045000) / 1000;
    // The first neutral R1 packet establishes readiness. Keep the manual
    // path active at zero thereafter so the IK tracks the measured angle.
    if (ms % 20 == 0) {
        host::TeleopInput u{r->packet+1, 0, uint16_t(host::Connected|host::R1|(ms == 0 && !vx ? host::Neutral : 0)),
                            float(vx), 0, 0};
        if (!r->send(r->now, host::TELEOP_INPUT, &u, sizeof u)) return 0;
    }
    drive_sample_t samples[3];
    for (int i=0; i<3; ++i, feedback+=3) {
        const double s = feedback[1]/DSD_DRIVE_STEER_RATIO;
        const double w = feedback[2]/DSD_DRIVE_DRIVE_RATIO;
        if (!(std::isfinite(feedback[0]) && std::abs(s)+std::abs(w)<1700)) return 0;
        samples[i] = {feedback[0], int16_t(std::lround((s+w)*19)), int16_t(std::lround((s-w)*19)),
                      true,true,true,{}};
        r->in.wheels[i] = {feedback[0]-front[i], sign[i]*feedback[2], true};
    }
    if (ms % 5 == 0) {
        auto &out = r->core.step(r->now, r->in);
        if (!out.op.output_permitted || !r->commit(r->now, out)) return 0;
    }
    for (auto &d : r->drive) {
        drive_tick(&d, r->now/1000, samples[d.id-1]);
        if (!d.permitted) return 0;
        *dst++ = d.output.motor1_current;
        *dst++ = d.output.motor2_current;
        *dst++ = d.active.steer_mdeg*.001f;
        *dst++ = d.active.wheel_rpm_milli*.001f;
    }
    r->now += 1000;
    return 1;
}

extern "C" void lab_batch(int n, Replay **states, const double *vx, const float *feedback,
                          float *dst, unsigned char *failed) {
    for (int i=0; i<n; ++i) {
        if (!failed[i] && !lab_tick(states[i], vx[i], feedback+i*9, dst+i*12)) failed[i]=1;
        if (failed[i]) std::fill_n(dst+i*12, 12, 0.f);
    }
}
