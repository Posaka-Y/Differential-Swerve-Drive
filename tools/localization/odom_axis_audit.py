"""Offline 2026-12-18 axis experiment. Read only the nine specified runs.

Run from repository root with python -m tools.localization.odom_axis_audit TESTS.
All residuals are external minus F405, mm, in the timber frame.
"""
import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.localization import outer_frame_map as frame
from tools.localization.core import rotate
from tools.localization.f405_field_drift import MM_PER_COUNT, read_trial
from tools.localization.f405_floor_check import windows
from tools.localization.imu_wheel_check import load_signals
from tools.localization.odom_recal import MAP, camera_return
from tools.localization.outer_cycle_score import stop_pose

RUNS = {"axis-dev12": ("a1", "a2", "a3"), "axis-spring2": ("c1", "c2", "c3"),
        "straight-spring2": ("s2", "s3", "s4")}


@dataclass
class Run:
    name: str
    error: np.ndarray  # adjacent stops, legs x xy
    design: dict       # legs x xy x coefficients
    audit: dict
    stress: dict
    moving: dict


def xy(z):
    return np.stack((z.real, z.imag), axis=-1)


def bases(x, y, unit):
    """Columns are signed or unsigned axis travel, rotated for each sample."""
    def columns(*vectors):
        return xy(np.array([unit @ v for v in vectors])).T

    gx = x * (abs(y) <= .05 * abs(x))
    gy = y * (abs(x) <= .05 * abs(y))
    return {
        "matrix": columns(x, 1j*y, y, 1j*x),
        "gate": columns(gy, abs(gy), 1j*gx, 1j*abs(gx)),
        "even": columns(abs(gy), 1j*abs(gx)),
        "open": columns(y, abs(y), 1j*x, 1j*abs(x)),
    }


def increments(counts, poses, offset, *, delay=0., gain=1., stride=1, clip=np.inf, traction=None):
    c = counts[::stride]
    yaw = np.interp(c[:, 1] - 1e6 * delay, poses[:, 1], poses[:, 4]) + offset
    yaw = yaw[0] + gain * (yaw - yaw[0])
    da = np.diff(yaw)
    unit = np.exp(1j * (yaw[:-1] + da/2)) * np.sinc(da/(2*np.pi))
    q = np.diff(c[:, 2:], axis=0) * MM_PER_COUNT
    dt = np.diff(c[:, 1:2], axis=0) * 1e-6
    if traction is not None:
        # Hypothetical acceleration-limited follower of recorded wheel speeds.
        # This perturbation is NOT a measurement of contact or vehicle motion.
        mu, inertia = traction
        accel = 1000 * mu * 1.0 * .029**2 / inertia  # 1 N per wheel, mm/s²
        speed = np.zeros(3)
        for i, step in enumerate(dt[:, 0]):
            speed += np.clip(q[i]/step - speed, -accel*step, accel*step)
            q[i] = speed * step
    limit = clip * dt
    j4, j5, j6 = np.clip(q, -limit, limit).T
    return (j6-j5)/2, -j4-200*da, unit


def distance(args):
    x, y, unit = args
    return xy(unit @ (x + 1j*y))


