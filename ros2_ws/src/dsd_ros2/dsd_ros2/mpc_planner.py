"""Finite horizon differential swerve MPC. All states in odom, SI units."""

import cmath
import itertools
from dataclasses import astuple, dataclass
from math import cos, hypot, isfinite, pi, sin
from time import perf_counter
from typing import NamedTuple

from tools.constants.drive_installation import AZIMUTH_DEG
from tools.constants.robot_constants import DRIVE
from tools.link.dsd_link import trajectory_chunk

from .trajectory import Reference, angle_delta, sample

H = 0.02
D = H * H / 2
E = H**3 / 6
MODULES = tuple((DRIVE["module_radius_m"] * cos(a*pi/180), DRIVE["module_radius_m"] * sin(a*pi/180))
                for a in AZIMUTH_DEG)
DR = 60 / (2 * pi * DRIVE["wheel_radius_m"] * DRIVE["drive_ratio"])
SR = 30 / (pi * DRIVE["steer_ratio"])
LIMIT = DRIVE["planned_motor_rpm"]
STEER = 90 / DRIVE["steer_ratio"]
EPS = DRIVE["zero_speed_epsilon_mps"]


@dataclass(frozen=True)
class MpcConfig:
    horizon: int = 20
    eta: float = 0.95
    v_max: float = 3.8
    omega_max: float = 6.0
    a_max: float = 9.0
    alpha_max: float = 16.0
    j_max: float = 180.0
    alpha_dot_max: float = 120.0
    robot_radius: float = 0.0
    rho: float = 40.0
    rho_u: float = 0.0001
    max_iterations: int = 10
    budget_ms: float = 8.0
    tolerance: float = 0.0001

    def __post_init__(self):
        if (
            type(self.horizon) != int
            or type(self.max_iterations) != int
            or not 3 <= self.horizon <= 100
            or not 0 < self.eta <= 1
            or self.robot_radius < 0
            or self.max_iterations < 1
            or not all(
                isfinite(x) and x > 0
                for k, x in vars(self).items()
                if k != "robot_radius"
            )
            or not isfinite(self.robot_radius)
        ):
            raise ValueError("invalid MPC limits")


@dataclass(frozen=True)
class CircleObstacle:
    x: float
    y: float
    radius: float

    def __post_init__(self):
        if not all(map(isfinite, astuple(self))) or self.radius <= 0:
            raise ValueError("invalid circle")


@dataclass(frozen=True)
class FieldBounds:
    xmin: float
    xmax: float
    ymin: float
    ymax: float

    def __post_init__(self):
        if (
            not all(map(isfinite, astuple(self)))
            or self.xmin >= self.xmax
            or self.ymin >= self.ymax
        ):
            raise ValueError("invalid bounds")


@dataclass(frozen=True)
class MpcState:
    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    omega: float = 0.0
    ax: float = 0.0
    ay: float = 0.0
    alpha: float = 0.0

    def vector(self):
        return [
            self.x,
            self.y,
            self.yaw,
            self.vx,
            self.vy,
            self.omega,
            self.ax,
            self.ay,
            self.alpha,
        ]


@dataclass
class MpcDiagnostics:
    iterations: int = 0
    rti: int = 0
    primal: float = 0.0
    dual: float = 0.0
    fallback_count: int = 0
    fallback: bool = False
    timed_out: bool = False
    solve_ms: float = 0.0
    max_ratio: float = 0.0


@dataclass
class MpcSolution:
    states: list
    inputs: list
    diagnostics: MpcDiagnostics


class Budget(NamedTuple):
    motor_rpm: tuple
    max_ratio: float
    common_scale: float


def evaluate_differential_l1(vx, vy, omega, ax, ay, alpha, yaw, config=MpcConfig()):
    c, s = cos(yaw), sin(yaw)
    u, v = c * vx + s * vy, c * vy - s * vx
    a, b = c * ax + s * ay + omega * v, c * ay - s * ax - omega * u
    budgets = []
    for x, y in MODULES:
        i, j = u - omega * y, v + omega * x
        speed = hypot(i, j)
        steer = (
            SR * abs(i * (b + alpha * x) - j * (a - alpha * y)) / (speed**2 + 0.04**2)
        )
        budgets.append(0.0 if speed <= EPS else DR * speed + min(STEER, steer))
    ratio = max(budgets) / LIMIT
    return Budget(tuple(budgets), ratio, 1 / max(1.0, ratio))


