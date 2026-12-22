"""Offline localization comparison. Keep the scoring beams out of every scan match."""

import argparse
import csv
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np
from scipy.signal import savgol_filter

from tools.constants.robot_constants import ODOMETRY
from tools.fullrate.identify_response import load
from tools.localization.core import (
    GridMatcher,
    Localizer,
    Odom,
    Pose,
    Scan,
    predict_odom_pose,
)
from tools.localization.eval_trench_lines import TIMBER_BOXES

IDS = ("204604", "205029", "221108", "192819")


def grid():
    cell = 0.015
    cells = np.zeros((math.ceil(6.924 / cell), math.ceil(7 / cell)), bool)
    for left, bottom, right, top in TIMBER_BOXES.values():
        cells[
            math.floor(bottom / cell) : math.ceil(top / cell),
            math.floor(left / cell) : math.ceil(right / cell),
        ] = True
    return GridMatcher(cells, ~cells, (0.0, 0.0), cell)


def arrivals(folder, origin):
    from mcap.reader import make_reader

    # Use MCAP receipt times as a proxy for callback availability, not as capture times.
    (bag,) = folder.glob("*/*.mcap")
    clock, stamps = [], []
    with bag.open("rb") as stream:
        for _, ch, m in make_reader(stream).iter_messages(
            topics=["/central/state", "/scan"]
        ):
            if ch.topic == "/central/state":
                us, _, _, _, ns, _ = struct.unpack_from("<6Q", m.data, 20)
                clock.append((ns, us, m.log_time))
            else:
                stamps.append(m.log_time)
    ns, us, received = np.array(clock).T

    def convert(a):
        return np.interp(np.array(a) - ns[0], ns - ns[0], us - origin) * 1e-6

    return dict(zip(us, convert(received))), convert(stamps)


