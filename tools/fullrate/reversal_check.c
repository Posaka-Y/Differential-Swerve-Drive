// Test the actual candidate drive_rx/drive_tick path without any physical I/O.
#include "drive_v3_app.h"
#include <assert.h>
#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>

static bool tx(void *ctx, uint16_t id, const void *data, uint8_t n) {
    (void)ctx;
    (void)id;
    (void)data;
    (void)n;
    return true;
}
static bool current(void *ctx, int16_t a, int16_t b) {
    (void)ctx;
    assert(abs(a) <= 4000 && abs(b) <= 4000);
    return true;
}

static void sequence(unsigned fault) {
    drive_app_t a;
    drive_init(&a, (drive_io_t){NULL, tx, current}, 2, 2);
    drive_v2_request_t request = {1, 1, 2, 1, 0};
    drive_rx(&a, 0, V2_PREPARE + 2, &request, sizeof request);
    drive_sample_t m = {.calibrated = true, .amt_ok = true, .motors_ok = true};
    int events = 0;
    for (unsigned ms = 0; ms < 3000; ms++) {
        unsigned leg = ms / 500, tick = ms % 500;
        int direction = leg % 2 ? -1 : 1;
        if (ms % 5 == 0) {
            unsigned seq = ms / 5 + 1;
            drive_v2_trajectory_t t = {
                .central_boot = 1, .epoch = 1, .sequence = seq, .duration_us = 5000};
            // Slew within the existing limits. Alternate 6 legs.
            int speed = tick < 10 || tick >= 160 ? 0 : tick == 10 || tick == 155 ? 8 : 16;
            t.wheel_rpm_milli = direction * speed * 1000;
            drive_v2_commit_t c = {1, 1, seq, ms * 1000};
            drive_rx(&a, ms, V2_TRAJECTORY + 2, &t, sizeof t);
            drive_rx(&a, ms, V2_COMMIT, &c, sizeof c);
            if (!ms) {
                request.flags = 1;
                drive_rx(&a, 0, V2_PERMISSION + 2, &request, sizeof request);
            }
        }
        m.rpm1 = direction * (tick >= 65 && tick < 160 ? 105 : 0);
        m.rpm2 = -m.rpm1;
        a.motor[0].good_ms = a.motor[1].good_ms = ms;
        a.motor_stale = fault == 1 && tick == 5;
        m.amt_ok = !(fault == 2 && tick == 5);
        if (fault == 3 && tick == 5)
            a.motor[0].good_ms = ms - 2;
        if (fault == 4 && tick == 5)
            a.rejoin = true;
        if (fault == 5 && tick == 5)
            a.last_ms = ms - 2;
        drive_tick(&a, ms, m);
        assert(a.permitted && !a.errors);
        float delta = a.controller.reversal.delta_raw;
        if (delta != 0) {
            assert(leg > 0 && tick >= 10 && tick < 75 && delta * direction > 0 &&
                   fabsf(delta) <= 4.001f);
            if (tick == 10)
                events++;
            if (fault)
                fprintf(stderr, "fault=%u ms=%u\n", fault, ms);
            assert(!fault);
        }
    }
    assert(events == (fault ? 0 : 5));
    drive_rx(&a, 3000, V2_ESTOP, NULL, 0);
    assert(!a.permitted && !a.controller.reversal.travel && !a.controller.reversal.delta_raw);
}
int main(void) {
    for (unsigned i = 0; i < 6; i++)
        sequence(i);
}
