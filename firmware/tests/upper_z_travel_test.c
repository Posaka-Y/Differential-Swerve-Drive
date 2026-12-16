/* Host-only kinematic replay. No CAN transmit path or physical motor model. */
#include "arm_path.h"
#include "z_travel.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

static void replay(unsigned origin, bool report)
{
    const ArmPose start = {.theta=-3.49f, .r=.12f}, end = {.theta=-3.49f, .r=.12f, .z=.010f};
    const float speed[] = {1, .010f, .1f}, accel[] = {1, .020f, .2f};
    const float seconds = arm_segment_duration(start, end, speed, accel);
    assert(seconds > 0 && arm_segment_clear(start, end));
    ZTravel tracker={0};
    uint32_t stamp=UINT32_MAX-16000;
    const unsigned ticks=(unsigned)ceilf(seconds/.004f);
    if (report) puts("time_ms,reference_mm,synthetic_raw,reconstructed_mm,braking_mm");
    float previous=0;
    for (unsigned i=0; i<=ticks; ++i) {
        ArmPose point;
        assert(arm_segment_sample(start,end,seconds,i*.004f,&point));
        float mm=1000*point.z;
        int counts=(int)lroundf(mm*1201154.f/358.75f);
        uint16_t raw=(uint16_t)((int)origin-counts);
        assert(z_travel_update(&tracker,raw,stamp));
        float recovered=z_travel_mm(&tracker);
        assert(fabsf(recovered-mm)<.00016f);
        float v=(mm-previous)/.004f;
        float brake=v*.004f+v*v/40.f;
        assert(v>=0 && v<=10.001f && brake<2.55f);
        if (report) printf("%u,%.6f,%u,%.6f,%.6f\n",4*i,mm,raw,recovered,brake);
        previous=mm;
        stamp+=4000;
    }
    assert(tracker.up_counts==33482);
    assert(!z_travel_update(&tracker,tracker.raw,stamp+10000));
    assert(!z_travel_update(&tracker,tracker.raw,stamp+14000));
}

int main(void)
{
    replay(32767,true);
    replay(0,false);
    replay(65535,false);
    ZTravel z={0};
    assert(z_travel_update(&z,65535,0));
    assert(z_travel_update(&z,0,4000) && z.up_counts==-1);
    assert(!z_travel_update(&z,32768,8000));
}
