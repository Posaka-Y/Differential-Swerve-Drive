// Steering and travel must run together: wheels are scaled by how far the
// units lag their *current* steer reference, synchronized across all units.
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
extern "C" {
void *rc_create(uint64_t boot);
void rc_destroy(void *context);
void rc_seed(void *context, const float angles[3]);
int rc_parallel_targets(void *context, float wheel, float angle, uint32_t track, uint32_t mask,
                        const float feedback[6], float dt, float out[12]);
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
    std::puts("canable_rc_bridge_test PASS: steer+travel together, synchronized taper, 30deg stop, wrap, twist projection, mutual parallelism, slowest-wheel sync, in-place spin");
    return 0;
}
