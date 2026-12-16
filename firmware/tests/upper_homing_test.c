/* Deterministic closed loop through actual CAN payloads; units match the URDF. */
#ifdef NDEBUG
#undef NDEBUG
#endif
#include "home_drive.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#define TAU 6.28318530718f

/* Bench-only values. Electrical trip points and motor polarity are synthetic. */
static const HomeDriveConfig motors[] = {
    {1,0x101,1,-1,25,45,8, 8,6,0,1},
    {2,0x102,2, 1,25,45,8, 60,10,.2f,1},
    {0x200,0x203,3,-1,0,0,0, 80,20,0,1}
};
static const HomeSettings settings[] = {
    {-359.6f*TAU/360.f,.12f,.03f,.4f,.025f,.5f,18},
    {.03f,.04f,.012f,.25f,.008f,.08f,12},
    {.035f,.04f,.012f,.25f,.008f,.09f,12}
};
static const float units[] = {32.f/90.f, .096f/TAU, .018f};
static unsigned mapped(float v, float max, unsigned mask)
{
    return (unsigned)lroundf((v/max+1)*.5f*mask);
}

static void feedback(HomeDrive *d, float p[], float v[], uint32_t now)
{
    for (unsigned i = 0; i < HOME_AXES; ++i) {
        const HomeDriveConfig *m = &motors[i];
        HomeCanFrame f = {.id=m->feedback_id,.dlc=8};
        float shaft = p[i]/units[i]*m->sign;
        float speed = v[i]/units[i]*m->sign;
        if (i == HOME_R) {
            unsigned raw = (unsigned)lroundf(shaft*36.f/TAU*8192.f) & 8191u;
            uint16_t rpm = (uint16_t)(int16_t)lroundf(speed*36.f*60.f/TAU);
            f.data[0] = raw>>8; f.data[1] = (uint8_t)raw;
            f.data[2] = rpm>>8; f.data[3] = (uint8_t)rpm;
        } else {
            unsigned pos = mapped(shaft,m->pmax,65535), vel = mapped(speed,m->vmax,4095);
            f.data[0] = 0x10 | m->node;
            f.data[1] = pos>>8; f.data[2] = (uint8_t)pos;
            f.data[3] = vel>>4; f.data[4] = (uint8_t)(vel<<4);
        }
        assert(home_drive_receive(d,&f,now));
    }
}

