#include "odom_v3_app.h"
#include <assert.h>
#include <math.h>

static unsigned tick, frames[4];
static bool noisy, missing;
static can1_payload_t received[4];
static void counts(uint16_t c[3])
{
    int n = tick>200 ? tick-200 : 0;
    c[0]=0; c[1]=-10*n; c[2]=10*n;
}
static int sample(int16_t d[7])
{
    if (missing) return 0;
    d[1]=0; d[2]=0; d[3]=2048; d[6]=tick>200 ? -10 : -1;
    if (noisy) d[6]=tick%2 ? 10 : -10;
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
    for (tick=1;tick<=1000;tick++) {
        odom_tick(&a,tick*1000);
        if (tick==80) assert(!received[2].wheels.quality);
        if (tick==200) assert(received[2].wheels.quality==(CAN1_VALID|CAN1_BIAS_OK|CAN1_STATIONARY));
    }
    assert(frames[0]==100 && frames[1]==100 && frames[2]==100 && frames[3]==100);
    assert(received[0].xy.x_01mm==1773 && received[1].yaw.yaw_mdeg>430);
    assert(received[2].wheels.j5_vel_mm_s==222 && received[2].wheels.j6_vel_mm_s==222);
    assert(received[3].imu.gz_001dps==-55 && received[3].imu.t_ms_low16==999);
    assert(!a.drops && a.gyro.integrated_us==1000000 && fabsf(a.quality.bias-.00106526f)<1e-6f);
    // The reading at 1000 belongs to the next IMU publication. One missing
    // DRDY is tolerated, but an entire missing group cannot repeat it.
    missing=true;
    for (;tick<=1009;tick++) odom_tick(&a,tick*1000);
    assert(received[3].imu.gz_001dps==-55 && received[3].imu.t_ms_low16==1000);
    for (;tick<=1019;tick++) odom_tick(&a,tick*1000);
    assert(received[3].imu.gz_001dps==INT16_MIN);
    missing=false;
    for (;tick<=1029;tick++) odom_tick(&a,tick*1000);
    assert(received[3].imu.gz_001dps!=INT16_MIN && received[3].imu.t_ms_low16==1029);
    float before=a.gyro.pose.x_mm;
    missing=true;
    for (;tick<=1090;tick++) odom_tick(&a,tick*1000);
    assert(a.gyro.pose.faults==ODOM_GYRO_GAP);
    missing=false;
    for (;tick<=1110;tick++) odom_tick(&a,tick*1000);
    assert(a.recovered==1 && a.gyro.pose.x_mm>before && (received[2].wheels.quality&CAN1_VALID));
    noisy=true;
    tick=0;
    for (int i=0;i<4;i++) frames[i]=0;
    odom_app_init(&a,(odom_io_t){counts,sample,tx},0);
    for (tick=1;tick<=200;tick++) odom_tick(&a,tick*1000);
    assert(!a.quality.bias_valid && !a.gyro.ready && !received[2].wheels.quality);
}
