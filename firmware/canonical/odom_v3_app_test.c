#include "odom_v3_app.h"
#include <assert.h>
#include <math.h>

static unsigned tick, frames[4];
static bool noisy, missing;
static can1_payload_t received[4];
static void counts(uint16_t c[3])
{
    int n = tick>2000 ? tick-2000 : 0;
    c[0]=0; c[1]=-10*n; c[2]=10*n;
}
static int sample(int16_t d[7])
{
    if (missing) return 0;
    d[1]=0; d[2]=0; d[3]=2048; d[6]=tick>2000 ? -10 : -1;
    if (noisy) {
        d[6]=tick%2 ? 10 : -10;
        d[1]=tick%2 ? 1448 : -1448;
        d[2]=1448;
        d[3]=0;
    }
    return 1;
}
static int tx(uint16_t id, const uint8_t *data)
{
    unsigned i=id-CAN1_ODOM_XY;
    assert(i<4 && can1_decode(id,data,8,&received[i]));
    ++frames[i];
    assert(tick==(i==2 ? frames[i]*10 : frames[i]*10-(i==3 ? 1 : 3-i)));
    return 1;
}
int main(void)
{
    odom_app_t a;
    odom_app_init(&a,(odom_io_t){counts,sample,tx},0);
    for (tick=1;tick<=2800;tick++) {
        odom_tick(&a,tick*1000);
        if (tick==80) assert(!received[2].wheels.quality);
        if (tick==2000) assert(received[2].wheels.quality==(CAN1_VALID|CAN1_BIAS_OK|CAN1_STATIONARY));
    }
    assert(frames[0]==280 && frames[1]==280 && frames[2]==280 && frames[3]==280);
    assert(received[0].xy.x_01mm==1773 && received[1].yaw.yaw_mdeg>430);
    assert(received[2].wheels.j5_vel_mm_s==222 && received[2].wheels.j6_vel_mm_s==222);
    assert(received[3].imu.gz_001dps==-55 && received[3].imu.t_ms_low16==2799);
    assert(!a.drops && a.gyro.integrated_us==2800000 && fabsf(a.quality.bias-.00106526f)<1e-6f);
    // The reading at 2800 belongs to the next IMU publication. One missing
    // DRDY is tolerated, but an entire missing group cannot repeat it.
    missing=true;
    for (;tick<=2809;tick++) odom_tick(&a,tick*1000);
    assert(received[3].imu.gz_001dps==-55 && received[3].imu.t_ms_low16==2800);
    for (;tick<=2819;tick++) odom_tick(&a,tick*1000);
    assert(received[3].imu.gz_001dps==INT16_MIN);
    assert(a.gyro.pose.faults==ODOM_GYRO_GAP);
    missing=false;
    for (;tick<=2829;tick++) odom_tick(&a,tick*1000);
    assert(received[3].imu.gz_001dps!=INT16_MIN && received[3].imu.t_ms_low16==2829);
    noisy=true;
    tick=0;
    for (int i=0;i<4;i++) frames[i]=0;
    odom_app_init(&a,(odom_io_t){counts,sample,tx},0);
    for (tick=1;tick<=2000;tick++) odom_tick(&a,tick*1000);
    assert(received[3].imu.gz_001dps==0);
    assert(received[3].imu.ax_mm_s2==0 && received[3].imu.ay_mm_s2==6934);
    assert(!a.quality.bias_valid && !a.gyro.ready && !received[2].wheels.quality);
    // Alternating +10 for 1.25 ms and -10 for 0.75 ms gives +2.5 counts.
    for (;tick<=2019;tick++) odom_tick(&a,tick*1000+(tick%2 ? 250 : 0));
    assert(received[3].imu.gz_001dps==15);
    assert(received[3].imu.ax_mm_s2==0 && received[3].imu.ay_mm_s2==6934);
}
