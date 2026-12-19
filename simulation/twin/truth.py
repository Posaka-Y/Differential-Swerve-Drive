"""Offline LiDAR reference for straight cross-cycle runs in a stationary U frame."""

import argparse
import json
from pathlib import Path

import numpy as np

from tools.constants.robot_constants import DRIVE, ODOMETRY
from tools.localization.core import rotate

MOUNT = ODOMETRY["lidar_link"]
ANGLE = np.linspace(-135.0, 135.0, 1081)
RAYS = (
    rotate([1.0, 0.0], np.deg2rad(ANGLE))
    @ np.array(MOUNT["rotation_to_base"])[:2, :2].T
)
DT = np.linspace(-0.009375, 0.009375, len(ANGLE))
# Stay off corners throughout this 0.8 m trial. Normals in the U frame.
FACES = [
    (abs(ANGLE) <= 9, [1, 0]),
    ((ANGLE >= 35) & (ANGLE <= 95), [0, -1]),
    ((ANGLE <= -35) & (ANGLE >= -95), [0, 1]),
]


def fit(points):
    """Solve for base in wall axes, using the mean side distance as lateral origin."""
    groups = []
    for mask, normal in FACES:
        p = points[mask]
        p = p[np.isfinite(p).all(1)]
        if len(p) < 15:
            continue
        # Coherent face required, reject isolated returns.
        depth = p @ normal
        p = p[abs(depth - np.median(depth)) < 0.055]
        if len(p) >= 15 and np.ptp(p @ np.array(normal)[::-1]) > 0.10:
            groups.append((p, normal))
    # A single side cannot establish the centre of the corridor.
    sides = [p for p, n in groups if n[1]]
    if len(sides) != 2:
        groups = [(p, n) for p, n in groups if n[0]]
    if not groups:
        return np.full(3, np.nan), np.eye(3) * 1e6, np.zeros(3), np.eye(3)
    p = np.vstack([g[0] for g in groups])
    membership = np.repeat(np.eye(len(groups)), [len(g[0]) for g in groups], axis=0)
    normals = membership @ np.array([g[1] for g in groups])
    # Fit side half-width as nuisance parameter, decouple it from SE(2).
    width = abs(normals[:, 1])
    x = np.zeros(4)
    for _ in range(4):
        q = rotate(p, x[2])
        r = ((q + x[:2]) * normals).sum(1) - width * x[3]
        h = np.column_stack(
            (normals, q[:, 0] * normals[:, 1] - q[:, 1] * normals[:, 0], -width)
        )
        w = np.ones(len(p)) if _ == 0 else 1 / np.hypot(1, r / 0.008)
        a = (h.T * w) @ h
        inv = np.linalg.pinv(a, rcond=1e-5, hermitian=True)
        x -= inv @ (h.T @ (w * r))
    info = a[:3, :3] - np.outer(a[:3, 3], a[3, :3]) / max(a[3, 3], 1e-12)
    eig, vec = np.linalg.eigh(info)
    weak = vec[:, eig < max(1.0, eig[-1] * 0.001)]
    l = inv[:3] @ (h.T * w)
    common = l @ membership
    cov = 0.010**2 * (l @ l.T) + 0.003**2 * (common @ common.T) + 1e6 * (weak @ weak.T)
    x[:3][np.linalg.norm(weak, axis=1) > 1e-6] = np.nan
    return x[:3], cov, eig, vec


def smooth(t, raw):
    """Local slope and intercept, no interpolation across gaps or invalid axes."""
    pose = np.full_like(raw, np.nan)
    velocity = pose.copy()
    for j in range(3):
        ix = np.flatnonzero(np.isfinite(raw[:, j]))
        for block in np.split(
            ix, np.flatnonzero((np.diff(ix) > 1) | (np.diff(t[ix]) > 0.09)) + 1
        ):
            s = t[block]
            for i in block:
                ids = block[s.searchsorted(t[i] - 0.35) : s.searchsorted(t[i] + 0.35)]
                if len(ids) < 5 or np.ptp(t[ids]) < 0.2:
                    continue
                dt = t[ids] - t[i]
                y = raw[ids, j]
                z = dt - dt.mean()
                velocity[i, j] = z @ y / (z @ z)
                pose[i, j] = y.mean() - velocity[i, j] * dt.mean()
    velocity[:, :2] = rotate(velocity[:, :2], -pose[:, 2])
    return pose, velocity


