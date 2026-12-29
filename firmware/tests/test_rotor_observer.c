#include "control/rotor_observer.h"
#include "control/c620_rpm_guard.h"
#include <assert.h>
#include <stdio.h>

static const double turn = 6.283185307179586;
static rotor_observer_t observer(void)
{
    return (rotor_observer_t){.b0=.0156f/(819.2f*2e-5f), .omega_o=70*turn,
                              .tau_q=.015f, .dob_max_current=600};
}

static uint16_t encoder(double theta)
{
    return (uint16_t)(lround(theta*8192/turn) & 8191);
}

static void constant(double rpm, double dt)
{
    rotor_observer_t o=observer();
    double sum=0, peak=0;
    for (int k=0;k<1100;k++) {
        double theta=k*dt*rpm*turn/60;
        double error=rotor_observer_step(&o,encoder(theta),0,dt)-rpm;
        if (k>=100) {
            sum+=error;
            peak=fmax(peak,fabs(error));
        }
    }
    printf("%.1f rpm, %.0f ms: bias %.4f peak %.3f rpm\n",rpm,1000*dt,sum/1000,peak);
    assert(fabs(sum/1000)<.02 && peak<4);
    rotor_observer_reset(&o);
    assert(!o.samples && !o.omega_rad_s && !o.dist_current && !o.dist_rad_s2);
}

/* Unknown sinusoidal load, zero commanded torque. Fit the fundamental
 * over whole cycles after settling, including encoder quantization. */
static void sine(int hz)
{
    rotor_observer_t o=observer();
    double x=0,y=0, bx=0,by=0, sq=0;
    double w=turn*hz, amplitude=100;
    for (int k=0;k<2000;k++) {
        double t=k*.001, phase=w*t;
        double theta=amplitude*turn/60*(1-cos(phase))/w-.01;
        double rpm=rotor_observer_step(&o,encoder(theta),0,.001f);
        double delayed=amplitude*sin(w*(t-.006));
        double blend=.5*(rpm+delayed);
        if (k<1000) continue;
        x+=rpm*sin(phase);
        y+=rpm*cos(phase);
        bx+=blend*sin(phase);
        by+=blend*cos(phase);
        sq+=pow(rpm-amplitude*sin(phase),2);
    }
    double lag=-atan2(y,x)/w*1000, blended=-atan2(by,bx)/w*1000;
    printf("%d Hz: ESO %.3f ms (%.2f deg), blend %.3f ms (%.2f deg), delayed %.2f deg, gain %.3f, RMS %.3f rpm\n",
           hz,lag,lag*hz*.36,blended,blended*hz*.36,6*hz*.36,hypot(x,y)/(500*amplitude),sqrt(sq/1000));
    assert(fabs(lag)<6 && fabs(blended)<6);
    if (hz==2) assert(sqrt(sq/1000)<1);
}

static void load_step(int load)
{
    rotor_observer_t o=observer();
    double theta=0, omega=0, sum=0;
    for (int k=0;k<600;k++) {
        int cmd=k<50 ? 0 : 250;
        double a=o.b0*(cmd-(k>=100 ? load : 0));
        theta+=.001*(omega+.0005*a);
        omega+=.001*a;
        rotor_observer_step(&o,encoder(theta),cmd,.001f);
        assert(fabsf(o.dist_current)<=600);
        if (k>=500) sum+=o.dist_current;
    }
    printf("load %d raw: mean compensation %.2f raw\n",load,sum/100);
    assert(fabs(sum/100-fmin(600,fmax(-600,load)))<3);
}

/* Reproduce main's independent angle and guarded RPM paths. Neither a
 * rejected RPM nor a bad zero crossing can change the ESO input. */
static void rpm_spike(void)
{
    rotor_observer_t clean=observer(), noisy=observer();
    c620_rpm_guard_t guard={0};
    int held=0;
    for (unsigned ms=0;ms<200;ms++) {
        int rpm=ms==100 ? -254 : 0;
        uint16_t angle=ms<100 ? 8191 : 0;
        bool accepted=c620_rpm_accept(&guard,ms,angle,rpm,true);
        if (accepted) held=rpm;
        assert(accepted==(ms!=100) && held==0);
        float reference=rotor_observer_step(&clean,angle,0,.001f);
        float estimate=rotor_observer_step(&noisy,angle,0,.001f);
        assert(.5f*reference==.5f*(estimate+held));
        assert(clean.dist_current==noisy.dist_current);
    }
}

int main(void)
{
    rpm_spike();
    constant(1234.5,.001);
    constant(-1234.5,.001);
    constant(-233.7,.005);
    sine(2);
    sine(46);
    sine(92);
    load_step(350);
    load_step(-350);
    load_step(1500);
    load_step(-1500);
    return 0;
}
