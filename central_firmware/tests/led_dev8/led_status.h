#ifndef LED_STATUS_H
#define LED_STATUS_H
#include <stdint.h>
#define LED_PIXELS 12U
#define LED_PROFILE_REVISION 2U
#define LED_LIMIT 64U
#define LED_REVERSE 0U
#define LED_TIMEOUT 500U
/* Theme (0x646): 0 normal, 1 Christmas. Drops back to normal without a refresh. */
#define LED_THEME_TIMEOUT 1000U
typedef struct {
    uint32_t nonce, challenge, challenge_at, last_state, event_at, boot_at;
    uint16_t session, sequence, event_sequence, flags;
    uint8_t pending, bound, fresh, timed_out, estop, battery, detail;
    uint8_t event, active, rejects;
    uint8_t theme;
    uint16_t theme_sequence;
    uint32_t theme_at;
} LedStatus;
void led_init(LedStatus *s, uint32_t now);
void led_tick(LedStatus *s, uint32_t now);
/* Returns 1 for accepted data, 2 for challenge reply, 3 for bound, 0 rejected. */
int led_receive(LedStatus *s, uint32_t now, uint32_t entropy, uint16_t id,
                const uint8_t data[8]);
void led_status_bytes(const LedStatus *s, uint8_t data[8]);
void led_pixel(const LedStatus *s, uint32_t now, unsigned pixel, uint8_t rgb[3]);
#endif
