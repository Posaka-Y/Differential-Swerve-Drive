#include "odom_gyro.h"
#include <math.h>
#include <stdlib.h>

OdomGyro *dsd_f405_create(void)
{
    OdomGyro *state = malloc(sizeof(*state));
    if (state) odom_gyro_init(state);
    return state;
}

void dsd_f405_destroy(OdomGyro *state)
{
    free(state);
}

uint32_t dsd_f405_update(OdomGyro *state, uint64_t now, float rate, unsigned sample,
                         unsigned stationary, float *yaw)
{
    const int32_t wheel_delta[3] = {0};
    uint64_t tick = state->integrated_us;
    while (state->ready && !state->pose.faults && tick < now) {
        tick += 1000;
        odom_gyro_wheels(state, tick, wheel_delta, 1000, 0, stationary);
    }
    if (sample) odom_gyro_sample(state, now, rate, 1);
    *yaw = state->pose.yaw_rad;
    return state->pose.faults;
}

/* Same planar speed used by the grounded profile, in metres per second. */
float dsd_trial_speed_mps(const OdomGyro *state)
{
    return hypotf(state->pose.vx_mm_s, state->pose.vy_mm_s) * 0.001f;
}

/* Feed one synthetic encoder tick to the production 3-DOF fusion core. */
uint32_t dsd_trial_pose(OdomGyro *state, uint64_t now, const int32_t delta[3],
                        unsigned sample, float rate, unsigned stationary, float pose[3])
{
    if (sample) odom_gyro_sample(state, now, rate, 1);
    odom_gyro_wheels(state, now, delta, 1000, 0, stationary);
    pose[0] = state->pose.x_mm;
    pose[1] = state->pose.y_mm;
    pose[2] = state->pose.yaw_rad;
    return state->pose.faults;
}

/* Counter-only control for comparing wheel-derived yaw with the gyro replay. */
uint32_t dsd_trial_wheel_pose(OdomGyro *state, const int32_t delta[3], float pose[3])
{
    odom_step(&state->pose, delta, 1000);
    pose[0] = state->pose.x_mm;
    pose[1] = state->pose.y_mm;
    pose[2] = state->pose.yaw_rad;
    return state->pose.faults;
}

/* Simulation comparison: supplied causal yaw increment with native wheel kinematics. */
uint32_t dsd_trial_increment_pose(OdomGyro *state, const int32_t delta[3], float angle, float pose[3])
{
    odom_step_yaw(&state->pose, delta, 1000, angle);
    pose[0] = state->pose.x_mm;
    pose[1] = state->pose.y_mm;
    pose[2] = state->pose.yaw_rad;
    return state->pose.faults;
}
