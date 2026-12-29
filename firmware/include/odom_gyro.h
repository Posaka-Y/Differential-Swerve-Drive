#ifndef ODOM_GYRO_H
#define ODOM_GYRO_H
#include "odometry.h"
/* Causal zero-order-held gyro yaw, wheel translation, no wheel scale fit.
 * Cold start waits for stationary bias. Loss of gyro latches invalid until
 * explicit reinitialization/reboot; never silently changes estimator source. */
typedef struct {
    Odometry pose;
    uint64_t integrated_us,last_gyro_us;
    float rate,pending_angle;
    unsigned ready;
    uint32_t stale_us;
} OdomGyro;
enum { ODOM_GYRO_GAP=8, ODOM_GYRO_INPUT=16 };
void odom_gyro_init(OdomGyro *s);
/* Explicitly restart timing after a gap only. Caller must reconcile lost motion. */
void odom_gyro_reset_gap(OdomGyro *s);
void odom_gyro_sample(OdomGyro *s,uint64_t now,float corrected_rate,unsigned bias_valid);
void odom_gyro_wheels(OdomGyro *s,uint64_t now,const int32_t delta[3],uint32_t dt_us,uint32_t wheel_faults,unsigned stationary);
uint32_t odom_gyro_selftest(void);
#endif
