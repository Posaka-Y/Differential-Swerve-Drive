"""Static LiDAR detection of floor balls and baskets with background subtraction.

usage (repo root):
    python -m tools.localization.lidar_objects --scene <dir> [--background <dir>]

Each dir holds lidar-raw.jsonl from the inverted URG logger (`scan`). The scene is
compared beam by beam with the median background (objects removed) so only new
returns remain. Each foreground cluster gets a geometric circle fit:
  - ball (65 mm): the scan plane cuts a circle of radius a = sqrt(h (d - h)). Near the
    ball's middle height a hardly changes with h (40 mm and 25 mm both give ~32 mm),
    so the fitted radius does not give the scan height; only the center is reported.
  - basket (295 mm top diameter): estimate the scan-plane radius from its
    angular width and fit the near envelope, rejecting returns through holes.
    The optional range scale is never inferred from ODOM on a single scan.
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
RCAP = .150  # 147.5 mm top rim with 2.5 mm fit tolerance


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
        d = np.maximum(np.hypot(dx, dy), 1e-9)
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


def _object(kind, cx, cy, radius, rms, angles, depth):
    # The static ROS consumer reads n/r, historical CLI tools read beams/R.
    count = len(depth)
    return dict(kind=kind, cx=float(cx), cy=float(cy), R=float(radius), r=float(radius),
                rms=float(rms), beams=count, n=count, support_count=count,
                bearing=float(np.median(angles)), rng=float(np.median(depth)))


def _mesh_groups(ranges, foreground):
    """Bridge narrow holes, including wall returns when no empty scan exists."""
    if np.count_nonzero(foreground) < 9:
        return
    depth = np.where(foreground, ranges, np.inf)
    pad = np.pad(depth, 6, constant_values=np.inf)
    windows = np.lib.stride_tricks.sliding_window_view(pad, 13)
    neighbours = windows.min(axis=1)
    idx = np.flatnonzero(foreground & (depth <= neighbours + .34))
    cuts = (np.diff(idx) > 6) | (abs(np.diff(depth[idx])) > .34)
    for c in np.split(idx, 1 + np.flatnonzero(cuts)):
        if len(c) >= 9:
            yield c


def _occluded(ranges, i, step, margin=.03):
    """A nearer neighbour or a continuing surface invalidates a silhouette edge."""
    idx = [j for j in (i + step, i + 2 * step) if 0 <= j < len(ranges)]
    outside = ranges[idx]
    return bool(np.any(np.isfinite(outside) & (outside < ranges[i] + margin)))


def _separate_arc(rays, ranges, group):
    """A depth jump can also expose a ball just *behind* a clean basket edge."""
    jumps = np.flatnonzero(abs(np.diff(ranges[group])) >= .05)
    if len(jumps) != 1:
        return False
    parts = np.split(group, jumps+1)
    rim, other = sorted(parts, key=len, reverse=True)
    if len(other) < 4 or len(rim) < 9:
        return False
    x = ranges[rim] * np.cos(rays[rim])
    y = ranges[rim] * np.sin(rays[rim])
    if np.hypot(x[0]-x[-1], y[0]-y[-1]) < .15:
        return False
    cx, cy, radius, rms = fit_circle(x, y)
    return .095 <= radius <= RCAP and rms < .003 and math.hypot(cx, cy) > np.median(ranges[rim])


def _edge_ball(rays, ranges, group, radius):
    """Separate a convex ball arc at either end of an otherwise joined rim.

    A touching sphere may have no depth jump at the junction. Test the outer
    3/4 diameter, then grow support inward up to the first off-circle return.
    """
    if len(group) < 14 or not .15 < abs(rays[group[-1]] - rays[group[0]]) * np.min(ranges[group]) < .45:
        return None
    for edge in (group, group[::-1]):
        d = ranges[edge]
        span = abs(rays[edge] - rays[edge[0]]) * d[0]
        n = int(np.searchsorted(span, 1.5*radius))
        if n < 5 or n >= len(group) - 8 or np.any(abs(np.diff(edge[:n])) > 1):
            continue
        near = np.argmin(d[:n])
        if not .4*radius < span[near] < 1.25*radius or d[0] - d[near] < .004:
            continue
        x, y = d * np.cos(rays[edge]), d * np.sin(rays[edge])
        cx, cy, r, rms = fit_circle(x[:n], y[:n])
        if abs(r-radius) > .007 or rms > .002 or math.hypot(cx, cy) < np.median(d[:n]):
            continue
        err = abs(np.hypot(x - cx, y - cy) - r)
        rejected = np.flatnonzero(err > max(.0005, 3*rms))
        stop = int(rejected[0]) if rejected.size else len(group)
        if stop >= n and span[stop-1] <= 2.15*radius:
            return edge[:stop]
    return None


def _merge_rim(results, fragments, group, item, rays, ranges):
    """Join split arcs from the same scan if their free centers agree."""
    for j, (idx, previous) in enumerate(fragments):
        prior = results[idx]
        if math.hypot(prior["cx"]-item["cx"], prior["cy"]-item["cy"]) > .025:
            continue
        both = np.r_[previous, group]
        d, a = ranges[both], rays[both]
        x, y, radius, rms = fit_circle(d*np.cos(a), d*np.sin(a))
        if .09 <= radius <= RCAP and rms < .012 and math.hypot(x, y) > np.median(d):
            results[idx] = dict(_object("basket", x, y, radius, rms, a, d),
                                estimator="free_arc", fallback_reason="split_rim")
            fragments[j] = (idx, both)
            return True
    fragments.append((len(results), group))
    return False


def fit_mesh_rim(angles, depth, radius_prior=BASKET_D / 2):
    """Robust near rim in laser coordinates. Return None on weak support.

    The silhouette angle constrains R / center_range, breaking the degeneracy
    between radius and radial translation of a short front arc. Give the
    uncertain physical radius little weight compared with the two edges.
    """
    width = abs(angles[-1] - angles[0])
    if not 0 < width < .95:
        return None
    closest = float(np.min(depth))
    if not .145 < width * closest < .355:
        return None
    theta = .5 * (angles[0] + angles[-1])
    beam = np.median(abs(np.diff(angles)))
    half = .5 * (width + beam)
    sine = math.sin(half)
    distance = float(np.quantile(depth, .10)) / (1. - sine)
    if not .093 < distance * sine < .17:
        return None
    # Work in local radial / transverse coordinates, both expressed in m.
    x = depth * np.cos(angles - theta)
    y = depth * np.sin(angles - theta)
    cx, cy, radius = distance, 0., distance * sine
    # Compare the center distances implied by the central front arc. A long
    # positive tail indicates penetration. In that case use the lower quantile
    # and allow one extra illuminated beam per edge for footprint broadening.
    middle = abs(y) < .8 * radius
    if middle.sum() < 4:
        return None
    implied = x[middle] + np.sqrt(radius**2 - y[middle]**2)
    low, high = np.quantile(implied, [.05, .90])
    high = min(high, low + .085)
    # Distinguish alternating depths from a smooth but noncircular arc.
    # Winsorize jumps so a single far return cannot switch the entire fit.
    roughness = np.mean(np.minimum(abs(np.diff(implied)), .020))
    spread = np.clip((roughness - .004) / .003, 0., 1.)
    sine = math.sin(half - spread * beam)
    # Solve (D - x)^2 + y^2 = (D sin(half))^2 per beam for the
    # farther center, then extrapolate the low tail to the front surface.
    k = 1. - sine**2
    disc = x[middle]**2 - k * depth[middle]**2
    implied = (x[middle] + np.sqrt(np.maximum(0., disc))) / k
    anchor = np.quantile(implied, .025) - .10 * (high - low)
    cx = (1. - spread) * distance + spread * anchor
    radius = cx * sine
    # Short IRLS solve. Inside-of-circle points have crossed the front mesh.
    # Redescending weights exclude the rear wall and the long mixed-pixel tail.
    aux = np.array([[-sine, 0., 1.], [0., 1., 0.], [0., 0., 1.], [1., 0., 0.]])
    penalty = np.array([3., 2., .08, 25. * spread**3])
    for _ in range(7):
        dx, dy = cx - x, cy - y
        d = np.maximum(np.hypot(dx, dy), 1e-9)
        residual = d - radius
        w = np.where(residual < 0., .35, 1.) / (1. + (residual / .008)**2)
        w[(dx <= 0.) | (abs(residual) > .035)] = 0.
        if np.count_nonzero(w) < 8:
            return None
        jac = np.column_stack((dx / d, dy / d, -np.ones_like(x)))
        # Angular endpoints provide a radius observation and approximate bearing.
        # Only a weak prior remains for the nominal top radius.
        mismatch = np.array([radius - cx*sine, cy, radius - radius_prior, cx - anchor])
        normal = jac.T * w
        step = np.linalg.solve(normal @ jac + (aux.T * penalty) @ aux,
                               normal @ residual + (aux.T * penalty) @ mismatch)
        cx, cy, radius = np.array([cx, cy, radius]) - step
        if np.linalg.norm(step) < 1e-6:
            break
    err = np.hypot(cx - x, cy - y) - radius
    support = (x < cx) & (err < .012) & (err > -.012 - spread * .009)
    if (not .095 <= radius <= RCAP or support.sum() < max(8, (.50 - .22 * spread) * len(x))
            or np.ptp(y[support]) < 1.3 * radius):
        return None
    # Fully resolved clean solid arcs need no angular quantization prior.
    if support.all():
        qx, qy, rad, rms = fit_circle(x, y)
        if .095 <= rad <= RCAP and (rms < .0002 or (rms < .003 and abs(rad-radius) > .008)):
            return dict(_object("basket", qx*math.cos(theta) - qy*math.sin(theta),
                                qx*math.sin(theta) + qy*math.cos(theta), rad, rms, angles, depth),
                        estimator="free_arc", fallback_reason="resolved_arc")
    # A flat wall also has a silhouette. Demand curvature on both sides.
    if (np.sum((y < -.5 * radius) & support) < 2
            or np.sum((y > .5 * radius) & support) < 2
            or np.sum((abs(y) < .45 * radius) & support) < 1):
        return None
    rms = np.sqrt(np.mean(err[support]**2))
    points = np.stack((x[support], y[support]))
    points -= points.mean(axis=1, keepdims=True)
    line_variance = np.linalg.eigvalsh(points @ points.T)[0] / points.shape[1]
    if line_variance <= rms**2:
        return None
    c, s = math.cos(theta), math.sin(theta)
    return dict(_object("basket", cx*c - cy*s, cx*s + cy*c, radius, rms, angles[support], depth[support]),
                estimator="mesh_rim", fallback_reason=None)


def detect(rays, scene, bg, margin=0.03, mount=(0.275, 0.0), *, mesh=True,
           range_bias=0., radius_prior=BASKET_D / 2, ball_radius=BALL_SECTION_R):
    """Laser-frame detections. Supply raw background and fractional range bias.

    The default leaves the LiDAR/ODOM scale discrepancy uncorrected. Set
    mesh=False to reproduce the original static circle fits for comparison.
    """
    if (not math.isfinite(range_bias) or range_bias <= -1
            or not math.isfinite(radius_prior) or radius_prior <= 0):
        raise ValueError("Invalid range scale or basket radius")
    if not math.isfinite(ball_radius) or ball_radius <= 0:
        raise ValueError("Invalid ball section")
    rays = np.asarray(rays)
    bg = np.asarray(bg) / (1. + range_bias)
    results = []
    for raw in scene:
        ranges = np.asarray(raw) / (1. + range_bias)
        fg = (np.isfinite(rays) & np.isfinite(ranges) & (ranges > MIN_RANGE)
              & (~np.isfinite(bg) | (ranges < bg - margin)))
        first = len(results)
        occluded = np.zeros_like(fg)
        if mesh:
            for group in _mesh_groups(ranges, fg):
                if (_occluded(ranges, group[0], -1) or _occluded(ranges, group[-1], 1)
                        or _separate_arc(rays, ranges, group)):
                    # Keep the complete original cluster for the free arc fit.
                    occluded[group] = True
                    continue
                ball = _edge_ball(rays, ranges, group, ball_radius)
                if ball is not None:
                    a, d = rays[ball], ranges[ball]
                    k = np.argmin(d)
                    cx, cy, rms = fit_center_fixed(d*np.cos(a), d*np.sin(a), ball_radius,
                                                    (d[k]+ball_radius)*math.cos(a[k]),
                                                    (d[k]+ball_radius)*math.sin(a[k]))
                    results.append(_object("ball", cx, cy, ball_radius, rms, a, d))
                    occluded[group] = True
                    fg[ball] = False
                    continue
                item = fit_mesh_rim(rays[group], ranges[group], radius_prior)
                if item is not None:
                    results.append(item)
                    fg[group] = False
        fragments = []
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
            partial_ball = (occluded[c].any() and .012 <= chord < .03
                            and abs(R - ball_radius) < .004 and rms < .001)
            if (0.03 <= chord <= 0.075 and R < 0.09) or partial_ball:
                # On a partial arc the median ray no longer points at the center.
                if not partial_ball:
                    d0 = float(np.median(ranges[c])) + ball_radius
                    b0 = float(np.median(rays[c]))
                    cx, cy = d0 * math.cos(b0), d0 * math.sin(b0)
                cx, cy, rms = fit_center_fixed(x, y, ball_radius, cx, cy)
                R, kind = ball_radius, "ball"
            else:
                plausible = not mesh or (len(c) >= 9 and chord >= .1 and rms < .012)
                kind = "basket" if plausible and 0.09 <= R <= (RCAP if mesh else .19) else "other"
            item = _object(kind, cx, cy, R, rms, rays[c], ranges[c])
            if kind == "basket":
                if mesh and _merge_rim(results, fragments, c, item, rays, ranges):
                    continue
                item.update(estimator="free_arc", fallback_reason=(
                    "occluded" if occluded[c].any() else "weak_rim" if mesh else None))
            results.append(item)
        finite = rays[np.isfinite(rays)]
        results[first:] = sorted(results[first:], key=lambda item: item["bearing"],
                                 reverse=bool(len(finite) > 1 and finite[-1] < finite[0]))
    return results


def detect_moving(ranges, angle_min, angle_increment, time_increment, vx_mps, vy_mps,
                  omega_rad_s, *, background=None, range_bias=0., scan_height_m=.0398, **options):
    """Native inverted scan to first-beam base_link. Bias precedes SE(2) deskew."""
    from tools.localization.lidar_deskew import XYZ, deskew_scan_to_base

    if not 0 < scan_height_m < BALL_D or not math.isfinite(range_bias) or range_bias <= -1:
        raise ValueError("Invalid scan height or range scale")
    r = np.asarray(ranges, dtype=float) / (1. + range_bias)
    keep = r > MIN_RANGE
    if background is not None:
        bg = np.asarray(background) / (1. + range_bias)
        keep &= ~np.isfinite(bg) | (r < bg - .03)
    x, y, _ = deskew_scan_to_base(np.where(keep, r, np.nan), angle_min, angle_increment,
                                  time_increment, vx_mps, vy_mps, omega_rad_s)
    x, y = x - XYZ[0], y - XYZ[1]
    rays, depth = np.arctan2(y, x), np.hypot(x, y)
    found = detect(rays, [depth], np.full_like(r, np.nan),
                   ball_radius=math.sqrt(scan_height_m * (BALL_D - scan_height_m)), **options)
    for item in found:
        item["cx"] += XYZ[0]
        item["cy"] += XYZ[1]
    return found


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
    ap.add_argument("--range-bias", type=float, default=0., help="fractional, e.g. 0.02")
    ap.add_argument("--margin-m", type=float, default=0.03)
    args = ap.parse_args()
    if args.moving:
        report_moving(args.moving, args.range_bias)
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
    found = summarize(detect(rays, scene, bg, args.margin_m, mount, range_bias=args.range_bias), len(scene), mount)
    print(json.dumps({"scans": len(scene), "objects": found}, indent=1))



def moving(run: Path, mount=None, **options):
    """Per-scan detections of a drive run, mapped into the start robot frame with ODOM.

    run holds lidar-raw.jsonl and rc.jsonl (canable_rc trajectory_fb local pose).
    Static objects should keep one position; scatter and drift show the error.
    """
    mount = mount or ofm.MOUNT
    with (run / "rc.jsonl").open() as stream:
        recs = [json.loads(line) for line in stream if line.strip()]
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
        for d in detect(rays, ranges[None, :], bg, mount=mount, **options):
            if d["kind"] not in ("ball", "basket"):
                continue
            lx, ly = d["cx"] + mount[0], d["cy"] + mount[1]
            wx = px + lx * math.cos(pa) - ly * math.sin(pa)
            wy = py + lx * math.sin(pa) + ly * math.cos(pa)
            out.append((ti, d["kind"], wx, wy, math.hypot(lx, ly), px, ti >= ft[0] and ti <= ft[-1]))
    return out, (ft[0], ft[-1])


def report_moving(run: Path, range_bias=0.):
    rows, (t0, t1) = moving(run, range_bias=range_bias)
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
