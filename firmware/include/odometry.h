#ifndef ODOMETRY_H
#define ODOMETRY_H
#include <stdint.h>
/* Body +X forward, +Y left, yaw CCW. Counts ordered J4,J5,J6. */
typedef struct {
    float x_mm,y_mm,yaw_rad,vx_mm_s,vy_mm_s,yaw_rate;
    uint32_t faults;
    int64_t counts[3];
} Odometry;
enum { ODOM_JUMP=1, ODOM_TIMING=2, ODOM_RANGE=4 };
void odom_init(Odometry *s);
int odom_step(Odometry *s,const int32_t delta[3],uint32_t dt_us);
uint32_t odom_selftest(void);
#endif
