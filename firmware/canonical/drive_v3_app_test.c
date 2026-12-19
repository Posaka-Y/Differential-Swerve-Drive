#include "drive_v3_app.h"
#include <assert.h>
#include <math.h>
#include <stddef.h>

static int16_t motor1, motor2;
static bool send(void *ctx, uint16_t id, const void *data, uint8_t len)
{
    assert(!ctx && data && ((id==V2_STATE+1 && len==64) || (id==V2_READY+1 && len==48)));
    return true;
}
static bool current(void *ctx, int16_t m1, int16_t m2)
{
    assert(!ctx);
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
int main(void)
{
    drive_init(&a,(drive_io_t){NULL,send,current},1,2);
    assert(a.controller.config.moving_angle_kp_rpm_per_deg==1);
    assert(a.controller.config.drive_coulomb_ff_current==0);
    drive_init_v2_tune(&a,a.io,1,2);
    unit_controller_t *u=&a.controller;
    assert(u->config.mode_integral_limit==1200 && u->config.drive_mode_integral_limit==2400);
    assert(u->config.angle_kp_rpm_per_deg==5.5f && u->config.moving_angle_kp_rpm_per_deg==4.9f);
    assert(u->config.steer_position_friction_gain==0 && u->config.drive_integral_floor_current==0);
    assert(u->steer_gain_knots[0].mode_kp==92);
    for (int i=1;i<UNIT_STEER_GAIN_KNOT_COUNT;i++) {
        const unit_steer_gain_knot_t *k=&u->steer_gain_knots[i];
        assert(fabsf(k->mode_kp-128.8f)<.001f && k->brake_kp_multiplier==1.35f);
        assert(k->accel_ff_gain==1 && k->decel_ff_gain==1 && k->mode_ki==50);
    }
    // 11 motor-mode rpm, wheel above 30 rpm. Ki=50 x 8 while stuck.
    a.prepared=a.committed=a.permitted=true;
    drive_tick(&a,0,sample);
    a.active.wheel_rpm_milli=32000;
    drive_tick(&a,1,sample);
    assert(fabsf(u->drive_mode_integral-4.4f)<.001f);
    assert(motor1==1084 && motor2==-motor1);
    a.active.steer_mdeg=30000;
    drive_tick(&a,2,sample);
    assert(a.output.torque_scaling_active && motor1==4000);
    drive_tick(&a,50,sample);
    assert(!a.permitted && !motor1 && !motor2 && !u->drive_mode_integral);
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
