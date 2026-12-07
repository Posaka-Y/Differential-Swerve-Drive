// Shared-core yaw feedback: heading hold, spin rate PI, yaw sign self-check.
#include "control/yaw_feedback.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace dsd::central;

namespace {
const YawFeedbackConfig cfg = default_yaw_feedback_config();

YawPose pose(float yaw, float rate, uint64_t boot = 7)
{
    YawPose p = {};
    p.valid = true;
    p.yaw_deg = yaw;
    p.yaw_rate_deg_s = rate;
    p.boot = boot;
    p.epoch = 1;
    p.config = 5;
    return p;
}

// Body plant: actual CCW rate = true_sign * model rate + drift (deg/s), with
// the bridge's 20% clamp and an optional transport delay in steps.
struct Plant {
    float yaw = 0, drift = 0;
    int true_sign = 1;
    float history[64] = {};
    float rates[64] = {};
    int n = 0;
    YawPose step(float dt, float model_rpm, float travel, int delay)
    {
        const float lim = .2f * std::fabs(travel);
        if (model_rpm > lim) model_rpm = lim;
        if (model_rpm < -lim) model_rpm = -lim;
        const float rate = true_sign * model_rpm / cfg.rpm_per_rad_s * 180 / 3.14159265f + drift;
        yaw += rate * dt;
        history[n % 64] = yaw;
        rates[n % 64] = rate;
        ++n;
        const int k = n - 1 - delay;
        if (k < 0) { YawPose p = {}; return p; }
        return pose(history[k % 64], rates[k % 64]);
    }
};

float run_hold(Plant &plant, HeadingHoldState &h, int sign, float seconds, int delay, uint32_t t0 = 0)
{
    float out = 0;
    for (int i = 0; i < static_cast<int>(seconds / .01f); ++i) {
        const YawPose p = plant.step(.01f, out, 400, delay);
        out = step_heading_hold(cfg, &h, t0 + static_cast<uint32_t>(i * 10), .01f, 400, p, sign);
        if (h.disabled) break;
    }
    return out;
}
}  // namespace

