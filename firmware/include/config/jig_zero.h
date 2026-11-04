#pragma once
#include <stdint.h>
#include <stdbool.h>
typedef struct {uint16_t raw[40];uint32_t at[40];unsigned count,next;} jig_zero_window_t;
void jig_zero_push(jig_zero_window_t *window,uint16_t raw,uint32_t now_ms,bool valid);
bool jig_zero_candidate(const jig_zero_window_t *window,uint32_t now_ms,uint16_t *zero);
uint32_t jig_zero_selftest(void);
