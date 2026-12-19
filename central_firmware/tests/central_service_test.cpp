// Hardware-free V3 service tests. --pipe connects the host updater to simulated CAN boards.
#include "central_v3_app.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace dsd;
using namespace central;
using namespace host;

namespace {
struct Message { uint8_t bus; uint16_t id; std::vector<uint8_t> data; };
std::vector<Message> out;
std::vector<uint8_t> input;
bool pins_ok=true, tx_ready=true;
uint64_t now=0;
uint32_t simulated_tag=0x12345678;

bool write(uint8_t bus,uint16_t id,const void *raw,size_t n)
{
    auto bytes=static_cast<const uint8_t *>(raw);
    out.push_back({bus,id,{bytes,bytes+n}});
    return true;
}
CentralIO io() {
    return {[](uint8_t *p,size_t cap){
                assert(input.size()<=cap);
                auto size=input.size();
                if (size) memcpy(p,input.data(),size);
                input.clear();
                return size;
            },
            [](const uint8_t *p,size_t n){return write(0,0,p,n);},
            [](uint16_t id,const uint8_t *p){return tx_ready && write(1,id,p,8);},
            [](uint16_t id,const void *p,uint8_t n){return tx_ready && write(3,id,p,n);},
            []{return true;}, [](bool enabled){assert(!enabled);},
            []{return true;}, []{return pins_ok;}, simulated_tag};
}
void submit(CentralApp &app, Type type, const void *p, size_t n) {
    out.clear();
    Frame f;
    assert(encode(type,1,p,n,f));
    input.assign(f.bytes,f.bytes+f.size);
    app.poll_host(now);
}
void hello(CentralApp &app) {
    Hello h{};
    submit(app,HELLO,&h,sizeof h);
    assert(out.size()==1);
}
MaintenanceRequest opening(uint8_t unit=1) {
    return {8,123,1,0,unit,MaintOpen,{}};
}
void service(CentralApp &app, MaintenanceRequest r) {
    submit(app,CAN_MAINT,&r,sizeof r);
}
void begin(CentralApp &app, MaintenanceRequest &r) {
    hello(app);
    service(app,r);
    assert(out.size()==1 && out[0].bus==0);
    ++r.request;
    r.op=MaintTransfer;
    memcpy(r.packet,"INFO",4);
    r.packet[4]=1;
    memcpy(r.packet+28,"UPD1",4);
}
void tests() {
    for (uint8_t id=1;id<=4;id++) {
        CentralApp app(8,io());
        auto r=opening(id);
        service(app,r);
        assert(out.empty()); // no HELLO
        begin(app,r);
        service(app,r);
        for (int i=0;i<7;i++) app.poll_host(++now);
        if (id==4) {
            assert(out.size()==5);
            upd1_rx_t group{};
            for (auto &m:out) {
                assert(m.bus==1 && m.id==0x6b4 && m.data.size()==8);
                bool good=upd1_fragment(&group,m.data.data(),now);
                assert(good==(&m==&out.back()));
            }
            assert(!memcmp(r.packet,group.bytes,32));
        } else {
            assert(out.size()==1 && out[0].bus==3 && out[0].id==0x410+id);
        }
        service(app,r);
        assert(out.empty()); // replay closes the session
        r.request++;
        service(app,r);
        assert(out.empty());
    }
    for (int fault=0;fault<9;fault++) {
        CentralApp app(8,io());
        auto r=opening();
        begin(app,r);
        switch (fault) {
        case 0: pins_ok=false; break;
        case 1: r.unit=2; break;
        case 2: r.key++; break;
        case 3: r.central_boot++; break;
        case 4: now+=1200000; break;
        case 5: memcpy(r.packet,"MOVE",4); break;
        case 6: memset(r.packet+28,0,4); break;
        case 7: r.packet[4]=0; break;
        case 8: {
            ModeReq arm{ARM,1};
            submit(app,MODE_REQ,&arm,sizeof arm);
            break;
        }
        }
        service(app,r);
        assert(out.empty());
        pins_ok=true;
        service(app,opening());
        assert(out.empty());
    }
    CentralApp app(8,io());
    hello(app);
    TeleopInput neutral{1,0,Connected|Neutral,0,0,0};
    submit(app,TELEOP_INPUT,&neutral,sizeof neutral);
    hello(app);
    service(app,opening());
    assert(out.empty()); // rebinding never clears a motion input seen this boot
    CentralApp other(8,io());
    auto r=opening(4);
    begin(other,r);
    tx_ready=false;
    service(other,r);
    other.poll_host(now+19999);
    tx_ready=true;
    other.poll_host(now+20000);
    assert(out.empty()); // do not drain a stalled Classic CAN request after timeout
}

// Synchronous packets on stdin/stdout. No serial, USB or CAN interface is opened.
void pipe_test() {
    CentralApp app(8,io());
    uint64_t next=0;
    for (;;) {
        uint8_t bus;
        uint16_t id,n;
        if (!fread(&now,sizeof now,1,stdin)) return;
        assert(fread(&bus,1,1,stdin) && fread(&id,2,1,stdin) && fread(&n,2,1,stdin));
        assert(n<=MaxFrame && (!bus || n<=64));
        std::vector<uint8_t> bytes(n);
        if (n) assert(fread(bytes.data(),1,n,stdin)==n);
        out.clear();
        while (next<=now) {
            app.tick(next);
            next+=5000;
        }
        if (bus==0) input=bytes;
        if (bus==1) app.can1_rx(now,id,bytes.data(),uint8_t(n));
        if (bus==3) app.can3_rx(now,id,bytes.data(),uint8_t(n));
        for (int k=0;k<7;k++) app.poll_host(now);
        for (const auto &m:out) {
            uint16_t size=uint16_t(m.data.size());
            fwrite(&m.bus,1,1,stdout);
            fwrite(&m.id,2,1,stdout);
            fwrite(&size,2,1,stdout);
            fwrite(m.data.data(),1,size,stdout);
        }
        fputc(255,stdout);
        fflush(stdout);
    }
}
}

int main(int argc,char **argv)
{
    if (argc==1) tests();
    else if (argc==3 && !strcmp(argv[1],"--pipe")) {
        simulated_tag=uint32_t(strtoul(argv[2],nullptr,16));
        pipe_test();
    } else return 2;
}