def observations(folder, ident, align=False):
    from tools.fullrate.trench_three_way import NORTH, line, north_wall, scans

    run = load(folder / "fullrate")
    origin = run.states[0, 0]
    t, b, dt, values, low, high = scans(folder, origin)
    seen, received = arrivals(folder, origin)
    st = run.states.copy()
    available = np.array([seen[int(u)] for u in st[:, 0]])
    st[:, 0] = (st[:, 0] - origin) * 1e-6
    raw = run.raw.copy()
    raw[:, 0] = (raw[:, 0] - origin) * 1e-6
    if (
        raw[0, 0] > st[0, 0]
        or raw[-1, 0] < st[-1, 0]
        or np.any(np.diff(raw[:, 0]) <= 0)
    ):
        raise ValueError("missing RAW clock coverage")
    if np.any(np.diff(available) <= 0) or np.any(st[:, 10]):
        raise ValueError("invalid state order or degraded fusion")
    # Absolute wall Y and sector in the original inverted laser frame.
    south = ident == "221108"
    end = {"204604": 36.724858, "192819": 36.694337}.get(ident, st[-1, 0])
    windows = [
        (
            "lane",
            end - 1.19164,
            end,
            0.038 if south else NORTH,
            -1 if south else 1,
            70,
            96,
        ),
        ("trench3", 5.3, 7.7, 2.962, 1, 45, 93),
    ]
    if not south:
        windows.append(("trench4", 16.85, 18.15, 1.0, 1, 45, 93))
    mask = values.copy()
    targets = []
    for name, start, stop, wall, sign, a, z in windows:
        ix = (t > start - 0.20) & (t < stop + 0.18)
        ts, y, _, rms = north_wall((t[ix], sign * b, dt, values[ix], low, high), (a, z))
        score = (ts >= start) & (ts <= stop)
        targets.append(
            (
                name,
                ts[score],
                (wall + sign * (savgol_filter(y, 5, 2) - NORTH))[score],
                rms[score],
            )
        )
        # Include a margin around the scoring sector and exclude the complete
        # temporal support of the noncausal reference smoother.
        mask[
            np.ix_(
                ix, (sign * np.degrees(b) >= a - 1) & (sign * np.degrees(b) <= z + 1)
            )
        ] = np.inf
    if ident in ("204604", "192819"):
        # Front timber at home. The central rays in 192819 are occluded.
        ix = (t > st[-1, 0] - 0.85) & (t < st[-1, 0] - 0.05)
        beam = (np.abs(np.degrees(b)) >= 11) & (np.abs(np.degrees(b)) <= 16)
        x = values[ix][:, beam]
        distance, ang, rms = line(
            x * np.sin(b[beam]),
            ODOMETRY["lidar_link"]["xyz_m"][0] + x * np.cos(b[beam]),
        )
        if (
            not len(x)
            or not np.isfinite(distance).all()
            or max(rms) > 0.020
            or max(abs(ang)) > 0.15
        ):
            raise ValueError("invalid home wall")
        targets.append(
            ("home", t[ix] + np.flatnonzero(beam).mean() * dt, 5.038 + distance, rms)
        )
        mask[np.ix_(ix, np.abs(np.degrees(b)) <= 17)] = np.inf
    if align:
        idx = np.searchsorted(raw[:, 0], st[:, 0], side="right") - 1
        for row, k in zip(st, idx):
            age = row[0] - raw[k, 0]
            if 0 <= age <= 0.0105:
                row[1:4] = cv(row[1:4], row[4:7], age)
    loc = Localizer(
        grid(), Pose(*ODOMETRY["lidar_link"]["xyz_m"][:2], 0.0), self_radius_m=0.35
    )
    # Same explicit home prior for every run, including the older unmasked recording.
    j = np.searchsorted(received, 0.0)
    valid = []
    fixes = []
    base = []
    for i, row in enumerate(st):
        now = row[0]
        sample = Odom(now, (1, 0, 0), Pose(*row[1:4]), tuple(row[4:7]))
        if i == 0:
            loc.initialize(sample, Pose(6.612, 3.462, math.pi))
        elif not loc.add_odom(sample):
            raise ValueError("odometry gap")
        while (
            j < len(t)
            and received[j] <= available[i]
            and t[j] + (len(b) - 1) * dt <= now
        ):
            scan = Scan(t[j], -b[0], b[0] - b[1], dt, low, high, mask[j])
            prior = loc.map_T_odom
            match = loc.match_scan(scan, now)
            if match.correction is not None:
                first = Pose(
                    *(
                        np.interp(t[j], st[: i + 1, 0], col)
                        for col in st[: i + 1, 1:4].T
                    )
                )
                pred = prior.compose(first)
                d = match.correction
                fixes.append(
                    [
                        i,
                        t[j],
                        pred.x + d.x,
                        pred.y + d.y,
                        pred.yaw + d.yaw,
                        *(match.wall_normal_xy or (0.0, 0.0)),
                        match.rms_m,
                    ]
                )
            j += 1
        est = loc.estimate(now)
        valid.append(est.status)
        p = est.map_T_base
        base.append([p.x, p.y, p.yaw])
    arrays = {
        "states": st,
        "raw": raw,
        "available": available,
        "fixes": np.array(fixes),
        "base": np.array(base),
        "valid": np.array(valid),
    }
    for name, times, y, rms in targets:
        arrays[name] = np.column_stack((times, y, rms))
    return arrays


def motion(raw):
    """Preintegrate CAN wheel velocity and IMU gyro using the Central midpoint convention."""
    gyro = raw[:, 9] * ODOMETRY["imu_link"]["rotation_to_base"][2][2]
    vx = 0.5 * (
        raw[:, 2] + raw[:, 3] + (ODOMETRY["j5"]["y_m"] + ODOMETRY["j6"]["y_m"]) * gyro
    )
    vy = raw[:, 1] - ODOMETRY["j4"]["x_m"] * gyro
    dt = np.diff(raw[:, 0], prepend=raw[0, 0])
    yaw = np.cumsum(gyro * dt)
    z = np.cumsum((vx + 1j * vy) * np.exp(1j * (yaw - 0.5 * gyro * dt)) * dt)
    return np.column_stack((z.real, z.imag, yaw)), np.column_stack((vx, vy, gyro))


def propagate(x, P, a, b, dt):
    """SE(2) EKF transport by the relative odometry since the last scan anchor."""
    d = complex(*(b[:2] - a[:2])) * np.exp(1j * (x[2] - a[2]))
    jac = np.array([[1.0, 0.0, -d.imag], [0.0, 1.0, d.real], [0.0, 0.0, 1.0]])
    noise = np.diag([0.020, 0.020, math.radians(0.5)]) ** 2 * dt
    return x + [d.real, d.imag, b[2] - a[2]], jac @ P @ jac.T + noise


