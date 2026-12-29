#include "protocol/drive_v2.h"
#include "sensor_codec.h"
void drive_v2_encode_state(const drive_v2_state_t *s,uint8_t o[64]){
    sensor_put64(o,s->central_boot);sensor_put64(o+8,s->epoch);sensor_put64(o+16,s->node_boot);
    sensor_put32(o+24,s->sequence);sensor_put32(o+28,s->applied_sequence);sensor_put32(o+32,s->time_us);
    sensor_put32(o+36,(uint32_t)s->steer_mdeg);sensor_put32(o+40,(uint32_t)s->steer_rate_mdeg_s);
    sensor_put32(o+44,(uint32_t)s->wheel_rpm_milli);sensor_put32(o+48,(uint32_t)s->motor1_rpm_milli);
    sensor_put32(o+52,(uint32_t)s->motor2_rpm_milli);sensor_put16(o+56,s->flags);sensor_put16(o+58,s->validity);sensor_put32(o+60,s->errors);
}
uint32_t drive_v2_selftest(void){
    drive_v2_state_t s={.central_boot=0x0102030405060708ULL,.epoch=2,.node_boot=3,.sequence=4,.applied_sequence=5,.time_us=6,.steer_mdeg=-90000,.steer_rate_mdeg_s=INT32_MIN,.wheel_rpm_milli=1000,.motor1_rpm_milli=-1000,.motor2_rpm_milli=INT32_MIN,.flags=0x64,.validity=9,.errors=0x100};
    uint8_t b[64];drive_v2_encode_state(&s,b);
    if(b[0]!=8||b[7]!=1||b[8]!=2||b[16]!=3||b[24]!=4||b[28]!=5||b[32]!=6)return 1;
    if(b[36]!=0x70||b[37]!=0xa0||b[38]!=0xfe||b[39]!=0xff||b[43]!=0x80)return 2;
    if(b[44]!=0xe8||b[45]!=3||b[48]!=0x18||b[49]!=0xfc||b[55]!=0x80||b[56]!=0x64||b[58]!=9||b[61]!=1)return 4;
    return 0;
}
_Static_assert(sizeof(drive_v2_trajectory_t)==48 && sizeof(drive_v2_commit_t)==24 &&
               sizeof(drive_v2_state_t)==64 && sizeof(drive_v2_request_t)==32 &&
               sizeof(drive_v2_ready_t)==48, "drive v2 wire ABI");
