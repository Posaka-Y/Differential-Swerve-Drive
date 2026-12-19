"""Offline comparison. No DDS, hardware or Isaac. Run from repository root."""

import cmath
import ctypes as ct
import math
import random
import statistics as stats
import time
from collections import deque

from dsd_ros2 import planner_node as pl

D = pl.DRIVE
R = [complex(m["x_m"], m["y_m"]) for m in D["modules"]]
RPM = 60 / (math.tau * D["wheel_radius_m"])
FRONT, SIGN = (-60, 60, 0), (1, -1, -1)
# Same motor-mode units, coefficients and 1 ms update as sil/swerve_plant.cpp.
STEER = [(2.515, 0.174, 373, 10.30), (2.889, 1.140, 343, 11.82), (3.065, 0.361, 622, 11.62)]
WHEEL = [(1.900, 0.345, 171, 11.88), (2.164, 0.062, 175, 10.18), (1.516, 6.296, 213, 6.78)]
CROSS = (-0.645, -0.443, 0.584)
COURSE = [(0, 0, 0), (1.4, 0, 0), (2.4, 0.6, 0), (3.2, 1.6, 0), (4.4, 1.8, 0)]
TURN = [(x, y, w) for (x, y, _), w in zip(COURSE, [0, 0.3, 1.0, 1.4, 1.9])]


def duration(route):
    return (
        pl.DURATION["figure8"]
        if route == "hermite"
        else (pl.DURATION[route] if isinstance(route, str) else route.duration)
    )


def pose(route, t):
    if route == "hermite":
        return pl.sample("figure8", t, hermite=True)[0]
    return pl.sample(route, t)[0] if isinstance(route, str) else route.sample(t).position


def packets(route, phase=0):
    hermite = route == "hermite"
    if hermite:
        route = "figure8"
    return [
        list(
            pl.link.SEGMENT.iter_unpack(
                pl.chunk(route, i + 1, 1, 40000 + 20000 * i, 60000 + phase, hermite=hermite)[
                    pl.link.CHUNK.size :
                ]
            )
        )
        for i in range(math.ceil(duration(route) * 50) + 16)
    ]


def wire(frames):
    """Pre-clamp FF demand at 200 Hz. Hold and reorientation are separate."""
    peak = [0.0] * 8
    last = [None] * 3
    exceed = 0
    for packet in frames:
        _, _, vx, ax, jx, _, vy, ay, jy, psi, w, alpha = packet[0]
        for t in (0, 0.005, 0.010, 0.015):
            z = cmath.exp(-1j * (psi + t * (w + t * alpha / 2)))
            vel = z * (complex(vx, vy) + t * (complex(ax, ay) + t * complex(jx, jy) / 2))
            acc = z * (complex(ax, ay) + t * complex(jx, jy)) - 1j * (w + t * alpha) * vel
            worst = 0
            for i, r in enumerate(R):
                b = vel + 1j * r * (w + t * alpha)
                if abs(b) <= D["zero_speed_epsilon_mps"]:
                    last[i] = None
                    continue
                db = acc + 1j * r * alpha
                rate = math.degrees((db / b).imag)
                accel = 0 if last[i] is None else abs(rate - last[i]) * 200
                last[i] = rate
                worst = max(worst, accel)
                usage = (RPM * abs(b) / D["drive_ratio"] + abs(rate) / 6 / D["steer_ratio"]) / D[
                    "planned_motor_rpm"
                ]
                vals = (
                    usage,
                    abs(rate),
                    accel,
                    abs(vel),
                    abs(acc + 1j * (w + t * alpha) * vel),
                    abs(w + t * alpha),
                    abs(alpha),
                    abs((db / b).real) * abs(b) * RPM,
                )
                peak = list(map(max, peak, vals))
            exceed += worst > 3600
    return [round(x, 5) for x in peak] + [exceed]


