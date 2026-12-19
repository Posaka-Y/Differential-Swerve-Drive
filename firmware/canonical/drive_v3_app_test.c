#include "drive_v3_app.h"
#include <assert.h>
#include <math.h>
#include <stddef.h>

static bool drop_current;
static unsigned current_count;
static uint8_t state_flags;
static int16_t motor1, motor2;
static bool send(void *ctx, uint16_t id, const void *data, uint8_t len)
{
    assert(!ctx && data && ((id==V2_STATE+1 && len==64) || (id==V2_READY+1 && len==48)));
    if (id==V2_STATE+1) state_flags=((const uint8_t *)data)[56];
    return true;
}
static bool current(void *ctx, int16_t m1, int16_t m2)
{
    assert(!ctx);
    ++current_count;
    if (drop_current) return false;
    motor1=m1; motor2=m2;
    return true;
}
static drive_app_t a;
static drive_sample_t sample={.calibrated=true,.amt_ok=true,.motors_ok=true};
static drive_v2_request_t request={1,1,2,1,0};
static drive_v2_commit_t commit={1,1,1,0};
static drive_v2_trajectory_t trajectory={.central_boot=1,.epoch=1,.sequence=1,.duration_us=5000};
static void apply(unsigned ms)
{
    commit.time_us=ms*1000;
    drive_rx(&a,ms,V2_TRAJECTORY+1,&trajectory,48);
    drive_rx(&a,ms,V2_COMMIT,&commit,24);
}
static void start(void)
{
    drive_init(&a,(drive_io_t){NULL,send,current},1,2);
    sample.bus[0].tec=0;
    sample.bus[1].off=false;
    request.flags=0;
    drive_rx(&a,0,V2_PREPARE+1,&request,32);
    trajectory.sequence=commit.sequence=1;
    trajectory.steer_mdeg=trajectory.wheel_rpm_milli=trajectory.wheel_accel_rpm_milli_s=0;
    apply(0);
    request.flags=1;
    drive_rx(&a,0,V2_PERMISSION+1,&request,32);
    drive_tick(&a,0,sample);
    assert(a.permitted && !motor1 && !motor2);
    trajectory.sequence=commit.sequence=2;
    trajectory.wheel_accel_rpm_milli_s=1000000;
    apply(1);
    drive_tick(&a,1,sample);
    assert(a.permitted && motor1>0 && motor2==-motor1);
}
static void restart_after_power_off(void)
{
    sample.steer_deg=0;
    trajectory.steer_rate_mdeg_s=trajectory.steer_accel_mdeg_s2=0;
    start();
    unsigned before=current_count;
    request.flags=0;
    drive_rx(&a,2,V2_PERMISSION+1,&request,32);
    assert(current_count==before+1 && !motor1 && !motor2);
    // Last feedback still cached by the receiver for 20 ms.
    for (unsigned t=2;t<20;t++) drive_tick(&a,t,sample);
    assert(current_count==before+1 && !a.permitted);
    sample.motors_ok=false;
    sample.bus[1].tec=128;
    sample.bus[1].passive=true;
    a.errors=1<<11;
    for (unsigned t=20;t<100;t++) drive_tick(&a,t,sample);
    assert(!a.errors && a.c620_recoveries==1 && drive_update_idle(&a));
    drive_rx(&a,100,V2_PREPARE+1,&request,32);
    assert(!a.prepared); // stale epoch
    request.epoch=trajectory.epoch=commit.epoch=2;
    drive_rx(&a,101,V2_PREPARE+1,&request,32);
    for (unsigned t=101;t<1800;t++) drive_tick(&a,t,sample);
    assert(a.prepared && !a.permitted && !a.errors);
    sample.motors_ok=true;
    for (unsigned t=1800;t<=1840;t++) {
        a.motor[0].good_ms=a.motor[1].good_ms=t;
        drive_tick(&a,t,sample);
        assert(!a.permitted && !motor1 && !motor2 && !(state_flags&V2_MOTORS));
    }
    assert(current_count==before+42);
    trajectory.sequence=commit.sequence=1;
    trajectory.wheel_accel_rpm_milli_s=0;
    apply(1841);
    request.flags=1;
    drive_rx(&a,1841,V2_PERMISSION+1,&request,32);
    assert(!a.permitted);
    sample.bus[1].tec=0;
    sample.bus[1].passive=false;
    drive_tick(&a,1845,sample);
    assert(!a.permitted && (state_flags&V2_MOTORS)==V2_MOTORS);
    drive_rx(&a,1845,V2_PERMISSION+1,&request,32);
    drive_tick(&a,1845,sample);
    assert(a.permitted && !a.errors);
    sample.bus[1].tec=96;
    for (unsigned t=1846;t<=1866;t++) drive_tick(&a,t,sample);
    assert(!a.permitted && a.errors==(1<<11) && !motor1 && !motor2);
    sample.motors_ok=false;
    sample.bus[1].off=true;
    drive_tick(&a,1867,sample);
    assert(a.errors==(1<<11) && !a.c620_recovering);
    sample.bus[1].off=false;
    sample.bus[1].tec=0;
    sample.bus[0].tec=96;
    for (unsigned t=1868;t<=1888;t++) drive_tick(&a,t,sample);
    assert(a.errors==(1<<11) && !a.permitted);
    sample.bus[0].tec=0;
    drive_tick(&a,1889,sample);
    assert(!a.errors && !a.permitted && !a.prepared);
}
int main(void)
{
    start();
    // A single late packet may not extend the command lease or move the target.
    trajectory.sequence=commit.sequence=3;
    commit.time_us=6000;
    drive_rx(&a,12,V2_TRAJECTORY+1,&trajectory,48);
    drive_rx(&a,12,V2_COMMIT,&commit,24);
    assert(a.committed_ms==1 && a.active.sequence==2 && a.missing==1);
    start();
    sample.bus[0].tec=1;
    drive_tick(&a,2,sample);
    assert(a.permitted && a.policy[0].transient_tec_events==1 && fabsf(a.output.wheel_rpm_command-1)<1e-5f);
    trajectory.sequence=commit.sequence=3;
    trajectory.steer_mdeg=2000;
    trajectory.wheel_rpm_milli=5000;
    apply(3);
    drive_tick(&a,3,sample);
    assert(fabsf(a.output.wheel_rpm_command-5)<.001f);
    for (int ms=4;ms<53;ms++) {
        drive_rx(&a,ms,V2_COMMIT,&commit,24);
        drive_tick(&a,ms,sample);
        assert(a.permitted);
        if (ms==32) assert(fabsf(a.output.wheel_rpm_command-10)<.001f);
        if (ms==33) assert(a.braking && a.output.wheel_rpm_command<10);
    }
    assert(a.controller.drive_accel_ff_current==0 && !a.output.wheel_rpm_command);
    drive_tick(&a,53,sample);
    assert(!a.permitted && !motor1 && !motor2 && (a.errors&(1<<10)));
    request.flags=0;
    drive_rx(&a,54,V2_PREPARE+1,&request,32);
    assert(!a.prepared);
    start();
    sample.bus[1].off=true;
    drive_tick(&a,2,sample);
    assert(!a.permitted && !motor1 && !motor2);
    start();
    sample.bus[0].tec=96;
    for (int ms=2;ms<=22;ms++) drive_tick(&a,ms,sample);
    assert(!a.permitted && !motor1 && !motor2);
    start();
    commit.sequence=3;
    drive_rx(&a,2,V2_COMMIT,&commit,24);
    assert(a.permitted && a.missing==1 && a.active.sequence==2);
    trajectory.sequence=3;
    apply(3); // late pair
    assert(a.active.sequence==2 && a.committed_ms==1);
    trajectory.sequence=commit.sequence=4;
    trajectory.wheel_rpm_milli=120000;
    trajectory.steer_mdeg=40000;
    apply(11);
    drive_tick(&a,11,sample);
    assert(a.permitted && a.output.wheel_rpm_command<=2 && a.controller.target.target_steer_deg<=.54f);
    start();
    sample.amt_ok=false;
    sample.rpm1=sample.rpm2=190;
    drop_current=true;
    drive_tick(&a,2,sample);
    assert(a.permitted && a.current.failures==1 && a.amt.failures==1 && fabsf(a.angle-.043636f)<.001f);
    drop_current=false;
    sample.amt_ok=true;
    sample.rpm1=sample.rpm2=0;
    drive_tick(&a,7,sample);
    assert(a.permitted && a.late_ticks==1);
    sample.amt_ok=false;
    drive_tick(&a,8,sample);
    sample.amt_ok=true;
    sample.steer_deg=12;
    drive_tick(&a,9,sample); // one inconsistent return is still unknown
    assert(a.permitted && a.amt.failures==3 && fabsf(a.angle)<.01f);
    sample.steer_deg=0;
    drive_tick(&a,10,sample);
    assert(a.permitted && a.amt.good_ms==10);
    for (int ms=11;ms<=30;++ms) {
        sample.amt_ok=false;
        drive_tick(&a,ms,sample);
        if (ms==18) assert(a.braking && a.permitted);
    }
    assert(!a.permitted);
    sample.amt_ok=true;
    start();
    drop_current=true;
    for(int ms=2;ms<=21;++ms) drive_tick(&a,ms,sample);
    assert(!a.permitted && a.timeouts==1);
    drop_current=false;
    sample.motors_ok=false;
    drive_tick(&a,22,sample);
    assert(!a.errors && a.timeouts==1 && drive_update_idle(&a));
    sample.motors_ok=true;
    start();
    // Neither a foreign epoch nor a late commit can extend the lease.
    trajectory.sequence=commit.sequence=3;
    trajectory.epoch=commit.epoch=2;
    apply(49);
    assert(a.active.sequence==2);
    trajectory.epoch=commit.epoch=1;
    drive_rx(&a,50,V2_TRAJECTORY+1,&trajectory,48);
    drive_rx(&a,51,V2_COMMIT,&commit,24);
    assert(!a.permitted && !motor1 && !motor2);
    start();
    trajectory.sequence=commit.sequence=3;
    trajectory.steer_rate_mdeg_s=120000;
    trajectory.steer_accel_mdeg_s2=600000;
    apply(2);
    drive_tick(&a,4,sample);
    assert(fabsf(a.controller.target.target_steer_deg-.2412f)<1e-5f);
    assert(fabsf(a.controller.target.steer_rate_ff_rpm-20.2f)<1e-5f);
    drive_tick(&a,7,sample);
    assert(a.controller.target.steer_rate_ff_rpm==0 && a.controller.target.steer_accel_ff_rpm_per_s==0);
    sample.steer_deg=121;
    drive_tick(&a,8,sample);
    assert(!a.permitted && !motor1 && !motor2 && a.errors==1);
    restart_after_power_off();
}