def update(x, P, measurement):
    px, py, heading, nx, ny, rms = measurement
    H = np.eye(3) if nx == ny == 0 else np.array([[nx, ny, 0.0], [0.0, 0.0, 1.0]])
    residual = np.array(
        [px - x[0], py - x[1], math.remainder(heading - x[2], math.tau)]
    )
    R = H @ np.diag([max(0.010, rms), max(0.010, rms), math.radians(0.35)]) ** 2 @ H.T
    K = np.linalg.solve(H @ P @ H.T + R, H @ P).T
    I = np.eye(3) - K @ H
    return x + K @ H @ residual, I @ P @ I.T + K @ R @ K.T


def delayed(data, partial):
    """Keep the posterior at the most recent accepted scan time, replay to each tick."""
    raw, states, fixes = data["raw"], data["states"], data["fixes"]
    path, _ = motion(raw)
    stamps = raw[:, 0]
    latest = np.searchsorted(stamps, states[:, 0], side="right") - 1
    x = data["base"][0].copy()
    P = np.diag([0.05, 0.05, 0.05]) ** 2
    last = stamps[latest[0]]
    anchor = path[latest[0]]
    result = []
    j = 0
    for i, k in enumerate(latest):
        while j < len(fixes) and fixes[j, 0] <= i:
            _, stamp, *measurement = fixes[j]
            j += 1
            if not partial and any(measurement[3:5]):
                continue
            if stamp <= last or stamp > stamps[k]:
                raise ValueError("noncausal scan")
            h = np.searchsorted(stamps, stamp)
            f = (stamp - stamps[h - 1]) / (stamps[h] - stamps[h - 1])
            at = path[h - 1] + f * (path[h] - path[h - 1])
            x, P = propagate(x, P, anchor, at, stamp - last)
            x, P = update(x, P, measurement)
            anchor, last = at, stamp
        result.append(propagate(x, P, anchor, path[k], stamps[k] - last)[0])
    return np.array(result)


def cv(p, twist, age):
    return predict_odom_pose(np.array([0.0]), p[None, :], age, body_twist=twist)


METHODS = ("A", "B", "C", "D", "E", "fixed25", "raw_cv", "aligned_cv", "odom")


def evaluate(data, aligned, ident):
    st, raw, base, available = (data[k] for k in ("states", "raw", "base", "available"))
    full = delayed(aligned, False)
    both = delayed(aligned, True)
    _, twist = motion(raw)
    states = st[:, 1:4].copy()
    states[:, 2] = np.unwrap(states[:, 2])
    initial = Pose(*base[0]).compose(Pose(*states[0]).inverse())
    result = []
    for window in ("lane", "trench3", "trench4", "home"):
        if window not in data:
            continue
        for t, truth, wall_rms in data[window]:
            for horizon in (0, 25):
                i = np.searchsorted(available, t - horizon * 0.001, side="right") - 1
                if i < 4 or st[i, 0] > t - horizon * 0.001:
                    raise ValueError("invalid state clock")
                k = np.searchsorted(raw[:, 0], st[i, 0], side="right") - 1
                age = t - raw[k, 0]
                if (
                    not 0 <= age <= 0.035 + horizon * 0.001
                    or np.max(np.diff(raw[k - 4 : k + 1, 0])) > 0.015
                ):
                    raise ValueError("stale wheel data")
                # Differentiate only odometry, in its own frame, never map corrections.
                future = predict_odom_pose(
                    st[i - 4 : i + 1, 0], states[i - 4 : i + 1], t
                )
                ca = propagate(
                    base[i], np.zeros((3, 3)), states[i], future, t - st[i, 0]
                )[0]
                dt = t - st[i, 0]
                odom = initial.compose(Pose(*states[i]))
                pred = {
                    "A": base[i],
                    "B": cv(base[i], st[i, 4:7], dt),
                    "C": ca,
                    "D": cv(full[i], twist[k], age),
                    "E": cv(both[i], twist[k], age),
                    "aligned_cv": cv(aligned["base"][i], st[i, 4:7], dt),
                    "raw_cv": cv(base[i], st[i, 4:7], age),
                    "fixed25": cv(base[i], st[i, 4:7], 0.025),
                    "odom": (odom.x, odom.y, odom.yaw),
                }
                result.append(
                    dict(
                        run=ident,
                        window=window,
                        horizon_ms=horizon,
                        t_s=t,
                        wall_m=truth,
                        mode=data["valid"][i],
                        state_age_ms=dt * 1e3,
                        raw_age_ms=age * 1e3,
                        wall_rms_mm=wall_rms * 1000,
                        **{
                            name: (pred[name][0 if window == "home" else 1] - truth)
                            * 1000
                            for name in METHODS
                        },
                    )
                )
    return result


