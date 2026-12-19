"""Seeded CPU ray casting for a 25 ms native LiDAR sweep.

One static ball and one mesh basket per trial. The wall-only background uses
the same sensor scale. No correction for the simulated +2% bias is applied.
"""
import argparse
import json
import math

import numpy as np

from tools.localization.lidar_deskew import BALL_D, BASKET_D, LIDAR, XYZ, detect_objects_deskewed

N = 1081
ANGLE_MIN = math.radians(-135)
ANGLE_STEP = math.radians(0.25)
DT = 0.025 / (N - 1)
HEIGHT = 0.040
YAW_RATE = 1.5


def synthetic_scan(targets, speed, yaw_rate, rng=None):
    """Ray cast in the initial base frame. Omit rng for ideal geometry."""
    i = np.arange(N)
    t = i * DT
    yaw = yaw_rate * t
    c, s = np.cos(yaw), np.sin(yaw)
    # Independent circular trajectory for forward body velocity.
    if yaw_rate:
        x, y = speed / yaw_rate * s, speed / yaw_rate * (1 - c)
    else:
        x, y = speed * t, np.zeros_like(t)
    ox = x + c * XYZ[0] - s * XYZ[1]
    oy = y + s * XYZ[0] + c * XYZ[1]
    angle = ANGLE_MIN + i * ANGLE_STEP
    dx, dy, _ = np.asarray(LIDAR["rotation_to_base"]) @ np.array(
        [np.cos(angle), np.sin(angle), np.zeros(N)])
    ux, uy = c * dx - s * dy, s * dx + c * dy
    wall = np.divide(3.0 - ox, ux, out=np.full(N, np.inf), where=ux > 0.25)
    ranges = wall.copy()
    for kind, (cx, cy) in targets.items():
        radius = math.sqrt(HEIGHT * (BALL_D - HEIGHT)) if kind == "ball" else BASKET_D / 2
        along = (cx - ox) * ux + (cy - oy) * uy
        across = (cx - ox) * uy - (cy - oy) * ux
        hit = np.flatnonzero((along > radius) & (abs(across) < radius))
        if not hit.size:
            continue
        half = np.sqrt(radius**2 - across[hit]**2)
        depth = along[hit] - half
        if rng is not None:
            if kind == "basket":
                # Holes expose the wall. Partial transmission blends front
                # and rear intersections, most strongly near the arc middle.
                fraction = rng.uniform(0, 0.10, len(hit))
                depth += 2 * half * fraction + rng.normal(0, 0.002, len(hit))
                holes = rng.random(len(hit)) < 0.30
                depth[holes] = wall[hit[holes]]
            else:
                depth += rng.normal(0, 0.0007, len(hit))
            edges = [0, -1]
            depth[edges] += rng.uniform(0.08, 0.35, 2) * (wall[hit[edges]] - depth[edges])
        ranges[hit] = np.minimum(ranges[hit], depth)
    scale = 1.02 if rng is not None else 1.0
    return ranges * scale, wall * scale


def run_benchmark(seed=19, trials=24):
    """Report recall within 100 mm and matched 2-D center RMS in millimetres."""
    rng = np.random.default_rng(seed)
    scenes = [dict(ball=(rng.uniform(0.95, 1.55), -side * rng.uniform(0.12, 0.50)),
                   basket=(rng.uniform(1.25, 1.85), side * rng.uniform(0.30, 0.65)))
              for side in np.resize([1, -1], trials)]
    rows = []
    for speed, yaw in [(0., 0.), (0., YAW_RATE), (0.2, YAW_RATE), (1., YAW_RATE), (2., YAW_RATE)]:
        errors = {mode: {"ball": [], "basket": []} for mode in ("raw", "deskewed")}
        for scene in scenes:
            ranges, bg = synthetic_scan(scene, speed, yaw, rng)
            for mode, by_kind in errors.items():
                found = detect_objects_deskewed(
                    ranges, ANGLE_MIN, ANGLE_STEP, DT if mode == "deskewed" else 0.,
                    speed, 0., yaw, background=bg, scan_height_m=HEIGHT)
                for kind, center in scene.items():
                    error = min((math.dist(center, (d["cx"], d["cy"])) for d in found
                                 if d["kind"] == kind), default=math.inf)
                    if error <= 0.10:
                        by_kind[kind].append(error * 1000)
        for mode, by_kind in errors.items():
            row = dict(speed_mps=speed, yaw_rad_s=yaw, mode=mode)
            for kind, distances in by_kind.items():
                row[kind + "_pct"] = round(100 * len(distances) / trials, 2)
                row[kind + "_rms_mm"] = (round(math.sqrt(np.mean(np.square(distances))), 2)
                                          if distances else None)
            rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    rows = run_benchmark()
    if args.json:
        print(json.dumps(rows, indent=2, allow_nan=False))
        return
    print("24 scenes per motion, +2% range bias, 100 mm match gate, RMS on matches")
    print("| m/s | rad/s | mode | ball % | RMS mm | basket % | RMS mm |")
    print("|---:|---:|:---|---:|---:|---:|---:|")
    for row in rows:
        print("| " + " | ".join(str(v) if v is not None else "—" for v in row.values()) + " |")


if __name__ == "__main__":
    main()
