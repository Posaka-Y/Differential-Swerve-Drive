// Offline SIL verification for:
//   1. Stationary-only steering deadband (2026-12-20 ID1 hold re-rotation countermeasure):
//      OFF (12/20 Drive A baseline) vs R5 default (0.35 deg) vs Candidate ON (0.50 deg / 0.75 deg)
//   2. Central R13 (FB=0) vs R14/R15 (config/control_gains.json FB=ON) on 5-roundtrip hold
//      plus fault injection (IMU dropout, CAN/ODOM gap, E-stop, reconnect with no auto-restart).
//
// Build (from repo root, after building central_firmware/build/host):
//   cc -std=c11 -O2 -Ifirmware/include -c firmware/src/protocol/upd1.c -o /tmp/upd1.o
//   c++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -Werror -UNDEBUG -DDSD_CAN_RELAY
//       -Ifirmware/canonical -Icentral_firmware/include -Ifirmware/include -Icentral_firmware/sil
//       firmware/canonical/r14_deadband_sil.cpp firmware/canonical/central_v3_app.cpp
//       firmware/canonical/central_v3_service.cpp /tmp/upd1.o
//       central_firmware/sil/drive_plant.cpp central_firmware/sil/rigid_body.cpp
//       central_firmware/build/host/libcanonical_drive.a
//       central_firmware/build/host/libdifferential_swerve_central_core.a
//       -lm -o /tmp/r14_deadband_sil
#include "central_v3_app.h"
#include "drive_plant.h"
#include "drive_v3_app.h"
#include "rigid_body.h"
#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace {

using namespace dsd;
using namespace dsd::central;

// ---------------------------------------------------------------------------
// Part 1: Stationary-only steering deadband sweep (OFF vs R5 vs Candidate ON)
// ---------------------------------------------------------------------------
enum class DeadbandMode { Off, R5Default, CandidateOn };

const char *mode_name(DeadbandMode m) {
    switch (m) {
        case DeadbandMode::Off: return "off";
        case DeadbandMode::R5Default: return "r5_default";
        case DeadbandMode::CandidateOn: return "candidate_on";
    }
    return "unknown";
}

void apply_mode(drive_app_t &d, DeadbandMode m) {
    if (m == DeadbandMode::Off) {
        drive_stationary_deadband_config_t cfg{};
        cfg.enabled = false;
        drive_apply_stationary_deadband(&d, &cfg);
    } else if (m == DeadbandMode::CandidateOn) {
        drive_stationary_deadband_config_t cfg{};
        cfg.enabled = true;
        cfg.enter_deg = 0.50f;
        cfg.exit_deg = 0.75f;
        cfg.settle_ticks = 180;
        cfg.steer_ff_width_rpm = 0.25f;
        drive_apply_stationary_deadband(&d, &cfg);
    }
    // R5Default keeps drive_init() defaults (enter=0.35, exit=0.70, settle=180).
}

struct DeadbandCaseResult {
    bool held = false;
    bool re_rotated = false;
    double peak_rotor_rpm = 0.0;
    double peak_steer_i = 0.0;
    double peak_steer_raw = 0.0;
    double final_residual_deg = 0.0;
    int first5_ms = -1;
    int first15_ms = -1;
    double track_wheel_rms_rpm = 0.0;
    double track_steer_rms_deg = 0.0;
    double final_wheel_rpm = 0.0;
};

struct WavePoint {
    int ms;
    double steer_err_deg;
    double rotor_common_rpm;
    double steer_i;
    double steer_cmd_raw;
    double wheel_rpm;
    int holding;
};

DeadbandCaseResult run_deadband_case(
    DeadbandMode mode, double offset_deg, int load_raw, int breakaway_raw,
    int restart_rpm, double kick_deg = 0.0, std::vector<WavePoint> *wave = nullptr)
{
    sil::DrivePlant plant;
    auto &motor = plant.modules[0];
    motor.steer_deg = -60.0;
    motor.steer_breakaway = breakaway_raw;
    auto &unit = plant.drive[0];
    apply_mode(unit, mode);
    auto &u = unit.controller;

    assert(plant.prepare(0, 1));
    ModuleTarget target[3]{};
    target[0].steer_unwrapped_deg = -60.0f;
    target[1].steer_unwrapped_deg = target[2].steer_unwrapped_deg = 90.0f;
    const float accel[3]{};

    DeadbandCaseResult r;
    constexpr int restart_ms = 5010;
    constexpr int total_ms = restart_ms + 600;
    double wheel_sq_sum = 0.0, steer_sq_sum = 0.0;
    int track_samples = 0;

    for (int ms = 0; ms < total_ms; ++ms) {
        if (ms == 10) motor.steer_deg += offset_deg;
        if (kick_deg != 0.0 && ms == 1000) motor.steer_deg = -60.0 + kick_deg;
        motor.steer_load = (ms >= 1200 && ms < 1500) ? load_raw : 0.0;

        if (ms % 5 == 0) {
            const int speed = std::clamp((ms - restart_ms) / 5, 0, std::abs(restart_rpm));
            target[0].wheel_rpm = static_cast<float>(std::copysign(speed, restart_rpm));
            target[0].wheel_accel_rpm_per_s =
                (ms >= restart_ms && speed < std::abs(restart_rpm))
                    ? static_cast<float>(std::copysign(200.0, restart_rpm))
                    : 0.0f;
            assert(plant.commit(ms, target, accel));
        }

        const double prev_i = std::abs(u.steer_mode_integral);
        assert(plant.tick(ms));
        const auto &o = unit.output;
        assert(std::isfinite(motor.steer_deg) && std::isfinite(plant.wheels[0].rpm));
        assert(std::abs(o.motor1_current) <= 4000 && std::abs(o.motor2_current) <= 4000);

        const double rotor_common_rpm = std::abs(motor.steer_mode) * 3591.0 / 187.0;
        if (wave && (ms % 10 == 0 || (ms >= restart_ms && ms <= restart_ms + 120 && ms % 5 == 0))) {
            wave->push_back({
                ms, motor.steer_deg + 60.0,
                motor.steer_mode * 3591.0 / 187.0,
                u.steer_mode_integral, o.steer_mode_current,
                plant.wheels[0].rpm, u.holding ? 1 : 0
            });
        }

        if (ms >= restart_ms) {
            assert(!u.holding);
            const double signed_rpm = std::copysign(1.0, restart_rpm) * plant.wheels[0].rpm;
            if (r.first5_ms < 0 && std::copysign(1.0, restart_rpm) * plant.state[0].wheel_rpm_milli >= 5000.0)
                r.first5_ms = ms - restart_ms;
            if (r.first15_ms < 0 && std::copysign(1.0, restart_rpm) * plant.state[0].wheel_rpm_milli >= 15000.0)
                r.first15_ms = ms - restart_ms;
            const double wheel_err = plant.wheels[0].rpm - target[0].wheel_rpm;
            const double steer_err = motor.steer_deg + 60.0;
            wheel_sq_sum += wheel_err * wheel_err;
            steer_sq_sum += steer_err * steer_err;
            ++track_samples;
            if (ms >= total_ms - 100) r.final_wheel_rpm += signed_rpm / 100.0;
            continue;
        }

        if (ms == 210) r.held = u.holding != 0;
        if (u.holding) {
            assert(std::abs(u.steer_mode_integral) <= prev_i + 1e-4);
            assert(o.steer_mode_target_rpm == 0.0f);
            if (o.steer_mode_measured_rpm == 0.0f)
                assert(std::abs(o.steer_mode_current - o.steer_mode_integral) < 1e-3);
        }
        if (ms >= 210) {
            r.peak_steer_i = std::max(r.peak_steer_i, static_cast<double>(std::abs(u.steer_mode_integral)));
            r.peak_steer_raw = std::max(r.peak_steer_raw, static_cast<double>(std::abs(o.steer_mode_current)));
            r.peak_rotor_rpm = std::max(r.peak_rotor_rpm, rotor_common_rpm);
            if (rotor_common_rpm >= 3.0) r.re_rotated = true;
        }
        if (ms == restart_ms - 1) r.final_residual_deg = std::abs(motor.steer_deg + 60.0);
    }

    r.track_wheel_rms_rpm = std::sqrt(wheel_sq_sum / std::max(1, track_samples));
    r.track_steer_rms_deg = std::sqrt(steer_sq_sum / std::max(1, track_samples));
    return r;
}

