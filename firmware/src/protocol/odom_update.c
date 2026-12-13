#include "platform/odom_update.h"
#include <string.h>

/* 5 x 7 bytes: shared UPD1 packet followed by the low 24 bits of CRC32.
 * Reject stale/partial groups. OD2 telemetry requests may interleave. */
void odom_wrap(uint8_t data[35])
{
    uint32_t crc = update_crc(data,32);
    memcpy(data+32,&crc,3);
}

bool odom_fragment(odom_packet_t *p, const uint8_t frame[8], uint64_t now)
{
    unsigned part = (unsigned)frame[0] - 0xe0U;
    if (part >= 5) return false;
    if (!part) {
        p->started = now;
        p->next = 0;
    }
    if (part != p->next || now - p->started > 30000) {
        p->next = 0;
        return false;
    }
    memcpy(p->data+7*part,frame+1,7);
    if (++p->next != 5) return false;
    p->next = 0;
    uint32_t crc = update_crc(p->data,32);
    return !memcmp(&crc,p->data+32,3);
}