def estimate(stamps, scans, start):
    t = stamps - DT[0]
    if not np.all(np.diff(t) > 0):
        raise ValueError("scan stamps must increase")
    v = np.zeros((len(t), 3))
    for _ in range(2):
        rows = []
        for r, u in zip(scans, v):
            p = (
                np.where((r > 0.35) & (r < 4), r, np.nan)[:, None] * RAYS
                + MOUNT["xyz_m"][:2]
            )
            u = np.nan_to_num(u)
            rows.append(fit(rotate(p, DT * u[2]) + DT[:, None] * u[:2]))
        raw, cov, eig, vec = map(np.array, zip(*rows))
        origin = np.array(
            [
                np.median(y[np.isfinite(y)]) if np.isfinite(y).any() else np.nan
                for y in raw[start].T
            ]
        )
        # Express displacement in initial base axes. A missing wall-frame X
        # also invalidates base Y when the axes are misaligned.
        raw -= origin
        yaw = origin[2]
        if np.isfinite(yaw) and abs(yaw) > 1e-10:
            raw[:, :2] = rotate(raw[:, :2], -yaw)
            transform = np.eye(3)
            transform[:2, :2] = rotate(np.eye(2), yaw)
            cov = transform @ cov @ transform.T
            vec = transform @ vec
        pose, v = smooth(t, raw)
    return {
        "t": t,
        "pose": pose,
        "twist": v,
        "cov": cov,
        "raw_pose": raw,
        "info_eig": eig,
        "info_axes": vec,
        "valid": np.isfinite(pose).all(1) & np.isfinite(v).all(1),
    }


def window(data, phase, t, trim):
    stamps = data["cmd_t"][data["phase"] == phase]
    if len(stamps) < 2 or stamps[-1] - stamps[0] <= 2 * trim:
        raise ValueError(f"missing or short cross-cycle phase: {phase}")
    return (t >= stamps[0] + trim) & (t <= stamps[-1] - trim)


def drive_speed(data, meta):
    # Centred equilateral layout cancels angular velocity in the mean.
    signs = meta.get("wheel_sign", meta.get("wheel_sign_observed_forward"))
    if signs is None:
        raise ValueError("need effective wheel_sign after polarity correction")
    front = np.deg2rad(meta["front_local_deg"])
    positions = np.deg2rad(meta["position_deg"])
    if abs(np.exp(1j * positions).mean()) > 1e-5:
        raise ValueError("drive layout must be centred")
    return DRIVE["wheel_radius_m"] * (
        data["wheel_rad_s"] * signs * np.cos(data["steer_rad"] - front)
    ).mean(1)


def base_gyro(data, meta):
    """Yaw rate in base_link. The IMU is mounted with Z down."""
    frame = meta.get("gyro_frame")
    if frame not in ("imu_link", "base_link"):
        raise ValueError("run.json needs gyro_frame imu_link or base_link")
    sign = ODOMETRY["imu_link"]["rotation_to_base"][2][2] if frame == "imu_link" else 1
    return data["gyro_z"] * sign


def sample(t, s, v):
    i = np.searchsorted(s, t).clip(1, len(s) - 1)
    return np.where(
        (s[i] - s[i - 1]) < 0.06, np.interp(t, s, v, left=np.nan, right=np.nan), np.nan
    )


