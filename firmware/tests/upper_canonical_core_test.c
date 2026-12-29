#include "upper_canonical_core.h"
#include "generated/robot_constants.h"
#include <assert.h>

int main(void)
{
    upper_core_t c;
    assert(!upper_init(&c,INT16_MAX));
    assert(upper_init(&c,0));
    upper_feedback_t m = {-100,100,-1000,0};
    can1_upper_goal_t g = {INT16_MAX,INT16_MAX,INT16_MIN,CAN1_GRIP_OPEN,CAN1_ENABLE};
    assert(!upper_step(&c,&g,m).enabled);
    g.flags |= CAN1_HOME;
    upper_output_t o = upper_step(&c,&g,m);
    assert(o.z_01mm == DSD_UPPER_BODY_URDF_LIMITS_Z_M_1*10000 && o.r_01mm == m.r_01mm);
    m.limits = UPPER_Z_MAX;
    m.z_01mm = o.z_01mm;
    upper_step(&c,&g,m);
    o = upper_step(&c,&g,m);
    assert(o.r_01mm == DSD_UPPER_BODY_URDF_LIMITS_R_M_0*10000 && o.z_01mm == m.z_01mm);
    m.r_01mm = o.r_01mm;
    m.limits = UPPER_R_MIN;
    upper_step(&c,&g,m);
    o = upper_step(&c,&g,m);
    assert(o.z_01mm == DSD_UPPER_BODY_URDF_LIMITS_Z_M_0*10000);
    m.z_01mm = o.z_01mm;
    m.limits |= UPPER_Z_MIN;
    upper_step(&c,&g,m);
    assert(upper_step(&c,&g,m).state.state_guard == UPPER_READY);
    g.flags = CAN1_ENABLE;
    o = upper_step(&c,&g,m);
    assert(o.r_01mm == m.r_01mm && (o.state.state_guard & UPPER_GUARD));
    assert(o.pulse_us == DSD_UPPER_BODY_J601_CLOSE_US + DSD_UPPER_BODY_J601_SLEW_US_PER_10MS);
    m.z_01mm = 1;
    m.limits = 0;
    for (int i = 0; i < 100; ++i) o = upper_step(&c,&g,m);
    assert(o.pulse_us == DSD_UPPER_BODY_J601_OPEN_US && o.r_01mm == DSD_UPPER_BODY_URDF_LIMITS_R_M_1*10000);
    assert(o.theta_01deg == DSD_UPPER_BODY_URDF_LIMITS_THETA_DEG_0*10);
    g.gripper_cmd = CAN1_GRIP_CLOSE;
    m.r_01mm = 1;
    g.z_01mm = -10;
    o = upper_step(&c,&g,m);
    assert(o.z_01mm == 0 && (o.state.state_guard & UPPER_GUARD));
    assert(o.pulse_us == DSD_UPPER_BODY_J601_OPEN_US - DSD_UPPER_BODY_J601_SLEW_US_PER_10MS);
    g.flags |= CAN1_ESTOP;
    assert(!upper_step(&c,&g,m).enabled);
    g.flags = CAN1_ENABLE;
    assert(!upper_step(&c,&g,m).enabled && !upper_step(&c,0,m).enabled);
    g.flags |= CAN1_HOME;
    assert(!upper_step(&c,&g,m).enabled); // reconnect with held home
    g.flags = CAN1_ENABLE;
    assert(!upper_step(&c,&g,m).enabled);
    g.flags |= CAN1_HOME;
    assert(upper_step(&c,&g,m).enabled);
    m.limits = UPPER_Z_MAX|UPPER_Z_MIN;
    assert(!upper_step(&c,&g,m).enabled);
}
