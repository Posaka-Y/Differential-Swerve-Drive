#include "platform/upper_z_position.h"
#include <assert.h>

int main(void)
{
    upper_z_position_t z={0};
    upper_slot_t s={.id=0x12,.dlc=8,.data={2,0x80,1}};
    for (unsigned pin=4; pin<=8; pin*=2) {
        unsigned t=pin*100;
        upper_z_update(&z,&s,t,0,0,false);
        s.ms=++t;
        ++s.count;
        upper_z_update(&z,&s,t,pin,0,false);
        assert(!z.reference);
        s.data[2]++;
        s.ms=t+9;
        ++s.count;
        upper_z_update(&z,&s,t+9,pin,pin,false);
        assert(z.reference==pin && z.edge_stamp==t && z.edge_position+1==z.position);
        upper_z_update(&z,&s,t+10,0,pin,false);
        upper_z_update(&z,&s,t+11,0,0,false);
        assert(z.reference==pin);
        upper_z_update(&z,&s,t+20,0,0,false);
        assert(!z.fresh && !z.reference && z.edge_pin==pin);
    }
    assert(z.edge_count==2);
    upper_z_update(&z,&s,900,12,12,false);
    assert(!z.fresh && !z.reference);
    s.data[1]=0;
    s.data[2]=0x33;
    s.ms=901;
    ++s.count;
    upper_z_update(&z,&s,901,0,0,false);
    assert(!z.fresh);
}
