// Steering and travel must run together: wheels are scaled by how far the
// units lag their *current* steer reference, synchronized across all units.
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <initializer_list>
extern "C" {
void *rc_create(uint64_t boot);
void rc_destroy(void *context);
void rc_seed(void *context, const float angles[3]);
int rc_parallel_targets(void *context, float wheel, float angle, uint32_t track, uint32_t mask,
                        const float feedback[6], float dt, float out[12]);
int rc_parallel_yaw_targets(void *context, float wheel, float angle, float yaw_rpm, const float tangent[3],
                            uint32_t track, uint32_t mask, const float feedback[6], float dt, float out[12]);
int rc_targets(void *context, float vx, float vy, float omega, const float feedback[6], float dt, float out[12]);
int rc_spin_targets(void *context, float wheel_rpm, const float heading[3], uint32_t track, uint32_t mask,
                    const float feedback[6], float dt, float out[12]);
int rc_set_tuning(void *context, uint32_t id, float value);
float rc_get_tuning(void *context, uint32_t id);
int rc_tuning_range(uint32_t id, float range[2]);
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
void tuning_tests() {
    void *b = rc_create(1);
    // Defaults are the constants used before tuning became runtime.
    const float defaults[] = {0, 80, 480, 2600, 72000, 1000, 25, .0025f, .2f};
    for (uint32_t id = 1; id <= 8; ++id) assert(rc_get_tuning(b, id) == defaults[id]);
    float range[2];
    assert(rc_tuning_range(2, range) && range[1] <= 540 && !rc_tuning_range(0, range) && !rc_tuning_range(9, range));
    assert(!rc_set_tuning(b, 2, 600) && rc_get_tuning(b, 2) == 480);   // beyond the unit wire guard
    assert(!rc_set_tuning(b, 5, NAN) && !rc_set_tuning(b, 99, 1) && std::isnan(rc_get_tuning(b, 99)));
    // A lower wheel acceleration limit is what the next targets use.
    assert(rc_set_tuning(b, 5, 200) && rc_get_tuning(b, 5) == 200);
    rc_seed(b, zero3);
    float fb[6] = {0, 0, 0, 0, 0, 0}, out[12];
    for (int i = 0; i < 100; ++i) {
        assert(rc_parallel_targets(b, 400, 0, 1, 7, fb, .01f, out));
        for (int j = 0; j < 3; ++j) { fb[j] = out[4 * j]; fb[j + 3] = out[4 * j + 3]; }
    }
    assert(std::fabs(out[3] - 200) < 1);  // 1 s at 200 rpm/s, default would have reached 400
    rc_destroy(b);
    // Each context keeps its own tuning.
    void *c = rc_create(2);
    assert(rc_get_tuning(c, 5) == 1000);
    rc_destroy(c);
}
}
int main() {
    tuning_tests();
    float out[12];
    // Perfect tracking: wheels accelerate *while* the steer reference is still moving.
    run_parallel(0, 0, 0, out, 20);  // Sample while the faster steering reference is still moving.
    assert(out[0] > 1 && out[0] < 55);
    assert(out[3] > 50);  // 300 rpm/s ramp for 0.2 s.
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
        assert(first_drive_t > 0 && first_drive_t < 0.5f);  // steering converges before travel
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
    // Pose feedback can steer beyond the nominal lateral angle.
    {
        const float tangent[3] = {330, 210, 90};
        void *b = rc_create(1);
        for (float angle : {-100.0f, 100.0f}) {
            const float seed[3] = {angle, angle, angle};
            const float feedback[6] = {angle, angle, angle, 0, 0, 0};
            float out[12];
            rc_seed(b, seed);
            assert(rc_parallel_yaw_targets(b, 30, angle, 0, tangent, 1, 7, feedback, .01f, out));
            assert(out[0] == angle && out[3] > 0);
            assert(!rc_parallel_targets(b, 30, angle, 1, 7, feedback, .01f, out));
            assert(!rc_parallel_yaw_targets(b, 30, angle * 1.01f, 0, tangent, 1, 7, feedback, .01f, out));
        }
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
    // High-speed (300 rpm) + 480 deg/s (80 rpm) 90-deg steer switch settles within 0.45 s and stays below wire guards.
    {
        const float tangent[3] = {330, 210, 90};
        void *b = rc_create(1); rc_seed(b, zero3);
        float f[6] = {0, 0, 0, 0, 0, 0}, o[12];
        float peak_rate = 0.0f, peak_accel = 0.0f, settled_at = -1.0f;
        for (int i = 0; i < 60; ++i) {
            assert(rc_parallel_yaw_targets(b, 300.0f, 90.0f, 0.0f, tangent, 1, 7, f, .01f, o));
            for (int j = 0; j < 3; ++j) { f[j] = o[4 * j]; f[j + 3] = o[4 * j + 3]; }
            peak_rate = std::fmax(peak_rate, std::fabs(o[1]));
            peak_accel = std::fmax(peak_accel, std::fabs(o[2]));
            if (settled_at < 0.0f && std::fabs(90.0f - o[0]) <= 0.5f && std::fabs(o[1]) < 5.0f) {
                settled_at = (i + 1) * .01f;
            }
        }
        assert(peak_rate > 400.0f && peak_rate <= 480.5f);
        assert(peak_accel <= 2605.0f);
        assert(settled_at > 0.0f && settled_at <= 0.50f);
        assert(o[3] > 290.0f);
        rc_destroy(b);
    }
    std::puts("canable_rc_bridge_test PASS: steer+travel together, synchronized taper, 30deg stop, wrap, twist projection, mutual parallelism, slowest-wheel sync, in-place spin, heading-hold yaw correction");
    return 0;
}
