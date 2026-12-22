#pragma once
#include "codec.h"
#include "trace_ring.h"
extern "C" {
#include "platform/clock.h"
}
#include "fixture.inc"

namespace logbench {
struct Replay {
    Codec codec;
    dsd::central::TraceRing<49152> *ring;
    uint64_t start,flush,report,prior;
    uint32_t cursor,at,mode,seconds;
    uint32_t count,total,worst,failed,periods,period_max,period_sum,blocked;
    void tick(uint64_t us){
        if(!start)return;
        if(prior){uint32_t v=us-prior;periods++;period_sum+=v;if(v>period_max)period_max=v;}
        prior=us;
    }
    void poll(uint64_t us,uint64_t deadline,bool room,bool safe,dsd::central::CentralIO& io,
              uint16_t& seq,uint32_t drops,uint32_t can){
        if(!start)return;
        auto& queue=*ring;
        if(!safe || us-start>(seconds+2)*1000000ull){start=0;return;}
        const unsigned limit=seconds*1000;
        if(at<limit && us-start>=at*1000ull && us+750<deadline && !failed){
            unsigned id=fixture[cursor++];
            const auto before=clock_micros();
            bool ok=codec.push(queue,mode,id,fixture+cursor);
            const auto cost=clock_micros()-before;
            total+=cost;if(cost>worst)worst=cost;
            if(!ok)failed++;
            count++;
            cursor+=size[id];
            at+=fixture[cursor++];
            if(cursor==sizeof fixture)cursor=0;
            return;
        }
        if(!room || us+750>=deadline)return;
        using namespace dsd::host;
        Frame f;
        bool done=(at>=limit || failed) && !queue.used && us-start>=limit*1000ull;
        if(done || us-report>=100000){
            uint32_t stats[]={mode,uint32_t(us-start),count,queue.used,queue.peak,total,worst,failed,
                              periods,period_sum,period_max,blocked,drops,can,uint32_t(done)};
            if(encode(Type(0x9b),++seq,stats,sizeof stats,f)&&io.usb_write(f.bytes,f.size)){
                report=us;if(done)start=0;
            }
        }else if(queue.used && (queue.used>=180 || us-flush>=2000)){
            uint8_t data[240];
            unsigned n=queue.peek(data,sizeof data,true);
            if(encode(Type(0x9a),++seq,data,n,f)&&io.usb_write(f.bytes,f.size)){
                queue.consume(n);flush=us;
            }else blocked++;
        }
    }
};
}
