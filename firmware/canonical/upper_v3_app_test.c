#include "upper_v3_app.h"
#include <assert.h>

static unsigned states;
static int z, r, pulse;
static bool active;
static can1_payload_t observed;
static void actuate(bool enabled, int16_t up, int16_t out, uint16_t us)
{
    active=enabled; z=up; r=out; pulse=us;
}
static bool send(uint16_t id, const uint8_t *d)
{
    ++states;
    return id==CAN1_UPPER_STATE && can1_decode(id,d,8,&observed);
}
static void goal(upper_app_t *a, unsigned ms, uint8_t flags, uint8_t grip)
{
    can1_payload_t p={.goal={-100,500,-1800,grip,flags}};
    uint8_t d[8];
    assert(can1_encode(CAN1_UPPER_GOAL,&p,d));
    assert(upper_rx(a,ms,CAN1_UPPER_GOAL,d,8));
}
int main(void)
{
    upper_app_t a;
    assert(upper_app_init(&a,(upper_io_t){actuate,send},0));
    upper_feedback_t m={0,0,-1800,0};
    goal(&a,0,CAN1_ENABLE|CAN1_HOME,0);
    upper_tick(&a,0,m,0,0,true);
    assert(active && z>0 && !pulse);
    for (int i=1;i<=950;i++) {
        if (i==10) m.limits=UPPER_Z_MAX;
        if (i==20) m.limits=UPPER_R_MIN;
        if (i==30) { m.limits|=UPPER_Z_MIN; m.z_01mm=-1560; m.r_01mm=-650; }
        if (i==40 || (i<=900 && i%20==0 && i>=40) || i==480)
            goal(&a,i,CAN1_ENABLE,i<480 ? CAN1_GRIP_OPEN : CAN1_GRIP_CLOSE);
        upper_tick(&a,i,m,0,0,i!=11);
        if (i==11) assert(active && a.feedback.failures==1);
        if (i==12) assert(r<0 && !pulse);
        if (i==24) assert(a.z.v_ref<0);
        if (i==40) assert(pulse==525 && !r && (observed.state.state_guard&UPPER_GUARD));
        if (i==470) assert(pulse==1600 && a.z.v_ref>0);
    }
    assert(pulse==500 && states==48 && !a.drops && observed.state.z_01mm==-1560);
    for (int i=951;i<=1050;i++) upper_tick(&a,i,m,0,0,true);
    assert(!active && !pulse && !z && !r);
    goal(&a,1051,CAN1_ENABLE|CAN1_HOME,0);
    for (int i=1051;i<=1060;i++) upper_tick(&a,i,m,0,0,true);
    assert(!active);
    uint8_t wire[8]={0};
    assert(!upper_rx(&a,1061,CAN1_UPPER_GOAL,wire,7));
    assert(!upper_rx(&a,1061,CAN1_UPPER_GOAL,wire,8));
    goal(&a,1062,CAN1_ENABLE|CAN1_HOME,0);
    for (int i=1062;i<=1070;i++) upper_tick(&a,i,m,0,0,true);
    assert(active);
    wire[7]=CAN1_ESTOP;
    assert(!upper_rx(&a,1071,CAN1_UPPER_GOAL,wire,8));
    assert(!active && !pulse && !r && !z);
}
