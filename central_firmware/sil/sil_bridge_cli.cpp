#include "control/central_rt_core.h"
#include "control/central_led.h"
#include "protocol/drive_v2.h"
#include "drive_plant.h"
#include "control/drive_installation.h"
extern "C" {
#include "upper_canonical_core.h"
#include "led_status.h"
}
#include <chrono>
#include <stdexcept>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <poll.h>
#include <unistd.h>

namespace {
using namespace dsd;
using namespace central;

struct Bridge {
    const CoordinatorConfig geometry = installed_geometry();
    CentralRtCore core;
    uint32_t gains_hash;
    double curvature = 0, lateral = 0;
    bool trace_hold = false;
    sil::DrivePlant plant;
    RtInputs in{};
    RtOutput rt{};
    upper_core_t upper{};
    upper_feedback_t measured{0, 0, -1800, 0};
    host::Decoder decoder;
    CentralLed led;
    LedStatus tape{};
    uint64_t us = 0, token = 0;
    uint16_t seq = 0, still_ms = 0;

    unsigned reversed_mask = 0, polarity_mask = 0;
    uint64_t polarity_stamp = 0;
    bool connected = false;

    int correction(int i) const { return (polarity_mask & (1u << i)) ? -1 : 1; }
    int mounting(int i) const { return (reversed_mask & (1u << i)) ? -1 : 1; }
    int sign(int i) const {
        return ((reversed_mask ^ polarity_mask) & (1u << i)) ? -1 : 1;
    }
    // Lifted motor dynamics supply no-load speeds. For conflicting tangent
    // wheels project those speeds onto the single rolling DOF. The mean
    // signed speed gives a 1/3 crawl; the odd encoder is dragged backwards.
    void contact(sil::Wheels &w) const {
        // The drive itself always sees local rotor signs. Only contact
        // converts simulated encoder speed to physical rolling direction.
        for (int i=0;i<3;i++) w[i].rpm*=mounting(i);
        const auto mask = reversed_mask ^ polarity_mask;
        if (!mask || mask == 7) return;
        // The simulated motors and USB report jig angles. Ground contact
        // and the rigid-body integrator operate in base_link.
        double tangent[3], sum = 0;
        for (int i=0; i<3; ++i) {
            const auto &g = geometry.modules[i];
            const auto angle = (w[i].angle_deg + installed[i].position_deg) / sil::deg;
            const double dot = (g.x_m*std::sin(angle) - g.y_m*std::cos(angle))
                               / std::hypot(g.x_m,g.y_m);
            if (std::abs(dot) < 0.99) return;
            tangent[i] = std::copysign(1.,dot);
            sum += tangent[i]*w[i].rpm;
        }
        for (int i=0; i<3; ++i) w[i].rpm = tangent[i]*sum/3;
    }
    void polarity(const host::Packet &p) {
        host::Polarity q{};
        if (!connected || !p.read(q) || rt.op.state != OperationState::Ready ||
            !rt.op.output_permitted || !rt.op.motor_power_enable || !rt.op.input_fresh ||
            !in.safety.estop_ok || in.safety.other_fault || !in.safety.drives_ok || !in.safety.motors_ready ||
            q.boot != 1 || q.epoch != rt.op.epoch || q.mask > 7 ||
            q.state_us <= polarity_stamp || q.state_us > us || us-q.state_us >= 100000) return;
        for (int i=0; i<3; ++i) {
            const auto &m = rt.allocation.modules[i];
            if (m.wheel_rpm || m.wheel_accel_rpm_per_s || !in.wheels[i].valid ||
                std::abs(in.wheels[i].wheel_rpm) > 3) return;
        }
        polarity_stamp = q.state_us;
        polarity_mask = q.mask;
        emit(host::POLARITY_ACK,q);
    }

