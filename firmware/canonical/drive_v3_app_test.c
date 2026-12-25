#include "drive_v3_app.h"
#include "generated/robot_constants.h"
#include <assert.h>
#include "control/c620_rpm_guard.h"
#include <math.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>

static unsigned frames;
static drive_v2_current_t latest;

static int16_t motor1, motor2;
static bool reject_current, reject_state;
static uint32_t reported;
enum { BUS_ERROR = 1u<<11 };
static bool send(void *ctx, uint16_t id, const void *data, uint8_t len)
{
    if (id==V2_CURRENT+1) {
        assert(len==16 && data);
        memcpy(&latest,data,len);
        assert(latest.time_us%20000==12000);
        ++frames;
        return false; /* diagnostics must never trip the drive */
    }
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
    trajectory.steer_rate_mdeg_s=trajectory.steer_accel_mdeg_s2=0;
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

static void test_hold(void)
{
    start();
    unit_controller_t *u=&a.controller;
    unit_controller_reset(u);
    u->profiled=1;
    unit_controller_set_target(u,0,0);
    unit_measurement_t m={.steer_deg=.1f};
    u->drive_mode_integral=800;
    for (int i=0;i<179;i++) unit_controller_update(u,&m,.001f,&a.output);
    assert(!u->holding);
    u->steer_mode_integral=50;
    unit_controller_update(u,&m,.001f,&a.output);
    assert(u->holding && a.output.steer_mode_target_rpm==0);
    m.steer_deg=.6f;
    m.motor1_rpm=m.motor2_rpm=-.1f;
    for (int i=0;i<450;i++) unit_controller_update(u,&m,.001f,&a.output);
    assert(u->holding && u->steer_mode_integral==50);
    assert(u->drive_mode_integral>290 && u->drive_mode_integral<300);
    m.motor1_rpm=m.motor2_rpm=.5f;
    for (int i=0;i<20;i++) unit_controller_update(u,&m,.001f,&a.output);
    assert(u->steer_mode_integral<50 && u->steer_mode_integral>0);
    m.steer_deg=.71f;
    unit_controller_update(u,&m,.001f,&a.output);
    assert(!u->holding);
    m=(unit_measurement_t){0};
    for (int i=0;i<180;i++) unit_controller_update(u,&m,.001f,&a.output);
    assert(u->holding);
    unit_controller_set_steer_rate_ff_rpm(u,.01f);
    unit_controller_update(u,&m,.001f,&a.output);
    assert(!u->holding);
}

static void test_quantized_stop(void)
{
    start();
    trajectory.sequence=commit.sequence=3;
    trajectory.wheel_accel_rpm_milli_s=0;
    drive_sample_t m=sample;
    m.rotor_updated[0]=m.rotor_updated[1]=true;
    for (unsigned ms=2;ms<1002;ms++) {
        if (ms%5==2) {
            apply(ms);
            trajectory.sequence=++commit.sequence;
        }
        m.steer_deg=(ms&1 ? 1.f : -1.f)*180.f/4096;
        drive_tick(&a,ms,m);
        assert(a.permitted && !a.errors);
        if (ms>=181) {
            assert(a.controller.holding && a.output.steer_mode_target_rpm==0);
            assert(!motor1 && !motor2);
        }
    }
    trajectory.wheel_rpm_milli=100000;
    apply(1002);
    drive_tick(&a,1002,sample);
    assert(!a.controller.holding);
    for (unsigned ms=1003;ms<=1040;ms++) drive_tick(&a,ms,sample);
    assert(a.braking && !a.local_stop);
    float before=a.output.wheel_rpm_command;
    trajectory.sequence=++commit.sequence;
    trajectory.wheel_accel_rpm_milli_s=200000;
    apply(1041);
    drive_tick(&a,1041,sample);
    assert(a.permitted && a.rejoin && !a.braking && !a.controller.drive_accel_ff_current);
    assert(fabsf(a.output.wheel_rpm_command-before-2.f)<.001f);
}

static void test_feedback(void)
{
    c620_rpm_guard_t g={0};
    assert(c620_rpm_accept(&g,1,0,-5,true));
    assert(!c620_rpm_accept(&g,2,8191,-254,true));
    assert(c620_rpm_accept(&g,3,0,2,true));
    assert(c620_rpm_accept(&g,4,35,254,true));
    assert(c620_rpm_accept(&g,5,35,10000,true));
    start();
    drive_sample_t bad=sample;
    bad.amt_ok=false;
    bad.rpm1=bad.rpm2=100;
    drive_tick(&a,2,bad);
    drive_tick(&a,3,bad);
    assert(a.permitted && fabsf(a.angle-.6f*187/3591*8/11*2)<1e-5f);
    drive_tick(&a,4,sample);
    assert(a.permitted);
    for (int ms=5;ms<=7;ms++) drive_tick(&a,ms,bad);
    assert(!a.permitted && a.errors==DRIVE_ERR_AMT);
    start();
    bad=sample;
    bad.calibrated=bad.motors_ok=false;
    drive_tick(&a,2,bad);
    assert(a.errors==(DRIVE_ERR_CAL|DRIVE_ERR_MOTORS));
    start();
    bad=sample;
    bad.rpm1=10000;
    drive_tick(&a,2,bad);
    assert(a.errors==DRIVE_ERR_LIMITS);
    start();
    bad=sample;
    bad.rpm1=3591;
    bad.rpm2=-3591;
    drive_tick(&a,4,bad);
    // 3 ms elapsed, 2 ms low-pass time constant, exact reduction.
    assert(fabsf(a.controller.drive_mode_filtered_rpm-187*.6f)<.001f);
}

static void test_recovery(void)
{
    drive_init(&a,(drive_io_t){NULL,send,current},1,2);
    drive_sample_t idle=sample;
    idle.motors_ok=false;
    idle.bus[1].tec=120;
    drive_tick(&a,1,idle);
    drive_tick(&a,22,idle);
    assert(a.c620_recovering && !a.errors);
    request.flags=0;
    drive_rx(&a,23,V2_PREPARE+1,&request,32);
    trajectory.sequence=commit.sequence=1;
    trajectory.wheel_accel_rpm_milli_s=0;
    apply(23);
    idle.motors_ok=true;
    drive_tick(&a,24,idle);
    request.flags=1;
    drive_rx(&a,24,V2_PERMISSION+1,&request,32);
    assert(a.prepared && !a.permitted);
    drive_tick(&a,25,sample);
    assert(!a.c620_recovering && !a.permitted);
    drive_rx(&a,26,V2_PERMISSION+1,&request,32);
    assert(a.permitted);
}

static void test_current_and_observer(void)
{
    start();
    drive_sample_t m=sample;
    m.rotor_updated[0]=m.rotor_updated[1]=true;
    m.actual_current[0]=-1234;
    m.actual_current[1]=2345;
    trajectory.wheel_rpm_milli=50000;
    trajectory.wheel_accel_rpm_milli_s=0;
    frames=0;
    for (unsigned ms=2; ms<=101; ++ms) {
        if (ms%5==2) {
            trajectory.sequence=++commit.sequence;
            apply(ms);
        }
        m.rotor[0]=(8190+ms*16)%8192;
        m.rotor[1]=(8194-ms*16)%8192;
        drive_tick(&a,ms,m);
        assert(a.permitted && !a.errors);
        if (ms%20==12) {
            assert(latest.time_us==ms*1000 && latest.cmd_m1_raw==motor1 &&
                   latest.cmd_m2_raw==motor2 && motor1>0 && motor2<0);
            assert(latest.act_m1_raw==-1234 && latest.act_m2_raw==2345);
            assert(latest.rotor1==m.rotor[0] && latest.rotor2==m.rotor[1]);
        }
    }
    assert(frames==5 && a.samples==21);
    assert(a.observer[0].omega_rad_s>10 && a.observer[1].omega_rad_s<-10);
    assert(a.controller.dob_current[0]>0 && a.controller.dob_current[1]<0);
    a.motor_stale=true;
    drive_tick(&a,102,m);
    assert(!a.observer[0].samples && !a.observer[1].samples);
    a.motor_stale=false;
    drive_tick(&a,103,m);
    assert(a.observer[0].samples==1);
    drive_rx(&a,104,V2_ESTOP,NULL,0);
    assert(!a.observer[0].samples && !a.observer[1].samples);
}

/* Symmetric rotor plant with 6 ms RPM delay, 2 ms current delay and
 * Coulomb friction. Encoder counts come from the current rotor position. */
static void test_speed_step(bool enabled)
{
    start();
    drive_sample_t m=sample;
    m.rotor_updated[0]=m.rotor_updated[1]=true;
    if (!enabled) {
        a.controller.config.velocity_observer_blend=0;
        a.controller.config.dob_gain=0;
    }
    double angle=0, rpm=0, history[6]={0}, effort[2]={0}, peak=0;
    unsigned rise=0, held=0;
    for (unsigned ms=2;ms<6002;ms++) {
        if (ms%5==2) {
            trajectory.sequence=++commit.sequence;
            trajectory.wheel_accel_rpm_milli_s=0;
            trajectory.wheel_rpm_milli=ms>=302 && ms<3302 ? 100000 : 0;
            apply(ms);
        }
        m.rpm1=lround(history[ms%6]);
        m.rpm2=-m.rpm1;
        history[ms%6]=rpm*(3591./187);
        m.rotor[0]=lround(angle*8192)&8191;
        m.rotor[1]=(-m.rotor[0])&8191;
        drive_tick(&a,ms,m);
        assert(a.permitted && !a.errors && motor1==-motor2);
        double u=effort[ms%2];
        effort[ms%2]=motor1;
        double next=rpm+.001*(u-2*rpm-copysign(190,rpm==0 ? u : rpm))/2.5;
        if ((rpm==0 && fabs(u)<=420) || (rpm*next<0 && fabs(u)<=190)) next=0;
        angle+=(rpm+next)*.5*(3591./187)/60000;
        rpm=next;
        double speed=rpm*32/11;
        if (ms>=302 && ms<3302) {
            peak=fmax(peak,speed);
            if (!rise && speed>=90) rise=ms-302;
        }
        if (ms>=3302 && !held && a.controller.holding) held=ms-3302;
        if (ms>=5502) {
            assert(a.controller.holding && rpm==0);
            assert(!a.observer[0].dist_current && !a.observer[1].dist_current);
        }
    }
    printf("step enabled=%d rise90=%u ms peak=%.2f rpm hold=%u ms\n",enabled,rise,peak,held);
    assert(rise && rise<2000 && peak<120 && held && held<2200);
}

static void test_unpermitted_timeout(void)
{
    drive_init(&a,(drive_io_t){NULL,send,current},1,2);
    request.flags=0;
    drive_rx(&a,0,V2_PREPARE+1,&request,32);
    for (unsigned ms=0; ms<5000; ++ms) {
        drive_tick(&a,ms,sample);
        // Includes the delayed motor check at 2052 ms and the last safe tick.
        assert(a.prepared && !a.permitted && !a.errors && !motor1 && !motor2);
    }
    drive_tick(&a,5000,sample);
    assert(!a.prepared && !a.permitted && a.errors==DRIVE_ERR_TIMEOUT);
    drive_tick(&a,5001,sample);
    assert(a.errors==DRIVE_ERR_TIMEOUT && !motor1 && !motor2);
}

static void test_ff_boundaries(void)
{
    const float gains[]={2,2.5f,3,4,5};
    for (unsigned g=0;g<sizeof gains/sizeof gains[0];g++) {
        start();
        assert(a.drive_accel_ff_gain==4.0f);
        a.drive_accel_ff_gain=gains[g];
        for (unsigned ms=2;ms<=6;ms++) {
            drive_tick(&a,ms,sample);
            float expected=gains[g]*1000.f/DSD_DRIVE_DRIVE_RATIO;
            assert(fabsf(a.controller.drive_accel_ff_current-expected)<.01f);
        }
        // Exercise both axes before the 30 ms brake and the non-rejoining lease.
        trajectory.sequence=commit.sequence=3;
        trajectory.wheel_rpm_milli=150000;
        trajectory.steer_mdeg=30000;
        apply(7);
        const int limit=6000;
        assert(a.controller.config.current_limit==limit);
        unsigned saturated=0;
        bool reached_limit=false;
        for (unsigned ms=7;ms<=57;ms++) {
            drive_tick(&a,ms,sample);
            assert(a.permitted && a.braking==(ms>=37) && a.local_stop==(ms>=57));
            if (ms>=14) assert(!a.controller.drive_accel_ff_current);
            assert(motor1>=-limit && motor1<=limit && motor2>=-limit && motor2<=limit);
            saturated+=a.output.torque_scaling_active;
            reached_limit |= motor1==limit || motor1==-limit || motor2==limit || motor2==-limit;
        }
        assert(saturated && reached_limit);
        trajectory.sequence=commit.sequence=4;
        apply(58);
        assert(a.active.sequence==3);
        for (unsigned ms=58;ms<=250;ms++) drive_tick(&a,ms,sample);
        assert(a.errors==DRIVE_ERR_TIMEOUT && !motor1 && !motor2 && !a.permitted);
        apply(251);
        drive_tick(&a,251,sample);
        assert(!a.permitted && !motor1 && !motor2);

        start();
        a.drive_accel_ff_gain=gains[g];
        a.motor_stale=true;
        drive_tick(&a,2,sample);
        assert(a.braking && !a.controller.drive_accel_ff_current);
        a.motor_stale=false;
        drive_sample_t missing=sample;
        missing.motors_ok=false;
        drive_tick(&a,3,missing);
        assert(!a.permitted && (a.errors&DRIVE_ERR_MOTORS));
        drive_tick(&a,4,sample);
        assert(!a.permitted && !motor1 && !motor2);

        start();
        a.drive_accel_ff_gain=gains[g];
        trajectory.wheel_accel_rpm_milli_s=0;
        for (unsigned ms=2;ms<=230;ms++) {
            if (ms%5==2) {
                trajectory.sequence=++commit.sequence;
                apply(ms);
            }
            drive_tick(&a,ms,sample);
            assert(a.permitted && !a.controller.drive_accel_ff_current);
        }
        assert(a.controller.holding && !motor1 && !motor2);
    }
}

static void test_ff_endpoints(void)
{
    // Missing packet while coming to a stop. Acceleration can persist for
    // two ticks but must never extrapolate past zero or survive braking.
    for (unsigned stale=0;stale<2;stale++) {
        start();
        trajectory.sequence=++commit.sequence;
        trajectory.wheel_rpm_milli=1000;
        trajectory.wheel_accel_rpm_milli_s=-200000;
        trajectory.steer_rate_mdeg_s=3000;
        trajectory.steer_accel_mdeg_s2=-600000;
        apply(2);
        for (unsigned age=0;age<=9;age++) {
            a.motor_stale=stale && age>=5;
            drive_tick(&a,2+age,sample);
            if (age<5) continue;
            assert(a.permitted && a.braking==stale);
            if (!stale) assert(fabsf(a.controller.target.target_wheel_rpm)<1e-5f);
            assert(fabsf(a.controller.target.steer_rate_ff_rpm)<1e-5f);
            assert((a.controller.drive_accel_ff_current<0)==(!stale && age<7));
            assert((a.controller.target.steer_accel_ff_rpm_per_s<0)==(!stale && age<7));
        }
    }
}

static void test_brake_deadline(void)
{
    start();
    trajectory.sequence=++commit.sequence;
    trajectory.wheel_rpm_milli=1300000;
    trajectory.wheel_accel_rpm_milli_s=0;
    apply(2);
    for (unsigned age=0;age<650;age++) {
        drive_tick(&a,age+2,sample);
        assert(a.permitted && a.controller.target.target_wheel_rpm>0);
        assert(a.braking==(age>=30) && a.local_stop==(age>=50));
    }
    drive_tick(&a,652,sample);
    assert(!a.permitted && !motor1 && !motor2 && a.errors==DRIVE_ERR_TIMEOUT);
}

static unsigned packet_period(unsigned schedule, unsigned j)
{
    if (schedule<3) return 4+schedule;
    if (schedule==3) return 4+2*(j%2);
    if (schedule==4) return j==49 ? 10 : 5;
    // 5 ms +/- 100 ppm, starting a quarter tick after a clock edge.
    const unsigned scaled=schedule==5 ? 10001 : 9999;
    return ((j+1)*scaled+500)/2000-(j*scaled+500)/2000;
}

static void test_packet_timing(unsigned expiry)
{
    // Constant 200 rpm/s segment repeated with fixed feedback. Count actual
    // motor command steps separately from the FF-only discontinuities.
    const char *names[]={"4","5","6","4/6","miss","fast","slow"};
    puts("expiry,first,schedule,ticks,expired,ff_steps,motor_steps_gt100,peak_step");
    for (unsigned first=0;first<=1;first++) {
        for (unsigned k=0;k<7;k++) {
            start();
            trajectory.wheel_accel_rpm_milli_s=200000;
            unsigned n=k>=5 ? 10000 : 100;
            unsigned ms=2, zero=0, edges=0, steps=0, peak=0;
            int previous=0, initial=0;
            bool valid=true;
            for (unsigned j=0;j<n;j++) {
                unsigned period=packet_period(k,j);
                trajectory.sequence=++commit.sequence;
                apply(ms-first);
                for (unsigned i=0;i<period;i++,ms++) {
                    drive_tick(&a,ms,sample);
                    bool active=a.controller.drive_accel_ff_current!=0;
                    assert(a.permitted && active==(first+i<expiry));
                    zero+=!active;
                    edges+=active!=valid;
                    valid=active;
                    if (ms==2) initial=motor1;
                    else {
                        unsigned delta=(unsigned)fabsf((float)(motor1-previous));
                        steps+=delta>100;
                        if (delta>peak) peak=delta;
                    }
                    previous=motor1;
                }
            }
            // Include the next packet's rising edge, without resetting PI.
            trajectory.sequence=++commit.sequence;
            apply(ms-first);
            drive_tick(&a,ms,sample);
            assert(a.controller.drive_accel_ff_current>0 && initial>0);
            unsigned delta=(unsigned)fabsf((float)(motor1-previous));
            printf("%u,%u,%s,%u,%u,%u,%u,%u\n",expiry,first,names[k],ms-2,
                   zero,edges+!valid,steps+(delta>100),delta>peak ? delta : peak);
        }
    }
}

int main(int argc, char **argv)
{
    if (argc==2 && !strcmp(argv[1],"--ff-probe")) {
        puts("gain,accel,age,ff,motor1,motor2,braking,local_stop,permitted");
        for (int sign=-1;sign<=1;sign+=2) {
            start();
            trajectory.sequence=++commit.sequence;
            trajectory.wheel_accel_rpm_milli_s=sign*200000;
            apply(2);
            for (unsigned age=0;age<=650;age++) {
                drive_tick(&a,age+2,sample);
                if (age<7) {
                    float expected=a.drive_accel_ff_gain*sign*200.f/DSD_DRIVE_DRIVE_RATIO;
                    assert(fabsf(a.controller.drive_accel_ff_current-expected)<.01f);
                }
                if (age==6 || age==7 || age==30 || age==50 || age==650)
                    printf("%.1f,%d,%u,%.3f,%d,%d,%d,%d,%d\n",a.drive_accel_ff_gain,
                           sign*200,age,a.controller.drive_accel_ff_current,motor1,motor2,
                           a.braking,a.local_stop,a.permitted);
            }
        }
        return 0;
    }
    if (argc==2 && !strcmp(argv[1],"--r5")) {
        test_packet_timing(5);
        return 0;
    }
    test_packet_timing(7);
    test_brake_deadline();
    test_ff_endpoints();
    test_ff_boundaries();
    test_unpermitted_timeout();
    test_speed_step(false);
    test_speed_step(true);
    test_current_and_observer();
    test_hold();
    test_quantized_stop();
    test_feedback();
    test_recovery();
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
    assert(a.braking && a.controller.drive_accel_ff_current==0);
    assert(a.output.wheel_rpm_command>0 && a.output.wheel_rpm_command<105);
    drive_tick(&a,53,sample);
    assert(a.local_stop && a.permitted);
    trajectory.sequence=commit.sequence=4;
    apply(54);
    assert(a.active.sequence==3);
    unsigned stopped=54;
    while (a.permitted && stopped<150) drive_tick(&a,stopped++,sample);
    assert(stopped<150 && !motor1 && !motor2 && a.errors==DRIVE_ERR_TIMEOUT);
    request.flags=0;
    drive_rx(&a,stopped,V2_PREPARE+1,&request,32);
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
    // One packet missing. At ages 5 and 6 hold the 5 ms endpoint,
    // including its derivative. At age 7 all three FF terms expire.
    for (unsigned age=3;age<=10;age++) {
        drive_tick(&a,2+age,sample);
        const float t=fminf(age,5)*.001f;
        assert(fabsf(a.steer_target-t*(120+300*t))<1e-5f);
        assert(fabsf(a.controller.target.target_wheel_rpm-t*1000)<1e-5f);
        assert(fabsf(a.controller.target.steer_rate_ff_rpm-(age<7 ? 20+100*t : 0))<1e-5f);
        assert(a.controller.target.steer_accel_ff_rpm_per_s==(age<7 ? 100 : 0));
        assert((a.controller.drive_accel_ff_current>0)==(age<7));
    }
    trajectory.sequence=++commit.sequence;
    trajectory.wheel_accel_rpm_milli_s=-1000000;
    trajectory.steer_rate_mdeg_s=-120000;
    trajectory.steer_accel_mdeg_s2=-600000;
    apply(13);
    drive_tick(&a,13,sample);
    assert(a.controller.drive_accel_ff_current<0 && a.controller.target.steer_rate_ff_rpm<0);
    trajectory.sequence=++commit.sequence;
    trajectory.wheel_accel_rpm_milli_s=0;
    trajectory.steer_rate_mdeg_s=trajectory.steer_accel_mdeg_s2=0;
    apply(14);
    drive_tick(&a,14,sample);
    assert(!a.controller.drive_accel_ff_current && !a.controller.target.steer_rate_ff_rpm &&
           !a.controller.target.steer_accel_ff_rpm_per_s);
    sample.steer_deg=121;
    drive_tick(&a,15,sample);
    assert(!a.permitted && !motor1 && !motor2);
}