def compare(data, meta, a, odd_even):
    t = a["t"]
    pars, report = {}, {}

    def param(name, unit, why, value=None, limits=(None, None)):
        pars[name] = {
            "value": value,
            "lo": limits[0],
            "hi": limits[1],
            "unit": unit,
            "status": "unidentifiable" if value is None else "fitted",
            "evidence": why,
        }

    for phase in ("start", "turn", "home"):
        m = window(data, phase, t, 0.6) & a["valid"]
        report[phase] = {"n": int(m.sum())}
        if m.any():
            report[phase].update(
                std=a["raw_pose"][m].std(0).tolist(),
                median=np.median(a["raw_pose"][m], 0).tolist(),
            )
    gyro = base_gyro(data, meta)[window(data, "start", data["imu_t"], 0.6)]
    gyro = gyro[np.isfinite(gyro)].astype(float)
    if len(gyro) >= 10:
        param(
            "gyro_bias",
            "rad/s",
            "start mean in base_link, block extrema",
            gyro.mean(),
            np.sort([b.mean() for b in np.array_split(gyro, 5)])[[0, -1]],
        )
    else:
        param("gyro_bias", "rad/s", "missing stationary gyro")
    start = window(data, "start", t, 0.6)
    ranges = data["scan"][start][:, abs(ANGLE) <= 9]
    good = np.isfinite(ranges).all(0)
    if good.sum() >= 15:
        noise = ranges[:, good].astype(float).std(0)
        param(
            "lidar_range_noise",
            "m",
            "start frontal ray temporal SD, median and 10/90 percentiles",
            np.median(noise),
            np.percentile(noise, [10, 90]),
        )
    else:
        param("lidar_range_noise", "m", "insufficient stationary frontal rays")
    for name in (
        "gyro_scale",
        "odom_scale_x",
        "odom_scale_y",
        "odom_xy",
        "odom_yx",
        "drive_radius_scale",
        "drive_slip",
    ):
        param(
            name,
            "1",
            "straight only, need surveyed travel, lateral motion and signed rotations",
        )
    param("lidar_range_bias", "m", "need known wall distances")
    for name in ("gyro", "odom", "lidar", "drive"):
        param(name + "_delay", "s", "no independent synchronized onset")

    fk = sample(t, data["drive_t"], drive_speed(data, meta))
    od = sample(t, data["odom_t"], data["odom_twist"][:, 0])
    floor = a["twist"][:, 0]
    a["drive_error_x"] = fk - floor
    a["odom_error_x"] = od - floor
    for phase in ("out", "back"):
        m = window(data, phase, t, 1)
        use = m & a["valid"] & np.isfinite(fk) & np.isfinite(od)
        split = odd_even[m & np.isfinite(odd_even)]
        row = report[phase] = {
            "n": int(use.sum()),
            "scans": int(m.sum()),
            "valid_fraction": float(a["valid"][m].mean()) if m.any() else 0,
            "split_n": len(split),
        }
        if len(split):
            row.update(
                split_x_rms=np.sqrt(np.mean(split**2)), split_x_max=max(abs(split))
            )
        if not use.any():
            continue
        row.update(
            floor_mps=floor[use].mean(), info_min=a["info_eig"][use].min(0).tolist()
        )
        for name, speed in (("drive", fk), ("odom", od)):
            err = speed[use] - floor[use]
            row[name] = {
                "mps": speed[use].mean(),
                "mean_error": err.mean(),
                "max_abs_error": max(abs(err)),
            }

    def acceptable(key):
        r = report[key]
        return (
            r["valid_fraction"] >= 0.9
            and r.get("split_x_rms", np.inf) <= 0.005
            and r["split_n"] >= 0.9 * r["scans"]
            and r["n"] >= 0.9 * r["scans"]
            and abs(r["floor_mps"]) > 0.05
        )

    def quiet(key):
        return report[key].get("std", [np.inf])[0] <= 0.005

    train = quiet("start") and acceptable("out")
    if train:
        scale = report["out"]["odom"]["mps"] / report["out"]["floor_mps"]
        param(
            "out_odom_over_lidar",
            "1",
            "out mean ratio only, not an intrinsic gain",
            scale,
        )
    else:
        param("out_odom_over_lidar", "1", "insufficient training coverage or precision")
    accepted = train and quiet("turn") and quiet("home") and acceptable("back")
    if accepted and scale > 0:
        error = report["back"]["odom"]["mps"] / scale / report["back"]["floor_mps"] - 1
        report["back"].update(
            corrected_relative_error=error, common_gain_pass=bool(abs(error) <= 0.01)
        )
    return {
        "model": "cross-cycle-u-frame",
        "parameters": pars,
        "reference_pass": bool(accepted),
        "metrics": report,
    }


def run(data, meta):
    t = data["scan_t"] - DT[0]
    start = window(data, "start", t, 0.6)
    if start.sum() < 10:
        raise ValueError("missing initial scans")

    def subset(s):
        return estimate(data["scan_t"][s], data["scan"][s], start[s])

    a = subset(slice(None))
    even, odd = subset(slice(None, None, 2)), subset(slice(1, None, 2))
    delta = np.full(len(t), np.nan)
    delta[::2] = even["pose"][:, 0] - sample(even["t"], odd["t"], odd["pose"][:, 0])
    delta[1::2] = odd["pose"][:, 0] - sample(odd["t"], even["t"], even["pose"][:, 0])
    return a, compare(data, meta, a, delta)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("-o", type=Path, required=True)
    args = parser.parse_args()
    with np.load(args.run) as data:
        a, report = run(
            dict(data), json.loads(args.run.with_suffix(".json").read_text())
        )
    args.o.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.o / "truth.npz", **a)
    (args.o / "sensors.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