    explicit Bridge(bool yaw6)
        : core(1, yaw6 ? yaw6_feedback : trajectory_feedback, geometry),
          gains_hash(yaw6 ? DSD_YAW6_GAINS_HASH : DSD_CONTROL_GAINS_HASH) {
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
        if (p.header.flags) return;
        if (p.header.type == host::POLARITY_SET) return polarity(p);
        if (p.header.type == host::HELLO) {
            host::Hello h;
            connected = p.read(h) && !h.role && h.constants_hash == DSD_ROBOT_CONSTANTS_HASH &&
                core.bind_source(1, ++token);
            if (connected) hello();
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
            sil::Wheels measured_wheels;
            for (int i=0;i<3;i++) {
                const auto &s=plant.state[i];
                measured_wheels[i]=s.sequence ? sil::Wheel{s.steer_mdeg*.001,s.wheel_rpm_milli*.001}
                                              : plant.wheels[i];
            }
            contact(measured_wheels);
            bool quiet = rt.op.state == OperationState::Stopping;
            for (int i = 0; i < 3; ++i) {
                const auto w = measured_wheels[i];
                in.wheels[i] = installed[i].to_body({float(w.angle_deg), float(sign(i)*w.rpm), true});
                quiet &= std::abs(w.rpm) <= 12 && std::abs(plant.modules[i].steer_mode*DSD_DRIVE_STEER_RATIO) < 1;
            }
            still_ms = quiet ? still_ms+5 : 0;
            in.safety.stop_confirmed = still_ms >= 100;
            rt = core.step(us, in);
            if (!rt.op.output_permitted || !rt.op.motor_power_enable) polarity_mask = 0;
            tick_led();
            if (rt.op.epoch != in.safety.prepared_epoch) hello();
            const uint32_t ms=us/1000;
            if (rt.op.start_accepted) {
                if (!plant.prepare(ms,rt.op.epoch)) throw std::runtime_error("SIL PREPARE");
                in.safety.prepared_epoch=rt.op.epoch;
            }
            if (rt.op.output_permitted) {
                ModuleTarget local[3]{};
                for (int i=0;i<3;i++) {
                    local[i]=installed[i].to_local(rt.allocation.modules[i]);
                    local[i].wheel_rpm*=correction(i);
                    local[i].wheel_accel_rpm_per_s*=correction(i);
                }
                if (!plant.commit(ms,local,rt.steer_accel_dps2))
                    throw std::runtime_error("SIL COMMIT");
            } else if (!rt.op.prepare_requested && !rt.op.motor_power_enable) {
                plant.disable(ms);
            }
            if (us % 10000 == 0) telemetry();
        }
        sil::Wheels actual;
        std::memcpy(actual,plant.wheels,sizeof(actual));
        if (!plant.tick(us/1000)) throw std::runtime_error("SIL Drive fault");
        for (int i=0;i<3;i++) {
            actual[i].angle_deg=(actual[i].angle_deg+plant.wheels[i].angle_deg)/2;
            actual[i].rpm=(actual[i].rpm+plant.wheels[i].rpm)/2;
        }
        contact(actual);
        for (int i=0; i<3; ++i) actual[i].angle_deg += installed[i].position_deg;
        const auto before = plant.pose;
        sil::integrate(plant.pose, actual, geometry);
        if (rt.op.state == OperationState::Running && rt.reference.chunk_seq) {
            const double c = std::cos(before.yaw), s = std::sin(before.yaw);
            const double forward = (plant.pose.x-before.x)*c + (plant.pose.y-before.y)*s;
            const double slip = std::abs(forward)*lateral;
            plant.pose.x -= slip*s;
            plant.pose.y += slip*c;
            plant.pose.yaw += forward*curvature;
            if (trace_hold && us%5000 == 0) {
                const auto &r = rt.reference;
                bool stop = !r.twist.vx_mps && !r.twist.vy_mps && !r.twist.omega_rad_per_s;
                bool commanded = false;
                unsigned holding = 0;
                for (int i=0; i<3; ++i) {
                    commanded |= rt.allocation.modules[i].wheel_rpm != 0;
                    if (plant.drive[i].controller.holding) holding |= 1u << i;
                }
                std::fprintf(stderr, "%llu %d %g %g %d %u %g %g %g\n",
                    (unsigned long long)us, stop, r.pose.y-in.pose.y, r.pose.yaw-in.pose.yaw,
                    commanded, holding, plant.wheels[0].angle_deg, plant.wheels[1].angle_deg,
                    plant.wheels[2].angle_deg);
            }
        }
        sil::Pose delta{};
        sil::integrate(delta, actual, geometry);
        in.twist = {float(delta.x/sil::dt),float(delta.y/sil::dt),float(delta.yaw/sil::dt)};
        us += 1000;
    }
    void telemetry() {
        emit(host::STATE_FAST, rt.state);
        if (us%500000 == 0) emit(host::CONTROL_DIAG, core.control_diag(us,gains_hash));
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
            d.wheel_rpm[i] = correction(i)*in.wheels[i].wheel_rpm;
            const auto &out=plant.commands[i];
            d.currents[2*i]=std::lround(out.cmd_m1_raw*20000./16384);
            d.currents[2*i+1]=std::lround(out.cmd_m2_raw*20000./16384);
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
    bool stepped = false, have_mask = false;
    bool yaw6 = false;
    for (int i=1; i<argc; ++i) yaw6 |= !strcmp(argv[i],"--yaw6");
    Bridge b(yaw6);
    for (int i=1; i<argc; ++i) {
        if (!strcmp(argv[i],"--stepped") && !stepped) stepped = true;
        else if (!strcmp(argv[i],"--preview-ms") && i+1<argc) {
            ++i;
            if (strcmp(argv[i],"20") && strcmp(argv[i],"40")) return 2;
            if (!b.core.set_preview_ms(unsigned(std::atoi(argv[i])))) return 2;
        }
        else if (!strcmp(argv[i],"--ff40") || !strcmp(argv[i],"--yaw6")) {
            if (!b.core.set_preview_ms(40) || !b.core.set_lead_ms(40,true)) return 2;
        }
        else if (!strcmp(argv[i],"--trace-hold")) b.trace_hold = true;
        else if ((!strcmp(argv[i],"--curvature") || !strcmp(argv[i],"--lateral-slip")) && i+1<argc) {
            double &value = !strcmp(argv[i],"--curvature") ? b.curvature : b.lateral;
            char *end;
            value = std::strtod(argv[++i], &end);
            if (end == argv[i] || *end || !std::isfinite(value)) return 2;
        }
        else if (!strcmp(argv[i],"--reversed-mask") && !have_mask && ++i<argc) {
            if (strlen(argv[i]) != 1 || *argv[i] < '0' || *argv[i] > '7') return 2;
            b.reversed_mask = *argv[i]-'0';
            have_mask = true;
        } else return 2;
    }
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
