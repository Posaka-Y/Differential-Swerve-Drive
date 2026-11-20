#pragma once

namespace dsd {
namespace central {

struct SteerTrajectoryConfig {
    float max_rate_deg_per_s;
    float max_accel_deg_per_s2;
    float max_decel_deg_per_s2;
    float max_jerk_deg_per_s3;
    float terminal_snap_max_error_deg;
    /* Small-error linear tracking (critically damped, destination-rate FF).
     * 0 = disabled: the time-optimal bang-bang law only (original behavior).
     * The bang-bang law alone limit-cycles at ~accel/jerk around a slowly
     * moving destination (2026-11-20 ground heading hold: 3.5 Hz, +-1.3deg). */
    float tracking_omega_rad_s;
};

struct SteerTrajectoryState {
    float position_unwrapped_deg;
    float rate_deg_per_s;
    float accel_deg_per_s2;
    bool initialized;
    /* Destination-rate estimate for linear tracking (low-passed, reset on reset). */
    float previous_destination_deg;
    float destination_rate_deg_per_s;
    bool has_previous_destination;
};

SteerTrajectoryConfig default_steer_trajectory_config();

void reset_steer_trajectory(SteerTrajectoryState *state,
                            float position_unwrapped_deg);

/* Exact distance required to stop from a positive speed while acceleration
 * slews toward -max_decel at max_jerk, then remains at max deceleration. */
float jerk_limited_stop_distance_deg(float speed_deg_per_s,
                                     float accel_deg_per_s2,
                                     float max_decel_deg_per_s2,
                                     float max_jerk_deg_per_s3);

/* Advances an unwrapped steering target by one central-control time step.
 * Returns false for invalid arguments and leaves an initialized state held
 * at its current position with zero rate/acceleration. */
bool advance_steer_trajectory(const SteerTrajectoryConfig &config,
                              float destination_unwrapped_deg,
                              float dt_s,
                              SteerTrajectoryState *state);

bool steer_trajectory_complete(const SteerTrajectoryState &state,
                               float destination_unwrapped_deg);

}  // namespace central
}  // namespace dsd
