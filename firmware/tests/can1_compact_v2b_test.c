#include "protocol/can1_compact_v2b.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    const struct { uint16_t id, hz; can1_payload_t payload; uint8_t wire[8]; } cases[] = {
        {CAN1_ODOM_XY,100,{.xy={INT32_MIN,INT32_MAX}},{0,0,0,128,255,255,255,127}},
        {CAN1_ODOM_YAW,100,{.yaw={-2,0xabcd,255,15}},{254,255,255,255,205,171,255,15}},
        {CAN1_ODOM_WHEELS,100,{.wheels={-1,256,-2,3,4}},{255,255,0,1,254,255,3,4}},
        {CAN1_IMU_COMPACT,100,{.imu={INT16_MIN,INT16_MAX,-32768,65535}},{0,128,255,127,0,128,255,255}},
        {CAN1_UPPER_GOAL,50,{.goal={1,2,-1,2,3}},{1,0,2,0,255,255,2,3}},
        {CAN1_UPPER_STATE,50,{.state={-2,3,-1,17,8}},{254,255,3,0,255,255,17,8}}
    };
    unsigned fps = 0;
    uint8_t data[8];
    can1_payload_t p;
    for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; ++i) {
        assert(can1_encode(cases[i].id, &cases[i].payload, data));
        assert(!memcmp(data, cases[i].wire, 8));
        assert(can1_decode(cases[i].id, data, 8, &p));
        assert(!memcmp(&p, &cases[i].payload, 8));
        fps += cases[i].hz;
    }
    assert(!can1_decode(CAN1_ODOM_XY, data, 7, &p) && !can1_encode(0x304, &p, data));
    assert(can1_sat16(INT32_MIN) == INT16_MIN + 1 && can1_sat16(INT32_MAX) == INT16_MAX);
    assert(can1_sat16(INT16_MIN) == -32767);
    for (int i = INT16_MIN + 1; i <= INT16_MAX; ++i) assert(can1_sat16(i) == i);
    assert(fps * 130 <= 150000);
    printf("%u frames/s, %.2f%% at 1 Mbps\n", fps, fps * 130 / 10000.);
}
