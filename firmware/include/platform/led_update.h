#pragma once
#include "platform/odom_update.h" /* shared Classic CAN packet codec */
#define LED_UID ((const uint8_t *)0x1ffff7acU)
_Noreturn void led_reset(void);
_Noreturn void led_jump(void);
bool led_flash_valid(void);
bool led_flash_install(const uint8_t *image, uint32_t size, uint32_t crc);
bool led_flash_supported(void);
