#pragma once
#include <stdint.h>
#include <stdbool.h>

void tape_start(uint32_t session_seq);
void tape_state(uint32_t session_seq, uint32_t state);
void tape_poll(bool busy);
unsigned tape_report(void);
