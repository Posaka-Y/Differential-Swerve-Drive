#pragma once
#include <math.h>
#include <stdint.h>

/* Rotor coordinates, radians and seconds. The input is the command held
 * over the preceding sample interval, not the next controller output. */
typedef struct {
    float b0, omega_o, tau_q, dob_max_current;
    float theta_rad, omega_rad_s, dist_rad_s2, dist_current;
    unsigned samples;
} rotor_observer_t;

static inline void rotor_observer_reset(rotor_observer_t *o)
{
    o->theta_rad = o->omega_rad_s = o->dist_rad_s2 = o->dist_current = 0;
    o->samples = 0;
}

static inline float rotor_wrap(float angle)
{
    const float turn = 6.28318530718f;
    return angle - turn * floorf(angle / turn + .5f);
}

/* Returns RPM. The second output, o->dist_current, is bounded raw current.
 * Acquisition requires less than half a turn between the first two samples. */
static inline float rotor_observer_step(rotor_observer_t *o, uint16_t angle,
                                        int16_t cmd, float dt)
{
    if (angle >= 8192 || !(dt > 0 && dt <= .005001f) ||
        !(o->b0 > 0 && o->omega_o > 0 && o->tau_q >= 0)) {
        rotor_observer_reset(o);
        return 0;
    }
    const float measured = rotor_wrap(angle * (6.28318530718f / 8192));
    if (!o->samples) {
        o->theta_rad = measured;
        o->samples = 1;
        return 0;
    }
    if (o->samples == 1) {
        o->omega_rad_s = rotor_wrap(measured - o->theta_rad) / dt;
        o->theta_rad = measured;
        o->samples = 2;
    } else {
        /* Exact constant-acceleration prediction, then correct at the
         * measurement time. det(zI - (I-KC)A) = (z-p)^3, p=exp(-w dt).
         * K/dt tends to (3w, 3w^2, w^3) for small dt. */
        const float a = o->b0 * cmd + o->dist_rad_s2;
        const float predicted = o->theta_rad + dt * (o->omega_rad_s + .5f * dt * a);
        const float e = rotor_wrap(measured - predicted);
        const float p = expf(-o->omega_o * dt), q = 1 - p;
        o->theta_rad = rotor_wrap(predicted + (1 - p*p*p) * e);
        o->omega_rad_s += dt * a + 1.5f * q*q * (1+p) * e / dt;
        o->dist_rad_s2 += q*q*q * e / (dt*dt);
        const float limit = fmaxf(0, o->dob_max_current);
        const float target = -o->dist_rad_s2 / o->b0;
        const float filtered = o->dist_current + dt/(dt+o->tau_q)*(target-o->dist_current);
        o->dist_current = fminf(limit, fmaxf(-limit, filtered));
    }
    return o->omega_rad_s * (60.f / 6.28318530718f);
}
