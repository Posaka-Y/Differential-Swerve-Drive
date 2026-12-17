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
    ap.add_argument("--scene", type=Path)
    ap.add_argument("--moving", type=Path, help="drive run dir with lidar-raw.jsonl and rc.jsonl")
    ap.add_argument("--background", type=Path)
    ap.add_argument("--margin-m", type=float, default=0.03)
    args = ap.parse_args()
    if args.moving:
        report_moving(args.moving)
        return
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



def moving(run: Path, mount=None):
    """Per-scan detections of a drive run, mapped into the start robot frame with ODOM.

    run holds lidar-raw.jsonl and rc.jsonl (canable_rc trajectory_fb local pose).
    Static objects should keep one position; scatter and drift show the error.
    """
    mount = mount or ofm.MOUNT
    recs = [json.loads(l) for l in open(run / "rc.jsonl") if l.strip()]
    tf = [r for r in recs if r.get("event") == "trajectory_fb"]
    ft = np.array([r["t"] for r in tf])
    fx = np.array([r["local_x_m"] for r in tf]); fy = np.array([r["local_y_m"] for r in tf])
    fa = np.radians([r["local_yaw_deg"] for r in tf])
    with ofm.level_scans(run).open() as stream:
        h = json.loads(next(stream))
        rays = h["angle_min"] + np.arange(h["n_ranges"]) * h["angle_increment"]
        rows = scan_frames(stream, h["n_ranges"], -math.inf, math.inf)
    t = np.array([s for s, _ in rows]); r = np.array([x for _, x in rows]); r[r <= 0.02] = np.nan
    bg = np.full(len(rays), np.nan)
    out = []
    for ti, ranges in zip(t, r):
        if ti < ft[0] - 2.5 or ti > ft[-1] + 2.5:
            continue
        px, py, pa = (np.interp(ti, ft, v) for v in (fx, fy, fa))
        for d in detect(rays, ranges[None, :], bg, mount=mount):
            if d["kind"] not in ("ball", "basket"):
                continue
            lx, ly = d["cx"] + mount[0], d["cy"] + mount[1]
            wx = px + lx * math.cos(pa) - ly * math.sin(pa)
            wy = py + lx * math.sin(pa) + ly * math.cos(pa)
            out.append((ti, d["kind"], wx, wy, math.hypot(lx, ly), px, ti >= ft[0] and ti <= ft[-1]))
    return out, (ft[0], ft[-1])


def report_moving(run: Path):
    rows, (t0, t1) = moving(run)
    groups = {}
    for ti, kind, wx, wy, rng, px, mov in rows:
        key = next((k for k in groups if k[0] == kind and math.hypot(k[1] - wx, k[2] - wy) < 0.08), None)
        if key is None:
            key = (kind, wx, wy); groups[key] = []
        groups[key].append((ti, wx, wy, rng, px, mov))
    for (kind, *_), g in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        a = np.array([x[1:] for x in g])
        if len(a) < 20:
            continue
        mv = a[:, 4] > 0.5
        st = ~mv
        line = f"{kind:6s} n={len(a)} (moving {mv.sum()}, rest {st.sum()}) range {a[:, 2].min():.2f}-{a[:, 2].max():.2f} m | "
        line += f"start-frame X {np.median(a[:, 0]) * 1000:.1f} Y {np.median(a[:, 1]) * 1000:.1f} mm | std all {np.std(a[:, 0]) * 1000:.1f}/{np.std(a[:, 1]) * 1000:.1f}"
        if mv.sum() > 5 and st.sum() > 5:
            line += f" moving {np.std(a[mv, 0]) * 1000:.1f}/{np.std(a[mv, 1]) * 1000:.1f} rest {np.std(a[st, 0]) * 1000:.1f}/{np.std(a[st, 1]) * 1000:.1f}"
            k = np.polyfit(a[:, 3], a[:, 0], 1)[0]
            line += f" | X drift vs robot travel {k * 1000:+.1f} mm/m"
        print(line)


if __name__ == "__main__":
    main()
