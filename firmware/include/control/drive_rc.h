#pragma once
#include "control/drive_closed.h"
/* CAN v2 receiver shared by hardware and host fault-injection tests. */
typedef struct {
    uint64_t node_boot, central_boot, epoch;
    uint32_t request, staged_sequence, applied_sequence, committed_at, prepared_at, staged_at;
    bool prepared, permitted, pending, committed;
    uint8_t reason;
    uint8_t staged[48], active[48];
} drive_rc_t;
void drive_rc_init(drive_rc_t *s, uint64_t node_boot);
/* cos(steer error) in [0,1], 0 beyond 90deg; wrap-safe. Scales the unit's own wheel. */
float drive_rc_alignment_scale(float error_deg);
/* RC bench controller profile applied on every PREPARE (shared with host tests). */
void drive_rc_configure(drive_closed_t *control);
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