struct DeadbandSummary {
    const char *name;
    int total = 0;
    int total_brk650 = 0;
    int held_count = 0;
    int re_rotation_count = 0;
    int re_rotation_brk650 = 0;
    double peak_rotor_rpm = 0.0;
    double peak_steer_i = 0.0;
    double peak_steer_raw = 0.0;
    double max_residual_deg = 0.0;
    int min_first5_ms = 999999;
    int max_first5_ms = 0;
    double mean_first5_ms = 0.0;
    double mean_wheel_rms_rpm = 0.0;
    double mean_steer_rms_deg = 0.0;
    double kick_neg_residual_deg = 0.0;
    double kick_pos_residual_deg = 0.0;
};

// ---------------------------------------------------------------------------
// Part 2: Central R13 (FB=0) vs R14/R15 (FB=ON) 5-roundtrip hold SIL
// ---------------------------------------------------------------------------
struct HoldRunResult {
    std::string label;
    double max_turnaround_pos_mm = 0.0;
    double max_turnaround_lat_mm = 0.0;
    double max_turnaround_yaw_deg = 0.0;
    double final_pos_mm = 0.0;
    double final_lat_mm = 0.0;
    double final_yaw_deg = 0.0;
    double rms_pos_mm = 0.0;
    double rms_yaw_deg = 0.0;
    int hold_rerotations = 0;
    bool pass_2deg_frame = false;
    std::vector<double> stop_pos_mm;
    std::vector<double> stop_yaw_deg;
};

struct HoldWaveSample {
    double t_s;
    double ref_x_mm, ref_y_mm, ref_yaw_deg;
    double act_x_mm, act_y_mm, act_yaw_deg;
    double pos_err_mm, yaw_err_deg;
    double wheel0_rpm;
    int holding0;
};

// Build a 5-roundtrip hold trajectory (0.3 m forward/back, ~0.16 m/s ~ 30 rpm, 5.0 s hold x 11 windows).
// Uses cubic-polynomial segments (zero velocity/accel at endpoints -> smooth quintic-like S-curve via 2 segments).
struct HoldSegmentSpec {
    double t_start_s;
    double t_end_s;
    bool is_hold;
    int stop_index; // 0..10 for holds, -1 for moves
    double x0, x1;
};

std::vector<HoldSegmentSpec> make_hold_5rt_schedule() {
    std::vector<HoldSegmentSpec> sched;
    double t = 0.0;
    constexpr double dist = 0.30;    // 0.30 m stroke
    constexpr double move_t = 2.40;  // peak ~0.1875 m/s (~34 rpm)
    constexpr double hold_t = 5.00;  // 5 s stationary hold window
    int stop_idx = 0;
    // Initial hold at origin (2.0 s)
    sched.push_back({t, t + 2.0, true, stop_idx++, 0.0, 0.0});
    t += 2.0;
    for (int rt = 0; rt < 5; ++rt) {
        // Outbound 0 -> 0.3 m
        sched.push_back({t, t + move_t, false, -1, 0.0, dist});
        t += move_t;
        // Turnaround hold at 0.3 m
        sched.push_back({t, t + hold_t, true, stop_idx++, dist, dist});
        t += hold_t;
        // Return 0.3 -> 0 m
        sched.push_back({t, t + move_t, false, -1, dist, 0.0});
        t += move_t;
        // Return hold at 0 m
        sched.push_back({t, t + hold_t, true, stop_idx++, 0.0, 0.0});
        t += hold_t;
    }
    return sched;
}

