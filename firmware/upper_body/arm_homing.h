#ifndef ARM_HOMING_H
#define ARM_HOMING_H

#include <stdbool.h>
#include <stdint.h>

enum HomeAxis { HOME_THETA, HOME_Z, HOME_R, HOME_AXES };
enum HomePhase { HOME_IDLE, HOME_SEARCH, HOME_CONFIRM, HOME_BACKOFF,
                 HOME_LATCH, HOME_FINAL_BACKOFF, HOME_SETTLE, HOME_DONE, HOME_FAULT };

/* One tracker per motor. Reset all trackers and invalidate home on a drive
 * reset, bad frame, timing discontinuity or interruption of its feedback. */
typedef struct {
    bool initialized;
    uint32_t stamp_us;
    uint16_t raw;
    int64_t rotor_counts;
    float joint, joint_speed, output_rpm, rotor_rpm, shaft_rad;
} HomeEncoder;

/* Call only on a new 8-byte classic data frame routed by its configured CAN ID.
 * sign maps positive shaft rotation to positive URDF joint coordinates.
 * For DM supply the configured PMAX, VMAX and low nibble of the motor ID. */
bool home_feedback(HomeEncoder *e, enum HomeAxis axis, int sign, uint8_t motor_id,
                   float pmax, float vmax, const uint8_t data[8], uint32_t now_us);

/* Units follow the URDF (theta radians, Z and R metres; positive R retracts).
 * order and home switch are Z/J504, R/J505, theta/J501. Set edge_coordinate
 * from switch measurements in the planner frame before hardware use. */
typedef struct {
    float edge_coordinate, seek_speed, latch_speed, acceleration;
    float backoff, max_search, phase_timeout;
} HomeSettings;

typedef struct {
    enum HomePhase phase;
    unsigned index;
    HomeSettings cfg[HOME_AXES];
    float offset[HOME_AXES], reference, first_edge, latch_edge;
    float command, elapsed, stable;
    bool second_touch, leaving_opposite;
} ArmHoming;

/* Begin only on a new authorized home request. On abort discard coordinates.
 * Contacts are normalized mechanically pressed bits J501..J506, sampled raw.
 * permit includes motion authorization, collision clearance for the next move,
 * and healthy drives (including support of the vertical load). */
bool arm_home_begin(ArmHoming *h, const HomeSettings settings[HOME_AXES]);
void arm_home_abort(ArmHoming *h);
enum HomeAxis arm_home_axis(const ArmHoming *h);
void arm_home_step(ArmHoming *h, const HomeEncoder enc[HOME_AXES], uint8_t contacts,
                   bool permit, float dt, uint32_t now_us);
bool arm_home_position(const ArmHoming *h, enum HomeAxis axis,
                       const HomeEncoder *e, uint32_t now_us, float *position);
/* Post-home jog envelope. low/high are measured soft limits in planner units,
 * inside both electrical trip points. Return false with a zero demand on
 * invalid input. Supply the last issued velocity and this tick's request. */
bool arm_home_limit_velocity(const ArmHoming *h, enum HomeAxis axis,
                             const HomeEncoder *encoder, uint32_t now_us, uint8_t contacts,
                             float low, float high, float previous, float request,
                             float dt, float *command);
/* Empty Z commissioning envelope, metres, positive up. Requires a calibrated
 * session and independent vertical support. Both positions are measured edges. */
bool arm_z_ramp_velocity(const ArmHoming *home, const HomeEncoder *encoder,
                         uint32_t now_us, uint8_t contacts, float lower_edge, float upper_edge,
                         float previous, float request, float dt, float *command);
#endif
