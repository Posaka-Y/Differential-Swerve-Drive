/* Shared single-axis servo core for the upper-body Z (DM3519, mNm) and R (C610, mA) drives.
 *
 * The same source is compiled into the F405 drives and into the Isaac Sim bench
 * (simulation/isaac_sim/upper_servo_night.py) so a gain found in simulation is the
 * gain that runs on the MCU.
 *
 * Modes 1 (effort), 2 (velocity), 3 (position, P on the error), and 4 (trapezoidal profile).
 * Modes 2 and 3 reproduce the 2026-12-16 drives upper_z_drive_f405 d7b26c80 /
 * upper_r_drive_f405 1b92d742 when coulomb == 0, deadband_mm == 0 and limit_clamp == 0,
 * and the deployed unified upper_rzs_drive_f405 5c09dce8 with its deadband, step Coulomb
 * (coulomb_min_mm_s = 2, band ~0) and limit clamp.
 * Mode 4 adds an MCU-side trapezoidal profile with velocity and acceleration feed-forward.
 * Any closed-loop mode adds a Coulomb-friction compensation term that follows the sign of
 * the velocity reference when coulomb > 0.
 *
 * Units: positions mm, velocities mm/s, outputs in the drive's native unit
 * (Z: mNm upward positive, R: mA extend positive). Limit bits: 1 = min end, 2 = max end.
 * Status: integrated into upper_rzs_drive_f405 and Isaac Sim bench (host-verified).
 */
#ifndef UPPER_AXIS_SERVO_H
#define UPPER_AXIS_SERVO_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum {
    AXIS_SERVO_EFFORT = 1,
    AXIS_SERVO_VEL = 2,
    AXIS_SERVO_POS = 3,
    AXIS_SERVO_PROFILE = 4,
};

enum {
    AXIS_SERVO_FLAG_OUT_SAT     = 1U << 0,
    AXIS_SERVO_FLAG_SLEW_LIM    = 1U << 1,
    AXIS_SERVO_FLAG_HOLD        = 1U << 2,
    AXIS_SERVO_FLAG_LIMIT_CLAMP = 1U << 3,
};

typedef struct {
    float dt_s;
    float out_max;        /* |output| limit */
    float slew_per_s;     /* output slew limit */
    float ff_const;       /* constant feed-forward (Z gravity), output units */
    float kp_pos;         /* (mm/s)/mm */
    float kp_vel;         /* output per (mm/s) */
    float ki_vel;         /* output per mm */
    float vmax_mm_s;
    float accel_mm_s2;    /* profile acceleration, mode 4 only */
    float coulomb;        /* friction compensation, output units */
    float coulomb_band_mm_s; /* velocity reference at which compensation is full */
    float ka;             /* output per (mm/s^2) of profile acceleration, mode 4 only */
    float coulomb_min_mm_s;  /* no compensation while |v_ref| <= this */
    float deadband_mm;    /* position modes: hold when |err| < deadband_mm and |vel| < deadband_vel */
    float deadband_vel_mm_s;
    float deadband_decay; /* integral multiplier per period while holding */
    float limit_hold;     /* limit_clamp: output ceiling at the max end (Z gravity hold), floor 0 at min */
    int32_t limit_clamp;  /* 1: clamp the final output and reset the integral at an active end */
    float min_mm, max_mm; /* soft range; targets are clamped to it */
} axis_servo_params;

typedef struct {
    float integral;
    float cmd;
    float ref_mm;
    float ref_vel;
    float ref_acc;
    float v_ref;          /* last velocity reference, for logging */
    uint32_t flags;       /* AXIS_SERVO_FLAG_* status bits from last step */
} axis_servo_state;

void axis_servo_reset(axis_servo_state *s, float pos_mm);

/* One control period. Returns the slew-limited command in output units. */
float axis_servo_step(const axis_servo_params *p, axis_servo_state *s, int32_t mode,
                      float target, float pos_mm, float vel_mm_s, uint32_t limit_bits);

/* Explicit research alternatives. The standard entry point retains legacy behavior. */
typedef enum {
    AXIS_AW_DEFAULT, AXIS_AW_CONDITIONAL, AXIS_AW_TRACK, AXIS_AW_CONDITIONING,
    AXIS_AW_TRACK_AMPLITUDE
} axis_servo_aw;

float axis_servo_step_aw(const axis_servo_params *p, axis_servo_state *s, int32_t mode,
                      float target, float pos_mm, float vel_mm_s, uint32_t limit_bits, axis_servo_aw aw);

#ifdef __cplusplus
}
#endif

#endif