static void run(bool start_pressed)
{
    HomeDrive d;
    assert(home_drive_init(&d,motors));
    assert(arm_home_begin(&d.home,settings));
    float p[] = {settings[0].edge_coordinate+.12f, start_pressed ? .031f : -.005f, -.005f}, v[] = {0,0,0};
    float origin[] = {p[0],p[1],p[2]};
    unsigned touch[HOME_AXES] = {0}, ticks;
    HomeCanFrame frames[HOME_AXES];
    uint32_t now = UINT32_MAX-6000; /* exercise the microsecond timer wrap */
    for (ticks = 0; ticks < 50000; ++ticks) {
        now += 1000;
        uint8_t contacts = (p[0] <= settings[0].edge_coordinate ? 1u : 0u) |
                           (p[1] >= .03f ? 8u : 0u) | (p[2] >= .035f ? 16u : 0u);
        float displacement[] = {p[0]-origin[0],p[1]-origin[1],p[2]-origin[2]};
        feedback(&d,displacement,v,now);
        enum HomePhase phase = d.home.phase;
        enum HomeAxis axis = arm_home_axis(&d.home);
        float last = d.home.command;
        if (!home_drive_tick(&d,contacts,true,.001f,now,frames)) break;
        if (d.home.phase == HOME_CONFIRM && phase != HOME_CONFIRM) {
            assert(d.home.command == 0);
            ++touch[axis];
        }
        if (phase == d.home.phase && d.home.command != 0)
            assert(fabsf(d.home.command-last) <= settings[axis].acceleration*.00101f);
        for (unsigned i = 0; i < HOME_AXES; ++i) {
            assert(frames[i].id == motors[i].tx_id && frames[i].dlc == 8);
            const uint8_t *b = frames[i].data;
            float effort;
            if (i == HOME_R) {
                assert(b[0] == 0 && b[1] == 0 && b[2] == 0 && b[3] == 0 && b[6] == 0 && b[7] == 0);
                effort = (int16_t)(b[4]*256+b[5])*.001f;
            } else {
                assert(b[4] == 0 && b[5] == 0 && (b[6] >> 4) == 0);
                effort = ((float)((b[6]&15)*256+b[7])/2047.5f-1.f)*motors[i].tmax;
            }
            effort *= motors[i].sign;
            assert(fabsf(effort) <= motors[i].effort_limit+.002f);
            /* Simple inertial axis; Z has a gravity load matched to the bench bias. */
            v[i] += .001f*((effort-motors[i].bias)*(i == HOME_THETA ? 8.f : 2.f) - 2.f*v[i]);
            p[i] += .001f*v[i];
        }
    }
    if (d.home.phase != HOME_DONE) fprintf(stderr,"phase %d axis %d ticks %u\n",d.home.phase,d.home.index,ticks);
    assert(d.home.phase == HOME_DONE);
    for (unsigned i = 0; i < HOME_AXES; ++i) {
        float q;
        assert(touch[i] == 2);
        assert(arm_home_position(&d.home,i,&d.enc[i],now,&q));
        assert(fabsf(q-p[i]) < .002f);
        assert(frames[i].dlc == 0);
    }
    const float target[] = {-.29740159f, .17343785f, .38609175f};
    ArmPath path;
    assert(home_drive_plan_tip(&d,now,0,target,&path));
    assert(path.count >= 2 && fabsf(path.waypoint[0].theta-p[0]) < .002f);
    assert(!home_drive_plan_tip(&d,now+11000,0,target,&path) && !path.count);
    ArmObstacle blocked = {{-1,-1,-1},{1,1,1}};
    assert(!home_drive_plan_tip_near(&d,now,0,target,&blocked,1,&path) && !path.count);
    float low = p[2]-.03f, high = p[2]+.04f, command;
    assert(arm_home_limit_velocity(&d.home,HOME_R,&d.enc[2],now,16,low,high,0,.1f,.001f,&command));
    assert(command == 0); /* R retract contact blocks positive URDF motion */
    assert(arm_home_limit_velocity(&d.home,HOME_R,&d.enc[2],now,16,low,high,0,-.1f,.001f,&command));
    assert(command < 0 && command >= -.000251f);
    float q;
    assert(arm_home_position(&d.home,HOME_R,&d.enc[2],now,&q));
    assert(arm_home_limit_velocity(&d.home,HOME_R,&d.enc[2],now,0,low,q+.001f,.1f,.1f,.001f,&command));
    assert(command > 0 && command < .023f);
    assert(!arm_home_limit_velocity(&d.home,HOME_R,&d.enc[2],now,48,low,high,0,.1f,.001f,&command));
    assert(command == 0);
    assert(!home_drive_tick(&d,0,false,.001f,now,frames));
    assert(d.home.phase == HOME_FAULT);
    assert(!home_drive_plan_tip(&d,now,0,target,&path) && !path.count);
    assert(!home_drive_tick(&d,0,true,.001f,now,frames));
    printf("three axes, initially pressed=%d, %u ticks, six captures\n",start_pressed,ticks);
}

static void encoder_vectors(void)
{
    HomeEncoder r = {0}, dm = {0};
    uint8_t frame[] = {0x1f,0xff,0x08,0x70,0,0,0,0}; /* 2160 rotor rpm */
    assert(home_feedback(&r,HOME_R,-1,3,0,0,frame,1000));
    assert(r.rotor_rpm == 2160 && r.output_rpm == 60);
    assert(fabsf(r.joint_speed + .036f*3.14159265f) < 1e-6f);
    frame[0] = frame[1] = 0;
    assert(home_feedback(&r,HOME_R,-1,3,0,0,frame,2000));
    assert(r.rotor_counts == 1 && r.joint < 0);
    frame[0] = 31; frame[1] = 255;
    assert(home_feedback(&r,HOME_R,-1,3,0,0,frame,3000));
    assert(r.rotor_counts == 0);
    assert(!home_feedback(&r,HOME_R,-1,3,0,0,frame,5000)); /* ambiguous 2 ms gap */
    frame[0] = 0x11; frame[1] = 0xbf; frame[2] = 0xff;
    frame[3] = 0xff; frame[4] = 0xf0;
    assert(home_feedback(&dm,HOME_Z,1,1,2*TAU,TAU,frame,1000));
    assert(fabsf(dm.joint-.096f) < .00001f);
    assert(fabsf(dm.output_rpm-60.f) < .0001f);
    assert(fabsf(dm.rotor_rpm-60.f*3591.f/187.f) < .001f);
    frame[0] = 0x81; /* drive overvoltage */
    assert(!home_feedback(&dm,HOME_Z,1,1,2*TAU,TAU,frame,2000));
}

