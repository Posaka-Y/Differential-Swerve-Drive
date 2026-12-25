"""ROS-independent motion primitives shared by planner and trial scenarios."""
import bisect
import cmath
import itertools
import math
from typing import NamedTuple

from tools.constants.robot_constants import DRIVE, SAFETY_LIMITS
from tools.link import dsd_link as link

# Smooth cross20, same arc-length geometry and quintic speed law as benchmark.cpp.
R = 0.8
GAP = 4.25 - 2 * R
ARC = R * (math.pi - math.acos(2 * R / GAP))
LINE = math.sqrt(GAP**2 - 4 * R**2)
HALF = 2 * ARC + LINE
DURATION = {"figure8": HALF + 1.25, "straight": 4.0, "axis_cycle": 12.0, "return_home": 60.0}


def ramp(t, duration):
    u = min(1.0, max(0.0, t / duration))
    return (
        duration * u**4 * (2.5 - 3 * u + u * u) + max(0.0, t - duration),
        u**3 * (10 - 15 * u + 6 * u * u),
        30 * u * u * (1 - u) ** 2 / duration,
    )


def eight(s):
    if s > HALF:
        p, v = eight(2 * HALF - s)
        return p.conjugate(), -v.conjugate()
    normal = cmath.exp(1j * ARC / R)
    line = -R + (R + 1j * (s - ARC)) * normal
    near = s < ARC + LINE / 2
    angle = s / R if near else (HALF - s) / R - math.pi
    n = cmath.exp(1j * angle)
    curve = R * n - R - (0 if near else GAP)
    _, w, dw = ramp((s - ARC if near else ARC + LINE - s) + 0.2, 0.4)
    sign = 1 if near else -1
    return (
        curve + w * (line - curve),
        (1 - w) * sign * 1j * n + w * 1j * normal + sign * dw * (line - curve),
    )


