#include "odom_v3_app.h"
#include "generated/robot_constants.h"
#include <math.h>

static const float rad = .01745329252f;
static const float mm_count = DSD_ODOMETRY_WHEEL_DIAMETER_M*3141.592654f/DSD_ODOMETRY_COUNTS_PER_REV;

void odom_app_init(odom_app_t *a, odom_io_t io, uint64_t us)
{
    *a = (odom_app_t){.io=io,.last=us,.window=us};
    odom_init(&a->wheels);
    odom_gyro_init(&a->gyro);
    a->gyro.stale_us=10000U;
    odom_quality_init(&a->quality);
    a->quality.last_us=us; /* start of the first sample interval */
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
    if (a->io.imu(raw)) {
        const float gz = -raw[6]*(2000.f/32768)*rad;
        const float x = raw[1]/2048.f, y = raw[2]/2048.f, z = raw[3]/2048.f;
        odom_quality_step(q,us,w->yaw_rad,w->counts,gz,x*x+y*y+z*z,w->faults);
        const float corrected = gz-q->bias;
        if (fabsf((float)raw[6])>=32760) p->faults |= ODOM_GYRO_INPUT;
        odom_gyro_sample(&a->gyro,us,corrected,q->bias_valid);
        // Keep sensor axes on CAN1. Base yaw is positive about the opposite axis.
        // Planar delta angle, weighted by actual tick duration before quantization.
        if (dt && dt<a->gyro.stale_us) {
            a->gz_us+=corrected*dt;
            a->imu_us+=dt;
            a->sum_ax+=raw[1];
            a->sum_ay+=raw[2];
            ++a->imu_count;
            a->imu.imu.t_ms_low16=us/1000;
        }
    }
    unsigned still = odom_quality_stationary(q,w->counts);
    odom_gyro_wheels(&a->gyro,us,d,dt,w->faults,still);
    bool valid = a->gyro.ready && !p->faults && us-q->last_us<a->gyro.stale_us;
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
        if (a->imu_count && us-q->last_us<a->gyro.stale_us) {
            float scale=9806.65f/(2048.f*a->imu_count);
            a->imu.imu.ax_mm_s2=can1_sat16(lroundf(a->sum_ax*scale));
            a->imu.imu.ay_mm_s2=can1_sat16(lroundf(a->sum_ay*scale));
            a->imu.imu.gz_001dps=can1_sat16(lroundf(-a->gz_us/a->imu_us*100/rad));
        } else {
            a->imu.imu.ax_mm_s2=a->imu.imu.ay_mm_s2=a->imu.imu.gz_001dps=INT16_MIN;
        }
        send(a,CAN1_IMU_COMPACT,&a->imu);
        a->sum_ax=a->sum_ay=0;
        a->gz_us=0;
        a->imu_count=a->imu_us=0;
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