def simulate(route, frames, delay=10, friction=1, inertia=1, missing=0, cap=1400, seed=0):
    lib = ct.CDLL("tmp/host/sil/libdsd_v3_sim.so")
    F, P, T = ct.c_float, ct.c_void_p, ct.c_uint64
    V, I = F * 3, ct.c_int16 * 6
    lib.v3_sim_create.argtypes = [V] + [F] * 6
    lib.v3_sim_create.restype = P
    lib.v3_sim_destroy.argtypes = [P]
    lib.v3_sim_destroy.restype = None
    lib.v3_sim_arm_and_seed.argtypes = [P, T, V]
    lib.v3_sim_push_chunk.argtypes = [P, T, ct.c_uint32, T, ct.POINTER(F), ct.c_int]
    lib.v3_sim_step_1ms.argtypes = [P, T] + [F] * 6 + [V, V, V, I, V]
    lib.v3_sim_wheel_sample.argtypes = [P, V, V]
    lib.v3_sim_wheel_sample.restype = None
    rng = random.Random(seed)
    ctx = lib.v3_sim_create(V(150, -90, 30), 0, 0, 0, 0, 1, cap)
    angle = [f + 90 for f in FRONT]
    rpm, currents, m1, m2 = V(), I(), V(), V()
    speed, lag = [0.0] * 6, [0.0] * 6
    held = V(*angle), V()
    pending = deque()
    p, yaw, v, w = 0j, 0.0, 0j, 0.0
    errors, saturation, peak = [], 0, 0
    try:
        if not ctx or not lib.v3_sim_arm_and_seed(ctx, 0, V(*angle)):
            raise RuntimeError("arm")
        for ms in range(60 + math.ceil(duration(route) * 1000) + 201):
            if ms % 20 == 0:
                pending.append((ms + delay, ms))
            if pending and ms == pending[0][0]:
                _, sent = pending.popleft()
                i = sent // 20
                data = (F * 36)(*(x for row in frames[i] for x in row))
                if not lib.v3_sim_push_chunk(ctx, ms * 1000, i + 1, 40000 + sent * 1000, data, 3):
                    raise RuntimeError(("chunk", ms))
            if ms % 5 == 0:
                if rng.random() >= missing:
                    held = V(*angle), V(*(s * D["drive_ratio"] for s in speed[1::2]))
                lib.v3_sim_wheel_sample(ctx, *held)
                if ms >= 60:
                    errors.append(1000 * abs(p - pose(route, (ms - 60) / 1000)))
            if not lib.v3_sim_step_1ms(
                ctx, ms * 1000, p.real, p.imag, yaw, v.real, v.imag, w, V(*angle), m1, m2, currents, rpm
            ):
                raise RuntimeError(("inhibit", ms))
            raw = max(map(abs, currents))
            peak = max(peak, raw)
            saturation += raw >= 4000
            v, w = 0j, 0.0
            for i, r in enumerate(R):
                a, b = currents[2 * i : 2 * i + 2]
                cross = 0
                for j, load, demand in (
                    (2 * i, STEER[i], (a + b) / 2),
                    (2 * i + 1, WHEEL[i], (a - b) / 2),
                ):
                    mass, drag, coulomb, tau = load
                    lag[j] += (demand - lag[j]) / tau
                    acc = (
                        lag[j] - drag * speed[j] - friction * coulomb * math.tanh(speed[j]) - cross
                    ) / (inertia * mass)
                    if j == 2 * i:
                        angle[i] += (speed[j] + 0.0005 * acc) * D["steer_ratio"] * 0.006
                        cross = CROSS[i] * acc
                    speed[j] += 0.001 * acc
                s, d = speed[2 * i : 2 * i + 2]
                m1[i], m2[i] = 19 * (s + d), 19 * (s - d)
                u = (
                    SIGN[i]
                    * d
                    * D["drive_ratio"]
                    / RPM
                    * cmath.exp(1j * math.radians(angle[i] - FRONT[i]))
                )
                v += u / 3
                w += (r.conjugate() * u).imag / (3 * D["module_radius_m"] ** 2)
            half = w * 0.0005
            p += 0.001 * v * cmath.exp(1j * (yaw + half)) * (math.sin(half) / half if half else 1)
            yaw += 2 * half
    finally:
        lib.v3_sim_destroy(ctx)
    return [
        round(x, 3)
        for x in (
            math.sqrt(stats.mean(e * e for e in errors)),
            max(errors),
            errors[-1],
            peak,
            saturation,
        )
    ]


