#pragma once
#include <stdint.h>
typedef struct {
    uint64_t boot;
    uint32_t sequence,time_us;
    int32_t steer_ref,steer_rate_ff,steer_accel_ff,wheel_ref,steer_actual;
    int16_t rpm1,rpm2,cmd1,cmd2,feedback1,feedback2;
    uint16_t rotor1,rotor2,amt;
    uint8_t temperature1,temperature2,period_ms,flags,age1_ms,age2_ms;
    int32_t wheel_accel_ref;
} drive_ident_t;
void drive_ident_encode(const drive_ident_t *s,uint8_t out[64]);
uint32_t drive_ident_selftest(void);
