#pragma once
#include <stdbool.h>
#include <stdint.h>

/* PA8 / TIM1_CH1. One 10 ms counter pass per request, PWM2 stays low at CNT=0. */
bool servo_prepare(void);
bool servo_pulse(unsigned us);
bool servo_busy(void);
bool servo_level(void);
unsigned servo_count_us(void);
void servo_release(void);
