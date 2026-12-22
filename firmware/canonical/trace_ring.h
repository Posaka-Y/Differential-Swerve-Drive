#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace dsd::central {
// Main-loop only, deliberately not shared with the CAN ISR. A failed USB
// write leaves the whole batch queued. Records are never partially evicted.
template<unsigned Size>
struct TraceRing {
    uint8_t bytes[Size];
    unsigned tail=0, used=0, peak=0;
    void clear() { used=tail=peak=0; }
    void copy_in(unsigned pos,const uint8_t *data,unsigned n) {
        const unsigned a=n<Size-pos ? n : Size-pos;
        memcpy(bytes+pos,data,a);
        if (a<n) memcpy(bytes,data+a,n-a);
    }
    bool push(uint8_t type,const void *data,unsigned n) {
        if (!n || n>238 || n+2>Size-used) return false;
        const uint8_t header[2]={type,uint8_t(n)};
        copy_in((tail+used)%Size,header,2);
        copy_in((tail+used+2)%Size,static_cast<const uint8_t *>(data),n);
        used+=2+n;
        if (used>peak) peak=used;
        return true;
    }
    unsigned peek(uint8_t *out,unsigned budget,bool batch) const {
        unsigned n=0;
        while (n<used) {
            const unsigned record=2+bytes[(tail+n+1)%Size];
            if (n+record>budget) break;
            n+=record;
            if (!batch) break;
        }
        const unsigned a=n<Size-tail ? n : Size-tail;
        memcpy(out,bytes+tail,a);
        if (a<n) memcpy(out+a,bytes,n-a);
        return n;
    }
    void consume(unsigned n) { tail=(tail+n)%Size; used-=n; }
};
}