@dataclass(frozen=True)
class MovingTargetReference:
    position: complex
    velocity: complex
    catcher_offset: complex = 0j
    yaw: float = 0.0

    def sample(self, t):
        return Reference(
            self.position
            + t * self.velocity
            - self.catcher_offset * cmath.exp(1j * self.yaw),
            self.velocity,
            0j,
            0j,
            self.yaw,
            0.0,
            0.0,
        )


# State stage weights for position, velocity and acceleration; jerk input weight.
Q = (40000.0, 180.0, 1.0)
R = 0.00012
A = ((1, H, D), (0, 1, H), (0, 0, 1))
B = (E, D, H)


def _cache(n, rho, ru):
    q = [v + rho for v in Q]
    P = [[q[i] if i == j else 0 for j in range(3)] for i in range(3)]
    rows = []
    for _ in range(n):
        PA = [
            [sum(P[i][k] * A[k][j] for k in range(3)) for j in range(3)]
            for i in range(3)
        ]
        g = [sum(B[k] * PA[k][j] for k in range(3)) for j in range(3)]
        inv = 1 / (
            R + ru + sum(B[i] * P[i][j] * B[j] for i in range(3) for j in range(3))
        )
        K = [v * inv for v in g]
        rows.append((*K, inv, P))
        P = [
            [
                sum(A[k][i] * PA[k][j] for k in range(3))
                - g[i] * K[j]
                + (q[i] if i == j else 0)
                for j in range(3)
            ]
            for i in range(3)
        ]
    return rows[::-1]


def _lqr(start, refs, inputs, cache, z=None, dual=None):
    n = len(cache)
    states = [start] + [[0.0] * 9 for _ in cache]
    controls = [[0.0] * 3 for _ in cache]
    for i in range(3):
        p = v = a = 0.0
        for k in range(n - 1, -1, -1):
            r = refs[k + 1]
            p -= Q[0] * r[i]
            v -= Q[1] * r[i + 3]
            a -= Q[2] * r[i + 6]
            f = R * inputs[k][i]
            if z is not None:
                w, d = z[k], dual[k]
                p += w[0] * (d[i] - w[1][i])
                v += w[0] * (d[i + 3] - w[1][i + 3])
                a += w[0] * (d[i + 6] - w[1][i + 6])
                f += w[2] * (w[3][i] - d[i + 9])
            kp, kv, ka, inv, _ = cache[k]
            b = f - E * p - D * v - H * a
            controls[k][i] = inv * b
            p, v, a = p + kp * b, v + H * p + kv * b, a + H * v + D * p + ka * b
        p, v, a = start[i], start[i + 3], start[i + 6]
        for k, (kp, kv, ka, _, _) in enumerate(cache):
            j = controls[k][i] - kp * p - kv * v - ka * a
            controls[k][i] = j
            p, v, a = p + H * v + D * a + E * j, v + H * a + D * j, a + H * j
            x = states[k + 1]
            x[i], x[i + 3], x[i + 6] = p, v, a
    return states, controls


def _planes(r, cfg, steer, obs, bounds):
    c, s = cos(r[2]), sin(r[2])
    u, v, w = c * r[3] + s * r[4], c * r[4] - s * r[3], r[5]
    rows = []

    def add(offset, h, b):
        norm = sum(t * t for t in h)
        if norm:
            rows.append((offset, h, b, 1 / norm))

    for i, (x, y) in enumerate(MODULES):
        a, b = u - w * y, v + w * x
        speed = hypot(a, b)
        if steer and speed < 0.05:
            l, m = -sin(steer[i]), cos(steer[i])
            h = (c * l - s * m, s * l + c * m, x * m - y * l)
            add(3, h, 0.001)
            add(3, tuple(-t for t in h), 0.001)
        if speed <= EPS:
            continue
        l, m = a / speed, b / speed
        tx, ty = c * l - s * m, s * l + c * m
        scale = SR * speed / (speed * speed + 0.0016)
        ds = (DR * tx, DR * ty, DR * (x * m - y * l), 0.0, 0.0, 0.0)
        ss = tuple(scale * t for t in (-w * tx, -w * ty, 0.0, -ty, tx, x * l + y * m))
        for sign in (-1, 1):
            h = tuple(sign * t for t in ss)
            add(3, h, STEER)
            for d in (-1, 1):
                add(3, tuple(t + d * f for t, f in zip(h, ds)), cfg.eta * LIMIT)
    for o in obs:
        dx, dy = r[0] - o.x, r[1] - o.y
        length = hypot(dx, dy)
        nx, ny = (dx / length, dy / length) if length else (0, 1)
        add(0, (-nx, -ny), -nx * o.x - ny * o.y - o.radius - cfg.robot_radius)
    if bounds:
        add(0, (1, 0), bounds.xmax)
        add(0, (-1, 0), -bounds.xmin)
        add(0, (0, 1), bounds.ymax)
        add(0, (0, -1), -bounds.ymin)
    return rows


