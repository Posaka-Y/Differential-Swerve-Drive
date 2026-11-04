#include "sensor_codec.h"
void sensor_put16(uint8_t *p,uint16_t v){p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8);}
void sensor_put32(uint8_t *p,uint32_t v){sensor_put16(p,(uint16_t)v);sensor_put16(p+2,(uint16_t)(v>>16));}
void sensor_put64(uint8_t *p,uint64_t v){sensor_put32(p,(uint32_t)v);sensor_put32(p+4,(uint32_t)(v>>32));}
uint32_t sensor_crc(const uint8_t *p,unsigned n){uint32_t c=0xffffffffU;for(unsigned i=0;i<n;++i){c^=p[i];for(unsigned j=0;j<8;++j)c=(c>>1)^((0U-(c&1U))&0xedb88320U);}return c^0xffffffffU;}
unsigned sensor_block(uint8_t *o,uint8_t kind,unsigned n,uint64_t boot,uint32_t seq,uint64_t t,uint32_t config,const uint8_t *p){
    o[0]=2;o[1]=kind;sensor_put16(o+2,(uint16_t)n);sensor_put64(o+4,boot);sensor_put32(o+12,seq);
    sensor_put64(o+16,t);sensor_put32(o+24,1);sensor_put32(o+28,config);
    for(unsigned i=0;i<n;++i)o[32+i]=p[i];
    sensor_put32(o+32+n,sensor_crc(o,32+n));return 36+n;
}
void sensor_fragment(const uint8_t *b,unsigned n,unsigned i,uint32_t seq,uint8_t f[8]){
    sensor_put16(f,(uint16_t)seq);f[2]=(uint8_t)i;
    for(unsigned j=0;j<5;++j){unsigned k=i*5+j;f[3+j]=k<n?b[k]:0;}
}
uint32_t sensor_codec_selftest(void){
    const uint8_t check[]="123456789";if(sensor_crc(check,9)!=0xcbf43926U)return 1;
    uint8_t b[68],p[32],f[8];for(unsigned i=0;i<32;++i)p[i]=(uint8_t)i;
    unsigned n=sensor_block(b,1,32,1,0x1234,1000,1,p);
    if(n!=68||b[0]!=2||b[1]!=1||b[12]!=0x34||b[13]!=0x12)return 2;
    for(unsigned i=0;i<14;++i){sensor_fragment(b,n,i,0x1234,f);for(unsigned j=0;j<5;++j){unsigned k=i*5+j;if(f[3+j]!=(k<n?b[k]:0))return 4;}}
    return 0;
}