static void switch_failures(void)
{
    HomeDrive d;
    HomeCanFrame frames[3];
    float p[3] = {0}, v[3] = {0};
    HomeSettings short_test[3] = {settings[0],settings[1],settings[2]};
    short_test[HOME_Z].phase_timeout = .08f;
    for (unsigned stuck = 0; stuck <= 1; ++stuck) {
        assert(home_drive_init(&d,motors) && arm_home_begin(&d.home,short_test));
        for (unsigned k = 1; k < 150; ++k) {
            feedback(&d,p,v,1000*k);
            if (!home_drive_tick(&d,stuck ? 8 : 0,true,.001f,1000*k,frames)) break;
            assert(d.home.phase != HOME_DONE);
        }
        assert(d.home.phase == HOME_FAULT && d.home.command == 0);
        for (unsigned i=0;i<3;++i) assert(!frames[i].dlc);
    }
    assert(home_drive_init(&d,motors) && arm_home_begin(&d.home,settings));
    feedback(&d,p,v,1000);
    assert(home_drive_tick(&d,8,true,.001f,1000,frames));
    feedback(&d,p,v,2000);
    assert(home_drive_tick(&d,0,true,.001f,2000,frames)); /* switch chatter */
    assert(d.home.phase == HOME_CONFIRM && d.home.command == 0);
    unsigned t = ((frames[1].data[6]&15)*256u)+frames[1].data[7];
    float torque = ((float)t/2047.5f-1)*motors[1].tmax;
    assert(torque <= motors[1].bias && torque > motors[1].bias-.02f);
    /* A disappearing contact cannot keep the drive in debounce for seconds. */
    for (unsigned k=3;k<36;++k) {
        feedback(&d,p,v,k*1000);
        if (!home_drive_tick(&d,0,true,.001f,k*1000,frames)) break;
    }
    assert(d.home.phase == HOME_FAULT);
}

static void vertical_ramp(void)
{
    ArmHoming h={.phase=HOME_DONE};
    h.cfg[HOME_Z].acceleration=.02f;
    HomeEncoder e={.initialized=true,.stamp_us=1000};
    float out=0;
    const float low=-.157242f, high=.201508f;
    for (int sign=-1;sign<=1;sign+=2) {
        float top=sign>0 ? .010f : .005f;
        float v=sign*top;
        for (int mm=31;mm>=15;--mm) {
            e.joint=sign>0 ? high-mm*.001f : low+mm*.001f;
            assert(arm_z_ramp_velocity(&h,&e,1000,0,low,high,v,v,.004f,&out));
            assert(fabsf(out-v*fminf(1,(mm-15)/15.f))<1e-6f);
        }
        e.joint=sign>0 ? high-.016f : low+.016f;
        e.joint_speed=v;
        if (sign>0) assert(!arm_z_ramp_velocity(&h,&e,1000,0,low,high,v,v,.004f,&out));
        e.joint_speed=0;
    }
    assert(!arm_z_ramp_velocity(&h,&e,1000,8,low,high,0,.01f,.004f,&out));
    assert(!arm_z_ramp_velocity(&h,&e,12000,0,low,high,0,.01f,.004f,&out));
    h.phase=HOME_IDLE;
    assert(!arm_z_ramp_velocity(&h,&e,1000,0,low,high,0,.01f,.004f,&out));
    assert(out==0);
}

int main(void)
{
    vertical_ramp();
    encoder_vectors();
    switch_failures();
    run(false);
    run(true);
    HomeDrive d;
    HomeCanFrame frames[3];
    float p[3] = {0}, v[3] = {0};
    assert(home_drive_init(&d,motors) && arm_home_begin(&d.home,settings));
    feedback(&d,p,v,500);
    assert(!home_drive_tick(&d,12,true,.001f,500,frames)); /* both Z contacts */
    assert(d.home.phase == HOME_FAULT);
    assert(arm_home_begin(&d.home,settings));
    assert(!home_drive_tick(&d,0,true,.001f,11000,frames)); /* stale */
    HomeCanFrame bad = {.id=motors[1].feedback_id,.dlc=7};
    assert(!home_drive_receive(&d,&bad,11000));
    assert(!home_drive_tick(&d,0,true,.001f,11000,frames) && d.input_fault);
    puts("PASS");
}
