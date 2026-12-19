// Offline integration test against DEV6 permission, loss policy, controller and STATE.
#include "control/c620_rpm_guard.h"
#include "drive_v3_app.h"
#include <assert.h>
#include <stddef.h>
#include <string.h>
static int32_t wheel;
static int16_t amps[2], normal_amps[2];
static bool current(void *ctx, int16_t a, int16_t b) {
    (void)ctx;
    amps[0] = a;
    amps[1] = b;
    return true;
}
static bool tx(void *ctx, uint16_t id, const void *data, uint8_t n) {
    (void)ctx;
    if (id == V2_STATE + 2 && n == 64)
        memcpy(&wheel, (const uint8_t *)data + 44, 4);
    return true;
}
enum scenario { NORMAL, SPIKE, LOST, SUSTAINED, OVERSPEED, NO_MORE, UNFILTERED };
static int32_t exercise(enum scenario test) {
    drive_app_t app;
    drive_init(&app, (drive_io_t){NULL, tx, current}, 2, 2);
    drive_sample_t m = {.amt_ok = true, .calibrated = true, .motors_ok = true};
    drive_v2_request_t req = {1, 1, 2, 1, 0};
    drive_rx(&app, 0, V2_PREPARE + 2, &req, sizeof req);
    c620_rpm_guard_t g = {0};
    int32_t event = 0;
    for (unsigned k = 0; k < 30; k++) {
        if (k % 5 == 0) {
            drive_v2_trajectory_t tr = {
                .central_boot = 1, .epoch = 1, .sequence = k / 5 + 1, .duration_us = 5000};
            drive_v2_commit_t co = {1, 1, tr.sequence, k * 1000};
            drive_rx(&app, k, V2_TRAJECTORY + 2, &tr, sizeof tr);
            drive_rx(&app, k, V2_COMMIT, &co, sizeof co);
            if (!k) {
                req.flags = 1;
                drive_rx(&app, k, V2_PERMISSION + 2, &req, sizeof req);
            }
        }
        int16_t rpm = k == 9 ? -5 : 0;
        if (k == 10)
            rpm = test == OVERSPEED ? 10000 : test == NORMAL ? -5 : -254;
        if (k > 10)
            rpm = test == SUSTAINED ? -254 : 2;
        bool received = !(k == 10 && test == LOST) && !(k > 10 && test == NO_MORE);
        if (received && (test == UNFILTERED ||
                         c620_rpm_accept(&g, k, k < 10 ? 3632 : 3634, rpm, app.permitted))) {
            m.rpm1 = rpm;
            app.motor[0].good_ms = k;
        }
        m.rpm2 = k >= 10 ? 2 : 0;
        app.motor[1].good_ms = k;
        loss_stage_t loss = loss_stage(LOSS_C620_RX, k - app.motor[0].good_ms);
        app.motor_stale = loss != LINK_OK;
        m.motors_ok = loss != LINK_STOP;
        drive_tick(&app, k, m);
        if (k == 10 && test == OVERSPEED) {
            assert(!app.permitted && !amps[0] && !amps[1]);
            return 0;
        }
        if (k == 10) {
            event = wheel;
            if (test == NORMAL)
                memcpy(normal_amps, amps, sizeof amps);
            if (test == SPIKE || test == LOST)
                assert(memcmp(normal_amps, amps, sizeof amps) == 0);
        }
        if (k == 15 && test == SUSTAINED)
            assert(wheel == -19598);
        if (test == NO_MORE && k == 17)
            assert(app.braking);
        if (test == NO_MORE && k == 29) {
            assert(!app.permitted && !amps[0] && !amps[1]);
            return event;
        }
        assert(app.permitted);
    }
    return event;
}
int main(void) {
    assert(exercise(UNFILTERED) == -19598);
    assert(exercise(NORMAL) == -536);
    assert(exercise(SPIKE) == -536);
    assert(exercise(LOST) == -536);
    assert(exercise(NO_MORE) == -536);
    exercise(SUSTAINED);
    exercise(OVERSPEED);
    c620_rpm_guard_t g = {0};
    assert(c620_rpm_accept(&g, UINT32_MAX, 8191, -3, true));
    assert(!c620_rpm_accept(&g, 0, 0, -256, true));
    assert(c620_rpm_accept(&g, 1, 0, -256, true));
    assert(c620_rpm_accept(&g, 2, 0, 0, false));
    assert(c620_rpm_accept(&g, 3, 0, 256, true));
    assert(c620_rpm_accept(&g, 5, 0, 0, true));    // stale reference
    assert(c620_rpm_accept(&g, 6, 35, 256, true)); // compatible angle change
    assert(c620_rpm_accept(&g, 7, 35, -32768, true));
}
