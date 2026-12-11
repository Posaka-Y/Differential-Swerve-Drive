#pragma once
#include "control/drive_closed.h"
/* Runtime tuning overrides (RAM only, cleared on reset). A PARAM frame shares
 * the PREPARE identifier 0x410+id and is told apart by the flags word at
 * byte 28 = DRIVE_RC_PARAM_MAGIC; pre-PARAM images reject such a PREPARE.
 * Writes are accepted only with no session and no output, and take effect at
 * the next PREPARE. See docs/communication/CANABLE_RC_V2_BENCH.md. */
enum { DRIVE_RC_PARAM_COUNT = 27 }; /* ids 1..26, 0 = query */
#define DRIVE_RC_PARAM_MAGIC 0x314D5250u     /* "PRM1" */
#define DRIVE_RC_PARAM_ACK_MAGIC 0x31415250u /* "PRA1" */
#define DRIVE_RC_PARAM_ACK_ID 0x440u         /* + unit id, 32 bytes */
#define DRIVE_RC_PARAM_CLEAR 0xFFFFu
enum {
    DRIVE_RC_PARAM_OK = 0, DRIVE_RC_PARAM_UNKNOWN = 1, DRIVE_RC_PARAM_RANGE = 2,
    DRIVE_RC_PARAM_BUSY = 3, DRIVE_RC_PARAM_BAD_FRAME = 4,
};
enum {
    DRIVE_RC_P_ANGLE_KP = 1, DRIVE_RC_P_MOVING_ANGLE_KP, DRIVE_RC_P_STEER_RATE_KP,
    DRIVE_RC_P_STEER_RATE_KI, DRIVE_RC_P_STEER_ACCEL_FF, DRIVE_RC_P_STEER_BRAKE_FF,
    DRIVE_RC_P_STEER_BRAKE_KP_MULT, DRIVE_RC_P_STEER_FAST_RATE_KP_MULT,
    DRIVE_RC_P_STEER_BACKCALC_GAIN, DRIVE_RC_P_STEER_FRICTION_FF, DRIVE_RC_P_STEER_MAX_RPM,
    DRIVE_RC_P_STEER_ACCEL_RPM_S, DRIVE_RC_P_WHEEL_ACCEL_RPM_S, DRIVE_RC_P_DRIVE_INTEGRAL_LIMIT,
    DRIVE_RC_P_DRIVE_COULOMB_FF, DRIVE_RC_P_DRIVE_COULOMB_SOFTSIGN_RPM, DRIVE_RC_P_DRIVE_VISCOUS_FF,
    DRIVE_RC_P_DRIVE_ACCEL_FF, DRIVE_RC_P_DRIVE_ONSET_CLAMP, DRIVE_RC_P_DRIVE_STUCK_KI_MULT,
    DRIVE_RC_P_DRIVE_KP_LOW, DRIVE_RC_P_DRIVE_KP_HIGH, DRIVE_RC_P_DRIVE_KI_LOW,
    DRIVE_RC_P_DRIVE_KI_HIGH, DRIVE_RC_P_DRIVE_GAIN_BLEND_RPM, DRIVE_RC_P_DRIVE_BACKCALC_GAIN,
};
typedef struct {
    uint32_t set_mask;                 /* bit n = id n overridden */
    float value[DRIVE_RC_PARAM_COUNT];
} drive_rc_params_t;

/* CAN v2 receiver shared by hardware and host fault-injection tests. */
typedef struct {
    uint64_t node_boot, central_boot, epoch;
    uint32_t request, staged_sequence, applied_sequence, committed_at, prepared_at, staged_at;
    bool prepared, permitted, pending, committed;
    uint8_t reason;
    uint8_t staged[48], active[48];
    drive_rc_params_t params;          /* survives PREPARE and stop */
} drive_rc_t;
void drive_rc_init(drive_rc_t *s, uint64_t node_boot);
/* cos(steer error) in [0,1], 0 beyond 90deg; wrap-safe. Scales the unit's own wheel. */
float drive_rc_alignment_scale(float error_deg);
/* RC bench controller profile applied on every PREPARE (shared with host tests). */
void drive_rc_configure(drive_closed_t *control);
/* Same profile followed by the runtime overrides (NULL = none). */
void drive_rc_configure_params(drive_closed_t *control, const drive_rc_params_t *params);
/* Handle a PARAM frame. Returns false when data is an ordinary PREPARE;
 * otherwise fills ack (bytes 24..27 left 0 for the caller's build tag). */
bool drive_rc_param_frame(drive_rc_t *s, const drive_closed_t *control, const uint8_t data[32], uint8_t ack[32]);
/* FNV-1a over (id u16, value f32 bits) of every override, ascending id. */
uint32_t drive_rc_param_digest(const drive_rc_params_t *params);
bool drive_rc_param_range(uint16_t id, float *min, float *max);
void drive_rc_stop(drive_rc_t *s, drive_closed_t *control, uint8_t reason);
/* PREPARE=0x410+id, PERMISSION=0x430+id; 32 bytes. */
bool drive_rc_prepare(drive_rc_t *s, drive_closed_t *control, const uint8_t data[32], uint32_t now);
bool drive_rc_permission(drive_rc_t *s, const uint8_t data[32], uint32_t now, const drive_jog_inputs_t *inputs);
bool drive_rc_stage(drive_rc_t *s, const uint8_t data[48], uint32_t now);
bool drive_rc_commit(drive_rc_t *s, drive_closed_t *control, const uint8_t data[24], uint32_t now);
void drive_rc_step(drive_rc_t *s, drive_closed_t *control, uint32_t now, uint32_t period_ms,
                   const drive_jog_inputs_t *inputs, int16_t *motor1, int16_t *motor2);

/* Diagnostic subscription loss must never cancel a live command session. */
static inline bool drive_rc_streaming(const drive_rc_t *s, bool diagnostic_lease) {
    return diagnostic_lease || s->prepared || s->permitted;
}
