#pragma once
#include <stdbool.h>
#include <stdint.h>

#if defined(LED_CAN_MAINTENANCE)
enum { UPDATE_BASE = 0x08002000U, UPDATE_CAPACITY = 8192,
       UPDATE_CODE = 0x210, UPDATE_META = 0x0800f800U };
#define UPDATE_STACK 0x20003000U
#define UPDATE_MARKER "DSD-F303-LED--V1"
#define UPDATE_COMMIT "DSDLED01"
#elif defined(ODOM_CAN_MAINTENANCE) || defined(UPPER_CAN_MAINTENANCE)
enum { UPDATE_BASE = 0x08010000U, UPDATE_CAPACITY = 65536,
       UPDATE_CODE = 0x210, UPDATE_META = 0x0800c000U };
#define UPDATE_STACK 0x20020000U
#if defined(UPPER_CAN_MAINTENANCE)
#define UPDATE_MARKER "DSD-F405-UPPR-V1"
#define UPDATE_COMMIT "DSDUPR01"
#else
#define UPDATE_MARKER "DSD-F405-ODOM-V1"
#define UPDATE_COMMIT "DSDODM01"
#endif
#else
#define UPDATE_STACK 0x20018000U
enum {
    UPDATE_BASE = 0x08040000U,
    UPDATE_CAPACITY = 65536,
    UPDATE_CODE = 0x210,
    UPDATE_META = 0x0807e000U,
};
#define UPDATE_MARKER "DSD-G474RE-RC-V1"
#define UPDATE_COMMIT "DSDAPP01"
#endif

typedef struct {
    uint32_t session, size, crc, received;
    bool done;
    _Alignas(8) uint8_t image[UPDATE_CAPACITY];
} drive_update_t;

typedef bool (*update_install_fn)(const uint8_t *, uint32_t, uint32_t);

uint32_t update_crc(const uint8_t *image, uint32_t size);
bool update_valid_image(const uint8_t *image, uint32_t size);
bool update_boot_request(const uint8_t request[32], const uint8_t uid[12]);

typedef enum { UPDATE_IGNORE, UPDATE_REPLY, UPDATE_RUN } update_action_t;
update_action_t update_request(drive_update_t *state, const uint8_t request[32],
                               const uint8_t uid[12], bool hardware_ok,
                               update_install_fn install, uint8_t reply[32]);
