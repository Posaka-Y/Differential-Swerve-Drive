"""Offline only. Candidate paths are never selectable as mission goals."""

import bisect
import cmath
import math

import numpy as np
from dsd_ros2 import planner_node as pl
from scipy.interpolate import PPoly, make_interp_spline


def figure_path(geometry):
    s = np.linspace(0.0, 2 * pl.HALF, 4097)
    p = np.array([geometry(t)[0] for t in s])
    return make_interp_spline(s, np.column_stack((p.real, p.imag, np.zeros_like(s))), k=5)


def through(points):
    """Explicit pass-through poses only. Endpoint yaw derivatives vanish."""
    q = np.array(points, dtype=float)
    q[:, 2] = np.unwrap(q[:, 2])
    ds = np.linalg.norm(np.diff(q[:, :2], axis=0), axis=1)
    if np.any(ds < 1e-5):
        raise ValueError("split stops and pure rotations before fitting")
    s = np.r_[0.0, np.cumsum(ds)]
    bc = []
    for i in (0, -1):
        tangent = np.diff(q, axis=0)[i] / ds[i]
        tangent[2] = 0.0
        bc.append([(1, tangent), (2, np.zeros(3))])
    return make_interp_spline(s, q, k=5, bc_type=bc)


def coefficients(path, s, steer=True, motor=True):
    """Return caps on x and rows |A*u+B*x| <= 1 at each node."""
    (_, _, psi), (px, py, w), (ax, ay, alpha), (jx, jy, jw) = (path(s, i).T for i in range(4))
    p, a, j = px + 1j * py, ax + 1j * ay, jx + 1j * jy
    D = pl.DRIVE
    z = np.exp(-1j * psi)
    inv = np.maximum(abs(p) / 2, abs(w) / 2)
    rows = [(w / 6, alpha / 6)]
    # Inscribed 16-gon in the 6 m/s^2 acceleration disk.
    for n in range(8):
        axis = cmath.exp(1j * math.pi * n / 8) / (6 * math.cos(math.pi / 16))
        rows.append(((axis * p).real, (axis * a).real))
    for m in D["modules"]:
        r = complex(m["x_m"], m["y_m"])
        b = z * p + 1j * r * w
        if np.min(abs(b)) < 1e-5:
            raise ValueError("singular module direction")
        db = z * (a - 1j * w * p) + 1j * r * alpha
        ddb = z * (j - 2j * w * a - (1j * alpha + w * w) * p) + 1j * r * jw
        k = (db / b).imag
        dk = (ddb / b - (db / b) ** 2).imag
        rpm = abs(b) * 60 / (math.tau * D["wheel_radius_m"])
        budget = rpm / D["drive_ratio"]
        if motor:
            budget += abs(k) * 60 / math.tau / D["steer_ratio"]
        inv = np.maximum(inv, budget / D["planned_motor_rpm"])
        rows.append((rpm / 4000, rpm * (db / b).real / 4000))
        if steer:
            inv = np.maximum(inv, abs(k) / math.radians(540))
            rows.append((k / math.radians(3600), dk / math.radians(3600)))
    if not np.all(np.isfinite(inv)) or np.min(inv) <= 0:
        raise ValueError("invalid path")
    return inv**-2, np.array(rows).transpose(2, 1, 0)


