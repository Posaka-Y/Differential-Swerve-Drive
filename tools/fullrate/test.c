#include <assert.h>
#include <stdio.h>
#include "fullrate.h"
static bool accept;
static bool sink(void *ctx,uint16_t id,const void *p,uint8_t n){
    assert(!ctx && (id==0x5e1 || id==0x5f1));
    if(!accept)return false;
    putchar(id==0x5f1); putchar(n); fwrite(p,1,n,stdout);return true;
}
int main(void){
    FullLog q={0};
    full_arm(&q,true);
    uint16_t x[8];
    for(uint32_t i=0;fread(x,2,8,stdin)==8;i++){
        full_sample(&q,0xfffffff0u+i,i,(int16_t*)x,x[4],x[5],x+6,i&3,i%2);
        accept=false;full_poll(&q,1,sink);
        accept=true;full_poll(&q,1,sink);
    }
    full_finish(&q);q.ending=true;
    while(q.ending)full_poll(&q,1,sink);
    full_arm(&q,true);
    for(unsigned i=0;i<5*(FR_DEPTH+1);i++)
        full_sample(&q,i,0,(int16_t*)x,0,0,x,0,false);
    assert(q.missed==5 && q.used==FR_DEPTH);
}
