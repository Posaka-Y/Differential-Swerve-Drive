#ifndef SWING_LOGGER_H
#define SWING_LOGGER_H
#include <stdint.h>
#define SWING_CAPACITY 1700U
typedef struct {
    uint32_t magic, version, command, state, count, capacity;
    uint32_t period_us, limit, missed, build_tag, record_bytes, reserved[5];
} SwingControl;
typedef struct {
    uint64_t encoder_us, imu_us;
    int64_t counts[3];
    int16_t imu[7]; /* temperature, accel XYZ, gyro XYZ: original register values */
    uint16_t flags; /* bit0 IMU fresh <=40ms; bit1 estimator fault */
    uint32_t imu_sequence, reserved;
} SwingRecord;
extern volatile SwingControl swing_control;
extern volatile SwingRecord swing_records[SWING_CAPACITY];
void swing_init(uint32_t build_tag);
void swing_wheels(uint64_t sample_us, const uint16_t raw[3]);
void swing_poll(uint64_t now, uint64_t imu_us, uint32_t imu_sequence,
                const int16_t imu[7], uint32_t faults);
#endif