def load(path):
    trial = read_trial(path / "rc.jsonl", expected_revision=6)
    start, rest = windows(trial.events)
    intervals = [start, *rest.values()]
    if len(rest) != (2 if path.name.startswith("s") else 4):
        raise ValueError("unexpected checkpoints")
    t, scans = zip(*((t, r) for t, r in trial.scans if start[0]-.2 < t < intervals[-1][1]+.2))
    t = np.array(t)
    obs = frame.observe(scans, trial.angles)
    points = obs.poses(frame.load_dimensions(MAP))

    def reference(shift):
        return np.array([stop_pose(t+shift, points, w)[0] for w in intervals])

    ref = reference(0)
    pos = np.array([trial.rest(*w).pose for w in intervals])
    offset = ref[0, 2] - pos[0, 2]
    measured = rotate(np.diff(pos[:, :2], axis=0), offset)
    error = 1000 * np.diff(ref[:, :2], axis=0) - measured
    mid = np.mean(intervals, axis=1)
    legs = [trial.counts[(trial.counts[:, 0] >= a) & (trial.counts[:, 0] < b)]
            for a, b in zip(mid, mid[1:])]
    if any(len(c) < 20 or np.diff(c[:, 1]).max() > 40000 for c in legs):
        raise ValueError("missing counts")

    def replay(**kw):
        return [increments(c, trial.poses, offset, **kw) for c in legs]

    inc = replay()
    design = [bases(*leg) for leg in inc]
    nominal = np.array(list(map(distance, inc)))

    cases = {"delay+": dict(delay=.05), "delay-": dict(delay=-.05),
             "scale+": dict(gain=1.005), "scale-": dict(gain=.995),
             "thin": dict(stride=3), "clip": dict(clip=250)}
    for mu in (.1, .45):
        for inertia in (2e-5, 1e-4):
            cases[f"traction {mu} {inertia}"] = dict(traction=(mu, inertia))
    stress = {}
    for label, kwargs in cases.items():
        changed = replay(**kwargs)
        delta = np.array(list(map(distance, changed))) - nominal
        stress[label] = error - delta, np.stack([bases(*v)["gate"] for v in changed])

    def relative(p):
        return 1000 * (p[1:, :2] - p[0, :2])

    sides = []
    for a, b in intervals:
        sides.append(np.median(obs.distance[(t >= a) & (t <= b), 2:], axis=0))
    walls = 1000 * (np.array(sides)[1:] - sides[0]) * [-1, 1]
    cam = np.array([camera_return(path, start, b)[:2] for b in intervals[2::2]])
    with (path / "cam.log").open() as stream:
        lens = next(json.loads(s)["locked_lens_h_mm"] for s in stream if '"camera_ready"' in s)
    _, imu, _, _ = load_signals(path / "rc.jsonl")
    gravity = []
    for a, b in intervals:
        samples = imu.values[(imu.receipt >= a) & (imu.receipt <= b), 3:]
        if len(samples) < 20:
            raise ValueError("missing rest acceleration")
        gravity.append(np.mean(samples, axis=0))
    g = np.array(gravity)
    g /= np.linalg.norm(g, axis=1, keepdims=True)
    # Closest scan to the time midpoint, with and without timing perturbations.
    halfway, partial = [], []
    for c, (_, a), (b, _) in zip(legs, intervals, intervals[1:]):
        i = np.abs(t - (a+b)/2).argmin()
        if abs(t[i] - (a+b)/2) > .05 or not np.isfinite(points[i]).all():
            raise ValueError("missing midpoint")
        partial.append(bases(*increments(c[c[:, 0] <= t[i]], trial.poses, offset)))
        for shift in (0., -.05, .05):
            p = [np.interp(t[i]+shift, trial.poses[:, 0], col) for col in trial.poses[:, 2:4].T]
            halfway.append(1000*(points[i, :2]-ref[0, :2]) - rotate(p-pos[0, :2], offset))
    halfway = np.array(halfway).reshape(len(legs), 3, 2)
    audit = dict(
        tilt_deg=np.degrees(np.arccos(np.clip(g[1:] @ g[0], -1, 1))).max(),
        midpoint=halfway[:, 0],
        midpoint_shift=np.linalg.norm(halfway-halfway[:, :1], axis=2).max(),
        replay=np.linalg.norm((nominal-measured).cumsum(axis=0), axis=1).max(),
        scan_ms=1000*np.median(np.diff(t)),
        lidar_shift=max(np.linalg.norm(relative(reference(s))-relative(ref), axis=1).max()
                        for s in (-.05, .05)),
        turn_deg=np.degrees((ref[:, 2]-ref[0, 2])[1::2]),
        camera_y_455=cam[:, 1]*(153.7/lens) - relative(ref)[1::2, 1]
                     + 455*np.sin((ref[:, 2]-ref[0, 2])[1::2]),
        wall_difference=walls[:, 0]-walls[:, 1],
        camera_minus_lidar=cam * (153.7/lens) - relative(ref)[1::2],
        yaw_difference_deg=np.degrees((ref[:, 2]-pos[:, 2]-offset)[1::2]),
    )
    full = {k: np.stack([d[k] for d in design]) for k in design[0]}
    moving = {k: v.cumsum(axis=0) - v + np.stack([d[k] for d in partial])
              for k, v in full.items()}
    return Run(path.name, error, full, audit, stress, moving)


def fit(train, model):
    a = np.vstack([r.design[model] for r in train])
    b = np.vstack([r.error for r in train])
    coeff, _, rank, _ = np.linalg.lstsq(a.reshape(b.size, -1), b.ravel(), rcond=None)
    if rank < len(coeff):
        raise ValueError("insufficient directions")
    return coeff


def score(runs, model, case=None, *, moving=False):
    if case and (moving or model not in ("nominal", "gate")):
        raise ValueError("stress variants are only for nominal and gate stops")
    result = []
    for run in runs:
        e, design = run.stress[case] if case else (run.error, run.design.get(model))
        if moving:
            e, design = run.audit["midpoint"], run.moving.get(model)
        if model != "nominal":
            group = "c" if run.name.startswith("s") else run.name[0]
            train = [r for r in runs if r.name.startswith(group) and r.name != run.name]
            e = e - design @ fit(train, model)
        result.append(e if moving else e.cumsum(axis=0))
    return result


def stats(errors):
    d = np.linalg.norm(errors, axis=-1)
    return np.round([np.sqrt(np.mean(d*d)), d.std(ddof=1), d.max()], 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tests", type=Path)
    root = parser.parse_args().tests
    runs = [load(root / ("2026-12-18_" + group) / name)
            for group, names in RUNS.items() for name in names]
    np.set_printoptions(precision=3, suppress=True)
    for r in runs:
        print(r.name, "cumulative", r.error.cumsum(axis=0).T, "audit",
              {k: np.round(v, 3).tolist() for k, v in r.audit.items()})

    for case in runs[0].stress:
        changes = [(r.stress[case][0]-r.error).cumsum(axis=0) for r in runs]
        print(case, "max shift", round(np.linalg.norm(np.vstack(changes), axis=1).max(), 4),
              "final 9 A/C", *[stats([e[-1] for e in score(runs, m, case)])
                                for m in ("nominal", "gate")])
    for letter in ("a", "c"):
        print(letter, "gate mm/m", 1000*fit([r for r in runs if r.name[0] == letter], "gate"))
    # Countercheck: only post-change hardware. Same leave-one-run-out fits.
    post = [r for r in runs if r.name.startswith("c")]
    for model in ("nominal", "gate"):
        rows = np.array(score(post, model))
        print("post only", model, "lateral / end / intermediate",
              stats(rows[:, 1]), stats(rows[:, 3]), stats(rows[:, ::2]))
    for model in ("nominal", *runs[0].design):
        print(model, "moving midpoint", stats(np.vstack(score(runs, model, moving=True))))
        rows = score(runs, model)
        axis, straight = np.array(rows[:6]), np.array(rows[6:])
        print(model, "RMS SD worst, lateral / end / intermediate / straight turn / end")
        print(np.array([stats(e) for e in (axis[:, 1], axis[:, 3], axis[:, ::2],
                                           straight[:, 0], straight[:, 1])]))
        if model == "gate":
            for r, row in zip(runs, rows):
                print(r.name, row.T)


if __name__ == "__main__":
    main()
