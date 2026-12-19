#include "protocol/upd1.h"
#include "sensor_codec.h"
#include <string.h>

bool upd1_boot(const uint8_t p[32], const uint8_t uid[12])
{
    static const uint8_t zero[4];
    return !memcmp(p,"BOOT",4) && !memcmp(p+28,"UPD1",4) &&
           memcmp(p+4,zero,4) && !memcmp(p+8,zero,4) &&
           !memcmp(p+12,uid,12) && !memcmp(p+24,zero,4);
}

void upd1_wrap(uint8_t p[35])
{
    const uint32_t crc=sensor_crc(p,32);
    for (unsigned i=0;i<3;i++) p[32+i]=(uint8_t)(crc>>(8*i));
}

bool upd1_fragment(upd1_rx_t *rx, const uint8_t f[8], uint64_t now)
{
    unsigned part=f[0]-0xe0u;
    if (!part) {
        rx->next=0;
        rx->started_us=now;
    }
    if (part>=5 || part!=rx->next || now-rx->started_us>30000) {
        rx->next=0;
        return false;
    }
    memcpy(rx->bytes+part*7,f+1,7);
    if (++rx->next!=5) return false;
    rx->next=0;
    const uint32_t crc=sensor_crc(rx->bytes,32);
    for (unsigned i=0;i<3;i++)
        if (rx->bytes[32+i]!=(uint8_t)(crc>>(8*i))) return false;
    return true;
}