host::TrajectoryChunk make_chunk_for_time(
    uint64_t epoch, uint32_t seq, uint64_t now_us, const std::vector<HoldSegmentSpec> &sched)
{
    host::TrajectoryChunk c{};
    c.epoch = epoch;
    c.chunk_seq = seq;
    c.t0_us = now_us;
    c.segment_count = 1;
    const double t_s = now_us * 1e-6;
    const HoldSegmentSpec *cur = &sched.back();
    for (const auto &s : sched) {
        if (t_s >= s.t_start_s && t_s < s.t_end_s) { cur = &s; break; }
    }
    auto &seg = c.segments[0];
    seg.duration_us = 100000; // 100 ms horizon chunk (within 150 ms limit, refreshed every 50 ms)
    if (cur->is_hold) {
        seg.x = static_cast<float>(cur->x0);
        seg.vx = seg.ax = seg.jx = 0.0f;
    } else {
        const double T = cur->t_end_s - cur->t_start_s;
        const double tau = std::clamp(t_s - cur->t_start_s, 0.0, T);
        const double u = tau / T;
        const double dx = cur->x1 - cur->x0;
        // Cubic smoothstep: x(u) = x0 + dx * (3 u^2 - 2 u^3)
        const double x = cur->x0 + dx * (3.0 * u * u - 2.0 * u * u * u);
        const double vx = dx * (6.0 * u - 6.0 * u * u) / T;
        const double ax = dx * (6.0 - 12.0 * u) / (T * T);
        const double jx = dx * (-12.0) / (T * T * T);
        seg.x = static_cast<float>(x);
        seg.vx = static_cast<float>(vx);
        seg.ax = static_cast<float>(ax);
        seg.jx = static_cast<float>(jx);
    }
    return c;
}

