#pragma once
#include "protocol/drive_update.h"

#define ODOM_UID ((const uint8_t *)0x1fff7a10U)
typedef struct {
    uint64_t started;
    uint8_t next;
    uint8_t data[35];
} odom_packet_t;

bool odom_fragment(odom_packet_t *packet, const uint8_t frame[8], uint64_t now_us);
void odom_wrap(uint8_t data[35]);
_Noreturn void odom_reset(void);
_Noreturn void odom_jump(void);
bool odom_flash_valid(void);
bool odom_flash_install(const uint8_t *image, uint32_t size, uint32_t crc);
bool odom_flash_supported(void);
