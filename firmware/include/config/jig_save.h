#pragma once
#include <stdbool.h>
#include <stdint.h>

/* One save attempt per MCU boot; policy shared by target and host tests. */
typedef struct {
    bool armed, consumed, motion_locked;
    uint32_t armed_at;
    uint16_t candidate;
} jig_save_t;
void jig_save_cancel(jig_save_t *save);
uint8_t jig_save_arm(jig_save_t *save, uint32_t now, bool permitted, uint16_t candidate);
/* 0 authorizes exactly one Flash write; caller consumes before touching Flash. */
uint8_t jig_save_commit(jig_save_t *save, uint32_t now, bool permitted, uint16_t candidate);
