#pragma once
#include <stdbool.h>
#include <stdint.h>

enum { UPPER_REQUEST=0x6b5, UPPER_REPLY=0x6d5, UPPER_SLOTS=24 };
typedef struct {
    uint32_t id, count, ms, dlc;
    uint8_t data[8];
} upper_slot_t;

typedef struct {
    uint32_t magic, ms, tag, fault;
    uint32_t raw_high, stable_high, rises[6], falls[6];
    uint32_t uplink_esr, motor_esr, motor_rx, overrun, ignored, used;
    uint32_t read_requests, read_failed, uplink_overrun, uplink_failed;
} upper_diag_t;

extern volatile upper_diag_t upper;
extern upper_slot_t slots[UPPER_SLOTS];
void upper_hw_init(void);
uint64_t upper_time_us(void);
void upper_service(void);
bool upper_receive(uint8_t packet[32]);
void upper_reply(uint8_t packet[35]);
#ifndef UPPER_LOADER
bool upper_read_id(uint32_t node, uint32_t reg);
#endif
