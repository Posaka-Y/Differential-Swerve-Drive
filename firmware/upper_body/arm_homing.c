#include "arm_homing.h"
#include <math.h>
#include <stddef.h>

#define TAU 6.28318530718f
#define FRESH_US 10000u
#define STABLE_S .010f
static const enum HomeAxis order[] = {HOME_Z, HOME_R, HOME_THETA};
static const unsigned home_bit[] = {0, 3, 4}; /* J501, J504, J505 */
static const int direction[] = {-1, 1, 1};
static const float per_rad[] = {32.f/90.f, .096f/TAU, .018f};

static int signed16(unsigned hi, unsigned lo)
{
    int n = (int)((hi << 8) | lo);
    return n >= 32768 ? n - 65536 : n;
}

bool home_feedback(HomeEncoder *e, enum HomeAxis axis, int sign, uint8_t motor_id,
                   float pmax, float vmax, const uint8_t d[8], uint32_t now)
{
    if (!e || !d || (unsigned)axis >= HOME_AXES || (sign != -1 && sign != 1)) return false;
    uint32_t delta_us = now - e->stamp_us;
    float dt = delta_us * 1e-6f;
    if (e->initialized && (!delta_us || delta_us > FRESH_US)) return false;
    HomeEncoder next = *e;
    if (axis == HOME_R) {
        int raw = d[0]*256 + d[1], rpm = signed16(d[2], d[3]);
        /* Reject ambiguous wraps even after a dropped frame. Use the absolute
         * no-load rotor speed bound, not the reported speed at just one end. */
        const float max_rpm = 18000.f; /* 500 output rpm x 36 */
        if (raw >= 8192 || fabsf((float)rpm) > max_rpm) return false;
        if (e->initialized) {
            float bound = max_rpm * dt * 8192.f/60.f + 2.f;
            int diff = raw - e->raw;
            if (diff > 4096) diff -= 8192;
            if (diff < -4096) diff += 8192;
            if (bound >= 4096.f || fabsf((float)diff) > bound) return false;
            next.rotor_counts += diff;
        }
        next.raw = (uint16_t)raw;
        next.rotor_rpm = rpm;
        next.output_rpm = rpm/36.f;
        next.shaft_rad = (float)next.rotor_counts * (TAU/(8192.f*36.f));
    } else {
        if ((d[0] >> 4) != 1 || (d[0] & 15) != motor_id ||
            !isfinite(pmax) || !isfinite(vmax) || pmax <= 0 || vmax <= 0) return false;
        unsigned pos = d[1]*256u+d[2], vel = d[3]*16u+(d[4] >> 4);
        if (!pos || pos == 65535u) return false; /* mapped position at saturation */
        next.shaft_rad = ((float)pos/65535.f*2.f-1.f)*pmax;
        float speed = ((float)vel/4095.f*2.f-1.f)*vmax;
        if (e->initialized && fabsf(next.shaft_rad-e->shaft_rad) >
            435.f*TAU/60.f*dt + 2.f*pmax/65535.f + .0001f) return false;
        next.output_rpm = speed * (60.f/TAU);
        next.rotor_rpm = next.output_rpm * (3591.f/187.f);
    }
    next.joint = sign * next.shaft_rad * per_rad[axis];
    next.joint_speed = sign * next.output_rpm * (TAU/60.f) * per_rad[axis];
    if (!isfinite(next.joint) || !isfinite(next.joint_speed) || !isfinite(next.rotor_rpm))
        return false;
    next.stamp_us = now;
    next.initialized = true;
    *e = next;
    return true;
}

enum HomeAxis arm_home_axis(const ArmHoming *h)
{
    return h && h->index < HOME_AXES ? order[h->index] : HOME_AXES;
}

void arm_home_abort(ArmHoming *h)
{
    if (h) { h->command = 0; h->phase = HOME_FAULT; }
}

bool arm_home_begin(ArmHoming *h, const HomeSettings cfg[HOME_AXES])
{
    if (!h || !cfg || (h->phase != HOME_IDLE && h->phase != HOME_FAULT &&
                       h->phase != HOME_DONE)) return false;
    *h = (ArmHoming){.phase=HOME_FAULT};
    for (unsigned i = 0; i < HOME_AXES; ++i) {
        HomeSettings s = cfg[i];
        if (!isfinite(s.edge_coordinate) || !isfinite(s.seek_speed) || !isfinite(s.latch_speed)
            || !isfinite(s.acceleration) || !isfinite(s.backoff) || !isfinite(s.max_search)
            || !isfinite(s.phase_timeout) || s.seek_speed <= 0 || s.latch_speed <= 0
            || s.latch_speed > s.seek_speed || s.acceleration <= 0 || s.backoff <= 0
            || s.max_search <= s.backoff || s.phase_timeout <= STABLE_S) return false;
        h->cfg[i] = s;
    }
    h->phase = HOME_SEARCH;
    return true;
}

