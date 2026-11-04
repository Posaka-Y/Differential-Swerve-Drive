#pragma once
#include <stdbool.h>
#include <stdint.h>

enum { JOG_MAX_CURRENT = 1000, JOG_MAX_MS = 300, JOG_LEASE_MS = 150 };
enum { JOG_IDLE, JOG_ACTIVE, JOG_DONE, JOG_LINK, JOG_SENSOR,
       JOG_SPEED, JOG_ANGLE, JOG_STOP, JOG_BUS, JOG_TIMING };
typedef struct {
    bool active, used;
    uint8_t mode, reason;
    int16_t current;
    uint32_t started, duration, sequence;
    int32_t start_angle;
} drive_jog_t;
typedef struct {
    bool link, sensors, bus_ok;
    int16_t rpm1, rpm2;
    int32_t angle_counts;
} drive_jog_inputs_t;
bool drive_jog_start(drive_jog_t *s, uint32_t now, uint32_t sequence,
                     uint8_t mode, int16_t current, uint32_t duration,
                     const drive_jog_inputs_t *in);
void drive_jog_stop(drive_jog_t *s, uint8_t reason);
void drive_jog_step(drive_jog_t *s, uint32_t now,
                    const drive_jog_inputs_t *in, int16_t *m1, int16_t *m2);
uint32_t drive_jog_selftest(void);
