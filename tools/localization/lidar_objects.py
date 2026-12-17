"""Static LiDAR detection of floor balls and baskets with background subtraction.

usage (repo root):
    python -m tools.localization.lidar_objects --scene <dir> [--background <dir>]

Each dir holds lidar-raw.jsonl from the inverted URG logger (`scan`). The scene is
compared beam by beam with the median background (objects removed) so only new
returns remain. Each foreground cluster gets a geometric circle fit:
  - ball (65 mm): the scan plane cuts a circle of radius a = sqrt(h (d - h)). Near the
    ball's middle height a hardly changes with h (40 mm and 25 mm both give ~32 mm),
    so the fitted radius does not give the scan height; only the center is reported.
  - basket (295 mm): radius close to the basket radius at the scan height.
Centers are reported in the laser frame and in the robot frame (laser at +0.275 m X,
as in outer_frame_map.MOUNT), as medians over all scans with their scatter.
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, os.getcwd())
from tools.localization import outer_frame_map as ofm  # noqa: E402
from tools.localization.scan_map import scan_frames  # noqa: E402

BALL_D = 0.065
BASKET_D = 0.295


def load(folder: Path):
    with ofm.level_scans(folder).open() as stream:
        h = json.loads(next(stream))
        rays = h["angle_min"] + np.arange(h["n_ranges"]) * h["angle_increment"]
        rows = scan_frames(stream, h["n_ranges"], -math.inf, math.inf)
    r = np.array([x for _, x in rows])
    r[r <= 0.02] = np.nan
    return rays, r


def fit_circle(x, y):
    """Algebraic fit, then Gauss-Newton on geometric distance. Returns cx, cy, R, rms."""
    A = np.c_[2 * x, 2 * y, np.ones_like(x)]
    b = x**2 + y**2
    (cx, cy, c), *_ = np.linalg.lstsq(A, b, rcond=None)
    R = math.sqrt(max(c + cx**2 + cy**2, 1e-12))
    for _ in range(20):
        dx, dy = x - cx, y - cy
        d = np.hypot(dx, dy)
        res = d - R
        J = np.c_[-dx / d, -dy / d, -np.ones_like(d)]
        step, *_ = np.linalg.lstsq(J, -res, rcond=None)
        cx, cy, R = cx + step[0], cy + step[1], R + step[2]
        if np.linalg.norm(step) < 1e-7:
            break
    res = np.hypot(x - cx, y - cy) - R
    return cx, cy, abs(R), float(np.sqrt(np.mean(res**2)))


def fit_center_fixed(x, y, R, cx, cy):
    """Center of a circle of known radius R through the points (Gauss-Newton)."""
    for _ in range(30):
        dx, dy = x - cx, y - cy
        d = np.maximum(np.hypot(dx, dy), 1e-9)
        res = d - R
        J = np.c_[-dx / d, -dy / d]
        step, *_ = np.linalg.lstsq(J, -res, rcond=None)
        cx, cy = cx + step[0], cy + step[1]
        if np.linalg.norm(step) < 1e-7:
            break
    res = np.hypot(x - cx, y - cy) - R
    return cx, cy, float(np.sqrt(np.mean(res**2)))


def clusters(rays, ranges, fg, jump=0.05, min_beams=4):
    idx = np.flatnonzero(fg)
    if idx.size == 0:
        return []
    out, cur = [], [idx[0]]
    for i in idx[1:]:
        if i == cur[-1] + 1 and abs(ranges[i] - ranges[cur[-1]]) < jump:
            cur.append(i)
        else:
            out.append(cur); cur = [i]
    out.append(cur)
    return [np.array(c) for c in out if len(c) >= min_beams]


BALL_SECTION_R = 0.032   # sqrt(h (d - h)) for h = 25..40 mm on a 65 mm ball
MIN_RANGE = 0.35         # closer returns are the robot's own parts


def detect(rays, scene, bg, margin=0.03, mount=(0.275, 0.0)):
    results = []
    for ranges in scene:
        fg = np.isfinite(ranges) & (ranges > MIN_RANGE) & (~np.isfinite(bg) | (ranges < bg - margin))
        for c in clusters(rays, ranges, fg):
            # drop mixed edge pixels (beam split between object and background)
            near = float(np.min(ranges[c]))
            span = math.hypot(*(ranges[c[-1]] * np.array([math.cos(rays[c[-1]]), math.sin(rays[c[-1]])])
                                - ranges[c[0]] * np.array([math.cos(rays[c[0]]), math.sin(rays[c[0]])])))
            while span < 0.12 and len(c) > 4 and ranges[c[0]] - near > 0.035:
                c = c[1:]
            while span < 0.12 and len(c) > 4 and ranges[c[-1]] - near > 0.035:
                c = c[:-1]
            x, y = ranges[c] * np.cos(rays[c]), ranges[c] * np.sin(rays[c])
            cx, cy, R, rms = fit_circle(x, y)
            # the visible arc must face the laser: center farther than the arc
            if math.hypot(cx, cy) < float(np.median(ranges[c])):
                continue
            chord = math.hypot(x[-1] - x[0], y[-1] - y[0])
            if 0.03 <= chord <= 0.075 and R < 0.09:
                # small arc: fix the ball section radius, fit the center only
                d0 = float(np.median(ranges[c])) + BALL_SECTION_R
                b0 = float(np.median(rays[c]))
                cx, cy, rms = fit_center_fixed(x, y, BALL_SECTION_R, d0 * math.cos(b0), d0 * math.sin(b0))
                R, kind = BALL_SECTION_R, "ball"
            else:
                kind = "basket" if 0.09 <= R <= 0.19 else "other"
            results.append(dict(kind=kind, cx=cx, cy=cy, R=R, rms=rms, beams=len(c),
                                bearing=float(np.median(rays[c])), rng=float(np.median(ranges[c]))))
    return results


def summarize(results, nscans, mount):
    """Group detections across scans by proximity and report medians."""
    groups = []
    for r in results:
        for g in groups:
            if g["kind"] == r["kind"] and math.hypot(g["cx"][0] - r["cx"], g["cy"][0] - r["cy"]) < 0.05:
                for k in ("cx", "cy", "R", "rms", "beams"):
                    g[k].append(r[k])
                break
        else:
            groups.append({"kind": r["kind"], **{k: [r[k]] for k in ("cx", "cy", "R", "rms", "beams")}})
    out = []
    for g in groups:
        n = len(g["cx"])
        if n < max(3, 0.3 * nscans):
            continue
        cx, cy, R = (float(np.median(g[k])) for k in ("cx", "cy", "R"))
        item = {
            "kind": g["kind"], "seen": f"{n}/{nscans}",
            "laser_xy_mm": [round(cx * 1000, 1), round(cy * 1000, 1)],
            "robot_xy_mm": [round((cx + mount[0]) * 1000, 1), round((cy + mount[1]) * 1000, 1)],
            "range_mm": round(math.hypot(cx, cy) * 1000, 1),
            "scatter_mm": [round(float(np.std(g["cx"])) * 1000, 2), round(float(np.std(g["cy"])) * 1000, 2)],
            "fit_radius_mm": round(R * 1000, 1),
            "fit_rms_mm": round(float(np.median(g["rms"])) * 1000, 2),
            "beams": int(np.median(g["beams"])),
        }
        out.append(item)
    return sorted(out, key=lambda i: i["range_mm"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scene", type=Path, required=True)
    ap.add_argument("--background", type=Path)
    ap.add_argument("--margin-m", type=float, default=0.03)
    args = ap.parse_args()
    mount = ofm.MOUNT
    rays, scene = load(args.scene)
    if args.background:
        rays_b, bgs = load(args.background)
        if not np.allclose(rays, rays_b):
            raise ValueError("scan geometry differs between scene and background")
        bg = np.nanmedian(bgs, axis=0)
    else:
        bg = np.full(len(rays), np.nan)
    found = summarize(detect(rays, scene, bg, args.margin_m, mount), len(scene), mount)
    print(json.dumps({"scans": len(scene), "objects": found}, indent=1))


if __name__ == "__main__":
    main()
