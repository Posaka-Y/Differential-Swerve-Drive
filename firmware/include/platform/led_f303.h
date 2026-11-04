#ifndef PLATFORM_LED_F303_H
#define PLATFORM_LED_F303_H
#include <stdint.h>
void led_hw_init(void);
uint32_t led_hw_now(void);
uint32_t led_hw_entropy(void);
int led_hw_receive(uint16_t *id, uint8_t data[8]);
int led_hw_send(uint16_t id, const uint8_t data[8]);
void led_hw_frame(const uint8_t rgb[64][3]);
int led_hw_busy(void);
uint32_t led_hw_errors(void);
extern volatile uint32_t led_diagnostic[32];
#endif
