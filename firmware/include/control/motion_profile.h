#pragma once
#include <stdint.h>
typedef struct { float position, velocity, acceleration; } motion_sample_t;
/* Rest-to-rest quintic; caller units carry through to derivatives /s and /s^2. */
float motion_profile_duration(float distance, float max_velocity, float max_acceleration);
motion_sample_t motion_profile_sample(float start,float delta,float duration,float elapsed);
uint32_t motion_profile_selftest(void);
