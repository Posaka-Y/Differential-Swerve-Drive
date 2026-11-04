#pragma once
#include <stdint.h>
#include <string.h>
extern "C" {
#include "sensor_codec.h"
}

namespace dsd { namespace monitor {
inline uint16_t u16(const uint8_t *p) { return p[0] | uint16_t(p[1]) << 8; }
inline uint32_t u32(const uint8_t *p) { return u16(p) | uint32_t(u16(p+2)) << 16; }
inline uint64_t u64(const uint8_t *p) { return u32(p) | uint64_t(u32(p+4)) << 32; }
inline int32_t i32(const uint8_t *p) {
    const uint32_t x=u32(p); return x<=INT32_MAX ? int32_t(x) : -1-int32_t(UINT32_MAX-x);
}
struct Freshness {
    bool seen=false, expired=false;
    uint64_t boot=0;
    uint32_t sequence=0, at=0, gaps=0, restarts=0, rejected=0;
    uint32_t expired_at=0,expiry_elapsed=0;
    void poll(uint32_t now,uint32_t timeout) {
        if(seen && !expired && now-at>=timeout) {
            expired=true;expired_at=now;expiry_elapsed=now-at;
        }
    }
    bool accept(uint64_t next_boot,uint32_t seq,uint32_t now) {
        if(!next_boot) {++rejected;return false;}
        if(seen && next_boot==boot && (seq<=sequence || expired)) {++rejected;return false;}
        if(seen && next_boot!=boot) ++restarts;
        else if(seen) gaps+=seq-sequence-1;
        boot=next_boot;sequence=seq;at=now;seen=true;expired=false;return true;
    }
    bool fresh() const {return seen && !expired;}
};

// Monitor only: a new node boot may be displayed, never grants RUN permission.
struct SensorAssembly {
    uint8_t block[70]={};
    uint16_t tag=0;
    uint8_t next=0;
    bool pending=false;
    uint32_t at=0,errors=0;
    bool push(const uint8_t *frame,uint8_t kind,unsigned payload_bytes,uint32_t now) {
        const uint16_t t=u16(frame);const unsigned index=frame[2];
        const unsigned total=36+payload_bytes,count=(total+4)/5;
        if(index==0) {tag=t;next=0;pending=true;at=now;}
        if(!pending) return false;
        if(total>sizeof(block) || now-at>=20 || t!=tag || index!=next || index>=count) {
            pending=false;++errors;return false;
        }
        memcpy(block+index*5,frame+3,5);++next;
        if(next<count) return false;
        pending=false;
        bool ok=block[0]==2 && block[1]==kind && u16(block+2)==payload_bytes &&
            u16(block+12)==tag && u64(block+4)!=0 &&
            sensor_crc(block,32+payload_bytes)==u32(block+32+payload_bytes);
        for(unsigned i=total;i<count*5;++i) if(block[i]) ok=false;
        if(!ok) ++errors;
        return ok;
    }
};

inline uint32_t selftest() {
    uint8_t check[]={0,0,0,0x80};if(i32(check)!=INT32_MIN)return 1;
    Freshness f;if(!f.accept(1,1,UINT32_MAX-10))return 2;
    f.poll(8,20);if(!f.fresh())return 4;
    f.poll(9,20);if(f.fresh()||f.accept(1,2,10))return 8;
    f.poll(UINT32_MAX-10,20);if(f.fresh())return 16;
    if(!f.accept(2,1,11)||f.restarts!=1)return 32;
    uint8_t block[68],payload[32]={},frame[8];
    const unsigned n=sensor_block(block,1,32,3,7,1000,1,payload);
    SensorAssembly a;
    for(unsigned i=0;i<14;++i) {
        sensor_fragment(block,n,i,7,frame);
        if(a.push(frame,1,32,i)!=(i==13))return 64;
    }
    block[35]^=1;
    for(unsigned i=0;i<14;++i) {
        sensor_fragment(block,n,i,7,frame);if(a.push(frame,1,32,i))return 128;
    }
    return a.errors==1 ? 0 : 256;
}
} }
