#pragma once
#include <stdbool.h>
#include <stdint.h>

/* Temporary output-shaft test. 2 / 0x12 only. No arbitrary frames. */
enum z_feedback_fault {
    Z_FEEDBACK_OK, Z_TX_BUSY, Z_TX_FAILED, Z_RX_TIMEOUT, Z_RX_FRAME,
    Z_RX_PAYLOAD, Z_RX_INTERLOCK, Z_DRIVE_STATUS, Z_ENCODER_REJECTED
};
typedef struct {
    uint32_t kind, detail, esr;
    uint8_t data[8];
} z_feedback_diagnostic_t;

typedef struct {
    float pmax,vmax,tmax;
    uint32_t mode,timeout;
    uint32_t faults, replies, disabled, halt_attempts;
    z_feedback_diagnostic_t feedback;
} z_bus_t;

/* Drain J301 fragments during a blocking J401 exchange. The main loop
 * still validates and acts on the completed packet, including expiry. */
void z_poll_uplink(void);
bool z_read_profile(z_bus_t *bus);
bool z_read_mapping(z_bus_t *bus,uint32_t values[5]);
bool z_set_trial_timeout(z_bus_t *bus);
bool z_poll_disabled(z_bus_t *bus,uint8_t feedback[8]);
bool z_enable(z_bus_t *bus,uint8_t feedback[8]);
bool z_sample(z_bus_t *bus,uint16_t position,bool damped,uint8_t feedback[8]);
/* Upward only, at most 200 mN m. Exposed to host tests for wire verification. */
static inline unsigned z_torque_code(unsigned milli_nm)
{
    /* TMAX=10 Nm, round the negative request towards zero. */
    return ((10000U-milli_nm)*4095U+19999U)/20000U;
}
bool z_upward_torque(z_bus_t *bus,uint16_t position,unsigned milli_nm,uint8_t feedback[8]);
bool z_lift_torque(z_bus_t *bus,uint16_t position,unsigned milli_nm,uint8_t feedback[8]);
bool z_halt(z_bus_t *bus,uint8_t feedback[8]);
bool z_input_ok(void);