def solve(s, caps, rows):
    """TOPP-RA with zero terminal speed. Eliminate y from |a*x+b*y| <= 1."""
    delta = np.diff(s)
    a, b = rows.transpose(1, 0, 2)
    slope = np.vstack((a[:-1].T, a[1:].T)).T / (2 * delta[:, None])
    left = -slope.copy()
    right = slope.copy()
    left[:, : b.shape[1]] += b[:-1]
    right[:, b.shape[1] :] += b[1:]
    # For nonzero b, y lies between -a/b*x +/- 1/|b|. Projection
    # needs every lower <= every upper, including y >= 0 and y <= K.
    zero = right == 0
    caps = caps.copy()
    caps[:-1] = np.minimum(
        caps[:-1], 1 / np.maximum(1e-30, np.max(np.where(zero, abs(left), 0), axis=1))
    )
    right[zero] = 1
    slope = np.where(zero, 0.0, -left / right)
    radius = np.where(zero, np.inf, 1 / abs(right))
    caps[-1] = 0
    for i in reversed(range(len(delta))):
        x = caps[i]
        m, r = slope[i], radius[i]
        while True:
            low, high = m * x - r, m * x + r
            j, k = low.argmax(), high.argmin()
            if max(0.0, low[j]) <= min(caps[i + 1], high[k]) + 1e-11:
                break
            ml, rl = (m[j], r[j]) if low[j] > 0 else (0.0, 0.0)
            mh, rh = (m[k], r[k]) if high[k] < caps[i + 1] else (0.0, caps[i + 1])
            bound = (rl + rh) / (ml - mh)
            if not 0 <= bound < x:
                raise ValueError("projection failed")
            x = bound
        caps[i] = x
    caps[0] = 0
    for i in range(len(delta)):
        y = slope[i] * caps[i]
        caps[i + 1] = min(caps[i + 1], (y + radius[i]).min())
        if caps[i + 1] < max(0.0, (y - radius[i]).max()) - 1e-8:
            raise ValueError("unreachable")
    return np.sqrt(np.maximum(caps, 0))


class Timed(pl.WaypointTrajectory):
    """Research sampler, not a certified continuous or wire-feasible trajectory."""

    def __init__(self, path, n=1000, duration=None, window=0.0, **options):
        self.path = path
        self.s = np.linspace(path.t[path.k], path.t[-path.k - 1], n + 1)
        speed = solve(self.s, *coefficients(path, self.s, **options))
        if np.any(speed[1:] + speed[:-1] <= 0):
            raise ValueError("no moving interval")
        dt = 2 * np.diff(self.s) / (speed[1:] + speed[:-1])
        self.fastest = sum(dt)
        scale = 1.0 if duration is None else (duration - window) / self.fastest
        if scale < 1:
            raise ValueError("requested duration too short")
        self.v = speed / scale
        self.u = np.diff(self.v) / (scale * dt)
        self.times = np.r_[0.0, (scale * dt).cumsum()]
        self.duration = self.times[-1] + window
        self.window = window
        if window:
            # Exact moving average of s(t) extended with stationary endpoints.
            times = np.r_[-window, self.times, self.duration]
            coeff = [np.r_[0.0, self.u / 2, 0.0], np.r_[0.0, self.v], np.r_[0.0, self.s]]
            self.integral = PPoly(coeff, times).antiderivative()

    def sample(self, t):
        if t <= 0 or t >= self.duration:
            s, v, u = self.s[0 if t <= 0 else -1], 0.0, 0.0
            du = 0.0
        elif self.window:
            s, v, u, du = (
                (self.integral(t, i) - self.integral(t - self.window, i)) / self.window for i in range(4)
            )
        else:
            i = bisect.bisect_right(self.times, t) - 1
            h = t - self.times[i]
            u, du = self.u[i], 0.0
            s, v = self.s[i] + h * (self.v[i] + h * u / 2), self.v[i] + h * u
        q, a, b, c = (self.path(s, k) for k in range(4))
        vel, acc, jerk = a * v, a * u + b * v * v, c * v**3 + 3 * b * v * u + a * du
        return pl.Reference(
            complex(*q[:2]),
            complex(*vel[:2]),
            complex(*acc[:2]),
            complex(*jerk[:2]),
            q[2],
            vel[2],
            acc[2],
        )


class Redirect(pl.WaypointTrajectory):
    """Fixed yaw example only. Splice at a future knot on the original plan."""

    def __init__(self, old, split, end, seconds):
        from scipy.interpolate import BPoly

        self.old, self.split, self.duration = old, split, split + seconds
        start = old.sample(split)
        if start.omega or start.alpha or seconds <= 0 or not 0 < split < old.duration:
            raise ValueError("expected moving fixed-heading splice")
        self.yaw = start.yaw
        self.curve = BPoly.from_derivatives(
            [split, self.duration],
            [[start.position, start.velocity, start.acceleration], [end, 0j, 0j]],
        )

    def sample(self, t):
        if t < self.split:
            return self.old.sample(t)
        if t >= self.duration:
            return pl.Reference(complex(self.curve(self.duration)), 0j, 0j, 0j, self.yaw, 0.0, 0.0)
        return pl.Reference(*(complex(self.curve(t, i)) for i in range(4)), self.yaw, 0.0, 0.0)
