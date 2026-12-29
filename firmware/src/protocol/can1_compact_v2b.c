#include "protocol/can1_compact_v2b.h"
#include <string.h>

/* All members occupy exactly eight bytes without padding on both MCU and host. */
_Static_assert(__BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__ && sizeof(can1_payload_t) == 8,
               "Compact v2b wire ABI");

int16_t can1_sat16(int32_t v)
{
    return v > INT16_MAX ? INT16_MAX : v <= INT16_MIN ? INT16_MIN + 1 : (int16_t)v;
}

static bool known(uint16_t id)
{
    return (id >= CAN1_ODOM_XY && id <= CAN1_IMU_COMPACT) ||
           id == CAN1_ODOM_TX_DIAG || id == CAN1_ODOM_TX_FAULT ||
           id == CAN1_UPPER_GOAL || id == CAN1_UPPER_STATE;
}

bool can1_encode(uint16_t id, const can1_payload_t *p, uint8_t data[8])
{
    if (!known(id) || !p || !data) return false;
    memcpy(data, p, 8);
    return true;
}

bool can1_decode(uint16_t id, const uint8_t *data, uint8_t dlc, can1_payload_t *p)
{
    if (!known(id) || !p || !data || dlc != 8) return false;
    memcpy(p, data, 8);
    return true;
}
