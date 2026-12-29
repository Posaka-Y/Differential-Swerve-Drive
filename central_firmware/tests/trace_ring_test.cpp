#include "trace_ring.h"
#include <cassert>
#include <cstring>
int main() {
    dsd::central::TraceRing<256> q{};
    uint8_t a[200]{}, b[32]{}, bytes[240]{};
    for (int i=0;i<200;i++) a[i]=i;
    for (int pass=0;pass<256;pass++) {
        assert(q.push(0x91,a,sizeof a));
        assert(q.push(0x92,b,sizeof b));
        assert(!q.push(0x92,b,sizeof b));
        assert(q.used==236 && q.peak==236);
        assert(!q.peek(bytes,201,true));
        assert(q.peek(bytes,240,false)==202);
        assert(q.peek(bytes,240,true)==236);
        assert(bytes[0]==0x91 && bytes[1]==200 && bytes[202]==0x92 && bytes[203]==32);
        assert(!memcmp(bytes+2,a,200) && !memcmp(bytes+204,b,32));
        q.consume(236);
    }
    q.clear();
    assert(!q.peak && !q.used && !q.push(1,a,0) && !q.push(1,a,239));
}
