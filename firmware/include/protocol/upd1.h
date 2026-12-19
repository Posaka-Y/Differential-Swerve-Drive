#pragma once
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Existing resident loaders. DATA and DONE are never interpreted as drive commands. */
enum {
    UPD1_DRIVE_HELLO = 0x400, UPD1_DRIVE_REQUEST = 0x410, UPD1_DRIVE_REPLY = 0x5d0,
    UPD1_ODOM_REQUEST = 0x6b4, UPD1_ODOM_REPLY = 0x6d4, UPD1_ODOM_IDENT = 0x6c4,
    UPD1_ODOM_BOOT = 0x6f4, UPD1_ODOM_CONFIG = 8
};

typedef struct {
    uint64_t started_us;
    uint8_t next, bytes[35];
} upd1_rx_t;

bool upd1_boot(const uint8_t packet[32], const uint8_t uid[12]);
void upd1_wrap(uint8_t bytes[35]);
bool upd1_fragment(upd1_rx_t *rx, const uint8_t frame[8], uint64_t now_us);

#ifdef __cplusplus
}
#endif
