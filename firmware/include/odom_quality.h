#ifndef ODOM_QUALITY_H
#define ODOM_QUALITY_H
#include <stdint.h>
typedef struct {
    uint64_t last_us, window_us, stationary_us;
    int64_t stationary_origin[3];
    float gyro_previous, gyro_integral, wheel_yaw_start;
    float bias, residual, bias_mean, bias_m2;
    uint32_t stationary_samples, bad_windows, bias_windows;
    unsigned initialized, bias_valid, residual_valid, inconsistent, stationary_valid;
} OdomQuality;
void odom_quality_init(OdomQuality *s);
void odom_quality_step(OdomQuality *s, uint64_t now, float wheel_yaw,
                       const int64_t counts[3], float gyro_yaw,
                       float accel_norm_sq, uint32_t pose_faults);
uint32_t odom_quality_selftest(void);
/* Recheck cumulative wheel motion at encoder rate, not only IMU polling. */
unsigned odom_quality_stationary(OdomQuality *s,const int64_t counts[3]);
#endif
