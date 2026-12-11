#include "control/drive_rc.h"
#include "sensor_codec.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
static drive_rc_t r;static drive_closed_t c;
static uint8_t prep[32],target[48],commit[24],enable[32];
static drive_jog_inputs_t in={true,true,true,0,0,0};
#ifndef RC_DRIVE_COULOMB_FF
#define RC_DRIVE_COULOMB_FF 600
#endif
static void setup(uint32_t now){
 drive_rc_init(&r,7);drive_closed_init(&c);memset(prep,0,32);sensor_put64(prep,10);sensor_put64(prep+8,1);sensor_put64(prep+16,7);sensor_put32(prep+24,1);
 assert(drive_rc_prepare(&r,&c,prep,now));
 memset(target,0,48);sensor_put64(target,10);sensor_put64(target+8,1);sensor_put32(target+16,1);sensor_put32(target+20,20000);
 memset(commit,0,24);sensor_put64(commit,10);sensor_put64(commit+8,1);sensor_put32(commit+16,1);
 memcpy(enable,prep,32);sensor_put32(enable+28,1);
 assert(drive_rc_stage(&r,target,now));assert(drive_rc_commit(&r,&c,commit,now));assert(drive_rc_permission(&r,enable,now,&in));
}
int main(void){
 int16_t a,b;setup(100);
#ifdef SIMSYNC_ANGLE_KP
 assert(c.controller.config.angle_kp_rpm_per_deg == SIMSYNC_ANGLE_KP);
 assert(c.controller.config.moving_angle_kp_rpm_per_deg == (float)SIMSYNC_MOVING_ANGLE_KP);
 assert(c.controller.steer_gain_knots[0].mode_kp == SIMSYNC_RATE_KP);
#ifdef SIMSYNC_ACCEL_FF
 assert(c.controller.config.steer_accel_ff_current_per_mode_rpm_per_s == SIMSYNC_ACCEL_FF);
#endif
 assert(c.controller.config.steer_decel_ff_current_per_mode_rpm_per_s == SIMSYNC_BRAKE_FF);
 for (unsigned i = 1; i < UNIT_STEER_GAIN_KNOT_COUNT; ++i)
     assert(fabsf(c.controller.steer_gain_knots[i].mode_kp -
                  (float)(SIMSYNC_RATE_KP * SIMSYNC_FAST_RATE_KP_MULTIPLIER)) < .001f);
#endif
 assert(c.controller.config.drive_mode_integral_limit==2400);
 assert(c.controller.config.mode_integral_limit==1200);
 assert(c.controller.config.current_limit==4000);
 assert(c.controller.config.drive_onset_integral_clamp_current==1200&&c.controller.config.drive_coulomb_ff_current==RC_DRIVE_COULOMB_FF&&c.controller.config.drive_stuck_ki_multiplier==8);
 drive_rc_step(&r,&c,101,1,&in,&a,&b);assert(c.active&&a==0&&b==0);
 drive_rc_step(&r,&c,150,1,&in,&a,&b);assert(!c.active&&!r.prepared&&a==0&&b==0);
 assert(!drive_rc_prepare(&r,&c,prep,151));assert(!drive_rc_commit(&r,&c,commit,151));assert(!drive_rc_permission(&r,enable,151,&in));
 sensor_put64(prep+8,2);assert(drive_rc_prepare(&r,&c,prep,152));assert(!drive_rc_stage(&r,target,101));
 /* dev6: COMMIT without its TRAJECTORY is ignored (hold), only the 50ms lease stops. */
 setup(100);sensor_put32(commit+16,2);assert(!drive_rc_commit(&r,&c,commit,101));assert(r.prepared&&r.permitted&&r.applied_sequence==1);
 drive_rc_step(&r,&c,149,1,&in,&a,&b);assert(c.active);drive_rc_step(&r,&c,150,1,&in,&a,&b);assert(!c.active&&r.reason==JOG_LINK);
 /* a later complete pair recovers before the lease expires */
 setup(100);sensor_put32(commit+16,2);assert(!drive_rc_commit(&r,&c,commit,110));
 sensor_put32(target+16,3);assert(drive_rc_stage(&r,target,120));sensor_put32(commit+16,3);assert(drive_rc_commit(&r,&c,commit,120));
 drive_rc_step(&r,&c,160,1,&in,&a,&b);assert(c.active&&r.applied_sequence==3);
 setup(100);sensor_put32(target+16,2);sensor_put32(target+36,1400001);assert(!drive_rc_stage(&r,target,101));
 setup(100);sensor_put32(target+16,2);assert(drive_rc_stage(&r,target,101));assert(!drive_rc_stage(&r,target,119));assert(r.staged_at==101);
 setup(100);in.sensors=false;drive_rc_step(&r,&c,101,1,&in,&a,&b);assert(!r.permitted&&!c.active);in.sensors=true;
 setup(0xfffffff0U);drive_rc_step(&r,&c,0x21,1,&in,&a,&b);assert(c.active);drive_rc_step(&r,&c,0x22,1,&in,&a,&b);assert(!c.active);
 setup(100);drive_rc_stop(&r,&c,JOG_STOP);assert(!drive_rc_prepare(&r,&c,prep,101));sensor_put64(prep+8,2);assert(drive_rc_prepare(&r,&c,prep,102));
 memcpy(enable,prep,32);sensor_put32(enable+28,1);assert(!drive_rc_permission(&r,enable,103,&in));
 drive_rc_init(&r,7);drive_closed_init(&c);sensor_put64(prep+16,8);assert(!drive_rc_prepare(&r,&c,prep,0));
 setup(100);sensor_put32(target+16,2);assert(drive_rc_stage(&r,target,101));sensor_put32(commit+16,2);assert(!drive_rc_commit(&r,&c,commit,121));assert(r.prepared&&r.applied_sequence==1);
 setup(100);sensor_put32(target+16,2);sensor_put32(target+36,1364364);assert(drive_rc_stage(&r,target,101));sensor_put32(commit+16,2);assert(drive_rc_commit(&r,&c,commit,101));
 in.rpm1=8911;in.rpm2=-8911;drive_rc_step(&r,&c,102,1,&in,&a,&b);assert(c.active&&a<=4000&&a>=-4000&&b<=4000&&b>=-4000);
 in.rpm1=10000;drive_rc_step(&r,&c,103,1,&in,&a,&b);assert(!c.active&&a==0&&b==0);in.rpm1=in.rpm2=0;
 setup(100);in.link=false;assert(drive_rc_streaming(&r,false));drive_rc_step(&r,&c,101,1,&in,&a,&b);assert(c.active);
 drive_rc_stop(&r,&c,JOG_STOP);assert(!drive_rc_streaming(&r,false));assert(drive_rc_streaming(&r,true));in.link=true;
 setup(100);assert(!drive_rc_commit(&r,&c,commit,125));assert(r.committed_at==100);drive_rc_step(&r,&c,150,1,&in,&a,&b);assert(!c.active);
 /* Cosine alignment replaces the hard 15deg wheel cut (steer+travel together). */
 assert(drive_rc_alignment_scale(0)==1.0f);
 assert(fabsf(drive_rc_alignment_scale(20)-0.93969f)<1e-3f&&fabsf(drive_rc_alignment_scale(-60)-0.5f)<1e-3f);
 assert(drive_rc_alignment_scale(90)==0&&drive_rc_alignment_scale(135)==0);
 assert(fabsf(drive_rc_alignment_scale(350)-drive_rc_alignment_scale(-10))<1e-5f&&drive_rc_alignment_scale(NAN)==0);
 for(int e=-89;e<=89;++e)assert(fabsf(drive_rc_alignment_scale((float)e)-cosf((float)e*0.01745329252f))<2e-4f);
 setup(100);assert(c.controller.config.steer_max_rpm==90&&c.controller.config.steer_accel_rpm_per_s==480&&c.controller.config.wheel_accel_rpm_per_s==2000);
 /* 20deg behind the reference: wheel still driven (was forced to 0 above 15deg). */
 sensor_put32(target+16,2);sensor_put32(target+24,20000);sensor_put32(target+36,100000);assert(drive_rc_stage(&r,target,101));
 sensor_put32(commit+16,2);assert(drive_rc_commit(&r,&c,commit,101));
 for(uint32_t t=102;t<140;++t)drive_rc_step(&r,&c,t,1,&in,&a,&b);
 assert(c.active&&fabsf(c.controller.target.target_wheel_rpm-100*0.93969f)<0.5f);
 /* dev12: high-response wire bounds accept 270deg/s,1440deg/s2,1000rpm/s; reject beyond 2x. */
 setup(100);sensor_put32(target+16,2);sensor_put32(target+28,270000);sensor_put32(target+32,1440000);sensor_put32(target+40,1000000);assert(drive_rc_stage(&r,target,101));
 setup(100);sensor_put32(target+16,2);sensor_put32(target+28,540001);assert(!drive_rc_stage(&r,target,101));
 setup(100);sensor_put32(target+16,2);sensor_put32(target+32,-2880001);assert(!drive_rc_stage(&r,target,101));
 puts("drive_rc_test PASS: lost-trajectory hold, lease stop, recovery, timeout, stale epoch, missing COMMIT, bounds, duplicate, sensor loss, clock wrap, explicit rearm, wrong boot, cosine alignment");return 0;
}