def summarize(rows):
    summary = []
    for horizon in (0, 25):
        for window in ("lane", "trench3", "trench4", "home"):
            for run in (*IDS, "pooled"):
                group = [
                    r
                    for r in rows
                    if r["window"] == window
                    and r["horizon_ms"] == horizon
                    and (run == "pooled" or r["run"] == run)
                ]
                if not group:
                    continue
                for method in METHODS:
                    err = np.array([r[method] for r in group])
                    delta = [
                        np.diff([r[method] for r in group if r["run"] == ident])
                        for ident in IDS
                    ]
                    summary.append(
                        {
                            "run": run,
                            "window": window,
                            "horizon_ms": horizon,
                            "method": method,
                            "n": len(err),
                            "bias_mm": err.mean(),
                            "rmse_mm": np.sqrt(np.mean(err**2)),
                            "p95_mm": np.percentile(abs(err), 95),
                            "max_mm": max(abs(err)),
                            "step_rmse_mm": np.sqrt(
                                np.mean(np.concatenate(delta) ** 2)
                            ),
                        }
                    )
    return summary


def write_csv(path, rows):
    with path.open("w") as stream:
        writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()}
            )


def timing_sensitivity(rows):
    """Shift only the scoring reference, keeping estimator inputs and deadlines fixed."""
    results = []
    for horizon in (0, 25):
        for shift in (-5, 0, 5):
            errors = {k: [] for k in METHODS}
            for ident in IDS:
                group = [
                    r
                    for r in rows
                    if r["window"] == "lane"
                    and r["run"] == ident
                    and r["horizon_ms"] == horizon
                ]
                t = np.array([r["t_s"] for r in group])
                y = np.array([r["wall_m"] for r in group])
                # Use identical interior indices at all shifts.
                delta = 1000 * (y[1:-1] - np.interp(t[1:-1] + shift * 0.001, t, y))
                for method in METHODS:
                    errors[method].extend(
                        np.array([r[method] for r in group])[1:-1] + delta
                    )
            for k, e in errors.items():
                results.append(
                    {
                        "horizon_ms": horizon,
                        "reference_shift_ms": shift,
                        "method": k,
                        "n": len(e),
                        "rmse_mm": np.sqrt(np.mean(np.square(e))),
                    }
                )
    return results


def report(pairs, output):
    rows = []
    stats = {}
    for ident, (baseline, aligned) in pairs.items():
        rows.extend(evaluate(baseline, aligned, ident))
        s = baseline["states"][:, 0]
        raw = baseline["raw"][:, 0]
        age = s - raw[np.searchsorted(raw, s, side="right") - 1]
        fix = baseline["fixes"]
        latency = baseline["available"][fix[:, 0].astype(int)] - fix[:, 1]
        stats[ident] = {
            name: np.round(np.percentile(v * 1000, [50, 95, 100]), 4).tolist()
            for name, v in (
                ("sample_age_ms", age),
                ("delivery_ms", baseline["available"] - s),
                ("scan_to_update_ms", latency),
            )
        }
    output.mkdir(exist_ok=True, parents=True)
    write_csv(output / "metrics.csv", summarize(rows))
    write_csv(output / "errors.csv", rows)
    write_csv(output / "sensitivity.csv", timing_sensitivity(rows))
    (output / "timing.json").write_text(json.dumps(stats, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    pairs = {}
    for ident in IDS:
        (folder,) = args.logs.glob(f"trench_four_*_{ident}")
        print("Replaying", ident, file=sys.stderr, flush=True)
        pairs[ident] = (observations(folder, ident), observations(folder, ident, True))
    report(pairs, args.output)
