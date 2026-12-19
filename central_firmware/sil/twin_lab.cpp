// Private host target: share Replay's startup and CAN/host codec. No Axis integration.
#include "twin_replay.cpp"

// One millisecond. Feedback is field_lab's encoder-quantized [deg, steer rpm,
// wheel rpm] in raw module order. Output [I1,I2,target deg,target rpm].
extern "C" int lab_tick(Replay *r, double vx, const float *feedback, float *dst) {
    const auto ms = (r->now - 1045000) / 1000;
    if (ms % 20 == 0) {
        host::TeleopInput u{r->packet+1, 0, uint16_t(host::Connected|host::R1|(vx ? 0 : host::Neutral)),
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