int main()
{
    // Heading hold removes a 4deg/s drift (both model signs), also with 100ms delay.
    for (int s = -1; s <= 1; s += 2) {
        for (int delay = 0; delay <= 10; delay += 10) {
            Plant plant;
            plant.true_sign = s;
            plant.drift = 4;
            HeadingHoldState h;
            reset_heading_hold(&h);
            const float out = run_hold(plant, h, s, 8, delay);
            assert(!h.disabled && h.active);
            assert(std::fabs(plant.yaw) < .3f);
            assert(std::fabs(out + s * 4 * 3.14159265f / 180 * cfg.rpm_per_rad_s) < 2);
        }
    }
    // Wrong sign: gives up at the divergence threshold instead of running away.
    {
        Plant plant;
        plant.true_sign = -1;
        plant.drift = 3;
        HeadingHoldState h;
        reset_heading_hold(&h);
        run_hold(plant, h, 1, 20, 0);
        assert(h.disabled && !h.has_target);
        assert(std::fabs(plant.yaw) < cfg.hold_diverge_deg + 1);
        assert(step_heading_hold(cfg, &h, 99999, .01f, 400, pose(0, 0), 1) == 0);   // latched
    }
    // Unknown sign / no travel / stale pose give no correction; stale keeps the target.
    {
        HeadingHoldState h;
        reset_heading_hold(&h);
        assert(step_heading_hold(cfg, &h, 0, .01f, 400, pose(5, 0), 0) == 0 && !h.has_target);
        assert(step_heading_hold(cfg, &h, 0, .01f, 10, pose(5, 0), 1) == 0 && !h.has_target);
        step_heading_hold(cfg, &h, 10, .01f, 400, pose(30, 0), 1);
        assert(h.has_target && std::fabs(h.target_deg - 30) < 1e-4f);
        YawPose stale = pose(50, 0);
        stale.valid = false;
        assert(step_heading_hold(cfg, &h, 20, .01f, 400, stale, 1) == 0 && h.target_deg == 30);
        // Brief stop keeps the target, 0.5s idle releases it.
        step_heading_hold(cfg, &h, 30, .01f, 0, stale, 1);
        step_heading_hold(cfg, &h, 300, .01f, 0, stale, 1);
        assert(h.has_target);
        step_heading_hold(cfg, &h, 531, .01f, 0, stale, 1);
        assert(!h.has_target);
        // New ODOM boot recaptures instead of steering to the old frame.
        step_heading_hold(cfg, &h, 600, .01f, 400, pose(50, 0, 7), 1);
        assert(step_heading_hold(cfg, &h, 610, .01f, 400, pose(0, 0, 8), 1) == 0);
        assert(h.boot == 8 && h.target_deg == 0);
    }
    // Millisecond counter wrap does not release a held target or stall release.
    {
        HeadingHoldState h;
        reset_heading_hold(&h);
        YawPose stale = pose(0, 0);
        stale.valid = false;
        step_heading_hold(cfg, &h, 0xFFFFFF00u, .01f, 400, pose(12, 0), 1);
        step_heading_hold(cfg, &h, 0xFFFFFFF0u, .01f, 0, stale, 1);
        step_heading_hold(cfg, &h, 0x00000100u, .01f, 0, stale, 1);   // 272ms later
        assert(h.has_target);
        step_heading_hold(cfg, &h, 0x00000200u, .01f, 0, stale, 1);   // 528ms later
        assert(!h.has_target);
    }
    // Spin rate PI compensates 15% rotational slip within the 30% bound.
    {
        SpinRateState s;
        reset_spin_rate(&s);
        float out = 300;
        for (int i = 0; i < 300; ++i) {
            const float actual = .85f * out;
            out = step_spin_rate(cfg, &s, .01f, 300, out,
                                 pose(0, actual / cfg.rpm_per_rad_s * 180 / 3.14159265f), 1);
        }
        assert(std::fabs(.85f * out - 300) < 3 && out <= 390.001f);
        // Stuck robot: correction saturates at +30%; posture not reached / stale -> open loop.
        reset_spin_rate(&s);
        for (int i = 0; i < 500; ++i) out = step_spin_rate(cfg, &s, .01f, 300, 300, pose(0, 0), 1);
        assert(std::fabs(out - 390) < 1e-3f);
        assert(step_spin_rate(cfg, &s, .01f, 300, 100, pose(0, 0), 1) == 300);
        YawPose stale = pose(0, 0);
        stale.valid = false;
        assert(step_spin_rate(cfg, &s, .01f, 300, 300, stale, 1) == 300);
        assert(step_spin_rate(cfg, &s, .01f, 300, 300, pose(0, 0), 0) == 300);
        // Direction change clears the integral.
        step_spin_rate(cfg, &s, .01f, -300, 300, pose(0, 0), 1);
        assert(s.integral <= 0 && s.integral > -3.01f);
    }
    // Yaw sign check: confirms either sign from real rotation, needs running wheels.
    for (int true_sign = -1; true_sign <= 1; true_sign += 2) {
        YawSignState g;
        reset_yaw_sign(&g, 0);
        for (int i = 0; i < 40; ++i) update_yaw_sign(cfg, &g, i * 10, -200, 200, pose(0, true_sign * -60.0f));
        assert(g.sign == true_sign && yaw_sign_confirmed(g));
    }
    {
        YawSignState g;
        reset_yaw_sign(&g, 0);
        for (int i = 0; i < 100; ++i) {
            update_yaw_sign(cfg, &g, i * 10, 200, 50, pose(0, 60));   // wheels not running
            update_yaw_sign(cfg, &g, i * 10, 200, 200, pose(0, 2));   // no measurable rotation
        }
        assert(g.sign == 0 && !yaw_sign_confirmed(g));
        reset_yaw_sign(&g, 1);                                         // verified, then contradicted
        for (int i = 0; i < 40; ++i) update_yaw_sign(cfg, &g, i * 10, 200, 200, pose(0, -60));
        assert(g.failed && !yaw_sign_confirmed(g));
    }
    // Rate loop + learned feedforward (2026-11-20): a speed-proportional yaw-rate
    // habit is rejected without waiting for an angle error, and the learned ratio
    // survives stops so the next leg starts compensated.
    {
        YawFeedbackConfig rc = cfg;
        rc.hold_kp = 1.0f; rc.hold_ki = 0.5f; rc.hold_max_ratio = 0.2f; rc.hold_output_filter_tau_s = 0.25f;
        rc.hold_min_travel_rpm = 8.0f; rc.hold_diverge_deg = 10.0f;
        const float travel = 18.18f, wd = 0.10f * travel / rc.rpm_per_rad_s;   // body rad/s habit
        float peaks[2][3] = {};
        for (int variant = 0; variant < 2; ++variant) {
            YawFeedbackConfig c2 = rc;
            if (variant) { c2.hold_rate_kr = 1.5f; c2.hold_ff_learn_per_s = 0.5f; }
            HeadingHoldState h;
            reset_heading_hold(&h);
            uint32_t ms = 0;
            for (int leg = 0; leg < 3; ++leg) {
                float yaw = 0, wc = 0, peak = 0;
                const float dir = leg % 2 ? -1.0f : 1.0f;
                for (int i = 0; i < 400; ++i, ms += 13) {     // 5.3 s leg
                    const float wb = wc - dir * wd;
                    yaw += wb * 180 / 3.14159265f * .0133f;
                    YawPose p = pose(yaw, wb * 180 / 3.14159265f);
                    const float u = step_heading_hold(c2, &h, ms, .0133f, dir * travel, p, -1);
                    wc += (-u / c2.rpm_per_rad_s - wc) * .0133f / .08f;  // sign -1 plant, steer lag
                    if (std::fabs(yaw) > peak) peak = std::fabs(yaw);
                }
                peaks[variant][leg] = peak;
                for (int i = 0; i < 60; ++i, ms += 13)             // 0.8 s stop releases the target
                    step_heading_hold(c2, &h, ms, .0133f, 0, pose(0, 0), -1);
                assert(!h.has_target);
            }
            if (variant) {
                assert(std::fabs(std::fabs(h.ff_ratio) - 0.10f) < 0.015f);   // learned the habit, kept across stops
                assert(std::fabs(h.ff_ratio) <= c2.hold_ff_max_ratio);
            } else {
                assert(h.ff_ratio == 0.0f);
            }
        }
        assert(peaks[1][0] < 0.5f * peaks[0][0]);        // rate loop alone: much smaller first transient
        assert(peaks[1][2] < 0.25f * peaks[0][2]);       // + learned feedforward on later legs
        // Reset clears the learned ratio; release does not (checked above).
        HeadingHoldState h;
        reset_heading_hold(&h);
        h.ff_ratio = 0.1f;
        release_heading_hold(&h);
        assert(h.ff_ratio == 0.1f);
        reset_heading_hold(&h);
        assert(h.ff_ratio == 0.0f);
    }
    std::puts("yaw_feedback_test PASS: drift rejection (+-sign, 100ms delay), divergence latch, stale/boot/idle handling, ms wrap, spin slip PI bound, sign self-check");
    return 0;
}
