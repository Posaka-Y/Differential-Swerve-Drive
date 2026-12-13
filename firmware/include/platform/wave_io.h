#pragma once
#include <stdbool.h>
#include <stdint.h>

void wave_io_init(void);
uint32_t wave_report(void);
uint32_t wave_cycles(void);
bool wave_expired(uint32_t start, unsigned ms);
bool wave_read(unsigned unit, uint8_t request[32]);
void wave_reply(unsigned unit, uint8_t reply[35]);
