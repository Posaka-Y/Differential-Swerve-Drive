/* Production OdomGyro fed by a 1kHz-ODR gyro, read every sample vs. every 20th.
 * Body moves forward at 0.8m/s while yaw rate swings +/-1.2rad/s (figure-eight
 * like) plus yaw vibration at 37/83/137/211Hz, 0.5deg/s each (~0.7deg/s rms).
 * 2026-12-17 real figure-eight 50Hz logs: gz high-frequency rms 0.62-0.75deg/s
 * moving vs 0.046 still. Encoder counts are exact quantized truth; only the
 * gyro read rate differs. */
#include "odom_gyro.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#define PI 3.14159265358979323846
static const double MM_COUNT = 58.0 * PI / 8192.0;

static double rate_at(double t) {
    static const double hz[4] = {37, 83, 137, 211};
    double w = 1.2 * sin(2 * PI * t / 4.0);
    for (unsigned i = 0; i < 4; ++i) w += 0.5 * PI / 180 * sin(2 * PI * hz[i] * t + i);
    return w;
}

typedef struct { double pos_max, yaw_max, pos_end, yaw_end; } Result;

static Result run(unsigned stride, unsigned seed) {
    srand(seed);
    OdomGyro s; odom_gyro_init(&s);
    const double v = 800.0, fine = 1e-5;   /* mm/s, 10us truth integration */
    double x = 0, y = 0, yaw = 0, t = 0, enc[3] = {0}, imu_acc = 0;
    int32_t sent[3] = {0};
    unsigned imu_index = 0, imu_n = 0;
    uint64_t pending_us = 0; float pending_rate = 0; int pending = 0;
    Result r = {0};
    odom_gyro_sample(&s, 0, (float)rate_at(0), 1);
    for (unsigned ms = 1; ms <= 20000; ++ms) {
        /* IMU sample k covers [k-1,k] ms (internal filter ~ window mean), phase 0.37ms. */
        for (unsigned k = 0; k < 100; ++k) {
            double w = rate_at(t), a = w * fine;
            double c = cos(yaw + a / 2), sn = sin(yaw + a / 2);
            x += c * v * fine; y += sn * v * fine; yaw += a;
            enc[0] += -(200.0 * a) / MM_COUNT;          /* transverse = -d0 */
            enc[1] += -(v * fine + 80.0 * a) / MM_COUNT; /* right = -d1 */
            enc[2] += (v * fine - 80.0 * a) / MM_COUNT;  /* left = d2 */
            imu_acc += w; ++imu_n;
            t += fine;
            if (k == 36) {
                ++imu_index;
                float sample = (float)(imu_acc / imu_n); imu_acc = 0; imu_n = 0;
                if (imu_index % stride == 0) {
                    /* Detected by the 200us DATA_RDY poll. */
                    pending_us = (uint64_t)llround(t * 1e6) + (stride == 1 ? (uint64_t)(rand() % 200) : 0);
                    pending_rate = sample; pending = 1;
                }
            }
        }
        uint64_t now = (uint64_t)ms * 1000;
        if (pending && pending_us <= now) { odom_gyro_sample(&s, pending_us, pending_rate, 1); pending = 0; }
        int32_t d[3];
        for (unsigned i = 0; i < 3; ++i) { int32_t c = (int32_t)llround(enc[i]); d[i] = c - sent[i]; sent[i] = c; }
        odom_gyro_wheels(&s, now, d, 1000, 0, 0);
        if (s.pose.faults) { r.pos_max = 1e9; return r; }
        double e = hypot(s.pose.x_mm - x, s.pose.y_mm - y), ey = fabs(s.pose.yaw_rad - yaw) * 180 / PI;
        if (e > r.pos_max) r.pos_max = e;
        if (ey > r.yaw_max) r.yaw_max = ey;
        r.pos_end = e; r.yaw_end = ey;
    }
    return r;
}

int main(void) {
    Result fast = run(1, 1), slow = run(20, 1);
    printf("{\"read_1khz\":{\"pos_max_mm\":%.2f,\"pos_end_mm\":%.2f,\"yaw_max_deg\":%.3f,\"yaw_end_deg\":%.3f},"
           "\"read_50hz\":{\"pos_max_mm\":%.2f,\"pos_end_mm\":%.2f,\"yaw_max_deg\":%.3f,\"yaw_end_deg\":%.3f}}\n",
           fast.pos_max, fast.pos_end, fast.yaw_max, fast.yaw_end,
           slow.pos_max, slow.pos_end, slow.yaw_max, slow.yaw_end);
    if (fast.pos_max >= 1e9 || slow.pos_max >= 1e9) return 3; /* any estimator fault fails */
    /* 16m path: 1kHz reads must stay within 5mm/0.1deg and beat 50Hz clearly. */
    if (fast.pos_max > 5.0 || fast.yaw_max > 0.1) return 1;
    if (fast.pos_max * 3 > slow.pos_max) return 2;
    return 0;
}
