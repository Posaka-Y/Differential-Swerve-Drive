#pragma once

/* Offline only. One post-reduction shaft, 1 ms steps. Positive effort drives
 * positive rpm. "raw" is an equivalent current command, not measured torque.
 * Effective inertia and damping absorb gear/load conversion. A Maxwell spring
 * stores prior twist and relaxes even at zero speed. Static friction balances
 * the remaining torque until breakaway. Parameters below are hypotheses for
 * sensitivity studies, not identified values or firmware settings. */
#include <math.h>
#include <stdbool.h>

typedef struct {
    double rotor_deg; // unwrapped, before the nominal 19:1 reduction
    double rpm;       // output shaft
    double current;   // raw, first-order actuator state
    double preload;   // raw, signed Maxwell reaction
    bool stuck;

    double static_raw;
    double kinetic_ratio; // fraction of the instantaneous breakaway limit
    double inertia;       // raw / (output rpm/s)
    double viscous;       // raw / output rpm
    double current_ticks; // first-order lag, in ticks, >= 1
    double stiffness;     // raw / output shaft degree
    double tau_s;         // relaxation time > 0
    double modulation;    // optional relative threshold variation, |m| < 1
    double order;         // cycles per mechanical rotor revolution
    double phase_rad;
    double external_raw; // optional constant external effort
} hold_shaft_t;

static inline hold_shaft_t hold_shaft_init(double rotor_deg, double preload_raw,
                                           double static_raw) {
    hold_shaft_t a = {0};
    a.rotor_deg = rotor_deg;
    a.preload = preload_raw;
    a.static_raw = static_raw;
    a.kinetic_ratio = 0.40;
    a.inertia = 2.5;
    a.viscous = 2.0;
    a.current_ticks = 3.0;
    a.stiffness = 100.0;
    a.tau_s = 0.8;
    a.order = 2.0;
    a.stuck = true;
    return a;
}

static inline double hold_shaft_limit(const hold_shaft_t *a) {
    const double rad = a->rotor_deg * (3.14159265358979323846 / 180.0);
    return a->static_raw * (1.0 + a->modulation * cos(a->order * rad + a->phase_rad));
}

static inline double hold_shaft_step(hold_shaft_t *a, double command_raw) {
    const double dt = 0.001;
    a->current += (command_raw - a->current) / a->current_ticks;
    const double effort = a->current + a->preload + a->external_raw;
    const double limit = hold_shaft_limit(a);
    const double previous = a->rpm;
    double next = 0.0;
    if (previous != 0.0 || fabs(effort) > limit) {
        const double direction = previous == 0.0 ? effort : previous;
        const double drag = copysign(limit * a->kinetic_ratio, direction);
        next = previous + dt * (effort - drag - a->viscous * previous) / a->inertia;
        // Resolve a sign crossing at zero. Test static balance next tick.
        if (previous * next < 0.0)
            next = 0.0;
    }
    a->rpm = next;
    a->stuck = next == 0.0;
    const double deg_s = 3.0 * (previous + next); // trapezoidal, 6 deg/s per rpm
    a->rotor_deg += 19.0 * deg_s * dt;
    // Exact Maxwell update for piecewise constant mean shaft speed:
    // q' = -q/tau - K * deg_s. This term resists new motion in either direction.
    const double decay = exp(-dt / a->tau_s);
    a->preload = decay * a->preload - a->stiffness * deg_s * a->tau_s * (1.0 - decay);
    return next;
}