def _clip(v, b):
    return max(-b, min(b, v))


def _project(x, rows, cfg):
    # Dykstra corrections are scalar along a plane normal, pairs for disks.
    if (
        hypot(*x[3:5]) <= cfg.v_max
        and hypot(*x[6:8]) <= cfg.a_max
        and abs(x[5]) <= cfg.omega_max
        and abs(x[8]) <= cfg.alpha_max
        and all(sum(t * x[i + k] for k, t in enumerate(h)) <= b for i, h, b, _ in rows)
    ):
        return x
    corrections = [0.0] * len(rows)
    disks = [[3, cfg.v_max, 0.0, 0.0], [6, cfg.a_max, 0.0, 0.0]]
    box = [(5, cfg.omega_max, 0.0), (8, cfg.alpha_max, 0.0)]
    for _ in range(10):
        old = x.copy()
        for disk in disks:
            i, r, a, b = disk
            u, v = x[i] + a, x[i + 1] + b
            f = r / max(r, hypot(u, v))
            x[i], x[i + 1] = u * f, v * f
            disk[2], disk[3] = u - x[i], v - x[i + 1]
        for j, (i, r, d) in enumerate(box):
            v = x[i] + d
            x[i] = _clip(v, r)
            box[j] = (i, r, v - x[i])
        for j, (i, h, b, inv) in enumerate(rows):
            delta = (sum(t * x[i + k] for k, t in enumerate(h)) - b) * inv
            if delta <= 0 and not corrections[j]:
                continue
            step = max(-corrections[j], delta)
            corrections[j] += step
            for k, t in enumerate(h):
                x[i + k] -= step * t
        if x == old or max(abs(a - b) for a, b in zip(old, x)) < 1e-9:
            break
    return x


def _advance(x, j, h=H):
    return (
        [x[i] + h * (x[i + 3] + h * (0.5 * x[i + 6] + h * j[i] / 6)) for i in range(3)]
        + [x[i + 3] + h * (x[i + 6] + h * j[i] / 2) for i in range(3)]
        + [x[i + 6] + h * j[i] for i in range(3)]
    )


def _budget(x):
    return evaluate_differential_l1(*x[3:], x[2]).max_ratio


def solution_to_chunk(sol, seq, epoch, t0_us):
    return trajectory_chunk(
        seq,
        epoch,
        t0_us,
        [
            (
                20000,
                r.x,
                r.vx,
                r.ax,
                j[0],
                r.y,
                r.vy,
                r.ay,
                j[1],
                r.yaw,
                r.omega,
                r.alpha + 0.5 * H * j[2],
            )
            for r, j in zip(sol.states[:3], sol.inputs)
        ],
    )


def _guide(refs, obs, cfg):
    # Seed a side for the nonconvex, head-on case. The tangent plane alone
    # would leave a symmetric straight-line optimum stopped before the disk.
    for o in obs:
        for r in refs:
            speed = hypot(*r[3:5])
            if speed < 0.001:
                continue
            tx, ty = r[3] / speed, r[4] / speed
            dx, dy = r[0] - o.x, r[1] - o.y
            along, lateral = dx * tx + dy * ty, dy * tx - dx * ty
            radius = o.radius + cfg.robot_radius
            width = max(3 * radius, 0.6 * speed)
            if abs(lateral) >= radius or abs(along) >= width:
                continue
            amp = (1 if lateral >= 0 else -1) * (radius * 1.2 - abs(lateral))
            z = along / width
            for i, value in enumerate(
                (
                    amp * (1 - z * z) ** 3,
                    -6 * amp * z * (1 - z * z) ** 2 * speed / width,
                    6 * amp * (5 * z * z - 1) * (1 - z * z) * (speed / width) ** 2,
                )
            ):
                r[3 * i] -= ty * value
                r[3 * i + 1] += tx * value