HOLDOUT = [(0, 0, 0), (1, 0.4, 0.5), (2, 0, 0.1), (3, -0.2, -0.4), (4, 0.2, 0)]
CASES = (
    {},
    {"delay": 30},
    {"friction": 0.8},
    {"friction": 1.2},
    {"inertia": 0.8},
    {"inertia": 1.2},
    {"missing": 0.2},
    {"cap": 500},
    {"delay": 35, "friction": 1.2, "inertia": 1.2, "missing": 0.2, "cap": 500},
)


def report(name, route, sweep=False):
    f = packets(route)
    print(name, round(duration(route), 6), wire(f), simulate(route, f))
    if not sweep:
        return
    phases = [wire(packets(route, i * 1000)) for i in range(20)]
    print("phase maxima", list(map(max, zip(*phases))))
    rows = [simulate(route, f, seed=i, **kw) for i, kw in enumerate(CASES)]
    errors = [row[0] for row in rows]
    print("rms", errors, stats.median(errors), stats.pstdev(errors), "worst", list(map(max, zip(*rows))))
    costs = []
    for i in range(1000):
        before = time.process_time_ns()
        pl.chunk(
            "figure8" if route == "hermite" else route,
            i + 1,
            1,
            i * 20000 % int(duration(route) * 1e6),
            0,
            hermite=route == "hermite",
        )
        costs.append((time.process_time_ns() - before) / 1000)
    print("chunk us", stats.median(costs), max(costs))


def compare():
    from trajectory_candidates import Timed, figure_path, through

    report("reference", "figure8", True)
    report("geometry", "hermite", True)
    T = duration("figure8")
    for hermite in (False, True):
        path = figure_path(lambda s, h=hermite: pl.eight(s, hermite=h))
        print("hermite", hermite, "grid", [Timed(path, n).duration for n in (500, 1000, 2000)])
        for kwargs in ({"steer": False}, {"motor": False}, {}):
            report(str(kwargs), Timed(path, **kwargs))
        report("equal", Timed(path, duration=T))
        report("box", Timed(path, duration=T, window=0.1), True)
    for pts in (COURSE, TURN, HOLDOUT):
        stop = pl.WaypointTrajectory(pts)
        path = through(pts)
        report("stops", stop, True)
        report("through", Timed(path))
        report("equal", Timed(path, duration=stop.duration))
        report("box", Timed(path, duration=stop.duration, window=0.1), True)
    times = []
    for _ in range(30):
        start = time.process_time_ns()
        Timed(figure_path(pl.eight), duration=T, window=0.1)
        times.append((time.process_time_ns() - start) / 1e6)
    print("offline ms", stats.median(times), max(times))


def challenge():
    """Independent joint stress draws; report paired relative changes."""
    rng = random.Random(20261220)
    old, new = packets("figure8"), packets("hermite")
    changes = []
    for seed in range(100, 132):
        params = {
            "delay": rng.randint(0, 39),
            "friction": rng.uniform(0.65, 1.35),
            "inertia": rng.uniform(0.65, 1.35),
            "missing": rng.uniform(0, 0.4),
            "cap": rng.uniform(480, 750),
            "seed": seed,
        }
        a = simulate("figure8", old, **params)
        b = simulate("hermite", new, **params)
        changes.append((100 * (b[0] / a[0] - 1), seed, a, b))
    print(
        "challenge",
        stats.median(c[0] for c in changes),
        stats.pstdev(c[0] for c in changes),
        sum(c[0] > 0 for c in changes),
        max(changes),
    )


if __name__ == "__main__":
    compare()
    challenge()