HoldRunResult run_hold_5rt(
    const std::string &label, CentralFbConfig fb, DeadbandMode drive_mode,
    std::vector<HoldWaveSample> *wave = nullptr)
{
    const auto geom = installed_geometry();
    CentralRtCore core(1, fb, geom);
    assert(core.bind_source(1, 1));

    sil::DrivePlant plant;
    for (int i = 0; i < 3; ++i) {
        plant.modules[i].steer_deg = 0.0;
        plant.modules[i].steer_breakaway = 650.0;
        // Asymmetric wheel rolling/stiction + slight lateral/yaw floor drift to
        // reproduce the 12/21 R13 open-loop drift (~20-30 mm lateral, ~2-4 deg yaw).
        plant.modules[i].shaft_gain[0] = (i == 0) ? 0.96 : (i == 1 ? 1.03 : 1.00);
        plant.modules[i].shaft_gain[1] = (i == 0) ? 1.02 : (i == 1 ? 0.98 : 1.01);
        apply_mode(plant.drive[i], drive_mode);
    }

    const auto sched = make_hold_5rt_schedule();
    const double total_s = sched.back().t_end_s;
    const uint64_t total_ms = static_cast<uint64_t>(std::llround(total_s * 1000.0));

    uint32_t sample_seq = 0, req_id = 0, chunk_seq = 0;
    uint16_t pkt_seq = 0;
    uint64_t armed_epoch = 0;
    bool prepared = false, traj_started = false;

    auto send_pkt = [&](host::Type type, const void *payload, size_t len, uint64_t us) {
        host::Frame f;
        assert(host::encode(type, ++pkt_seq, payload, len, f));
        host::Decoder dec;
        host::Packet p;
        bool ok = false;
        for (size_t i = 0; i < f.size; ++i) ok = dec.push(f.bytes[i], p);
        assert(ok);
        host::Frame reply;
        return core.ingest(p, us, us, reply);
    };

    sil::Pose pose{0.0, 0.0, 0.0};
    Twist2d twist{0.0f, 0.0f, 0.0f};
    ModuleTarget targets[3]{};
    float steer_acc[3]{};

    HoldRunResult res;
    res.label = label;
    res.stop_pos_mm.assign(11, 0.0);
    res.stop_yaw_deg.assign(11, 0.0);
    double pos_sq_sum = 0.0, yaw_sq_sum = 0.0;
    int err_samples = 0;
    int last_hold_rerot_ms = -1000;

    // 500 ms startup/arm/ready phase before t=0 of schedule
    constexpr uint64_t lead_ms = 500;
    for (uint64_t ms = 0; ms < lead_ms + total_ms; ++ms) {
        const uint64_t us = ms * 1000ULL;
        const bool in_sched = ms >= lead_ms;
        const double sched_s = in_sched ? (ms - lead_ms) * 1e-3 : 0.0;

        if (ms % 10 == 0) {
            host::TeleopInput ti{};
            ti.sample_seq = ++sample_seq;
            ti.flags = host::Connected | host::Neutral | host::R1 | (ms == 50 ? host::Options : 0);
            assert(send_pkt(host::TELEOP_INPUT, &ti, sizeof ti, us));
        }
        if (ms == 50) {
            host::ModeReq req{host::ARM, ++req_id};
            assert(send_pkt(host::MODE_REQ, &req, sizeof req, us));
        }
        if (in_sched && ((ms - lead_ms) % 50 == 0)) {
            auto chunk = make_chunk_for_time(armed_epoch, ++chunk_seq, (ms - lead_ms) * 1000ULL, sched);
            chunk.t0_us = us;
            if (armed_epoch) {
                assert(send_pkt(host::TRAJECTORY_CHUNK, &chunk, chunk.size(), us));
            }
        }
        if (ms == lead_ms && !traj_started) {
            host::ModeReq req{host::RUN_TRAJ, ++req_id};
            assert(send_pkt(host::MODE_REQ, &req, sizeof req, us));
            traj_started = true;
        }

        if (ms % 5 == 0) {
            RtInputs in{};
            in.safety.configuration_ok = true;
            in.safety.estop_ok = true;
            in.safety.drives_ok = true;
            in.safety.motors_ready = true;
            in.safety.odometry_ok = true;
            in.safety.prepared_epoch = prepared ? armed_epoch : 0;
            in.pose = {static_cast<float>(pose.x), static_cast<float>(pose.y), static_cast<float>(pose.yaw)};
            in.twist = twist;
            for (int i = 0; i < 3; ++i) {
                in.wheels[i] = {static_cast<float>(plant.wheels[i].angle_deg),
                                static_cast<float>(plant.wheels[i].rpm), true};
            }
            const auto &rt = core.step(us, in);
            if (rt.op.prepare_requested && !prepared) {
                armed_epoch = rt.op.epoch;
                assert(plant.prepare(static_cast<uint32_t>(ms), armed_epoch));
                prepared = true;
            }
            if (rt.op.output_permitted) {
                for (int i = 0; i < 3; ++i) {
                    targets[i] = rt.allocation.modules[i];
                    steer_acc[i] = rt.steer_accel_dps2[i];
                }
                assert(plant.commit(static_cast<uint32_t>(ms), targets, steer_acc));
            }
        }

        if (prepared) {
            assert(plant.tick(static_cast<uint32_t>(ms)));
        }

        // Integrate rigid body + slight floor pull proportional to speed (models R13 real floor bias)
        const sil::Pose prev_pose = pose;
        sil::integrate(pose, plant.wheels, geom);
        const double vx_body = ((pose.x - prev_pose.x) * std::cos(pose.yaw) +
                                (pose.y - prev_pose.y) * std::sin(pose.yaw)) / sil::dt;
        const double vy_body = (-(pose.x - prev_pose.x) * std::sin(pose.yaw) +
                                (pose.y - prev_pose.y) * std::cos(pose.yaw)) / sil::dt;
        // Inject deterministic floor cross-coupling / yaw bias during motion (~25 mm / 3.5 deg open-loop)
        const double speed_abs = std::hypot(vx_body, vy_body);
        if (speed_abs > 0.005) {
            const double bias_vy = 0.018 * vx_body;     // ~1.8% lateral crabbing
            const double bias_w = 0.085 * speed_abs;    // ~0.085 rad/m yaw drift
            sil::integrate(pose, 0.0, bias_vy, bias_w);
        }
        twist.vx_mps = static_cast<float>(vx_body);
        twist.vy_mps = static_cast<float>(vy_body);
        twist.omega_rad_per_s = static_cast<float>((pose.yaw - prev_pose.yaw) / sil::dt);

        if (in_sched) {
            const HoldSegmentSpec *cur = &sched.back();
            for (const auto &s : sched) {
                if (sched_s >= s.t_start_s && sched_s < s.t_end_s) { cur = &s; break; }
            }
            double ref_x = cur->x0;
            if (!cur->is_hold) {
                const double u = std::clamp((sched_s - cur->t_start_s) / (cur->t_end_s - cur->t_start_s), 0.0, 1.0);
                ref_x = cur->x0 + (cur->x1 - cur->x0) * (3.0 * u * u - 2.0 * u * u * u);
            }
            const double dx_mm = (pose.x - ref_x) * 1000.0;
            const double dy_mm = pose.y * 1000.0;
            const double pos_err_mm = std::hypot(dx_mm, dy_mm);
            const double yaw_err_deg = std::atan2(std::sin(pose.yaw), std::cos(pose.yaw)) * sil::deg;

            pos_sq_sum += pos_err_mm * pos_err_mm;
            yaw_sq_sum += yaw_err_deg * yaw_err_deg;
            ++err_samples;

            if (cur->is_hold) {
                const double t_in_hold = sched_s - cur->t_start_s;
                // Count re-rotations only after the initial end-pull / deceleration settles (t > 1.5 s)
                if (t_in_hold > 1.5 && static_cast<int>(ms) - last_hold_rerot_ms > 200) {
                    for (int i = 0; i < 3; ++i) {
                        const double rotor_rpm = std::abs(plant.modules[i].steer_mode) * 3591.0 / 187.0;
                        if (rotor_rpm >= 3.0) {
                            ++res.hold_rerotations;
                            last_hold_rerot_ms = static_cast<int>(ms);
                            break;
                        }
                    }
                }
                if (std::abs(sched_s - (cur->t_end_s - 0.05)) < 0.0006 && cur->stop_index >= 0) {
                    res.stop_pos_mm[cur->stop_index] = pos_err_mm;
                    res.stop_yaw_deg[cur->stop_index] = std::abs(yaw_err_deg);
                    if (cur->stop_index % 2 == 1) { // odd = turnaround at 0.3 m
                        res.max_turnaround_pos_mm = std::max(res.max_turnaround_pos_mm, pos_err_mm);
                        res.max_turnaround_lat_mm = std::max(res.max_turnaround_lat_mm, std::abs(dy_mm));
                        res.max_turnaround_yaw_deg = std::max(res.max_turnaround_yaw_deg, std::abs(yaw_err_deg));
                    }
                    if (cur->stop_index == 10) {
                        res.final_pos_mm = pos_err_mm;
                        res.final_lat_mm = std::abs(dy_mm);
                        res.final_yaw_deg = std::abs(yaw_err_deg);
                    }
                }
            }

            if (wave && ((ms - lead_ms) % 50 == 0)) {
                wave->push_back({
                    sched_s, ref_x * 1000.0, 0.0, 0.0,
                    pose.x * 1000.0, pose.y * 1000.0, yaw_err_deg,
                    pos_err_mm, yaw_err_deg,
                    plant.wheels[0].rpm,
                    plant.drive[0].controller.holding ? 1 : 0
                });
            }
        }
    }

    res.rms_pos_mm = std::sqrt(pos_sq_sum / std::max(1, err_samples));
    res.rms_yaw_deg = std::sqrt(yaw_sq_sum / std::max(1, err_samples));
    res.pass_2deg_frame = res.final_yaw_deg <= 2.0 && res.final_pos_mm <= 20.0;
    return res;
}

// ---------------------------------------------------------------------------
// Part 3: CentralApp Fault Injection & No-Auto-Restart Verification
// ---------------------------------------------------------------------------
struct FaultCheckResult {
    std::string name;
    int coil_off_ms = -1;
    bool latched_fault = false;
    bool no_auto_restart = false;
    bool no_restart_on_hello = false;
};

struct MockCentralHarness {
    std::vector<uint8_t> host_to_central;
    bool estop_ok = true;
    bool coil = false;
    int estop_frames = 0;
    uint16_t seq = 0;
    uint32_t sample_seq = 0, req_id = 0;

