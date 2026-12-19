#include "drive_v3_app.h"
#include <assert.h>
#include <math.h>
#include <stddef.h>

static int16_t motor1, motor2;
static bool reject_current, reject_state;
static uint32_t reported;
enum { BUS_ERROR = 1u<<11 };
static bool send(void *ctx, uint16_t id, const void *data, uint8_t len)
{
    assert(!ctx && data && ((id==V2_STATE+1 && len==64) || (id==V2_READY+1 && len==48)));
    if (id==V2_STATE+1) {
        if (reject_state) return false;
        const uint8_t *b=data;
        reported=b[60] | (uint32_t)b[61]<<8 | (uint32_t)b[62]<<16 | (uint32_t)b[63]<<24;
    }
    return true;
}
static bool current(void *ctx, int16_t m1, int16_t m2)
{
    assert(!ctx);
    motor1=m1; motor2=m2;
    return !reject_current;
}
static drive_app_t a;
static drive_sample_t sample={.calibrated=true,.amt_ok=true,.motors_ok=true};
static drive_v2_request_t request={1,1,2,1,0};
static drive_v2_commit_t commit={1,1,1,0};
static drive_v2_trajectory_t trajectory={.central_boot=1,.epoch=1,.sequence=1,.duration_us=5000};
static void apply(unsigned ms)
{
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
static void test_idle_bus(void)
{
    start();
    request.flags=0;
    drive_rx(&a,2,V2_PERMISSION+1,&request,32);
    assert(drive_update_idle(&a));
    reject_current=true;
    for (unsigned ms=2;ms<=5;ms++) drive_tick(&a,ms,sample);
    assert(reported==BUS_ERROR && !motor1 && !motor2);
    drive_sample_t idle=sample;
    idle.motors_ok=false;
    drive_tick(&a,10,idle);
    assert(!reported && drive_update_idle(&a));
    reject_current=false;
    request.flags=1;
    drive_rx(&a,11,V2_PERMISSION+1,&request,32);
    assert(!a.permitted);

    // A full TX queue must not swallow an idle event.
    reject_current=reject_state=true;
    drive_tick(&a,12,sample);
    drive_tick(&a,15,idle);
    assert(!reported);
    reject_current=reject_state=false;
    drive_tick(&a,20,idle);
    assert(reported==BUS_ERROR);
    drive_tick(&a,25,idle);
    assert(!reported);

    // Continuous C620 degradation stays visible until the bus recovers.
    idle.bus[1].passive=true;
    for (unsigned ms=26;ms<=50;ms++) drive_tick(&a,ms,idle);
    assert(reported==BUS_ERROR);
    idle.bus[1].passive=false;
    drive_tick(&a,55,idle);
    assert(!reported && drive_update_idle(&a));
    idle.bus[1].off=true;
    drive_tick(&a,56,idle);
    idle.bus[1].off=false;
    drive_tick(&a,60,idle);
    assert(reported==BUS_ERROR);

    // Preparation is already a live session, even before permission.
    drive_init(&a,(drive_io_t){NULL,send,current},1,2);
    request.flags=0;
    drive_rx(&a,0,V2_PREPARE+1,&request,32);
    assert(a.prepared && !a.permitted);
    reject_current=true;
    drive_tick(&a,1,sample);
    reject_current=false;
    drive_tick(&a,5,idle);
    assert(reported==BUS_ERROR && drive_update_idle(&a));

    start();
    reject_current=true;
    drive_tick(&a,2,sample);
    reject_current=false;
    drive_tick(&a,5,idle);
    assert(reported==BUS_ERROR && drive_update_idle(&a));

    start();
    drive_rx(&a,2,V2_ESTOP,NULL,0);
    idle.bus[0].tec=96;
    for (unsigned ms=3;ms<=25;ms++) drive_tick(&a,ms,idle);
    drive_tick(&a,30,sample);
    assert(reported==BUS_ERROR && a.estop && drive_update_idle(&a));
}

int main(void)
{
    test_idle_bus();
    start();
    sample.bus[0].tec=1;
    drive_tick(&a,2,sample);
    assert(a.permitted && a.policy[0].transient_tec_events==1 && fabsf(a.output.wheel_rpm_command-1)<1e-5f);
    trajectory.sequence=commit.sequence=3;
    trajectory.steer_mdeg=30000;
    trajectory.wheel_rpm_milli=100000;
    apply(3);
    drive_tick(&a,3,sample);
    assert(fabsf(a.output.wheel_rpm_command-100)<.001f);
    for (int ms=4;ms<53;ms++) {
        drive_rx(&a,ms,V2_COMMIT,&commit,24);
        drive_tick(&a,ms,sample);
        assert(a.permitted);
    }
    assert(a.controller.drive_accel_ff_current==0 && fabsf(a.output.wheel_rpm_command-105)<.001f);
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
    assert(!a.permitted && (a.errors&(1<<9)));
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
    drive_tick(&a,2,sample);
    assert(!a.permitted && !motor1 && !motor2);
}