class DifferentialSwerveMpc:
    solution_to_chunk = staticmethod(solution_to_chunk)

    def __init__(self, config=MpcConfig()):
        self.config = config
        self.free = _cache(config.horizon, 0.0, 0.0)
        self.cache = _cache(config.horizon, config.rho, config.rho_u)
        self.fallback_count = 0
        self.reset()

    def reset(self):
        self.previous = None

    def fallback(self, x):
        self.reset()
        self.fallback_count += 1
        hold = MpcState(
            *[v if isfinite(v) and abs(v) < 1e30 else 0.0 for v in x.vector()[:3]]
        )
        return MpcSolution(
            [hold] * (self.config.horizon + 1),
            [(0.0, 0.0, 0.0)] * self.config.horizon,
            MpcDiagnostics(fallback=True, fallback_count=self.fallback_count),
        )

    def solve(
        self,
        x0,
        ref_states,
        *,
        ref_inputs=None,
        obstacles=(),
        field_bounds=None,
        measured_steer_rad=None,
    ):
        try:
            return self._solve(
                x0, ref_states, ref_inputs, obstacles, field_bounds, measured_steer_rad
            )
        except (ArithmeticError, ValueError, IndexError, TypeError):
            return self.fallback(x0)

    def _solve(self, x0, ref_states, ref_inputs, obs, bounds, steer):
        begin = perf_counter()
        c = self.config
        deadline = begin + c.budget_ms * 0.001
        n = c.horizon
        stats = MpcDiagnostics(fallback_count=self.fallback_count)
        start = x0.vector()
        refs = [r.vector() for r in ref_states]
        inputs = ref_inputs if ref_inputs is not None else [(0.0, 0.0, 0.0)] * n
        if (
            len(refs) != n + 1
            or len(inputs) != n
            or (
                steer is not None and (len(steer) != 3 or not all(map(isfinite, steer)))
            )
        ):
            raise ValueError
        if any(not all(map(isfinite, v)) for v in [start, *refs, *inputs]) or any(
            len(u) != 3 for u in inputs
        ):
            raise ValueError
        if obs:
            _guide(refs, obs, c)
        if bounds:
            for r in refs:
                for i, lo, hi in (
                    (0, bounds.xmin, bounds.xmax),
                    (1, bounds.ymin, bounds.ymax),
                ):
                    if r[i] < lo or r[i] > hi:
                        r[i] = max(lo, min(hi, r[i]))
                        r[i + 3] = r[i + 6] = 0.0
        limits = (c.j_max, c.j_max, c.alpha_dot_max)
        # The unconstrained optimum is also optimal for the QP if feasible.
        states, controls = _lqr(start, refs, inputs, self.free)
        seed = self.previous[1:] + self.previous[-1:] if self.previous else states
        for outer in range(1 if self.previous else 2):
            stats.rti += 1
            planes = [
                _planes(
                    seed[k],
                    c,
                    steer if k <= 2 and hypot(*start[3:5]) < 0.003 else None,
                    obs,
                    bounds,
                )
                for k in range(1, n + 1)
            ]
            z = [(c.rho, x[:], c.rho_u, list(j)) for x, j in zip(states[1:], controls)]
            dual = [[0.0] * 12 for _ in range(n)]
            for it in range(c.max_iterations + 1):
                if perf_counter() >= deadline:
                    stats.timed_out = True
                    break
                primal = change = 0.0
                for k, (x, u) in enumerate(zip(states[1:], controls)):
                    if k % 4 == 0 and perf_counter() >= deadline:
                        stats.timed_out = True
                        break
                    d = dual[k]
                    w = z[k]
                    projected = _project([a + b for a, b in zip(x, d)], planes[k], c)
                    for i, a in enumerate(x):
                        b = projected[i]
                        primal = max(primal, abs(a - b))
                        change = max(change, c.rho * abs(w[1][i] - b))
                        d[i] += a - b
                        w[1][i] = b
                    for i, a in enumerate(u):
                        b = _clip(a + d[9 + i], limits[i])
                        primal = max(primal, abs(a - b))
                        change = max(change, c.rho_u * abs(w[3][i] - b))
                        d[9 + i] += a - b
                        w[3][i] = b
                stats.primal, stats.dual = primal, change
                if max(primal, change) < c.tolerance or it == c.max_iterations:
                    break
                if perf_counter() >= deadline:
                    stats.timed_out = True
                    break
                states, controls = _lqr(start, refs, inputs, self.cache, z, dual)
                stats.iterations += 1
            if stats.timed_out or (not stats.iterations and not self.previous):
                break
            seed = states
        # Restore dynamic consistency after a truncated ADMM solve. Intersect
        # the reachable acceleration rectangle with the friction disk.
        xs = [start]
        us = []
        for target in states[1:]:
            x = xs[-1]
            a, b, g = target[6:]
            f = c.a_max / max(c.a_max, hypot(a, b))
            j = [
                _clip((t - x[i + 6]) / H, limits[i])
                for i, t in enumerate((a * f, b * f, _clip(g, c.alpha_max)))
            ]
            if steer and len(xs) <= 2 and hypot(*start[3:5]) < 0.003:
                # Soft start even when the ADMM iteration limit is reached. Scale
                # lateral jerk only for a large mismatch. Preserve a steering cue.
                direction = complex(j[0], j[1]) * cmath.exp(-1j * x[2])
                slip = max(abs((direction * cmath.exp(-1j * t)).imag) for t in steer)
                if slip > 0.7 * abs(direction) and abs(direction) > 20:
                    j[0] *= 0.25
                    j[1] *= 0.25
            y = _advance(x, j)
            if hypot(*y[6:8]) > c.a_max + 1e-10:
                # Move toward the closest reachable point to zero.
                brake = [_clip(-x[i + 6] / H, limits[i]) for i in range(3)]
                lo, hi = 0.0, 1.0
                for _ in range(18):
                    mid = (lo + hi) / 2
                    trial = [v + mid * (w - v) for v, w in zip(j, brake)]
                    if hypot(*_advance(x, trial)[6:8]) > c.a_max:
                        lo = mid
                    else:
                        hi = mid
                j = [v + hi * (w - v) for v, w in zip(j, brake)]
                y = _advance(x, j)
            xs.append(y)
            us.append(j)
        if any(
            not all(isfinite(t) and abs(t) < 1e30 for t in row)
            for row in xs + us + states + controls
        ):
            raise ValueError
        stats.max_ratio = max(map(_budget, xs[1:]))

        def inside(x):
            if bounds and not (
                bounds.xmin <= x[0] <= bounds.xmax
                and bounds.ymin <= x[1] <= bounds.ymax
            ):
                return False
            return all(
                hypot(x[0] - o.x, x[1] - o.y) >= o.radius + c.robot_radius for o in obs
            )

        def feasible(path):
            return all(
                hypot(*x[3:5]) <= c.v_max
                and abs(x[5]) <= c.omega_max
                and _budget(x) <= c.eta
                and inside(x)
                for x in path[1:]
            )

        if stats.max_ratio > c.eta or any(
            hypot(*x[3:5]) > c.v_max
            or abs(x[5]) > c.omega_max
            or ((bounds or obs) and not inside(x))
            for x in xs[1:]
        ):
            # Backtrack towards zero acceleration with bounded jerk. The affine
            # combination preserves ZOH dynamics and convex input/accel bounds.
            base = [start]
            neutral = []
            for _ in us:
                j = [_clip(-a / H, b) for a, b in zip(base[-1][6:], limits)]
                neutral.append(j)
                base.append(_advance(base[-1], j))
            if not feasible(base) and (bounds or obs):
                # Coasting can cross a boundary. Try a jerk-limited stop.
                base = [start]
                neutral = []
                for _ in us:
                    x = base[-1]
                    speed = hypot(x[3], x[4])
                    rate = min(10.0, c.a_max / max(speed, 1e-9))
                    target = (
                        -rate * x[3],
                        -rate * x[4],
                        _clip(-10 * x[5], c.alpha_max),
                    )
                    fraction = min(
                        [1.0]
                        + [
                            H * b / abs(t - a)
                            for t, a, b in zip(target, x[6:], limits)
                            if t != a
                        ]
                    )
                    j = [fraction * (t - a) / H for t, a in zip(target, x[6:])]
                    neutral.append(j)
                    base.append(_advance(x, j))
            if feasible(base):
                low, high = 0.0, 1.0
                best = base
                for _ in range(9):
                    f = (low + high) / 2
                    trial = [
                        [v + f * (w - v) for v, w in zip(a, b)]
                        for a, b in zip(base, xs)
                    ]
                    if feasible(trial):
                        low, best = f, trial
                    else:
                        high = f
                xs = best
                us = [
                    [v + low * (w - v) for v, w in zip(a, b)]
                    for a, b in zip(neutral, us)
                ]
                stats.max_ratio = max(map(_budget, xs[1:]))
        if (obs or bounds) and any(not inside(x) for x in xs[1:]):
            return self.fallback(x0)
        self.previous = xs
        stats.solve_ms = (perf_counter() - begin) * 1000
        return MpcSolution([MpcState(*x) for x in xs], us, stats)