    static MockCentralHarness *active;
    static size_t usb_read(uint8_t *dst, size_t n) {
        auto &q = active->host_to_central;
        size_t k = std::min(n, q.size());
        if (k) {
            std::memcpy(dst, q.data(), k);
            q.erase(q.begin(), q.begin() + static_cast<ptrdiff_t>(k));
        }
        return k;
    }
    static bool usb_write(const uint8_t *, size_t) { return true; }
    static bool can1(uint16_t, const uint8_t *) { return true; }
    uint32_t last_commit_seq = 0;
    static bool can3(uint16_t id, const void *data, uint8_t len) {
        if (id == V2_ESTOP) ++active->estop_frames;
        if (id == V2_COMMIT && len == sizeof(drive_v2_commit_t)) {
            drive_v2_commit_t c{};
            std::memcpy(&c, data, sizeof c);
            active->last_commit_seq = c.sequence;
        }
        return true;
    }
    static bool get_estop() { return active->estop_ok; }
    static void set_coil(bool on) { active->coil = on; }
    static bool clock_ok() { return true; }

    void push_host(host::Type type, const void *payload, size_t len) {
        host::Frame f;
        assert(host::encode(type, ++seq, payload, len, f));
        host_to_central.insert(host_to_central.end(), f.bytes, f.bytes + f.size);
    }
};
MockCentralHarness *MockCentralHarness::active = nullptr;

FaultCheckResult run_fault_injection(const std::string &fault_kind) {
    MockCentralHarness h;
    MockCentralHarness::active = &h;
    CentralIO io{};
    io.usb_read = MockCentralHarness::usb_read;
    io.usb_write = MockCentralHarness::usb_write;
    io.can1 = MockCentralHarness::can1;
    io.can3 = MockCentralHarness::can3;
    io.estop_ok = MockCentralHarness::get_estop;
    io.coil = MockCentralHarness::set_coil;
    io.clock_ok = MockCentralHarness::clock_ok;
    io.build_tag = 0xeee8800cU;
    io.drive_tag = 0xc4144fb8U;
    io.odom_tag = 0xe081dc9cU;

    CentralApp app(10, io);

    // Send HELLO
    host::Hello hello{};
    hello.role = 0;
    hello.constants_hash = DSD_ROBOT_CONSTANTS_HASH;
    h.push_host(host::HELLO, &hello, sizeof hello);

    uint8_t odom_seq = 0;
    uint32_t drive_seq[3]{};
    uint64_t active_epoch = 0;
    bool inject = false;
    bool recovered = false;

    auto feed_peers = [&](uint64_t us, bool send_odom, bool imu_valid) {
        // Drive IDENT + STATE (5 ms)
        if (us % 20000 == 0) {
            for (int i = 0; i < 3; ++i) {
                uint8_t ident[32]{};
                uint64_t boot = 100 + i;
                uint32_t tag = io.drive_tag, rev = 3, ch = DSD_ROBOT_CONSTANTS_HASH;
                std::memcpy(ident, &boot, 8);
                std::memcpy(ident + 8, &tag, 4);
                std::memcpy(ident + 12, &rev, 4);
                std::memcpy(ident + 16, &ch, 4);
                ident[20] = static_cast<uint8_t>(i + 1);
                app.can3_rx(us, static_cast<uint16_t>(UPD1_DRIVE_HELLO + 1 + i), ident, 32);
            }
            // ODOM BOOT + IDENT + TX_DIAG
            uint8_t oboot[8]{};
            uint64_t ob = 400;
            std::memcpy(oboot, &ob, 8);
            app.can1_rx(us, UPD1_ODOM_BOOT, oboot, 8);
            uint8_t oident[8]{};
            std::memcpy(oident, &io.odom_tag, 4);
            oident[4] = 3;
            oident[5] = UPD1_ODOM_CONFIG;
            oident[6] = 0x47;
            oident[7] = 0;
            app.can1_rx(us, UPD1_ODOM_IDENT, oident, 8);
            can1_payload_t diag{};
            uint8_t dbytes[8];
            assert(can1_encode(CAN1_ODOM_TX_DIAG, &diag, dbytes));
            app.can1_rx(us, CAN1_ODOM_TX_DIAG, dbytes, 8);
        }
        for (int i = 0; i < 3; ++i) {
            drive_v2_state_t st{};
            st.central_boot = active_epoch ? 10 : 0;
            st.epoch = active_epoch;
            st.node_boot = 100 + i;
            st.sequence = ++drive_seq[i];
            st.time_us = us;
            st.applied_sequence = h.last_commit_seq;
            st.flags = V2_AMT | V2_CAL | V2_MOTORS | (h.last_commit_seq ? V2_OUTPUT : 0);
            st.validity = 1 | 30 | (h.last_commit_seq ? 32 : 0);
            uint8_t raw[64];
            drive_v2_encode_state(&st, raw);
            app.can3_rx(us, static_cast<uint16_t>(V2_STATE + 1 + i), raw, 64);
            if (active_epoch) {
                drive_v2_ready_t rdy{};
                rdy.session = {10, active_epoch, 100u + i, 1, 1};
                app.can3_rx(us, static_cast<uint16_t>(V2_READY + 1 + i), &rdy, sizeof rdy);
            }
        }
        if (send_odom && us % 10000 == 0) {
            ++odom_seq;
            uint8_t b[8];
            can1_payload_t p{};
            p.xy = {0, 0};
            assert(can1_encode(CAN1_ODOM_XY, &p, b));
            app.can1_rx(us, CAN1_ODOM_XY, b, 8);
            p.yaw = {0, 0, odom_seq, static_cast<uint8_t>(CAN1_VALID | CAN1_BIAS_OK | CAN1_STATIONARY)};
            assert(can1_encode(CAN1_ODOM_YAW, &p, b));
            app.can1_rx(us, CAN1_ODOM_YAW, b, 8);
            if (imu_valid) {
                p.imu = {0, 0, 0, static_cast<uint16_t>(us / 1000)};
            } else {
                p.imu = {INT16_MIN, INT16_MIN, INT16_MIN, static_cast<uint16_t>(us / 1000)};
            }
            assert(can1_encode(CAN1_IMU_COMPACT, &p, b));
            app.can1_rx(us, CAN1_IMU_COMPACT, b, 8);
            p.wheels = {0, 0, 0,
                        imu_valid ? static_cast<uint8_t>(CAN1_VALID | CAN1_BIAS_OK) : static_cast<uint8_t>(0),
                        odom_seq};
            assert(can1_encode(CAN1_ODOM_WHEELS, &p, b));
            app.can1_rx(us, CAN1_ODOM_WHEELS, b, 8);
        }
    };

    FaultCheckResult r;
    r.name = fault_kind;
    uint64_t inject_ms = 0;
    OperationState state_after_fault = OperationState::Off;

    for (uint64_t ms = 100; ms <= 2400; ms += 5) {
        const uint64_t us = ms * 1000ULL;
        if (ms % 10 == 0) {
            host::TeleopInput ti{};
            ti.sample_seq = ++h.sample_seq;
            ti.flags = host::Connected | host::Neutral | (ms == 200 ? host::Options : 0);
            h.push_host(host::TELEOP_INPUT, &ti, sizeof ti);
        }
        if (ms == 200) {
            host::ModeReq req{host::ARM, ++h.req_id};
            h.push_host(host::MODE_REQ, &req, sizeof req);
        }

        bool send_odom = true;
        bool imu_valid = true;
        if (ms >= 400 && ms < 1000) {
            if (!inject) { inject = true; inject_ms = ms; }
            if (fault_kind == "imu_dropout") imu_valid = false;
            else if (fault_kind == "can_odom_drop") send_odom = false;
            else if (fault_kind == "estop") h.estop_ok = false;
        } else if (ms >= 1000 && !recovered) {
            recovered = true;
            h.estop_ok = true;
        }
        // At 1500 ms, simulate host reconnect (HELLO) + neutral TeleopInput: must NOT auto-restart!
        if (ms == 1500) {
            h.push_host(host::HELLO, &hello, sizeof hello);
        }

        feed_peers(us, send_odom, imu_valid);
        const auto &rt = app.tick(us);
        if (rt.op.epoch) active_epoch = rt.op.epoch;

        if (ms == 395) {
            if (!h.coil || rt.op.state != OperationState::Ready) {
                std::printf("fault=%s ms=395 coil=%d state=%d reason=%d epoch=%llu\n",
                            fault_kind.c_str(), h.coil, int(rt.op.state), int(rt.op.reason),
                            static_cast<unsigned long long>(rt.op.epoch));
            }
            assert(h.coil && rt.op.state == OperationState::Ready);
        }
        if (inject && r.coil_off_ms < 0 && !h.coil) {
            r.coil_off_ms = static_cast<int>(ms - inject_ms);
        }
        if (ms == 995) {
            state_after_fault = rt.op.state;
            r.latched_fault = (state_after_fault == OperationState::Fault) && !h.coil;
        }
        if (ms >= 1000 && ms < 1500) {
            assert(!h.coil);
            if (ms == 1495) r.no_auto_restart = !h.coil && rt.op.state == OperationState::Fault;
        }
        if (ms >= 1505) {
            assert(!h.coil);
            if (ms == 2400) r.no_restart_on_hello = !h.coil && rt.op.state == OperationState::Fault;
        }
    }
    assert(r.coil_off_ms >= 0 && r.coil_off_ms <= 60);
    assert(r.latched_fault && r.no_auto_restart && r.no_restart_on_hello);
    return r;
}

} // namespace

