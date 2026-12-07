#pragma once
#include <stdbool.h>
#include <stdint.h>

/* RC bench CAN health (2026-11-16, ID3 central-bus bus-off at speed).
 *
 * Bus-off policy: the drive output is stopped and latched by the caller
 * (JOG_BUS, explicit re-arm needed), but the controller itself is allowed to
 * rejoin the bus after BUSOFF_HOLD_MS so the node keeps reporting instead of
 * going silent until a power cycle. Recovery never restarts motion. */
enum { CAN_HEALTH_BUSOFF_HOLD_MS = 100U, CAN_HEALTH_ID_BASE = 0x2E0U };

typedef struct {
    uint8_t busoff_count;  /* saturating, since boot */
    uint8_t tec_max;       /* highest transmit error count seen since boot */
    bool busoff_latched;
    uint32_t busoff_at;
} can_health_t;

typedef enum { CAN_HEALTH_OK, CAN_HEALTH_BUSOFF_NEW, CAN_HEALTH_BUSOFF_WAIT, CAN_HEALTH_RECOVER } can_health_action_t;

static inline can_health_action_t can_health_step(can_health_t *h, uint32_t ecr, bool busoff, uint32_t now)
{
    const uint8_t tec = (uint8_t)(ecr & 0xFFU);
    if (tec > h->tec_max) h->tec_max = tec;
    if (busoff) h->tec_max = 255U;
    if (!busoff) {
        h->busoff_latched = false;
        return CAN_HEALTH_OK;
    }
    if (!h->busoff_latched) {
        h->busoff_latched = true;
        h->busoff_at = now;
        if (h->busoff_count < 255U) ++h->busoff_count;
        return CAN_HEALTH_BUSOFF_NEW;
    }
    return (uint32_t)(now - h->busoff_at) >= CAN_HEALTH_BUSOFF_HOLD_MS ? CAN_HEALTH_RECOVER : CAN_HEALTH_BUSOFF_WAIT;
}

/* 8-byte frame 0x2E0+id, sent with DIAG (10Hz) while streaming:
 * [0] central TEC [1] central REC [2] C620 TEC [3] C620 REC
 * [4] central bus-off count [5] C620 bus-off count [6] central TEC max [7] flags
 * flags: b0/b1/b2 central BO/EP/EW, b3/b4/b5 C620 BO/EP/EW, b6 C620 TEC max>=128. */
static inline void can_health_encode(const can_health_t h[2], uint32_t ecr_central, uint32_t psr_central,
                                     uint32_t ecr_c620, uint32_t psr_c620, uint8_t out[8])
{
    out[0] = (uint8_t)(ecr_central & 0xFFU);
    out[1] = (uint8_t)((ecr_central >> 8) & 0x7FU);
    out[2] = (uint8_t)(ecr_c620 & 0xFFU);
    out[3] = (uint8_t)((ecr_c620 >> 8) & 0x7FU);
    out[4] = h[0].busoff_count;
    out[5] = h[1].busoff_count;
    out[6] = h[0].tec_max;
    out[7] = (uint8_t)(((psr_central >> 7) & 1U) | (((psr_central >> 5) & 1U) << 1) | (((psr_central >> 6) & 1U) << 2) |
                       (((psr_c620 >> 7) & 1U) << 3) | (((psr_c620 >> 5) & 1U) << 4) | (((psr_c620 >> 6) & 1U) << 5) |
                       ((h[1].tec_max >= 128U ? 1U : 0U) << 6));
}
