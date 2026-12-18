#include "protocol/host_bin_v3.h"
#include <cassert>
using namespace dsd::host;

int main()
{
    const uint8_t golden[] = {6,3,2,0x34,0x12,24,2,1,12,8,7,6,5,4,3,2,1,0x40,
                              0xe2,1,1,1,1,1,4,0x43,0xe2,1,1,1,1,1,3,0x5a,0x3c,0};
    TimeSyncResp sync{0x0102030405060708ULL,123456,123459};
    Frame frame;
    assert(encode(TIME_SYNC,0x1234,&sync,sizeof(sync),frame,1));
    assert(frame.size == sizeof(golden) && !memcmp(frame.bytes,golden,sizeof(golden)));
    Decoder decoder;
    Packet packet{};
    auto feed = [&]() {
        for (size_t i = 0; i+1 < frame.size; ++i) assert(!decoder.push(frame.bytes[i],packet));
        return decoder.push(0,packet);
    };
    assert(feed());
    TimeSyncResp out;
    assert(packet.read(out) && !memcmp(&out,&sync,sizeof(sync)));
    frame.bytes[10] ^= 1;
    assert(!feed() && decoder.bad_crc == 1);
    decoder.push(17,packet);
    assert(!decoder.push(0,packet));
    for (int i = 0; i < 500; ++i) assert(!decoder.push(1,packet));
    assert(!decoder.push(0,packet) && decoder.drops == 3 && decoder.oversize == 1);
    assert(packet.read(out) && !memcmp(&out,&sync,sizeof(sync)));
    uint8_t bytes[MaxPayload]{};
    assert(!encode(HELLO,1,bytes,sizeof(bytes)+1,frame));
    for (unsigned i = 0; i <= MaxPayload; ++i) {
        if (i) bytes[i-1] = i;
        assert(encode(HELLO,1,bytes,i,frame) && feed());
        assert(packet.header.length == i && !memcmp(bytes,packet.data,i));
    }
}
