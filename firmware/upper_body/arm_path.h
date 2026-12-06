#ifndef UPPER_BODY_ARM_PATH_H
#define UPPER_BODY_ARM_PATH_H

#include <stdbool.h>

/* theta [rad], lift [m], R slide [m], gripper opening [m], in URDF joint signs. */
typedef struct { float theta, z, r, gripper; } ArmPose;
typedef struct { unsigned count; ArmPose waypoint[4]; } ArmPath;

/* Target is the gripper-link origin in base_link metres. Opening is held fixed.
 * A successful path starts at start and uses straight joint-space segments.
 * On rejection count is zero. The caller supplies a homed, fresh state. */
bool arm_plan_tip(ArmPose start, const float target[3], ArmPath *out);
/* Conservative nearby AABBs in base_link metres. Excess count rejects the
 * entire request. The caller holds the base still and supplies a fresh map. */
#define ARM_OBSTACLE_MAX 8u
typedef struct { float low[3], high[3]; } ArmObstacle;
bool arm_plan_tip_near(ArmPose start, const float target[3], const ArmObstacle *near,
                       unsigned count, ArmPath *out);
bool arm_segment_clear_near(ArmPose start, ArmPose end, const ArmObstacle *near,
                            unsigned count);
bool arm_segment_clear(ArmPose start, ArmPose end);
/* Duration for a straight segment with zero speed at each waypoint.
 * Supply positive axis limits [rad/s, m/s, m/s] and [rad/s², m/s², m/s²].
 * Negative duration indicates invalid input. Gripper opening is held fixed. */
float arm_segment_duration(ArmPose start, ArmPose end,
                           const float speed[3], const float accel[3]);
/* Sample a segment of the accepted path with its computed duration [s]. */
bool arm_segment_sample(ArmPose start, ArmPose end, float duration,
                        float elapsed, ArmPose *sample);
#endif
