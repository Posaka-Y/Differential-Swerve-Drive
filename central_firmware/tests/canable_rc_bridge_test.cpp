// Steering and travel must run together: wheels are scaled by how far the
// units lag their *current* steer reference, synchronized across all units.
#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
extern "C" {
void *rc_create(uint64_t boot);
void rc_destroy(void *context);
void rc_rebind(void *context);
void rc_policy(void *context, uint32_t now, uint64_t sequence, uint32_t age, uint32_t buttons,
               uint32_t health, uint64_t prepared, uint64_t out[4]);
void rc_seed(void *context, const float angles[3]);
int rc_parallel_targets(void *context, float wheel, float angle, uint32_t track, uint32_t mask,
                        const float feedback[6], float dt, float out[12]);
int rc_parallel_yaw_targets(void *context, float wheel, float angle, float yaw_rpm, const float tangent[3],
                            uint32_t track, uint32_t mask, const float feedback[6], float dt, float out[12]);
int rc_targets(void *context, float vx, float vy, float omega, const float feedback[6], float dt, float out[12]);
int rc_spin_targets(void *context, float wheel_rpm, const float heading[3], uint32_t track, uint32_t mask,
                    const float feedback[6], float dt, float out[12]);
}
namespace {
const float zero3[3] = {0, 0, 0};
// Feedback follows the reference with a fixed per-unit lag (deg).
float run_parallel(float lag0, float lag1, float lag2, float out[12], int steps) {
    void *b = rc_create(1);
    rc_seed(b, zero3);
    float fb[6] = {0, 0, 0, 0, 0, 0};
    const float lag[3] = {lag0, lag1, lag2};
    for (int i = 0; i < steps; ++i) {
        assert(rc_parallel_targets(b, 200, 60, 1, 7, fb, .01f, out));
        for (int j = 0; j < 3; ++j) { fb[j] = out[4 * j] - lag[j]; fb[j + 3] = out[4 * j + 3]; }
    }
    rc_destroy(b);
    return out[3];
}

enum class FaultEvent { drive_loss, rebind, circle, old_sequence };

void test_fault_order() {
    // Match the bit positions used by the mini PC at the bridge boundary.
    constexpr uint32_t connected = 1, options = 2, circle = 4, r1 = 8, neutral = 16;
    constexpr uint32_t estop_ok = 1, drives_ok = 2, odometry_ok = 4;
    constexpr uint32_t configuration_ok = 8, motors_ready = 16, stop_confirmed = 32;
    constexpr uint32_t healthy = estop_ok | drives_ok | odometry_ok | configuration_ok | motors_ready;
    constexpr uint64_t prepare = 1, output_permitted = 2, tracking = 4, start_accepted = 8, power_enable = 32;
    constexpr uint64_t start_or_motion = prepare | start_accepted | tracking;
    constexpr uint32_t moving = connected | r1;
    constexpr uint32_t released = connected | neutral;
    constexpr uint32_t held_options = released | options;
    std::array<FaultEvent, 4> order{{FaultEvent::drive_loss, FaultEvent::rebind,
                                     FaultEvent::circle, FaultEvent::old_sequence}};
    int cases = 0;
    do {
        for (uint32_t base : {1000u, UINT32_MAX - 8u}) {
            for (uint32_t age : {149u, 150u, 151u}) {
                void *bridge = rc_create(1);
                uint32_t now = base;
                uint32_t health = healthy;
                uint64_t sequence = 10, prepared = 0, state[4] = {};
                const auto step = [&](uint32_t buttons, uint32_t input_age = 0) {
                    rc_policy(bridge, now++, ++sequence, input_age, buttons, health, prepared, state);
                };

                step(released);
                step(held_options);
                assert((state[0] & (prepare | start_accepted)) == (prepare | start_accepted));
                const uint64_t running_epoch = state[1];
                prepared = running_epoch;
                step(released);  // enter Starting
                step(released);  // observe motor readiness
                step(released | r1);
                step(moving);
                assert((state[0] & (tracking | output_permitted | power_enable)) ==
                       (tracking | output_permitted | power_enable));

                step(moving, age);
                assert(bool(state[0] & tracking) == (age < 150));
                --now;  // Deliver the first event before the 149 ms sample reaches 150 ms.
                bool stopped_tracking = age >= 150;
                for (FaultEvent event : order) {
                    switch (event) {
                    case FaultEvent::drive_loss:
                        health &= ~drives_ok;
                        step(held_options);
                        assert(!(state[0] & (output_permitted | power_enable)));
                        stopped_tracking = true;
                        break;
                    case FaultEvent::rebind:
                        rc_rebind(bridge);
                        step(held_options);
                        stopped_tracking = true;
                        break;
                    case FaultEvent::circle:
                        step(held_options | circle);
                        stopped_tracking = true;
                        break;
                    case FaultEvent::old_sequence:
                        rc_policy(bridge, now++, sequence - 1, 0, moving | options,
                                  health, prepared, state);
                        break;
                    }
                    assert(state[1] == running_epoch);
                    assert(!(state[0] & (prepare | start_accepted)));
                    assert(bool(state[0] & tracking) == !stopped_tracking);
                }

                health = healthy | stop_confirmed;
                // Recovery and a new binding with Options still held must stay stopped.
                for (int i = 0; i < 3; ++i) {
                    step(held_options);
                    assert(state[1] == running_epoch && !(state[0] & start_or_motion));
                }
                rc_rebind(bridge);
                step(held_options);
                assert(state[1] == running_epoch && !(state[0] & start_or_motion));
                assert(!(state[0] & (output_permitted | power_enable)));

                // An older release cannot turn the still-held button into a new press.
                prepared = 0;
                rc_policy(bridge, now++, sequence - 1, 0, released, health, prepared, state);
                step(held_options);
                assert(state[1] == running_epoch && !(state[0] & start_or_motion));

                // The valid, newly bound session can still start after release and a new press.
                step(released);
                assert(!(state[0] & start_or_motion));
                step(held_options);
                assert((state[0] & (prepare | start_accepted)) == (prepare | start_accepted));
                assert(state[1] == running_epoch + 1);
                rc_destroy(bridge);
                ++cases;
            }
        }
    } while (std::next_permutation(order.begin(), order.end()));
    assert(cases == 144);
}

}
int main() {
    float out[12];
    // Perfect tracking: wheels accelerate *while* the steer reference is still moving.
    run_parallel(0, 0, 0, out, 30);  // 0.3s: reference ~<30deg, far from the 60deg destination
    assert(out[0] > 1 && out[0] < 55);
    assert(out[3] > 80);  // 300rpm/s ramp for 0.3s = 90rpm, not cut to 0
    for (int j = 1; j < 3; ++j) assert(std::fabs(out[4 * j + 3] - out[3]) < 1e-4f);
    // One unit lagging 17.5deg halves the taper for *all* units (no single dragged unit).
    run_parallel(0, 17.5f, 0, out, 200);
    assert(std::fabs(out[3] - 100) < 1 && std::fabs(out[7] - out[3]) < 1e-4f && std::fabs(out[11] - out[3]) < 1e-4f);
    // Beyond 30deg lag every wheel stops.
    run_parallel(0, 0, 35, out, 200);
    assert(std::fabs(out[3]) < 1e-4f && std::fabs(out[7]) < 1e-4f);
    // Wrap safety: 359deg vs 1deg is 2deg of lag, not 358.
    {
        void *b = rc_create(1);
        const float seed[3] = {359, 359, 359};
        rc_seed(b, seed);
        float fb[6] = {1, 1, 1, 0, 0, 0};
        for (int i = 0; i < 100; ++i) {
            assert(rc_parallel_targets(b, 200, -1, 1, 7, fb, .01f, out));
            for (int j = 0; j < 3; ++j) fb[j + 3] = out[4 * j + 3];
        }
        assert(out[3] > 199);  // 200rpm reached after 1s at 300rpm/s
        rc_destroy(b);
    }
    // Twist mode keeps all wheels moving through a heading change with tracking feedback.
    {
        void *b = rc_create(1);
        rc_seed(b, zero3);
        float fb[6] = {0, 0, 0, 0, 0, 0};
        for (int i = 0; i < 100; ++i) {
            assert(rc_targets(b, .3f, 0, 0, fb, .01f, out));
            for (int j = 0; j < 3; ++j) { fb[j] = out[4 * j]; fb[j + 3] = out[4 * j + 3]; }
        }
        float moving = 0;
        for (int i = 0; i < 30; ++i) {
            assert(rc_targets(b, .2f, .2f, 0, fb, .01f, out));
            for (int j = 0; j < 3; ++j) { fb[j] = out[4 * j]; fb[j + 3] = out[4 * j + 3]; }
            moving += std::fabs(out[3]) + std::fabs(out[7]) + std::fabs(out[11]);
        }
        assert(moving > 0);
        rc_destroy(b);
    }
    // Units seeded at different angles are not parallel: no travel until the
    // references converge, even though each unit tracks its own reference.
    {
        void *b = rc_create(1);
        const float seed[3] = {-90, -153, -90};
        rc_seed(b, seed);
        float fb[6] = {-90, -153, -90, 0, 0, 0};
        float first_drive_t = -1;
        for (int i = 0; i < 150; ++i) {
            assert(rc_parallel_targets(b, 200, -90, 1, 7, fb, .01f, out));
            for (int j = 0; j < 3; ++j) { fb[j] = out[4 * j]; fb[j + 3] = out[4 * j + 3]; }
            const float spread = std::fabs(out[4] - out[0]);
            if (spread >= 30) assert(std::fabs(out[3]) < 1e-4f && std::fabs(out[7]) < 1e-4f);
            if (first_drive_t < 0 && std::fabs(out[3]) > 0) first_drive_t = i * .01f;
        }
        assert(first_drive_t > 0.15f);      // waited for ID2 to swing ~63deg at 270deg/s
        assert(out[3] > 50 && std::fabs(out[7] - out[3]) < 1e-4f);
        rc_destroy(b);
    }
    // Slowest-wheel sync: one unit stuck at 0rpm caps every wheel target at the lead.
    {
        void *b = rc_create(1);
        rc_seed(b, zero3);
        float fb[6] = {0, 0, 0, 0, 0, 0};
        for (int i = 0; i < 200; ++i) {
            assert(rc_parallel_targets(b, 200, 0, 1, 7, fb, .01f, out));
            fb[3] = out[3]; fb[4] = 0; fb[5] = out[11];   // ID2 wheel stuck
        }
        assert(std::fabs(out[3] - 80) < 1e-3f && std::fabs(out[7] - 80) < 1e-3f && std::fabs(out[11] - 80) < 1e-3f);
        for (int i = 0; i < 200; ++i) {                   // ID2 recovers and follows
            assert(rc_parallel_targets(b, 200, 0, 1, 7, fb, .01f, out));
            for (int j = 0; j < 3; ++j) fb[j + 3] = out[4 * j + 3];
        }
        assert(out[3] > 199 && out[7] > 199);
        // Deceleration is never held up by the sync cap.
        for (int i = 0; i < 100; ++i) assert(rc_parallel_targets(b, 0, 0, 1, 7, fb, .01f, out));
        assert(std::fabs(out[3]) < 1e-3f);
        rc_destroy(b);
    }
    // In-place spin: units swing to their tangent headings first (wheels held),
    // each picks heading or heading+180 within 90deg, then all wheels run together.
    {
        void *b = rc_create(1);
        rc_seed(b, zero3);
        const float heading[3] = {330, 210, 90};       // tangent CCW (ID1 240, ID2 120, ID3 0 + 90)
        float fb[6] = {0, 0, 0, 0, 0, 0};
        float first_drive_t = -1;
        for (int i = 0; i < 200; ++i) {
            assert(rc_spin_targets(b, 100, heading, 1, 7, fb, .01f, out));
            for (int j = 0; j < 3; ++j) { fb[j] = out[4 * j]; fb[j + 3] = out[4 * j + 3]; }
            if (first_drive_t < 0 && std::fabs(out[3]) > 0) first_drive_t = i * .01f;
        }
        assert(first_drive_t > .2f);                    // waited for a 90deg posture change
        // ID1: 330 == -30 (nearest to 0, no flip); ID2: 210 -> 30 with flip; ID3: 90 (no flip).
        assert(std::fabs(out[0] + 30) < .5f && std::fabs(out[4] - 30) < .5f && std::fabs(out[8] - 90) < .5f);
        assert(std::fabs(out[3] - 100) < 1e-3f && std::fabs(out[7] + 100) < 1e-3f && std::fabs(out[11] - 100) < 1e-3f);
        // A unit whose actual angle lags its destination holds every wheel.
        fb[1] = out[4] - 35;
        for (int i = 0; i < 30; ++i) assert(rc_spin_targets(b, 100, heading, 1, 7, fb, .01f, out));
        assert(std::fabs(out[3]) < 1e-3f && std::fabs(out[7]) < 1e-3f);
        rc_destroy(b);
    }
    // Heading-hold yaw correction on parallel steer.
    {
        const float tangent[3] = {330, 210, 90};
        // yaw_rpm=0 is bit-identical to rc_parallel_targets (incl. lag/taper path).
        void *a = rc_create(1), *b = rc_create(1);
        rc_seed(a, zero3); rc_seed(b, zero3);
        float fa[6] = {0, 0, 0, 0, 0, 0}, fb[6] = {0, 0, 0, 0, 0, 0}, oa[12], ob[12];
        for (int i = 0; i < 150; ++i) {
            assert(rc_parallel_targets(a, 300, 40, 1, 7, fa, .01f, oa));
            assert(rc_parallel_yaw_targets(b, 300, 40, 0, tangent, 1, 7, fb, .01f, ob));
            for (int k = 0; k < 12; ++k) assert(oa[k] == ob[k]);
            for (int j = 0; j < 3; ++j) { fa[j] = oa[4 * j] - 3; fa[j + 3] = oa[4 * j + 3]; fb[j] = ob[4 * j] - 3; fb[j + 3] = ob[4 * j + 3]; }
        }
        rc_destroy(a); rc_destroy(b);
        // Forward travel + CCW correction: each unit follows wheel*u(0)+yaw*u(tangent).
        b = rc_create(1); rc_seed(b, zero3);
        float f[6] = {0, 0, 0, 0, 0, 0};
        const float wheel = 400, yaw = 40;
        for (int i = 0; i < 300; ++i) {
            assert(rc_parallel_yaw_targets(b, wheel, 0, yaw, tangent, 1, 7, f, .01f, ob));
            for (int j = 0; j < 3; ++j) { f[j] = ob[4 * j]; f[j + 3] = ob[4 * j + 3]; }
        }
        for (int j = 0; j < 3; ++j) {
            const float t = tangent[j] * 3.14159265f / 180;
            const float x = wheel + yaw * std::cos(t), y = yaw * std::sin(t);
            const float expect_deg = std::atan2(y, x) * 180 / 3.14159265f, expect_rpm = std::sqrt(x * x + y * y);
            assert(std::fabs(ob[4 * j] - expect_deg) < .05f);
            // Common speed is capped by the slowest-normalized wheel +80 lead; at steady state all reach the goal.
            assert(std::fabs(ob[4 * j + 3] - expect_rpm) < .5f);
        }
        assert(ob[8] > 5 && ob[0] < 0 && ob[4] < 0);   // front ID3 (tangent 90) turns left for CCW
        // Clamp: yaw larger than 20% of travel is limited to 20%.
        for (int i = 0; i < 300; ++i) {
            assert(rc_parallel_yaw_targets(b, wheel, 0, 4000, tangent, 1, 7, f, .01f, ob));
            for (int j = 0; j < 3; ++j) { f[j] = ob[4 * j]; f[j + 3] = ob[4 * j + 3]; }
        }
        assert(std::fabs(ob[8] - std::atan2(.2f, 1.0f) * 180 / 3.14159265f) < .05f);
        // Reverse travel keeps the units near the common angle (factor stays positive).
        for (int i = 0; i < 300; ++i) {
            assert(rc_parallel_yaw_targets(b, -wheel, 0, yaw, tangent, 1, 7, f, .01f, ob));
            for (int j = 0; j < 3; ++j) { f[j] = ob[4 * j]; f[j + 3] = ob[4 * j + 3]; }
        }
        for (int j = 0; j < 3; ++j) assert(std::fabs(ob[4 * j]) < 12 && ob[4 * j + 3] < -300);
        assert(ob[8] < -5);                              // reversing, the front unit turns the other way for CCW
        // No travel: the correction is ignored (parallel mode cannot rotate in place).
        for (int i = 0; i < 300; ++i) {
            assert(rc_parallel_yaw_targets(b, 0, 0, yaw, tangent, 1, 7, f, .01f, ob));
            for (int j = 0; j < 3; ++j) { f[j] = ob[4 * j]; f[j + 3] = ob[4 * j + 3]; }
        }
        for (int j = 0; j < 3; ++j) assert(std::fabs(ob[4 * j + 3]) < 1e-3f);
        const float bad[3] = {0, NAN, 0};
        assert(!rc_parallel_yaw_targets(b, wheel, 0, yaw, bad, 1, 7, f, .01f, ob));
        assert(!rc_parallel_yaw_targets(b, wheel, 0, NAN, tangent, 1, 7, f, .01f, ob));
        rc_destroy(b);
    }
    // Heading hold slowly varying yaw must not make the steer reference hunt (ground 3.5 Hz).
    {
        const float tangent[3] = {330, 210, 90};
        void *b = rc_create(1); rc_seed(b, zero3);
        float f[6] = {0, 0, 0, 0, 0, 0}, o[12];
        double sum = 0, sum2 = 0; int n = 0;
        for (int i = 0; i < 1500; ++i) {
            const float yaw = 1.8f * std::sin(2 * 3.14159265f * .07f * i * .01f) + .02f * ((i * 7919) % 11 - 5) / 5.0f;
            // Like the ground run: held (track=0, wheel 0) first, then travel starts with a
            // ~1 rpm yaw offset already present (a 3-5deg step into a slowly moving destination).
            const bool go = i >= 100;
            assert(rc_parallel_yaw_targets(b, go ? 18.2f : 0.0f, 0, 1.1f + yaw, tangent, go, 7, f, .0133f, o));
            for (int j = 0; j < 3; ++j) { f[j] = o[4 * j]; f[j + 3] = o[4 * j + 3]; }
            if (i > 300) { sum += o[1]; sum2 += o[1] * o[1]; ++n; }
        }
        const double m = sum / n;
        assert(std::sqrt(sum2 / n - m * m) < 3.0);    // was ~23deg/s on the ground (bang-bang only)
        rc_destroy(b);
    }
    test_fault_order();
    std::puts("canable_rc_bridge_test PASS: steer+travel together, synchronized taper, 30deg stop, wrap, twist projection, mutual parallelism, slowest-wheel sync, in-place spin, heading-hold yaw correction, 144 fault-order cases");
    return 0;
}
