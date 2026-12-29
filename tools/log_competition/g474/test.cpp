#include <cstdio>
#include <cassert>
#include "codec.h"
#include "fixture.inc"
#include "trace_ring.h"
int main(){
    for(unsigned mode=0;mode<3;mode++){
        logbench::Codec c{};
        dsd::central::TraceRing<512> q{};
        char name[]="test0";
        name[4]+=mode;
        auto f=fopen(name,"wb");
        for(int r=0;r<2;r++)for(unsigned i=0;i<sizeof fixture;){
            unsigned id=fixture[i++];
            q.used=512;
            assert(!c.push(q,mode,id,fixture+i));
            q.used=0;
            assert(c.push(q,mode,id,fixture+i));
            uint8_t data[240];
            unsigned n=q.peek(data,240,true);
            fwrite(data,1,n,f);q.consume(n);
            i+=logbench::size[id]+1;
        }
        fclose(f);
    }
}
