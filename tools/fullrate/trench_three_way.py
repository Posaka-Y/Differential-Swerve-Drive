"""Northbound blue lane, 2026-12-22. Independent wall ranging and two wheel estimates."""

import argparse
import csv
import json
import struct
from pathlib import Path

import numpy as np
from mcap.reader import make_reader
from scipy.integrate import cumulative_trapezoid
from scipy.signal import savgol_filter

from tools.constants.drive_installation import AZIMUTH_DEG
from tools.constants.robot_constants import DRIVE, ODOMETRY
from tools.fullrate.identify_response import ROTOR_RATIO, RPM_TO_MPS, load

MOUNT = ODOMETRY["lidar_link"]
NORTH = 6.886  # Inner face of the north timber in kantou_haru_robocon_2027.usda.
WINDOW = 1.19164


def scans(folder, central_end):
    """Interpolate first-beam header times on the bridge's paired clocks."""
    (bag,) = folder.glob("*/*.mcap")
    pairs, stamps, values = [], [], []
    geometry = None
    with bag.open("rb") as source:
        for _, ch, msg in make_reader(source).iter_messages(
            topics=["/central/state", "/scan"]
        ):
            d = msg.data
            if ch.message_encoding != "cdr" or d[:2] != b"\x00\x01":
                raise ValueError("expected little endian CDR")
            if ch.topic == "/central/state":
                if struct.unpack_from("<III", d, 4) != (0, 0, 6):
                    raise ValueError("unexpected central layout")
                us, _, _, _, ns, _ = struct.unpack_from("<6Q", d, 20)
                pairs.append((ns, us))
                continue
            sec, nano, size = struct.unpack_from("<III", d, 4)
            if d[16 : 16 + size] != b"lidar_link\0":
                raise ValueError("unexpected scan frame")
            offset = 16 + ((size + 3) // 4) * 4
            g = struct.unpack_from("<7fI", d, offset)
            if geometry is not None and geometry != g:
                raise ValueError("scan geometry changed")
            geometry = g
            stamps.append(sec * 10**9 + nano)
            values.append(np.frombuffer(d, "<f4", g[-1], offset + 32))
    ns, us = np.asarray(pairs).T
    if not geometry or not np.all(np.diff(ns) > 0) or not np.all(np.diff(us) > 0):
        raise ValueError("missing scans or nonmonotone bridge clock")
    t = np.interp(
        np.asarray(stamps) - ns[0],
        ns - ns[0],
        us - central_end,
        left=np.nan,
        right=np.nan,
    )
    amin, _, step, dt, _, lo, hi, n = geometry
    return t * 1e-6, amin + step * np.arange(n), dt, np.stack(values), lo, hi


def line(x, y):
    """Orthogonal fit to an approximately horizontal wall, one per scan."""
    dx, dy = x - x.mean(axis=1, keepdims=True), y - y.mean(axis=1, keepdims=True)
    angle = -0.5 * np.arctan2(2 * (dx * dy).sum(1), (dx * dx - dy * dy).sum(1))
    normal = x * np.sin(angle[:, None]) + y * np.cos(angle[:, None])
    return normal.mean(1), angle, normal.std(1)


def north_wall(data, sector=(70, 99), deskew=True):
    t, bearing, dt, ranges, lo, hi = data
    j = np.flatnonzero(
        (np.degrees(bearing) >= sector[0] - 0.001)
        & (np.degrees(bearing) <= sector[1] + 0.001)
    )
    if len(j) < 40 or not 0 < dt < 0.0001:
        raise ValueError("insufficient wall coverage")
    t = t + dt * j.mean()
    v = ranges[:, j]
    if (
        not np.all((v >= lo) & (v <= hi))
        or np.any(np.diff(t) <= 0)
        or np.max(np.diff(t)) > 0.035
    ):
        raise ValueError("invalid wall sector or scan gap")
    # Project to nominal west-facing map axes. The measured line gives yaw relative to west.
    rays = np.asarray(MOUNT["rotation_to_base"])[:2, :2] @ np.array(
        [np.cos(bearing[j]), np.sin(bearing[j])]
    )
    x, y = [-MOUNT["xyz_m"][i] - v * rays[i] for i in range(2)]
    distance, yaw, rms = line(x, y)
    # Estimate within-sector motion solely from neighbouring laser scans.
    for _ in range(2 if deskew else 0):
        offsets = dt * (j - j.mean())
        rate = np.gradient(savgol_filter(yaw, 7, 2), t)
        speed = np.gradient(savgol_filter(distance, 7, 2), t)
        angle = yaw[:, None] + rate[:, None] * offsets
        tangent = x * np.cos(angle) - y * np.sin(angle)
        normal = x * np.sin(angle) + y * np.cos(angle) - speed[:, None] * offsets
        distance, correction, rms = line(tangent, normal)
        yaw += correction
    if (
        np.max(abs(yaw)) > np.deg2rad(10)
        or np.max(rms) > 0.020
        or np.min(np.ptp(x, axis=1)) < 0.25
    ):
        raise ValueError(f"poor wall fit: {max(rms) * 1000:.1f} mm")
    return t, NORTH - distance, yaw, rms


def displacement(t, velocity, query):
    if query[0] < t[0] or query[-1] > t[-1] or np.any(np.diff(t) <= 0):
        raise ValueError("invalid integration interval")
    d = np.interp(query, t, cumulative_trapezoid(velocity, t, initial=0))
    return (d - d[0]) * 1000


def rotor_track(run, unit, tw, heading, query):
    """Cross-check wheel RPM with the unwrapped 1 kHz rotor angles."""
    m = run.motors[unit]
    heads = m[(m[:, 2] == 0) & (m[:, 1] >= run.seq[0]) & (m[:, 1] <= run.seq[-1])]
    seq, indices = np.unique(heads[:, 1], return_index=True)
    anchors = heads[indices, 0]
    if not np.all(np.diff(anchors) > 0) or np.max(np.diff(anchors)) > 15:
        raise ValueError("ambiguous rotor time anchors")
    # Associate block heads with the observed command number, never USB receipt time.
    time = np.interp(
        m[:, 0], anchors, tw[np.searchsorted(run.seq, seq)], left=np.nan, right=np.nan
    )
    keep = (time >= query[0] - 0.05) & (time <= query[-1] + 0.05)
    t = time[keep]
    if t[0] > query[0] or t[-1] < query[-1]:
        raise ValueError("rotor window not bracketed")
    pos = []
    for i in range(2):
        fresh = m[keep, 5 + i] == 1
        stamps = t[fresh]
        if (
            np.max(np.diff(stamps)) > 0.005
            or stamps[0] > query[0]
            or stamps[-1] < query[-1]
        ):
            raise ValueError("rotor gap")
        pos.append(
            np.interp(
                t, stamps, np.unwrap(m[keep, 13 + i][fresh].astype(float), period=8192)
            )
        )
    travel = (pos[0] - pos[1]) * (
        DRIVE["drive_ratio"] * RPM_TO_MPS * 60 / (2 * 8192 * ROTOR_RATIO)
    )
    angle = np.interp((t[:-1] + t[1:]) * 0.5, tw, heading)
    y = np.r_[0.0, np.cumsum(-np.sin(angle) * np.diff(travel))]
    return np.diff(np.interp(query, t, y))[0] * 1000


def compare(folder, control_y=None):
    run = load(folder / "fullrate", tail_us=15000)
    origin = run.states[-1, 0] if control_y is None else run.time[0] + 36_700_000
    t, b, dt, v, lo, hi = scans(folder, origin)
    keep = (t > -1.50) & (t < 0.25)
    data = (t[keep], b, dt, v[keep], lo, hi)
    ts, y, yaw, rms = north_wall(data)
    yy = savgol_filter(y, 5, 2)
    if control_y is None:
        end = 0.0
    else:
        hits = np.flatnonzero((yy[:-1] <= control_y) & (yy[1:] > control_y))
        if len(hits) != 1:
            raise ValueError("no unique northbound crossing")
        i = hits[0]
        end = np.interp(control_y, yy[i : i + 2], ts[i : i + 2])
    levels = [(ts, yy), (ts, y)]
    for sector in [(74, 99), (70, 96), (76, 97)]:
        t2, y2, _, _ = north_wall(data, sector)
        levels.append((t2, savgol_filter(y2, 5, 2)))
    levels.append((ts, savgol_filter(north_wall(data, deskew=False)[1], 5, 2)))

    # Interpolate the same scan-only orientation for both body velocities.
    def north(time, velocity):
        theta = np.interp(time, ts, savgol_filter(yaw, 7, 2))
        return -(velocity * np.exp(1j * theta)).imag

    w, raw = run.wheels, run.raw
    signs = np.array([-1 if run.mask & (1 << i) else 1 for i in range(3)])
    wheels = (
        w[:, :, 7]
        * signs
        * RPM_TO_MPS
        * np.exp(1j * np.radians(w[:, :, 6] + AZIMUTH_DEG))
    )
    tw = (run.time - origin) * 1e-6
    tr = (raw[:, 0] - origin) * 1e-6
    omega = raw[:, 9] * ODOMETRY["imu_link"]["rotation_to_base"][2][2]
    vy = raw[:, 1] - ODOMETRY["j4"]["x_m"] * omega
    vx = 0.5 * (
        raw[:, 2] + raw[:, 3] + (ODOMETRY["j5"]["y_m"] + ODOMETRY["j6"]["y_m"]) * omega
    )
    if np.max(np.diff(tr[(tr > -1.5) & (tr < 0.2)])) > 0.015:
        raise ValueError("wheel measurement gap")

    def estimate(q, drive_age=0.0, odom_age=0.005):
        drive = displacement(tw - drive_age, north(tw - drive_age, wheels.mean(1)), q)
        odom = displacement(tr - odom_age, north(tr - odom_age, vx + 1j * vy), q)
        return drive, odom

    def laser(q, pair=levels[0], offset=0.0):
        times, pos = pair
        if q[0] < times[0] + offset or q[-1] > times[-1] + offset:
            raise ValueError("missing endpoint")
        z = np.interp(q - offset, times, pos)
        return (z - z[0]) * 1000

    # A corner follows chassis translation plus the rotation of its mounting point.
    # Use only the laser-derived orientation to remove this latter displacement.
    def per_wheel(q):
        heading = np.interp(q, ts, savgol_filter(yaw, 7, 2))
        mount = -DRIVE["module_radius_m"] * np.exp(1j * np.deg2rad(AZIMUTH_DEG))
        rotation = mount * (np.exp(1j * heading[-1]) - np.exp(1j * heading[0]))
        return [
            displacement(tw, north(tw, wheels[:, i]), q)[-1] - rotation[i].imag * 1000
            for i in range(3)
        ]

    def rotor_mean(q):
        theta = np.interp(tw, ts, savgol_filter(yaw, 7, 2))
        angles = np.radians(w[:, :, 6] + AZIMUTH_DEG) + theta[:, None]
        return np.mean(
            [signs[i] * rotor_track(run, i, tw, angles[:, i], q) for i in range(3)]
        )

    rows = []
    for length in (WINDOW, 0.8, 0.5, 0.3):
        query = np.array([end - length, end])
        d, o = estimate(query)
        l = laser(query)
        variants = [
            laser(query, pair, shift)[1]
            for pair in levels
            for shift in (-0.010, 0.0, 0.010)
        ]
        ds = [estimate(query, drive_age=age)[0][1] for age in (0.0, 0.005, 0.010)]
        os = [estimate(query, odom_age=age)[1][1] for age in (0.0, 0.005, 0.010)]
        rows.append(
            {
                "window_s": length,
                "rotor_mm": rotor_mean(query),
                "unit_mm": per_wheel(query),
                "drive_mm": d[1],
                "odom_mm": o[1],
                "laser_mm": l[1],
                "drive_range": [min(ds), max(ds)],
                "odom_range": [min(os), max(os)],
                "laser_range": [min(variants), max(variants)],
            }
        )
    q = np.linspace(end - WINDOW, end, 121)
    d, o = estimate(q)
    return {
        "end_run_s": (origin - run.time[0]) * 1e-6 + end,
        "end_y_m": np.interp(end, ts, yy),
        "scans": len(ts),
        "rms_median_mm": np.median(rms) * 1000,
        "rms_max_mm": max(rms) * 1000,
        "windows": rows,
    }, np.stack([q - end, d, o, laser(q)], axis=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    results = {}
    with (args.output / "displacements.csv").open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["run", "relative_s", "drive_mm", "odom_mm", "lidar_mm"])
        for ident in ("205029", "204604", "192819"):
            (path,) = args.logs.glob(f"trench_four_*_20261222_{ident}")
            result, series = compare(path, results.get("205029", {}).get("end_y_m"))
            results[ident] = result
            writer.writerows([ident, *row] for row in series.round(5))
    (args.output / "windows.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