class MpcPlannerAdapter:
    def __init__(self, config=MpcConfig()):
        self.mpc = DifferentialSwerveMpc(config)
        self.stats = MpcDiagnostics()
        self.reset()

    def reset(self):
        self.history = {}
        self.mpc.reset()

    def _anchor(self, t0, m):
        now = t0 - 40000
        if now not in self.history or t0 not in self.history:
            return MpcState(*_advance(m.vector(), (0, 0, 0), 0.04))
        x = self.history[t0].vector()
        innovation = [a - b for a, b in zip(m.vector(), self.history[now].vector())]
        innovation[2] = angle_delta(innovation[2])
        gain = (
            0.8
            if hypot(*innovation[:2]) > 0.12
            or abs(innovation[2]) > 0.5
            or hypot(*innovation[3:5]) > 0.8
            else 0.00001
        )
        for i in range(3):
            x[i] += gain * (innovation[i] + 0.04 * innovation[i + 3])
            x[i + 3] += gain * innovation[i + 3]
        return MpcState(*x)

    def chunk(
        self,
        route,
        seq,
        epoch,
        t0_us,
        start_us,
        origin,
        yaw,
        measured,
        obstacles=(),
        measured_steer_rad=None,
        field_bounds=None,
    ):
        try:
            if not all(map(isfinite, measured.vector())):
                raise ValueError("nonfinite odometry")
            anchor = self._anchor(t0_us, measured)
            refs = []
            axis = cmath.exp(1j * yaw)
            prev_yaw = anchor.yaw
            for k in range(self.mpc.config.horizon + 1):
                t = (t0_us - start_us) * 1e-6 + k * H
                if isinstance(route, str):
                    p, v = sample(route, t)
                    a = (
                        sample(route, t + 0.001)[1] - sample(route, t - 0.001)[1]
                    ) * 500
                    heading = w = g = 0.0
                else:
                    p, v, a, _, heading, w, g = route.sample(t)
                p, v, a = origin + axis * p, axis * v, axis * a
                ref_yaw = prev_yaw + angle_delta(yaw + heading - prev_yaw)
                prev_yaw = ref_yaw
                refs.append(
                    MpcState(
                        p.real,
                        p.imag,
                        ref_yaw,
                        v.real,
                        v.imag,
                        w,
                        a.real,
                        a.imag,
                        g,
                    )
                )
            inputs = [
                tuple((y - x) / H for x, y in zip(a.vector()[6:], b.vector()[6:]))
                for a, b in itertools.pairwise(refs)
            ]
            sol = self.mpc.solve(
                anchor,
                refs,
                ref_inputs=inputs,
                obstacles=obstacles,
                field_bounds=field_bounds,
                measured_steer_rad=measured_steer_rad,
            )
        except (ValueError, ArithmeticError, KeyError, TypeError):
            sol = self.mpc.fallback(measured)
        self.stats = sol.diagnostics
        if self.stats.fallback:
            self.reset()
        else:
            self.history = {t: r for t, r in self.history.items() if t >= t0_us - 40000}
            self.history.update(
                {t0_us + 20000 * i: r for i, r in enumerate(sol.states[:4])}
            )
            # Seed the pre-start latency interval for the next tick.
            self.history.setdefault(
                t0_us - 20000, MpcState(*_advance(measured.vector(), (0, 0, 0), H))
            )
        return solution_to_chunk(sol, seq, epoch, t0_us)
