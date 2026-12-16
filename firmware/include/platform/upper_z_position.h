#pragma once
#include "platform/upper_f405.h"

/* Passive telemetry only. Latch a raw electrical edge, confirm it after the
 * existing debounce and retain its paired DM sample for this boot. */
typedef struct {
    uint32_t count, stamp, edge_stamp, edge_count;
    uint16_t position, edge_position;
    uint8_t contacts, pending, reference, edge_pin;
    uint16_t pending_position;
    uint32_t pending_stamp;
    bool fresh;
} upper_z_position_t;

static inline void upper_z_update(upper_z_position_t *z, const upper_slot_t *slot,
                                  uint32_t ms, unsigned raw, unsigned stable, bool fault)
{
    raw &= 12;
    stable &= 12;
    bool changed = raw != z->contacts;
    z->contacts = raw;
    if (fault || raw == 12 || stable == 12) {
        z->fresh = false;
        z->reference = z->pending = 0;
        return;
    }
    if (z->fresh && ms-z->stamp > 10) {
        z->fresh = false;
        z->reference = 0;
    }
    if (slot && slot->count != z->count) {
        const uint8_t *d = slot->data;
        unsigned position = ((unsigned)d[1]<<8) | d[2];
        bool valid = slot->id == 0x12 && slot->dlc == 8 && (d[0] == 2 || d[0] == 0x12)
            && ms-slot->ms <= 10 && position && position < 65535
            && !(d[1] == 0 && (d[2] == 0x33 || d[2] == 0x55 || d[2] == 0xaa));
        int delta = (int)position-z->position;
        /* 435 rpm at the output shaft, PMAX=12.5, plus rounding and 1 ms timing. */
        uint32_t elapsed = slot->ms-z->stamp;
        int bound = elapsed <= 10 ? 120 * (int)(elapsed + 1) + 2 : 0;
        if (!valid || slot->count != z->count+1 || slot->ms-z->stamp > 10 ||
            delta < -bound || delta > bound) {
            z->reference = z->pending = 0;
        }
        z->fresh = valid;
        z->count = slot->count;
        z->position = position;
        z->stamp = slot->ms;
    }
    if (changed) {
        z->pending = 0;
        if (raw && !stable && z->fresh) {
            z->pending = raw;
            z->pending_position = z->position;
            z->pending_stamp = z->stamp;
        }
    }
    if (z->pending && stable == z->pending && raw == stable) {
        z->edge_pin = stable;
        z->edge_position = z->pending_position;
        z->edge_stamp = z->pending_stamp;
        z->reference = z->fresh ? stable : 0;
        ++z->edge_count;
        z->pending = 0;
    }
}
