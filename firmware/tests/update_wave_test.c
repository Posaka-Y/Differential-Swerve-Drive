#include "platform/update_wave.h"
#include <assert.h>
#include <stdio.h>

int main(void)
{
    unsigned total[3]={0};
    for (unsigned x=0; x<256; ++x) {
        unsigned level[3]={0};
        for (unsigned slot=0; slot<64; ++slot) {
            uint32_t ticks=x*128+slot;
            unsigned mask=update_wave_mask(ticks);
            assert(mask<8 && (mask&5)!=5);
            assert(mask==update_wave_mask(ticks+32768));
            assert(mask==update_wave_mask(ticks+64));
            assert(mask==update_wave_mask((256-x)*128+slot));
            for (unsigned i=0;i<3;i++) if (mask&(1U<<i)) level[i]++;
        }
        assert(level[0]+level[1]+level[2]>=32);
        assert(level[0]+level[1]+level[2]<=65);
        if (x==0) assert(level[0]==64 && !level[1] && !level[2]);
        if (x==64 || x==192) assert(level[1]==64 && !level[0] && !level[2]);
        if (x==128) assert(level[2]==64 && !level[0] && !level[1]);
        if (x==32) assert(level[0]==16 && level[1]==16 && !level[2]);
        for (unsigned i=0;i<3;i++) total[i]+=level[i];
    }
    assert(total[0]==total[2] && total[1]==2U*total[0]);
    puts("WAV1: verified 256 phase steps and 64 PWM levels");
}
