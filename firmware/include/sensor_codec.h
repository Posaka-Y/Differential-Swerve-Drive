#ifndef SENSOR_CODEC_H
#define SENSOR_CODEC_H
#include <stdint.h>
void sensor_put16(uint8_t *p,uint16_t v);
void sensor_put32(uint8_t *p,uint32_t v);
void sensor_put64(uint8_t *p,uint64_t v);
uint32_t sensor_crc(const uint8_t *p,unsigned n);
unsigned sensor_block(uint8_t *out,uint8_t kind,unsigned length,uint64_t boot,uint32_t seq,uint64_t capture,uint32_t config,const uint8_t *payload);
void sensor_fragment(const uint8_t *block,unsigned length,unsigned index,uint32_t sequence,uint8_t frame[8]);
uint32_t sensor_codec_selftest(void);
#endif
