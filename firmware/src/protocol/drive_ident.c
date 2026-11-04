#include "protocol/drive_ident.h"
#include "sensor_codec.h"
void drive_ident_encode(const drive_ident_t *s,uint8_t o[64]){
    sensor_put64(o,s->boot);sensor_put32(o+8,s->sequence);sensor_put32(o+12,s->time_us);
    sensor_put32(o+16,(uint32_t)s->steer_ref);sensor_put32(o+20,(uint32_t)s->steer_rate_ff);
    sensor_put32(o+24,(uint32_t)s->steer_accel_ff);sensor_put32(o+28,(uint32_t)s->wheel_ref);
    sensor_put32(o+32,(uint32_t)s->steer_actual);
    sensor_put16(o+36,(uint16_t)s->rpm1);sensor_put16(o+38,(uint16_t)s->rpm2);
    sensor_put16(o+40,(uint16_t)s->cmd1);sensor_put16(o+42,(uint16_t)s->cmd2);
    sensor_put16(o+44,(uint16_t)s->feedback1);sensor_put16(o+46,(uint16_t)s->feedback2);
    sensor_put16(o+48,s->rotor1);sensor_put16(o+50,s->rotor2);sensor_put16(o+52,s->amt);
    o[54]=s->temperature1;o[55]=s->temperature2;o[56]=s->period_ms;o[57]=s->flags;
    o[58]=s->age1_ms;o[59]=s->age2_ms;sensor_put32(o+60,(uint32_t)s->wheel_accel_ref);
}
uint32_t drive_ident_selftest(void){
    drive_ident_t s={.boot=0x0102030405060708ULL,.sequence=0x10203040,.time_us=1234,
        .steer_ref=-90000,.steer_rate_ff=INT32_MIN,.steer_accel_ff=1000,.wheel_ref=500000,
        .steer_actual=INT32_MIN,.rpm1=-4800,.rpm2=INT16_MIN,.cmd1=-4000,.cmd2=4000,
        .feedback1=INT16_MIN,.feedback2=500,.rotor1=8191,.rotor2=65535,.amt=4095,
        .temperature1=29,.temperature2=255,.period_ms=1,.flags=0x7f,.age1_ms=2,.age2_ms=255,
        .wheel_accel_ref=-300000};
    uint8_t b[64];drive_ident_encode(&s,b);
    if(b[0]!=8||b[7]!=1||b[8]!=0x40||b[11]!=0x10||b[12]!=0xd2||b[13]!=4)return 1;
    if(b[16]!=0x70||b[17]!=0xa0||b[18]!=0xfe||b[19]!=0xff||b[23]!=0x80||b[35]!=0x80)return 2;
    if(b[40]!=0x60||b[41]!=0xf0||b[42]!=0xa0||b[43]!=0x0f||b[45]!=0x80)return 3;
    if(b[48]!=255||b[49]!=31||b[50]!=255||b[51]!=255||b[52]!=255||b[53]!=15)return 4;
    if(b[54]!=29||b[55]!=255||b[56]!=1||b[57]!=0x7f||b[58]!=2||b[59]!=255)return 5;
    if(b[60]!=0x20||b[61]!=0x6c||b[62]!=0xfb||b[63]!=0xff)return 6;
    return 0;
}
