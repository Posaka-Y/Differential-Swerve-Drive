#pragma once
#include "odom_quality.h"
#include "odom_gyro.h"
#include "protocol/can1_compact_v2b.h"

typedef struct {
    void (*counts)(uint16_t counts[3]);
    int (*imu)(int16_t raw[7]);
    int (*send)(uint16_t id, const uint8_t data[8]);
} odom_io_t;
typedef struct {
    odom_io_t io;
    Odometry wheels;
    OdomGyro gyro;
    OdomQuality quality;
    uint64_t last, window;
    int32_t delta[3];
    uint16_t previous[3];
    uint32_t ticks, drops;
    uint8_t seq;
    float gz_us;
    int32_t sum_ax, sum_ay;
    uint32_t imu_us, imu_count;
    can1_payload_t imu, xy, yaw;
} odom_app_t;

void odom_app_init(odom_app_t *, odom_io_t, uint64_t us);
void odom_tick(odom_app_t *, uint64_t us);
