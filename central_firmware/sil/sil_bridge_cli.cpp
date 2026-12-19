#include "control/central_rt_core.h"
#include "control/central_led.h"
#include "protocol/drive_v2.h"
#include "swerve_plant.h"
extern "C" {
#include "upper_canonical_core.h"
#include "led_status.h"
}
#include <chrono>
#include <cmath>
#include <cstdio>
#include <poll.h>
#include <unistd.h>

namespace {
using namespace dsd;
using namespace central;

struct Bridge {
    CentralRtCore core{1, {12,12,.5f,1}};
    sil::Plant plant{90, sil::WheelFF::Analytic};
    RtInputs in{};
    RtOutput rt{};
    upper_core_t upper{};
    upper_feedback_t measured{0, 0, -1800, 0};
    host::Decoder decoder;
    CentralLed led;
    LedStatus tape{};
    uint64_t us = 0, token = 0;
    uint16_t seq = 0, still_ms = 0;

    Bridge() {
        auto &s = in.safety;
        s.estop_ok = s.configuration_ok = s.drives_ok = s.odometry_ok = s.motors_ready = true;
        upper_init(&upper, 0); // SIL-only clearance plane
        led_init(&tape,0);
    }
    void write(const host::Frame &f) { std::fwrite(f.bytes, 1, f.size, stdout); }
    template<class T> void emit(host::Type type, const T &payload) {
        host::Frame f;
        if (host::encode(type, ++seq, &payload, sizeof(payload), f)) write(f);
    }
    void hello() {
        host::Hello h{};
        h.role = 1;
        h.central_boot_id = 1;
        h.control_epoch = rt.op.epoch;
        emit(host::HELLO, h);
    }
    void receive(const host::Packet &p, bool stepped) {
        if (p.header.type == host::HELLO) {
            host::Hello h;
            if (p.read(h) && !h.role && h.constants_hash == DSD_ROBOT_CONSTANTS_HASH &&
                core.bind_source(1, ++token)) hello();
            return;
        }
        // In lockstep a valid TIME_SYNC is also a 10 ms barrier. Its reply
        // follows all telemetry, so no out-of-band bytes enter the stream.
        if (stepped && p.header.type == host::TIME_SYNC && p.header.length == sizeof(host::TimeSyncReq))
            for (int i = 0; i < 10; ++i) tick();
        host::Frame reply;
        if (core.ingest(p, us, us, reply) && reply.size) write(reply);
    }
    void tick_led() {
        const uint32_t ms=uint32_t(us/1000);
        led.update(rt,in.safety.estop_ok,core.led_theme(us));
        LedSafetyLink::Frame f;
        if (led.link.next(ms,f)) {
            led.link.sent(ms,f);
            if (led_receive(&tape,ms,1,f.id,f.data)==2) {
                memcpy(f.data+4,&tape.challenge,4);
                led.link.receive(ms,0x696,f.data);
            }
        }
        led_tick(&tape,ms);
        if (tape.bound && ms%100==0) {
            led_status_bytes(&tape,f.data);
            led.link.receive(ms,0x686,f.data);
        }
    }
    void tick() {
        if (us % 5000 == 0) {
            const auto &p = plant.pose;
            in.pose = {float(p.x), float(p.y), float(p.yaw)};
            // Fresh measured stop, 100 ms dwell as in drive MOTION_SETTLED.
            bool quiet = rt.op.state == OperationState::Stopping;
            for (int i = 0; i < 3; ++i) {
                const auto w = plant.wheels[i];
                in.wheels[i] = {float(w.angle_deg), float(w.rpm), true};
                quiet &= std::abs(w.rpm) <= 12 && std::abs(plant.modules[i].steer_mode*DSD_DRIVE_STEER_RATIO) < 1;
            }
            still_ms = quiet ? still_ms+5 : 0;
            in.safety.stop_confirmed = still_ms >= 100;
            rt = core.step(us, in);
            tick_led();
            if (rt.op.epoch != in.safety.prepared_epoch) hello();
            in.safety.prepared_epoch = rt.op.epoch;
            if (us % 10000 == 0) telemetry();
        }
        const double t = (us%5000 + 500)*1e-6;
        sil::Wheels actual{};
        for (int i = 0; i < 3; ++i) {
            const auto &m = rt.allocation.modules[i];
            const double a = rt.steer_accel_dps2[i], v = m.steer_rate_deg_per_s;
            const auto before = plant.wheels[i];
            if (!rt.op.output_permitted) plant.coast(i);
            else plant.step(i, {m.steer_unwrapped_deg+t*(v+t*a/2), m.wheel_rpm+t*m.wheel_accel_rpm_per_s},
                       v+t*a, a, std::lround(m.wheel_accel_rpm_per_s*1000));
            const auto after = plant.wheels[i];
            actual[i] = {(before.angle_deg+after.angle_deg)/2, (before.rpm+after.rpm)/2};
        }
        sil::integrate(plant.pose, actual);
        sil::Pose delta{};
        sil::integrate(delta, actual);
        in.twist = {float(delta.x/sil::dt),float(delta.y/sil::dt),float(delta.yaw/sil::dt)};
        us += 1000;
    }
    void telemetry() {
        emit(host::STATE_FAST, rt.state);
        const auto out = upper_step(&upper, &rt.upper, measured);
        // The goal reached the upper body: acknowledge a hold frame, report its state.
        if (!rt.upper_motion) in.upper_hold_ack = rt.upper_hold_seq;
        in.upper = {true, out.state.z_01mm, out.state.r_01mm, out.state.theta_01deg, out.state.state_guard};
        // Ideal position feedback one upper tick later.
        measured = {out.z_01mm, out.r_01mm, out.theta_01deg, 0};
        if (measured.z_01mm >= DSD_UPPER_BODY_URDF_LIMITS_Z_M_1*10000) measured.limits |= UPPER_Z_MAX;
        if (measured.z_01mm <= DSD_UPPER_BODY_URDF_LIMITS_Z_M_0*10000) measured.limits |= UPPER_Z_MIN;
        if (measured.r_01mm <= DSD_UPPER_BODY_URDF_LIMITS_R_M_0*10000) measured.limits |= UPPER_R_MIN;
        if (us%20000) return;
        host::Frame frame;
        if (core.emit_upper_state(++seq, us, out.state, frame)) write(frame);
        host::DriveState d{};
        d.time_us = us;
        for (int i = 0; i < 3; ++i) {
            d.steer_deg[i] = plant.wheels[i].angle_deg;
            d.wheel_rpm[i] = plant.wheels[i].rpm;
            d.state[i] = V2_CAL | V2_AMT | (rt.op.motor_power_enable ? V2_MOTORS : 0) |
                         (rt.op.output_permitted ? V2_OUTPUT : 0);
        }
        emit(host::DRIVE_STATE, d);
        host::ImuOdomRaw raw{};
        raw.time_us = us;
        raw.gyro[2] = in.twist.omega_rad_per_s * DSD_ODOMETRY_IMU_LINK_ROTATION_TO_BASE_2_2;
        emit(host::IMU_ODOM_RAW, raw);
        if (us%100000 == 0) {
            host::PowerDiag power{};
            power.time_us = us;
            power.usb_drops = decoder.drops;
            emit(host::POWER_DIAG, power);
            emit(host::LED_DIAG, led.diagnostics(us));
        }
    }
};
}

int main(int argc, char **argv) {
    const bool stepped = argc == 2 && !strcmp(argv[1], "--stepped");
    if (argc != 1 && !stepped) return 2;
    Bridge b;
    using namespace std::chrono;
    const auto start = steady_clock::now();
    pollfd fd{STDIN_FILENO, POLLIN, 0};
    while (poll(&fd, 1, stepped ? -1 : 1) >= 0) {
        if (!stepped)
            while (start + microseconds(b.us) <= steady_clock::now()) b.tick();
        if (fd.revents) {
            uint8_t buf[1024];
            const auto n = read(fd.fd, buf, sizeof(buf));
            if (n <= 0) break;
            host::Packet p;
            for (int i = 0; i < n; ++i)
                if (b.decoder.push(buf[i], p)) b.receive(p, stepped);
        }
        std::fflush(stdout);
    }
}