static void transition(ArmHoming *h, enum HomePhase phase, float position)
{
    h->phase = phase;
    h->reference = position;
    h->elapsed = h->stable = h->command = 0;
}

static void ramp(ArmHoming *h, float target, float acceleration, float dt)
{
    float step = acceleration*dt;
    h->command += fminf(step, fmaxf(-step, target-h->command));
}

static bool fresh(const HomeEncoder *e, uint32_t now)
{
    return e && e->initialized && now-e->stamp_us <= FRESH_US &&
           isfinite(e->joint) && isfinite(e->joint_speed);
}

void arm_home_step(ArmHoming *h, const HomeEncoder enc[HOME_AXES], uint8_t contacts,
                   bool permit, float dt, uint32_t now)
{
    if (!h || h->phase == HOME_IDLE || h->phase == HOME_FAULT) return;
    if (!enc || !permit || !isfinite(dt) || dt <= 0 || dt > .01f) { arm_home_abort(h); return; }
    for (unsigned i = 0; i < HOME_AXES; ++i) {
        if (!fresh(&enc[i], now) || ((contacts >> (2*i)) & 3u) == 3u) {
            arm_home_abort(h); return;
        }
    }
    if (h->phase == HOME_DONE) return;
    enum HomeAxis axis = arm_home_axis(h);
    if (axis == HOME_AXES) { arm_home_abort(h); return; }
    unsigned bit = home_bit[axis];
    bool pressed = (contacts & (1u << bit)) != 0;
    bool opposite = (contacts & (1u << (bit ^ 1u))) != 0;
    int dir = direction[axis];
    const HomeSettings *s = &h->cfg[axis];
    float p = enc[axis].joint;
    if (h->elapsed == 0 && h->phase == HOME_SEARCH) {
        h->reference = p;
        h->leaving_opposite = opposite;
    }
    if (!opposite) h->leaving_opposite = false;
    if (opposite && !(h->phase == HOME_SEARCH && h->leaving_opposite &&
                      fabsf(p-h->reference) <= s->backoff)) {
        arm_home_abort(h); return;
    }
    h->elapsed += dt;
    if (h->elapsed > s->phase_timeout || fabsf(p-h->reference) > s->max_search) {
        arm_home_abort(h); return;
    }
    switch (h->phase) {
    case HOME_SEARCH:
    case HOME_LATCH:
        if (pressed) {
            h->second_touch = h->phase == HOME_LATCH;
            if (h->second_touch && fabsf(p-h->first_edge) > s->backoff) {
                arm_home_abort(h); return;
            }
            transition(h, HOME_CONFIRM, p); /* cut inward demand on first raw edge */
        } else {
            if (dir*(p-h->reference) < -s->backoff) { arm_home_abort(h); return; }
            /* With no absolute position the first edge can be anywhere. */
            float speed = s->latch_speed;
            if (h->phase == HOME_LATCH) {
                float remaining = dir*(h->first_edge-p);
                if (remaining < -s->backoff) { arm_home_abort(h); return; }
                speed = fminf(s->seek_speed, sqrtf(s->latch_speed*s->latch_speed +
                                           2*s->acceleration*fmaxf(0, remaining)));
                /* Start braking early enough for the sample interval. */
                speed = fmaxf(s->latch_speed, speed-s->acceleration*dt);
            }
            ramp(h, dir*speed, s->acceleration, dt);
        }
        break;
    case HOME_CONFIRM:
        /* A disappearing edge cannot justify remaining in debounce while the
         * axis is moving away (e.g. gravity on Z). Invalidate the reference. */
        if (h->elapsed > 3*STABLE_S || fabsf(p-h->reference) > s->backoff) {
            arm_home_abort(h); return;
        }
        h->stable = pressed ? h->stable+dt : 0;
        if (h->stable >= STABLE_S) {
            if (h->second_touch) h->latch_edge = h->reference;
            else h->first_edge = h->reference;
            transition(h, h->second_touch ? HOME_FINAL_BACKOFF : HOME_BACKOFF, p);
        }
        break;
    case HOME_BACKOFF:
    case HOME_FINAL_BACKOFF: {
        float distance = -dir*(p-h->reference);
        float remaining = s->backoff-distance;
        if (distance < -s->backoff || distance > 2*s->backoff) { arm_home_abort(h); return; }
        h->stable = pressed ? 0 : h->stable+dt;
        if (remaining <= 0) {
            h->command = 0;
            if (h->stable >= STABLE_S) {
                bool final = h->phase == HOME_FINAL_BACKOFF;
                transition(h, final ? HOME_SETTLE : HOME_LATCH, p);
            }
        } else {
            float speed = fminf(s->seek_speed, sqrtf(2*s->acceleration*remaining));
            ramp(h, -dir*speed, s->acceleration, dt);
        }
        break;
    }
    case HOME_SETTLE:
        if (pressed) { arm_home_abort(h); return; }
        h->stable = fabsf(enc[axis].joint_speed) <= s->latch_speed*.5f ? h->stable+dt : 0;
        if (h->stable >= STABLE_S) {
            h->offset[axis] = s->edge_coordinate-h->latch_edge;
            ++h->index;
            transition(h, h->index == HOME_AXES ? HOME_DONE : HOME_SEARCH, p);
        }
        break;
    default: arm_home_abort(h); break;
    }
}