def sample(route, t):
    """Local position and velocity in metres and m/s, fixed yaw."""
    t = max(0.0, min(t, DURATION[route]))
    if route == "return_home":
        # Without a localized plan the only valid relative reference is rest.
        return 0j, 0j
    if route in TRENCH_ROUTES:
        r = _DEFAULT_TRENCH[route].sample(t)
        return r.position, r.velocity
    if route == "axis_cycle":
        # right, left, back, front with a 0.5 s hold after each leg.
        points = (0j, -1j, 0j, -0.8 + 0j, 0j)
        i = min(3, int(t // 3))
        _, w, dw = ramp(t - 3 * i, 2.5)
        d = points[i + 1] - points[i]
        return points[i] + w * d, dw * d
    up, start, _ = ramp(t, 1.25)
    down, end, _ = ramp(t - DURATION[route] + 1.25, 1.25)
    s, v = 2 * (up - down), 2 * (start - end)
    if route == "straight":
        return complex(s), complex(v)
    pos, tangent = eight(s)
    return pos, tangent * v


# DRIVE_RATIO is a speed multiplier (KINEMATICS_AND_RPM.md).
WHEEL_LIMIT = math.tau * DRIVE["wheel_radius_m"] * DRIVE["drive_ratio"] * DRIVE["planned_motor_rpm"] / 60
TIMEOUT_NS = SAFETY_LIMITS["teleop_timeout_ms"] * 10**6


def corrected_transform(current, target, pivot, *, soft=False):
    """Limit the SE(2) correction at the commanded point, even far from map origin."""
    offset, yaw = current
    new_offset, new_yaw = target
    p = offset + cmath.exp(1j * yaw) * pivot
    delta = new_offset + cmath.exp(1j * new_yaw) * pivot - p
    turn = angle_delta(new_yaw - yaw)
    if soft and (abs(delta) > .35 or abs(turn) > .25):
        return current
    max_pos, max_yaw = (.002, .002) if soft else (.02, .03)
    yaw += max(-max_yaw, min(max_yaw, turn))
    p += delta * (max_pos / max(max_pos, abs(delta)))
    return p - cmath.exp(1j * yaw) * pivot, yaw


def angle_delta(angle):
    return math.remainder(angle, math.tau)


class Reference(NamedTuple):
    position: complex
    velocity: complex
    acceleration: complex
    jerk: complex
    yaw: float
    omega: float
    alpha: float


def finite(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("expected finite number")
    return float(value)


class WaypointTrajectory:
    """Absolute poses, shortest yaw arc, zero velocity/acceleration/jerk at each stop."""

    def __init__(self, waypoints, max_v_mps=2.0, max_omega_rad_s=2.0):
        speed, spin = finite(max_v_mps), finite(max_omega_rad_s)
        if min(speed, spin) <= 0:
            raise ValueError("non-positive speed limit")
        self.times = [0.0]
        self.points = []
        for x, y, yaw in waypoints:
            p, yaw = complex(finite(x), finite(y)), finite(yaw)
            if self.points:
                prev, heading = self.points[-1]
                distance, turn = abs(p - prev), angle_delta(yaw - heading)
                yaw = heading + turn
                if not distance and not turn:
                    continue
                # Peak of 140*u^3*(1-u)^3 is 35/16. Triangle inequality
                # bounds |v + omega x r_i| for every module at every yaw.
                travel = distance + DRIVE["module_radius_m"] * abs(turn)
                duration = (35 / 16) * max(distance / speed, abs(turn) / spin, travel / WHEEL_LIMIT)
                # Allow for extrapolating omega linearly across the 20 ms wire
                # segment. Relative error <= 12*(0.020/T)^2 (peak jerk / 2).
                self.times.append(finite(self.times[-1] + max(0.24, duration + 0.020)))
            self.points.append((p, yaw))
        if not self.points:
            raise ValueError("empty trajectory")
        self.duration = self.times[-1]

    def sample(self, t):
        if t <= 0 or t >= self.duration:
            p, yaw = self.points[0 if t <= 0 else -1]
            return Reference(p, 0j, 0j, 0j, yaw, 0.0, 0.0)
        i = bisect.bisect_right(self.times, t) - 1
        h = self.times[i + 1] - self.times[i]
        u = (t - self.times[i]) / h
        z = u * (1 - u)
        s = u**4 * (35 + u * (-84 + u * (70 - 20 * u)))
        v = 140 * z**3 / h
        a = 420 * z**2 * (1 - 2 * u) / h**2
        j = 840 * z * (1 - 5 * z) / h**3
        p, yaw = self.points[i]
        q, end = self.points[i + 1]
        d, turn = q - p, end - yaw
        return Reference(p + d * s, d * v, d * a, d * j, yaw + turn * s, turn * v, turn * a)


def field_home(team):
    # Reserve 50 mm outside the provisional chassis radius and the tracking guard.
    inset = .038 + .400 + TrenchCycle.safety_m + .050
    if team not in ("blue", "red"):
        raise ValueError("invalid team")
    return complex(7.-inset if team == "blue" else inset, 3.462)


class TrenchCycle:
    """Fixed heading. Home-relative for trials, absolute map coordinates with map_start."""

    allowed_speeds = (.5, 1., 1.5, 2.)
    safety_m = .060
    safety_rad = math.radians(5)
    trench_ys = (2.481, 4.443)

    def __init__(self, speed_m_s=0.5, team="blue", dwell_s=1.0, *, map_start=None, field_margin=False):
        if finite(speed_m_s) not in self.allowed_speeds or team not in ("blue", "red"):
            raise ValueError(f"expected {self.allowed_speeds} m/s and blue/red")
        if finite(dwell_s) <= 0:
            raise ValueError("expected positive dwell")
        self.home = field_home(team) if field_margin else complex(6.612 if team == "blue" else 0.388, 3.462)
        self.lane = 6.00 if team == "blue" else 1.00
        lane = self.lane
        start, self.heading = map_start if map_start is not None else (self.home, 0.)
        points = [start]
        if abs(start.real-lane) > 1e-9:
            points.append(complex(lane, start.imag))
        self._first_leg = first_leg = len(points)-1
        for y in self.trench_ys:
            mouth = complex(lane, y)
            points.extend((mouth, complex(3.5, y), mouth))
        points.extend((complex(lane, self.home.imag), self.home))
        origin = self.home if map_start is None else 0j
        self.points = tuple(p-origin for p in points)
        stop_legs = {1 + 3 * k for k in range(len(self.trench_ys))} | {3 * len(self.trench_ys) + 1}
        self.starts, self.travel = [], []
        self.duration = 0.
        for i, (a, b) in enumerate(zip(self.points, self.points[1:])):
            self.starts.append(self.duration)
            # Quintic smoothstep peaks at 15/8. Allow steering to reorient at corners.
            h = max(1.8, 1.875 * abs(b-a) / speed_m_s)
            self.travel.append(h)
            self.duration += h + (dwell_s if i-first_leg in stop_legs else 0.4)

    def reference(self, t):
        i = max(0, bisect.bisect_right(self.starts, t) - 1)
        dt, h = t - self.starts[i], self.travel[i]
        a, b = self.points[i:i+2]
        if dt <= 0 or dt >= h:
            ref = Reference(a if dt <= 0 else b, 0j, 0j, 0j, self.heading, 0., 0.)
        else:
            _, s, v = ramp(dt, h)
            u, d = dt/h, b-a
            acc = 60*u*(1-u)*(1-2*u)/h**2
            jerk = 60*(1-6*u*(1-u))/h**3
            ref = Reference(a+d*s, d*v, d*acc, d*jerk, self.heading, 0., 0.)
        return ref, i, None, dt >= h

    def sample(self, t):
        return self.reference(t)[0]


class ReturnScan:
    """One positive revolution, then hold until the planner binds a new map fix."""

    turn_s = 16.0
    timeout_s = 3.0

    def __init__(self, start, heading):
        self.points = (start,)
        self.heading = heading
        self.departure = None
        self.leg = None
        self.duration = self.turn_s + self.timeout_s

    def depart(self, t, leg):
        self.leg = leg
        self.departure = t
        self.duration = t + leg.duration

    def sample(self, t):
        if self.leg is not None and t >= self.departure:
            return self.leg.sample(t-self.departure)
        # Do not wrap the full turn to the shortest arc.
        u = min(1., max(0., t/self.turn_s))
        _, s, rate = ramp(u, 1.)
        accel = 60*u*(1-u)*(1-2*u)/self.turn_s**2
        return Reference(self.points[0], 0j, 0j, 0j, self.heading+math.tau*s,
                         math.tau*rate/self.turn_s, math.tau*accel)


class ReturnHome(TrenchCycle):
    """Absolute map legs with a full stop before changing direction."""

    def __init__(self, team, *, map_start, field_margin=False):
        start, self.heading = map_start
        if team not in ("blue", "red"):
            raise ValueError("invalid team")
        if not (.30 <= start.real <= 6.70 and .40 <= start.imag <= 6.52):
            raise ValueError("start pose outside field interior")
        self.home = field_home(team) if field_margin else complex(6.612 if team == "blue" else .388, 3.462)
        self.lane = lane = 6. if team == "blue" else 1.
        points = [start]
        y = start.imag
        across = start.real < 5.50 if team == "blue" else start.real > 1.50
        # Half a trench minus the provisional radius and tracking allowance.
        lateral = .481 - .400 - self.safety_m
        trench_centers = (0.519, 2.481, 4.443, 6.405)
        if across and min(abs(y-c) for c in trench_centers) > lateral:
            # From the opposite corridor a direct crossing can cut through
            # timber. Align there first. Never change Y inside a trench.
            opposite = 7.-lane
            if (start.real > 1.50 if team == "blue" else start.real < 5.50):
                raise ValueError("no clear trench exit")
            if start.real != opposite:
                points.append(complex(opposite, y))
            y = min(trench_centers, key=lambda c: abs(y-c))
            points.append(complex(opposite, y))
        if across or (abs(start.real-lane) > .02 and abs(y-self.home.imag) > .05):
            points.append(complex(lane, y))
        if abs(y-self.home.imag) > .02:
            points.append(complex(lane, self.home.imag))
        points.append(self.home)
        self.points = tuple(points)
        self.starts, self.travel = [], []
        self.duration = 0.
        for i, (a, b) in enumerate(itertools.pairwise(points)):
            final = i == len(points)-2
            # Quintic peak acceleration is 10/sqrt(3) * distance / h².
            distance = abs(b-a)
            speed = .20 if final or abs(a-self.home) <= .65 else .35
            h = max(1.875*distance/speed, math.sqrt(12*distance))
            self.starts.append(self.duration)
            self.travel.append(h)
            self.duration += h + (1. if final else .4)


def _fillet_path(points):
    """Sample straight lines and quartic Bézier turns with zero end curvature."""
    yield points[0], 0.
    for a, b, c in zip(points, points[1:], points[2:]):
        incoming, outgoing = b-a, c-b
        cut = min(.45, abs(incoming)/2, abs(outgoing)/2)
        x, y = -incoming*cut/abs(incoming), outgoing*cut/abs(outgoing)
        yield b+x, 0.
        # Control points relative to b: x, .45x, 0, .45y, y.
        for k in range(1, 81):
            u = k/80
            v = 1-u
            p = b + x*v**3*(1+.8*u) + y*u**3*(1+.8*v)
            d = -x*v*v*(2.2+3.2*u) + y*u*u*(2.2+3.2*v)
            dd = x*v*(1.2+9.6*u) + y*u*(1.2+9.6*v)
            yield p, abs((d.conjugate()*dd).imag)/abs(d)**3
    yield points[-1], 0.


class _SmoothLeg:
    """Forward/backward squared-speed envelope, then a uniform cubic B-spline."""
    step = .08
    corridor = None
    a_tan_max = 1.05
    a_brake_max = .78
    high_speed_brake_max = .95
    high_speed_tan_max = 1.30
    high_speed_trench_cap = 1.00
    a_lat_max = .85
    rate_max = math.radians(240)

    def __init__(self, points, speed, entering, exiting):
        high_speed = speed > 1.5
        a_tan_max = self.high_speed_tan_max if high_speed else self.a_tan_max
        a_brake_max = self.high_speed_brake_max if high_speed else self.a_brake_max
        a_lat_max = 0.95 if high_speed else self.a_lat_max
        if self.corridor:
            ns_cap, ns_accel, ns_brake, a_lat_max, window = self.corridor
        trench_cap = self.high_speed_trench_cap if high_speed else .80
        path, limit = self._sample_path(points, _fillet_path(points), speed, a_lat_max,
                                        trench_cap, entering, exiting)
        ds = [abs(b-a) for a, b in itertools.pairwise(path)]
        if self.corridor:
            # Classify by tangent so this works in both home-relative and map frames.
            north_south = [abs((b-a).imag) > abs((b-a).real)
                           for a, b in itertools.pairwise(path)]
            for i, ns in enumerate(north_south):
                if ns:
                    limit[i] = min(limit[i], ns_cap**2)
        for i, distance in enumerate(ds):
            accel = ns_accel if self.corridor and north_south[i] else a_tan_max
            limit[i+1] = min(limit[i+1], limit[i]+2*accel*distance)
        remaining = 0.
        slow_distance = .74 if self.corridor else .70
        for i in reversed(range(len(ds))):
            remaining += ds[i]
            # Brake before the home turn. Leave room for spline smoothing
            # ahead of the final 0.65 m, including the stop at the wall.
            braking = ns_brake if self.corridor and north_south[i] else a_brake_max
            if not entering:
                if remaining <= slow_distance:
                    limit[i] = min(limit[i], .20**2)
                if remaining <= 1.4:
                    braking = min(braking, .499)  # Allow for spline interpolation at the turn.
            limit[i] = min(limit[i], limit[i+1]+2*braking*ds[i])
        self._spline(path, limit, ds, window if self.corridor else 1)

    def _sample_path(self, points, geometry, speed, a_lat_max, trench_cap, entering, exiting):
        path, limit = [], []
        for p, curvature in geometry:
            # Subdivide long straights so acceleration and braking can meet.
            if path:
                a = path[-1]
                n = math.ceil(abs(p-a)/.012)
                for k in range(1, n):
                    path.append(a+(p-a)*(k/n))
                    limit.append(speed**2)
            path.append(p)
            limit.append(min(speed**2, a_lat_max/curvature, (self.rate_max/curvature)**2)
                         if curvature else speed**2)
        # Reserve tracking margin for map slew on both trench straights.
        for i, p in enumerate(path):
            if ((entering and p.imag == points[-1].imag)
                    or (exiting and p.imag == points[0].imag)):
                limit[i] = min(limit[i], trench_cap**2)
        limit[0] = limit[-1] = 0.
        return path, limit

    def _spline(self, path, limit, ds, window=1, *, fit_step=False):
        speeds = list(map(math.sqrt, limit))
        times = [0.]
        for i, distance in enumerate(ds):
            times.append(times[-1]+2*distance/(speeds[i]+speeds[i+1]))

        # Resample constant-acceleration intervals. Tripled end controls give
        # exactly zero velocity and acceleration at each dwell.
        self.controls = [path[0]]*3
        count = math.ceil(times[-1]/self.step)
        if fit_step:
            self.step = times[-1]/count
        for k in range(1, count):
            t = k*times[-1]/count
            i = bisect.bisect_right(times, t)-1
            dt = t-times[i]
            u = dt/(times[i+1]-times[i])
            s = dt*(speeds[i]+.5*u*(speeds[i+1]-speeds[i]))
            self.controls.append(path[i]+(path[i+1]-path[i])*(s/ds[i]))
        self.controls.extend([path[-1]]*3)
        if window > 1:
            # Convolve with a boxcar, extending the stationary ends so that
            # the first and last three controls remain identical.
            pad = window-1
            c = [path[0]]*pad + self.controls + [path[-1]]*pad
            self.controls = [sum(c[i:i+window])/window for i in range(len(c)-pad)]
            count += pad
        self.duration = (count+2)*self.step

    def sample(self, t, yaw):
        h = self.step
        i = min(int(t/h), len(self.controls)-4)
        u = t/h-i
        a, b, c, d = self.controls[i:i+4]
        v, w, z = b-a, c-b, d-c
        acc, jerk = w-v, z-2*w+v
        vel = (v+w)/2
        p = b+acc/6+u*(vel+u*(acc/2+u*jerk/6))
        return Reference(p, (vel+u*(acc+u*jerk/2))/h, (acc+u*jerk)/h**2,
                         jerk/h**3, yaw, 0., 0.)


class TrenchSmooth(TrenchCycle):
    """Continuous traversals with holds only at the trenches and home."""

    leg_type = _SmoothLeg

    def __init__(self, speed_m_s=.5, team="blue", dwell_s=1., *, map_start=None, field_margin=False):
        super().__init__(speed_m_s, team, dwell_s, map_start=map_start, field_margin=field_margin)
        self.legs = []
        self.starts, self.travel = [], []
        self.duration = 0.
        n = len(self.trench_ys)
        first = self._first_leg
        outbound = self.points[:first+3]
        # A very short lateral pullout would demand an arbitrarily tight turn.
        if len(outbound) == 4 and abs(outbound[1]-outbound[0]) < .15:
            outbound = (outbound[0], *outbound[2:])
        sequences = [outbound]
        for k in range(n-1):
            sequences.append(self.points[first+2+3*k:first+6+3*k])
        sequences.append(self.points[-4:])
        for i, points in enumerate(sequences):
            leg = self.leg_type(points, speed_m_s, entering=i < n, exiting=i > 0)
            self.legs.append(leg)
            self.starts.append(self.duration)
            self.travel.append(leg.duration)
            self.duration += leg.duration+dwell_s

    def reference(self, t):
        i = max(0, bisect.bisect_right(self.starts, t)-1)
        dt = t-self.starts[i]
        leg = self.legs[i]
        if dt <= 0 or dt >= leg.duration:
            p = leg.controls[0 if dt <= 0 else -1]
            ref = Reference(p, 0j, 0j, 0j, self.heading, 0., 0.)
        else:
            ref = leg.sample(dt, self.heading)
        return ref, i, None, dt >= leg.duration


class TrenchFourSmooth(TrenchSmooth):
    """Continuous smooth entry/exit across all four trenches (3 -> 4 -> 2 -> 1 -> home)."""

    trench_ys = (2.481, 0.519, 4.443, 6.405)


def _ramped_turns(points, max_cut):
    """Integrate a quarter turn with linear curvature ramps over each outer 16%."""
    intervals = 320
    ramp = .16*intervals
    q = [min(1., k/ramp, (intervals-k)/ramp) for k in range(intervals+1)]
    scale = math.pi/(2*sum(q))
    theta = itertools.accumulate(((a+b)*scale/2 for a, b in itertools.pairwise(q)), initial=0.)
    tangent = [cmath.exp(1j*t) for t in theta]
    delta = [(a+b)/2 for a, b in itertools.pairwise(tangent)]
    yield points[0], 0.
    for a, b, c in zip(points, points[1:], points[2:]):
        incoming, outgoing = b-a, c-b
        cut = min(max_cut, abs(incoming)/2, abs(outgoing)/2)
        incoming, outgoing = incoming/abs(incoming), outgoing/abs(outgoing)
        ds = cut/sum(delta).real
        p = b-cut*incoming
        yield p, 0.
        for d, curvature in zip(delta[:-1], q[1:-1]):
            p += ds*(d.real*incoming+d.imag*outgoing)
            yield p, curvature*scale/ds
        yield b+cut*outgoing, 0.
    yield points[-1], 0.


class _FastLeg(_SmoothLeg):
    def __init__(self, points, speed, entering, exiting):
        long_leg = entering and exiting and abs(points[2]-points[1]) > 5.
        # Only 4 -> 1 has enough room for 3 m/s. Keep both passes through
        # trench 3 and the entire 2 m/s profile on the original envelope.
        fast = long_leg and speed == 3.
        if fast:
            cut, self.step = .21, .01
            east_west, trench_cap = 1.19, 1.6
        else:
            cut, self.step = (.32, .02) if long_leg else (.95, .08)
            east_west, trench_cap = .8, 1.2
        geometry = _ramped_turns(points, cut)
        path, limit = self._sample_path(points, geometry, speed, 1.0, trench_cap, entering, exiting)
        delta = [b-a for a, b in itertools.pairwise(path)]
        ds = list(map(abs, delta))
        ns = [abs(d.imag) > abs(d.real) for d in delta]
        for i, distance in enumerate(ds):
            accel = east_west
            if ns[i]:
                accel = 2.1 if fast else (1.4 if limit[i] < 2.0**2 else 1.0)
            limit[i+1] = min(limit[i+1], limit[i]+2*accel*distance)
        remaining = 0.
        for i in reversed(range(len(ds))):
            remaining += ds[i]
            brake = east_west
            if ns[i] and fast:
                # Ease off between 2.75 and 2.45 m/s while the drive catches
                # up with the change from acceleration to braking.
                if limit[i+1] >= 2.75**2:
                    brake = 1.4
                elif limit[i+1] >= 2.45**2:
                    brake = .5
                else:
                    brake = 2.3
            elif ns[i]:
                brake = 1.4 if limit[i+1] < 2.0**2 else 1.0
            if not entering and remaining <= 1.4:
                brake = .499
                if remaining <= .74:
                    limit[i] = min(limit[i], .20**2)
            limit[i] = min(limit[i], limit[i+1]+2*brake*ds[i])
        self._spline(path, limit, ds, fit_step=True)


class TrenchFourFast(TrenchFourSmooth):
    """G3Y with a fast northbound straight and inset home, including relative trials."""

    allowed_speeds = (2., 3.)
    trench_ys = (2.481, .519, 6.405, 4.443)
    leg_type = _FastLeg

    def __init__(self, speed_m_s=3., team="blue", dwell_s=1., *, map_start=None, field_margin=True):
        if dwell_s != 1.:
            raise ValueError("trench_four_fast requires 1 s holds")
        super().__init__(speed_m_s, team, dwell_s, map_start=map_start, field_margin=True)


class _FieldBrakeLeg(_SmoothLeg):
    high_speed_tan_max = .95
    high_speed_brake_max = .65


class FieldBrakeFour(TrenchFourSmooth):
    """Inset-home 2 m/s cap with the 231832 replay envelope."""
    leg_type = _FieldBrakeLeg


class _Cap120Leg(_FieldBrakeLeg):
    high_speed_trench_cap = 1.20


class _Cap120Four(FieldBrakeFour):
    leg_type = _Cap120Leg


class _GentleLeg(_FieldBrakeLeg):
    high_speed_tan_max = .75
    high_speed_brake_max = .60
    # NS speed, acceleration, braking, lateral acceleration, smoothing samples.
    corridor = (1.20, .75, .60, .70, 7)


class GentleFour(FieldBrakeFour):
    leg_type = _GentleLeg


class _Gentle120Leg(_GentleLeg):
    high_speed_trench_cap = 1.20


class _Gentle120Four(GentleFour):
    leg_type = _Gentle120Leg


def parse_trench_caps(value, *, enabled, corridor="standard"):
    if corridor not in ("standard", "gentle") or (corridor == "gentle" and not enabled):
        raise ValueError("gentle corridor requires blue ground field trench_four_smooth at 2.0 m/s")
    caps = value.split(",")
    if len(caps) > 5 or any(c not in ("1.00", "1.20") for c in caps):
        raise ValueError("trench_caps requires 1–5 comma-separated values of 1.00 or 1.20")
    if value != "1.00" and not enabled:
        raise ValueError("custom trench_caps require blue ground field trench_four_smooth at 2.0 m/s")
    return tuple(map(float, caps))


class FieldLaps:
    """One measured departure, then fixed home and heading in the same map frame."""

    home_rest_us = 2_500_000

    def __init__(self, caps, map_start, *, gentle=False):
        self.laps, self.starts = [], []
        self.duration = 0.
        for cap in caps:
            if self.laps:
                # Includes 1 s at home already. Allow 0.4 s to settle,
                # 2 s measured rest and 0.1 s chunk lookahead.
                self.duration += self.home_rest_us*1e-6 - 1.
                if map_start is not None:
                    map_start = self.home, self.heading
            if gentle:
                cls = GentleFour if cap == 1. else _Gentle120Four
            else:
                cls = FieldBrakeFour if cap == 1. else _Cap120Four
            lap = cls(2., "blue", map_start=map_start, field_margin=True)
            self.home, self.heading = lap.home, lap.heading
            self.starts.append(self.duration)
            self.laps.append(lap)
            self.duration += lap.duration
        self.starts_us = [round(t*1e6) for t in self.starts]

    def sample(self, t):
        i = max(0, bisect.bisect_right(self.starts, t)-1)
        return self.laps[i].sample(t-self.starts[i])


TRENCH_ROUTES = {
    "trench_cycle": TrenchCycle,
    "trench_smooth": TrenchSmooth,
    "trench_four_smooth": TrenchFourSmooth,
    "trench_four_fast": TrenchFourFast,
}
_DEFAULT_TRENCH = {name: cls() for name, cls in TRENCH_ROUTES.items()}
DURATION.update({name: plan.duration for name, plan in _DEFAULT_TRENCH.items()})


def chunk(route, seq, epoch, t0_us, start_us, origin=0j, yaw=0.0):
    h = 0.020
    axis = cmath.exp(1j * yaw)
    t = (t0_us - start_us) * 1e-6
    if not isinstance(route, str):
        refs = [route.sample(t + i * h) for i in range(4)]
        knots = [(r.position, r.velocity) for r in refs]
        angles = [(yaw + r.yaw, r.omega, r.alpha) for r in refs]
    else:
        knots = [sample(route, t + i * h) for i in range(4)]
        angles = [(yaw, 0.0, 0.0)] * 3
    segments = []
    for (p, v), (q, w) in itertools.pairwise(knots):
        mean = (q - p) / h
        a = axis * (6 * mean - 4 * v - 2 * w) / h
        j = axis * 6 * (v + w - 2 * mean) / h**2
        p, v = origin + axis * p, axis * v
        segments.append(
            (
                20000,
                p.real,
                v.real,
                a.real,
                j.real,
                p.imag,
                v.imag,
                a.imag,
                j.imag,
                *angles[len(segments)],
            )
        )
    return link.trajectory_chunk(seq, epoch, t0_us, segments)
