#pragma once
#include <stdint.h>
#include <string.h>

namespace logbench {
constexpr unsigned size[] = {200,128,75,75,75,19,19,19,19,59,59,59};
struct Codec {
    uint8_t previous[806];
    uint8_t age[12];

    // Mode 1: changed bytes. Mode 2: zigzag current differences before masking.
    // Header high nibble carries a per-stream sequence. Raw length is a key.
    template<class Ring>
    bool push(Ring& queue, unsigned mode, unsigned id, const uint8_t* x) {
        const unsigned n=size[id];
        unsigned offset=0;
        for(unsigned i=0;i<id;i++)offset+=size[i];
        uint8_t *p=previous+offset;
        uint8_t out[200];
        unsigned used=(n+7)/8;
        memset(out,0,used);
        auto add=[&](unsigned i, uint8_t v){
            if(v && used<n){out[i/8]|=1u<<(i%8);out[used++]=v;}
        };
        if(!mode || age[id]%20==0)used=n;
        else if(mode==2 && id>=9){
            for(unsigned i=0;i<n;){
                if(i==10){add(i,uint8_t(x[i]-p[i]));i++;continue;}
                const auto get=[](const uint8_t *q){return q[0]+256u*q[1];};
                unsigned base=i<19?get(p+i):i<27?0:get(x+i-8);
                unsigned d=get(x+i)-base;
                unsigned z=((d<<1)&65535)^((d&32768)?65535:0);
                add(i,uint8_t(z));add(i+1,uint8_t(z>>8));i+=2;
            }
        }else{
            for(unsigned i=0;i<n && used<n;i++)add(i,x[i]^p[i]);
        }
        if(!queue.push(uint8_t(id|(age[id]<<4)),used==n?x:out,used))return false;
        memcpy(p,x,n);
        age[id]=(age[id]+1)%80; // common multiple of 16 and 20
        return true;
    }
};
}
