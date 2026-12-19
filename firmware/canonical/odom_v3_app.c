#include "odom_v3_app.h"
#include "generated/robot_constants.h"
#include <math.h>
#include <stdlib.h>

static const float rad = .01745329252f;
static const float mm_count = DSD_ODOMETRY_WHEEL_DIAMETER_M*3141.592654f/DSD_ODOMETRY_COUNTS_PER_REV;

void odom_app_init(odom_app_t *a, odom_io_t io, uint64_t us)
{
    *a = (odom_app_t){.io=io,.last=us,.window=us};
    odom_init(&a->wheels);
    odom_gyro_init(&a->gyro);
    odom_quality_init(&a->quality);
    io.counts(a->previous);
}

static void send(odom_app_t *a, uint16_t id, const can1_payload_t *p)
{
    uint8_t data[8];
    if (!can1_encode(id,p,data) || !a->io.send(id,data)) ++a->drops;
}

void odom_tick(odom_app_t *a, uint64_t us)
{
    uint16_t counts[3];
    int32_t d[3];
    a->io.counts(counts);
    for (int i=0;i<3;i++) {
        d[i] = (int16_t)(counts[i]-a->previous[i]);
        a->previous[i] = counts[i];
        a->delta[i] += d[i];
    }
    uint32_t dt = us-a->last;
    a->last = us;
    Odometry *w = &a->wheels, *p = &a->gyro.pose;
    OdomQuality *q = &a->quality;
    odom_step(w,d,dt);
    int16_t raw[7];
    bool imu=a->io.imu(raw) && abs(raw[6])<32760;
    loss_stage_t phase=loss_sample(&a->gyro_link,LOSS_GYRO,us/1000,imu);
    if (imu) {
        const float gz = -raw[6]*(2000.f/32768)*rad;
        const float x = raw[1]/2048.f, y = raw[2]/2048.f, z = raw[3]/2048.f;
        odom_quality_step(q,us,w->yaw_rad,w->counts,gz,x*x+y*y+z*z,w->faults);
        const float corrected = gz-q->bias;
        // The lower-level integrator latches a gap. Resume its clock only
        // for a clean rate, never erase a count jump, range or timing fault.
        if (p->faults==ODOM_GYRO_GAP && isfinite(corrected) && fabsf(corrected)<=35 && !w->faults) {
            p->faults=0;
            a->gyro.ready=0;
            a->gyro.pending_angle=0;
            ++a->recovered;
        }
        odom_gyro_sample(&a->gyro,us,corrected,q->bias_valid);
        // Keep sensor axes on CAN1. Base yaw is positive about the opposite axis.
        a->imu.imu.ax_mm_s2 = can1_sat16(lroundf(x*9806.65f));
        a->imu.imu.ay_mm_s2 = can1_sat16(lroundf(y*9806.65f));
        a->imu.imu.gz_001dps = can1_sat16(lroundf(-corrected*100/rad));
        a->imu.imu.t_ms_low16 = us/1000;
        a->imu_new = true;
    }
    unsigned still = odom_quality_stationary(q,w->counts);
    odom_gyro_wheels(&a->gyro,us,d,dt,w->faults,still);
    bool valid = a->gyro.ready && !p->faults && phase==LINK_OK && us-q->last_us<10000;
    uint8_t flags = (valid?CAN1_VALID:0)|(q->bias_valid?CAN1_BIAS_OK:0)|
                    (still?CAN1_STATIONARY:0)|(q->inconsistent?CAN1_DEGRADED:0);
    // One bxCAN mailbox. Freeze pose pairs together, stagger the four IDs.
    switch (++a->ticks%10) {
    case 7:
        a->xy.xy.x_01mm = lroundf(p->x_mm*10);
        a->xy.xy.y_01mm = lroundf(p->y_mm*10);
        a->yaw.yaw.yaw_mdeg = lroundf(p->yaw_rad*1000/rad);
        a->yaw.yaw.t_ms_low16 = us/1000;
        a->yaw.yaw.flags = flags;
        a->yaw.yaw.seq = ++a->seq;
        send(a,CAN1_ODOM_XY,&a->xy);
        break;
    case 8: send(a,CAN1_ODOM_YAW,&a->yaw); break;
    case 9:
        // A new CAN frame does not imply a new SPI reading. Preserve the
        // compact slot but never advertise the previous group's IMU as fresh.
        if (!a->imu_new || !q->last_us || us-q->last_us>=10000)
            a->imu.imu.gz_001dps=INT16_MIN;
        send(a,CAN1_IMU_COMPACT,&a->imu);
        a->imu_new=false;
        break;
    case 0:
        // Config 8 closes each 10 ms window. A 20 ms sender left no budget for
        // arbitration and receive jitter at the host's 20 ms inter-arrival limit.
        if (us > a->window) {
            float k = mm_count*1e6f/(us-a->window);
            can1_payload_t v = {.wheels={
                can1_sat16(lroundf(a->delta[0]*k*DSD_ODOMETRY_J4_COUNT_SIGN)),
                can1_sat16(lroundf(a->delta[1]*k*DSD_ODOMETRY_J5_COUNT_SIGN)),
                can1_sat16(lroundf(a->delta[2]*k*DSD_ODOMETRY_J6_COUNT_SIGN)),flags,a->seq}};
            send(a,CAN1_ODOM_WHEELS,&v);
            a->window = us;
            for (int i=0;i<3;i++) a->delta[i]=0;
        }
    }
}