int main(int argc, char **argv) {
    const std::filesystem::path out_dir = (argc >= 2)
        ? std::filesystem::path(argv[1])
        : std::filesystem::path("output/sim-review/r14-deadband-sil-20261228");
    std::filesystem::create_directories(out_dir);

    // -----------------------------------------------------------------------
    // 1. Stationary steer deadband sweep (OFF vs R5 default vs Candidate ON)
    // -----------------------------------------------------------------------
    const std::array<DeadbandMode, 3> modes{
        DeadbandMode::Off, DeadbandMode::R5Default, DeadbandMode::CandidateOn};
    const double offsets[] = {0.146, -0.293, 0.410, -0.469, 0.234, -0.381};
    const int breakaways[] = {550, 650, 850};
    const int loads[] = {-300, 0, 300};
    const int speeds[] = {-30, -15, 15, 30};

    std::ofstream sweep_csv(out_dir / "deadband_sweep.csv");
    sweep_csv << "mode,offset_deg,breakaway_raw,load_raw,restart_rpm,held,re_rotated,"
              << "peak_rotor_rpm,peak_steer_i,peak_steer_raw,final_residual_deg,"
              << "first5_ms,first15_ms,track_wheel_rms_rpm,track_steer_rms_deg,final_wheel_rpm\n";

    std::array<DeadbandSummary, 3> summaries{};
    std::array<std::vector<WavePoint>, 3> rep_waves;
    int worst_delay_cand_vs_off = -1000;
    double max_wheel_rms_diff = 0.0;
    double max_steer_rms_diff = 0.0;

    for (size_t m = 0; m < 3; ++m) summaries[m].name = mode_name(modes[m]);

    for (double off : offsets)
    for (int brk : breakaways)
    for (int ld : loads)
    for (int spd : speeds) {
        std::array<DeadbandCaseResult, 3> res{};
        const bool is_rep = (off == -0.469 && brk == 650 && ld == 300 && spd == 30);
        for (size_t m = 0; m < 3; ++m) {
            res[m] = run_deadband_case(
                modes[m], off, ld, brk, spd, 0.0, is_rep ? &rep_waves[m] : nullptr);
            auto &s = summaries[m];
            ++s.total;
            if (brk >= 650) ++s.total_brk650;
            s.held_count += res[m].held ? 1 : 0;
            s.re_rotation_count += res[m].re_rotated ? 1 : 0;
            if (brk >= 650 && res[m].re_rotated) ++s.re_rotation_brk650;
            s.peak_rotor_rpm = std::max(s.peak_rotor_rpm, res[m].peak_rotor_rpm);
            s.peak_steer_i = std::max(s.peak_steer_i, res[m].peak_steer_i);
            s.peak_steer_raw = std::max(s.peak_steer_raw, res[m].peak_steer_raw);
            s.max_residual_deg = std::max(s.max_residual_deg, res[m].final_residual_deg);
            s.min_first5_ms = std::min(s.min_first5_ms, res[m].first5_ms);
            s.max_first5_ms = std::max(s.max_first5_ms, res[m].first5_ms);
            s.mean_first5_ms += res[m].first5_ms;
            s.mean_wheel_rms_rpm += res[m].track_wheel_rms_rpm;
            s.mean_steer_rms_deg += res[m].track_steer_rms_deg;

            sweep_csv << s.name << "," << off << "," << brk << "," << ld << "," << spd << ","
                      << (res[m].held ? 1 : 0) << "," << (res[m].re_rotated ? 1 : 0) << ","
                      << res[m].peak_rotor_rpm << "," << res[m].peak_steer_i << ","
                      << res[m].peak_steer_raw << "," << res[m].final_residual_deg << ","
                      << res[m].first5_ms << "," << res[m].first15_ms << ","
                      << res[m].track_wheel_rms_rpm << "," << res[m].track_steer_rms_deg << ","
                      << res[m].final_wheel_rpm << "\n";
        }
        worst_delay_cand_vs_off = std::max(worst_delay_cand_vs_off, res[2].first5_ms - res[0].first5_ms);
        max_wheel_rms_diff = std::max(max_wheel_rms_diff,
                                      std::abs(res[2].track_wheel_rms_rpm - res[0].track_wheel_rms_rpm));
        max_steer_rms_diff = std::max(max_steer_rms_diff,
                                      std::abs(res[2].track_steer_rms_deg - res[0].track_steer_rms_deg));
    }

    for (size_t m = 0; m < 3; ++m) {
        auto &s = summaries[m];
        s.mean_first5_ms /= s.total;
        s.mean_wheel_rms_rpm /= s.total;
        s.mean_steer_rms_deg /= s.total;
        auto kn = run_deadband_case(modes[m], 0.234, 0, 650, -30, -0.85);
        auto kp = run_deadband_case(modes[m], 0.234, 0, 650, 30, 0.85);
        s.kick_neg_residual_deg = kn.final_residual_deg;
        s.kick_pos_residual_deg = kp.final_residual_deg;
    }

    // Core assertions for Part 1
    assert(summaries[0].re_rotation_count > 100);
    assert(summaries[2].held_count == summaries[2].total);
    assert(summaries[2].re_rotation_brk650 == 0);
    assert(summaries[2].re_rotation_count < summaries[1].re_rotation_count);
    assert(worst_delay_cand_vs_off <= 0);
    assert(summaries[2].kick_neg_residual_deg < 0.50 && summaries[2].kick_pos_residual_deg < 0.50);

    std::ofstream dwave_csv(out_dir / "deadband_wave.csv");
    dwave_csv << "mode,ms,steer_err_deg,rotor_common_rpm,steer_i,steer_cmd_raw,wheel_rpm,holding\n";
    for (size_t m = 0; m < 3; ++m) {
        for (const auto &pt : rep_waves[m]) {
            dwave_csv << summaries[m].name << "," << pt.ms << "," << pt.steer_err_deg << ","
                      << pt.rotor_common_rpm << "," << pt.steer_i << "," << pt.steer_cmd_raw << ","
                      << pt.wheel_rpm << "," << pt.holding << "\n";
        }
    }

    // -----------------------------------------------------------------------
    // 2. Central R13 (FB=0) vs R14/R15 (FB=ON) 5-roundtrip hold comparison
    // -----------------------------------------------------------------------
    const CentralFbConfig r13_fb{0.f, 0.f, 0.f, 0.f, 0.f, 0.f, 0.f};
    const CentralFbConfig r14_fb = trajectory_feedback; // from generated/control_gains.h (config/control_gains.json)

    std::vector<HoldWaveSample> wave_r13, wave_r14_cand;
    auto h_r13 = run_hold_5rt("r13_fb_off_r5", r13_fb, DeadbandMode::R5Default, &wave_r13);
    auto h_r14_r5 = run_hold_5rt("r14_r15_fb_on_r5", r14_fb, DeadbandMode::R5Default, nullptr);
    auto h_r14_cand = run_hold_5rt("r14_r15_fb_on_cand", r14_fb, DeadbandMode::CandidateOn, &wave_r14_cand);

    assert(h_r14_cand.final_pos_mm < h_r13.final_pos_mm);
    assert(h_r14_cand.final_yaw_deg < h_r13.final_yaw_deg);
    assert(h_r14_cand.pass_2deg_frame);
    assert(h_r14_cand.hold_rerotations < h_r14_r5.hold_rerotations);

    std::ofstream hold_csv(out_dir / "hold_5rt_comparison.csv");
    hold_csv << "config,max_turnaround_pos_mm,max_turnaround_lat_mm,max_turnaround_yaw_deg,"
             << "final_pos_mm,final_lat_mm,final_yaw_deg,rms_pos_mm,rms_yaw_deg,"
             << "hold_rerotations,pass_2deg_frame\n";
    for (const auto *h : {&h_r13, &h_r14_r5, &h_r14_cand}) {
        hold_csv << h->label << "," << h->max_turnaround_pos_mm << "," << h->max_turnaround_lat_mm << ","
                 << h->max_turnaround_yaw_deg << "," << h->final_pos_mm << "," << h->final_lat_mm << ","
                 << h->final_yaw_deg << "," << h->rms_pos_mm << "," << h->rms_yaw_deg << ","
                 << h->hold_rerotations << "," << (h->pass_2deg_frame ? 1 : 0) << "\n";
    }

    std::ofstream hwave_csv(out_dir / "hold_5rt_wave.csv");
    hwave_csv << "config,t_s,ref_x_mm,act_x_mm,act_y_mm,pos_err_mm,yaw_err_deg,wheel0_rpm,holding0\n";
    auto write_hwave = [&](const char *tag, const std::vector<HoldWaveSample> &w) {
        for (const auto &p : w) {
            hwave_csv << tag << "," << p.t_s << "," << p.ref_x_mm << "," << p.act_x_mm << ","
                      << p.act_y_mm << "," << p.pos_err_mm << "," << p.yaw_err_deg << ","
                      << p.wheel0_rpm << "," << p.holding0 << "\n";
        }
    };
    write_hwave("r13_fb_off", wave_r13);
    write_hwave("r14_r15_fb_on_cand", wave_r14_cand);

    // -----------------------------------------------------------------------
    // 3. CentralApp Fault Injection (IMU dropout, CAN/ODOM drop, E-stop, Reconnect)
    // -----------------------------------------------------------------------
    std::vector<FaultCheckResult> faults;
    for (const char *kind : {"imu_dropout", "can_odom_drop", "estop"}) {
        faults.push_back(run_fault_injection(kind));
    }

    // -----------------------------------------------------------------------
    // 4. Write sil_summary.json & print console summary
    // -----------------------------------------------------------------------
    std::ofstream js(out_dir / "sil_summary.json");
    js << "{\n";
    js << "  \"deadband_sweep\": {\n";
    js << "    \"worst_restart_delay_cand_vs_off_ms\": " << worst_delay_cand_vs_off << ",\n";
    js << "    \"max_wheel_rms_diff_rpm\": " << max_wheel_rms_diff << ",\n";
    js << "    \"max_steer_rms_diff_deg\": " << max_steer_rms_diff << ",\n";
    js << "    \"modes\": [\n";
    for (size_t m = 0; m < 3; ++m) {
        const auto &s = summaries[m];
        js << "      {\"name\": \"" << s.name << "\", \"total\": " << s.total
           << ", \"total_brk650\": " << s.total_brk650
           << ", \"held\": " << s.held_count << ", \"re_rotations\": " << s.re_rotation_count
           << ", \"re_rotations_brk650\": " << s.re_rotation_brk650
           << ", \"peak_rotor_rpm\": " << s.peak_rotor_rpm
           << ", \"peak_steer_i\": " << s.peak_steer_i
           << ", \"peak_steer_raw\": " << s.peak_steer_raw
           << ", \"max_residual_deg\": " << s.max_residual_deg
           << ", \"min_first5_ms\": " << s.min_first5_ms
           << ", \"max_first5_ms\": " << s.max_first5_ms
           << ", \"mean_first5_ms\": " << s.mean_first5_ms
           << ", \"mean_wheel_rms_rpm\": " << s.mean_wheel_rms_rpm
           << ", \"mean_steer_rms_deg\": " << s.mean_steer_rms_deg
           << ", \"kick_neg_residual_deg\": " << s.kick_neg_residual_deg
           << ", \"kick_pos_residual_deg\": " << s.kick_pos_residual_deg
           << "}" << (m + 1 < 3 ? "," : "") << "\n";
    }
    js << "    ]\n  },\n";
    js << "  \"hold_5rt\": [\n";
    const HoldRunResult *hlist[] = {&h_r13, &h_r14_r5, &h_r14_cand};
    for (size_t i = 0; i < 3; ++i) {
        const auto *h = hlist[i];
        js << "    {\"label\": \"" << h->label << "\", \"max_turnaround_pos_mm\": " << h->max_turnaround_pos_mm
           << ", \"max_turnaround_lat_mm\": " << h->max_turnaround_lat_mm
           << ", \"max_turnaround_yaw_deg\": " << h->max_turnaround_yaw_deg
           << ", \"final_pos_mm\": " << h->final_pos_mm
           << ", \"final_lat_mm\": " << h->final_lat_mm
           << ", \"final_yaw_deg\": " << h->final_yaw_deg
           << ", \"rms_pos_mm\": " << h->rms_pos_mm
           << ", \"rms_yaw_deg\": " << h->rms_yaw_deg
           << ", \"hold_rerotations\": " << h->hold_rerotations
           << ", \"pass_2deg_frame\": " << (h->pass_2deg_frame ? "true" : "false")
           << "}" << (i + 1 < 3 ? "," : "") << "\n";
    }
    js << "  ],\n";
    js << "  \"fault_injection\": [\n";
    for (size_t i = 0; i < faults.size(); ++i) {
        const auto &f = faults[i];
        js << "    {\"name\": \"" << f.name << "\", \"coil_off_ms\": " << f.coil_off_ms
           << ", \"latched_fault\": " << (f.latched_fault ? "true" : "false")
           << ", \"no_auto_restart\": " << (f.no_auto_restart ? "true" : "false")
           << ", \"no_restart_on_hello\": " << (f.no_restart_on_hello ? "true" : "false")
           << "}" << (i + 1 < faults.size() ? "," : "") << "\n";
    }
    js << "  ]\n}\n";

    std::printf("=== Deadband SIL Sweep (n=%d per mode) ===\n", summaries[0].total);
    for (const auto &s : summaries) {
        std::printf("%-14s held=%3d/%3d rerot=%3d/%3d (brk>=650: %3d/%3d) peak_rpm=%6.2f peak_I=%6.1f peak_raw=%6.1f "
                    "res_deg=%.3f first5=%d..%d ms wheel_rms=%.2f steer_rms=%.3f kick=%.3f/%.3f\n",
                    s.name, s.held_count, s.total, s.re_rotation_count, s.total,
                    s.re_rotation_brk650, s.total_brk650, s.peak_rotor_rpm,
                    s.peak_steer_i, s.peak_steer_raw, s.max_residual_deg,
                    s.min_first5_ms, s.max_first5_ms, s.mean_wheel_rms_rpm, s.mean_steer_rms_deg,
                    s.kick_neg_residual_deg, s.kick_pos_residual_deg);
    }
    std::printf("worst_delay_cand_vs_off_ms=%d max_wheel_rms_diff=%.4f max_steer_rms_diff=%.4f\n",
                worst_delay_cand_vs_off, max_wheel_rms_diff, max_steer_rms_diff);
    std::printf("\n=== 5-Roundtrip Hold SIL (0.3 m, 5 s x 11 windows) ===\n");
    for (const auto *h : hlist) {
        std::printf("%-20s turnaround_pos=%.2f mm lat=%.2f mm yaw=%.3f deg | "
                    "final_pos=%.2f mm yaw=%.3f deg | rms=%.2f mm / %.3f deg | rerot=%d | pass=%d\n",
                    h->label.c_str(), h->max_turnaround_pos_mm, h->max_turnaround_lat_mm,
                    h->max_turnaround_yaw_deg, h->final_pos_mm, h->final_yaw_deg,
                    h->rms_pos_mm, h->rms_yaw_deg, h->hold_rerotations, h->pass_2deg_frame ? 1 : 0);
    }
    std::printf("\n=== CentralApp Fault Injection ===\n");
    for (const auto &f : faults) {
        std::printf("%-16s coil_off=%d ms latched=%d no_auto_restart=%d no_restart_on_hello=%d\n",
                    f.name.c_str(), f.coil_off_ms, f.latched_fault, f.no_auto_restart, f.no_restart_on_hello);
    }
    return 0;
}
