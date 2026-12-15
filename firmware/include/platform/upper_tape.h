#pragma once
#include <stdbool.h>
#include <stdint.h>

bool tape_begin(void);
bool tape_send(unsigned pixel,unsigned channel,unsigned brightness);
int tape_poll(void); /* 0 busy, 1 complete, -1 error */
void tape_disable(void);
unsigned tape_pins(void);
uint32_t tape_flags(void);
