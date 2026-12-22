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
DURATION = {"figure8": HALF + 1.25, "straight": 4.0, "axis_cycle": 12.0}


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
    if route == "trench_cycle":
        r = _DEFAULT_TRENCH.sample(t)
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


class TrenchCycle:
    """Fixed heading. Home-relative for trials, absolute map coordinates with map_start."""

    safety_m = .060
    safety_rad = math.radians(5)

    def __init__(self, speed_m_s=0.5, team="blue", dwell_s=1.0, *, map_start=None):
        if finite(speed_m_s) not in (0.5, 1.0, 1.5) or team not in ("blue", "red"):
            raise ValueError("expected 0.5/1.0/1.5 m/s and blue/red")
        if finite(dwell_s) <= 0:
            raise ValueError("expected positive dwell")
        self.home = complex(6.612 if team == "blue" else 0.388, 3.462)
        self.lane = 6.00 if team == "blue" else 1.00
        lane = self.lane
        lower, upper = complex(lane, 2.481), complex(lane, 4.443)
        start, self.heading = map_start if map_start is not None else (self.home, 0.)
        points = [start]
        if abs(start.real-lane) > 1e-9:
            points.append(complex(lane, start.imag))
        first_leg = len(points)-1
        points.extend((lower, 3.5+2.481j, lower, upper, 3.5+4.443j, upper,
                       complex(lane, self.home.imag), self.home))
        origin = self.home if map_start is None else 0j
        self.points = tuple(p-origin for p in points)
        self.starts, self.travel = [], []
        self.duration = 0.
        for i, (a, b) in enumerate(zip(self.points, self.points[1:])):
            self.starts.append(self.duration)
            # Quintic smoothstep peaks at 15/8. Allow steering to reorient at corners.
            h = max(1.8, 1.875 * abs(b-a) / speed_m_s)
            self.travel.append(h)
            self.duration += h + (dwell_s if i-first_leg in (1, 4, 7) else 0.4)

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


_DEFAULT_TRENCH = TrenchCycle()
DURATION["trench_cycle"] = _DEFAULT_TRENCH.duration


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