bool arm_home_position(const ArmHoming *h, enum HomeAxis axis,
                       const HomeEncoder *e, uint32_t now, float *position)
{
    if (!h || h->phase != HOME_DONE || (unsigned)axis >= HOME_AXES ||
        !position || !fresh(e, now)) return false;
    *position = e->joint+h->offset[axis];
    return true;
}

bool arm_home_limit_velocity(const ArmHoming *h, enum HomeAxis axis,
                             const HomeEncoder *e, uint32_t now, uint8_t contacts,
                             float low, float high, float previous, float request,
                             float dt, float *command)
{
    if (!command) return false;
    *command = 0;
    float p;
    if (!arm_home_position(h,axis,e,now,&p) || !isfinite(low) || !isfinite(high) ||
        low >= high || !isfinite(previous) || !isfinite(request) ||
        !isfinite(dt) || dt <= 0 || dt > .01f) return false;
    unsigned positive = 2u*axis + (axis == HOME_R ? 0u : 1u);
    bool pos = (contacts & (1u << positive)) != 0;
    bool neg = (contacts & (1u << (positive ^ 1u))) != 0;
    if (pos && neg) return false;
    float a = h->cfg[axis].acceleration;
    float dv = a*dt;
    float v = previous + fmaxf(-dv, fminf(dv, request-previous));
    if ((pos && v > 0) || (neg && v < 0)) return true;
    float remaining = v > 0 ? high-p : p-low;
    /* Account for one full sample before braking begins. Rationalized
     * solution of v*dt + v²/(2*a) <= remaining. */
    if (remaining > 0) {
        float bound = (2*a*remaining)/(sqrtf(dv*dv+2*a*remaining)+dv);
        *command = copysignf(fminf(fabsf(v),bound),v);
    }
    return true;
}

bool arm_z_ramp_velocity(const ArmHoming *home, const HomeEncoder *encoder,
                         uint32_t now_us, uint8_t contacts, float lower_edge, float upper_edge,
                         float previous, float request, float dt, float *command)
{
    if (!command) return false;
    *command=0;
    const float margin=.015f, ramp=.015f;
    float low=lower_edge+margin, high=upper_edge-margin;
    float position;
    if (!arm_home_position(home,HOME_Z,encoder,now_us,&position) ||
        !isfinite(position) || !isfinite(low) || !isfinite(high) || high-low<2*ramp ||
        !isfinite(request) || !isfinite(previous) || !isfinite(dt) ||
        dt<=0 || dt>.01f || (contacts&12) || position<low || position>high)
        return false;
    /* The original Z velocity limiter also enforces the one-tick braking bound. */
    float acceleration=home->cfg[HOME_Z].acceleration;
    if (!isfinite(acceleration) || acceleration<=0) return false;
    float measured=encoder->joint_speed;
    float space=measured>0 ? high-position : position-low;
    if (fabsf(measured)*dt + measured*measured/(2*acceleration)>space) return false;
    float up=.010f*fminf(1,(high-position)/ramp);
    float down=.005f*fminf(1,(position-low)/ramp);
    if (!arm_home_limit_velocity(home,HOME_Z,encoder,now_us,contacts,low,high,
                                 previous,request,dt,command)) return false;
    *command=fminf(up,fmaxf(-down,*command));
    return true;
}
