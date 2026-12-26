"""Bound what an entrance observer can see during the first blue T2 retreat.

Geometry only. No inference of contact, lift or permission to enter a trench.
The rival uses the same CAD in its nominal wheel pose. The front is replaced
by an opaque scan-plane circle to isolate the effect of its shadow.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from pxr import Usd, UsdGeom, UsdPhysics
from scipy.spatial import ConvexHull

from .geometry import LANES, STOWED, trapezoid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isaac_sim"))
from arm_collision import visual_triangles
from camera_four_ball import lens_pose
from drive import LOWERED_LIDAR_ASSET
from fast_four_ball import BASE_Z, Robot
from perception.ak_camera import H_TOP_MM, SIZE, world_slopes
from upper_motion import LINKS, link_paths

G = LANES[1]
STEP = 0.25
ANGLES = np.arange(-180.0, 180.0, STEP)
OFFSETS = (0, 90, 120, 135, 180)
# Effective radius estimated near the floor from the static Dec 18 dataset.
RANGES = (0.1175, 0.1244, 0.1475)


def section(height):
    stage = Usd.Stage.Open(str(LOWERED_LIDAR_ASSET))
    cache = UsdGeom.XformCache()
    paths = link_paths(stage.GetDefaultPrim().GetPath())
    inv = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(paths["base_link"])).GetInverse()
    segments = []
    for prim in stage.Traverse():
        if not prim.HasAPI(UsdPhysics.RigidBodyAPI) or prim.GetName() == "base_link":
            continue
        if any(paths[k] == prim.GetPath() for k in LINKS[1:]):
            continue
        vertices, faces = visual_triangles(prim, cache)
        m = np.asarray(cache.GetLocalToWorldTransform(prim) * inv)
        v = vertices @ m[:3, :3] + m[3, :3]
        z = v[:, 2] + BASE_Z - height
        fz = z[faces]
        f = faces[(fz.min(1) <= 0) & (fz.max(1) > 0)]
        if not len(f):
            continue
        corners = v[f]
        h = z[f]
        ends = np.empty((len(f), 2, 2))
        slot = np.zeros(len(f), int)
        for i in range(3):
            j = (i + 1) % 3
            mask = (h[:, i] <= 0) != (h[:, j] <= 0)
            t = h[mask, i] / (h[mask, i] - h[mask, j])
            ends[mask, slot[mask]] = (
                corners[mask, i, :2] * (1 - t[:, None]) + corners[mask, j, :2] * t[:, None]
            )
            slot[mask] += 1
        if not (slot == 2).all():
            raise ValueError("invalid slice")
        segments.append(ends)
    edges = np.concatenate(segments)
    return edges[np.linalg.norm(edges[:, 1, :] - edges[:, 0, :], axis=1) > 1e-8]


def wrap(degrees):
    return (degrees + 180) % 360 - 180


def body_rays(pts, origin):
    """Angular union of CAD slice segments, allowing gaps and wrapping at ±180°."""
    d = pts - origin
    angles = np.degrees(np.arctan2(d[..., 1], d[..., 0]))
    a = angles[:, 0]
    b = a + wrap(angles[:, 1] - a)
    lo = np.ceil((np.minimum(a, b) + 180.0) / STEP - 1e-9).astype(int)
    hi = np.floor((np.maximum(a, b) + 180.0) / STEP + 1e-9).astype(int)
    keep = hi >= lo
    n = len(ANGLES)
    hits = np.zeros(n, bool)
    for offset in (-n, 0, n):
        left = np.clip(lo[keep] + offset, 0, n)
        right = np.clip(hi[keep] + offset + 1, 0, n)
        hits |= np.cumsum(np.bincount(left, minlength=n + 1) - np.bincount(right, minlength=n + 1))[:-1] > 0
    return hits


def exit_path(trace):
    poses = []
    with trace.open() as stream:
        for line in stream:
            row = json.loads(line)
            if row.get("phase") == "exit":
                poses.append(row)
            elif poses:
                break
    if not poses or abs(poses[0]["pose"][1] - G["y"]) > 0.01:
        raise ValueError("expected first T2 exit from the short blue run")
    return poses


def arm_example(robot):
    # Move only the upper assembly. Its lowest vertex stays above the beam.
    checks = {}
    for name, q in zip(("stowed", "extended"), G["arm_routes"]["pregrasp"]):
        transforms = robot.body.world(np.array(q))
        verts = np.vstack(
            [h @ transforms[k][:3, :3].T + transforms[k][:3, 3] for k, h in robot.hulls.items()]
        )
        points = robot.outline(np.array(q)[:3], False)
        # Blue heading is +90° CAD: field X equals base X minus CAD Y.
        gap = 5.438 - G["head"][1] - points[:, 1].max()
        checks[name] = {
            "edge_mm": round(float(1000 * gap), 3),
            "upper_low_mm": round(float(1000 * (verts[:, 2].min() + BASE_Z)), 3),
        }
    return checks


def optics(robot):
    u, v = map(np.arange, SIZE)
    border = np.vstack(
        [np.column_stack([u, u * 0 + y]) for y in (0, len(v) - 1)]
        + [np.column_stack([v * 0 + x, v]) for x in (0, len(u) - 1)]
    )
    s = world_slopes(border)
    lens_h = H_TOP_MM / 1000
    q = G["arm_routes"]["pregrasp"][0][:3]
    o, _ = lens_pose(robot, [0.0, 0.0, -math.pi / 2, *q])
    rim_plane = (lens_h - 0.35) * s
    return {
        "lens_top_m": lens_h,
        "rim_width_height_m": np.ptp(rim_plane, axis=0).round(5).tolist(),
        "lens_to_home_center_m": round(float(np.linalg.norm(o[:2] - [0.7, 0.0])), 5),
        "max_distance_from_optical_ground_point_m": round(float(np.linalg.norm(rim_plane, axis=1).max()), 5),
    }


def evaluate(trace, library):
    config = Path(__file__).resolve().parents[2] / "config/robot_constants.json"
    mount = json.loads(config.read_text())["odometry"]["lidar_link"]["xyz_m"]
    height = BASE_Z + mount[2]
    segments = section(height)
    pts = segments.reshape(-1, 2)
    hull = pts[ConvexHull(pts).vertices]
    x0, y0, yaw = G["stage"]
    gate = np.array([x0, y0])
    rows = exit_path(trace)
    records = []
    for row in rows:
        x, y, h = row["pose"][:3]
        c, s = math.cos(h), math.sin(h)
        vertices = segments @ np.array([[c, s], [-s, c]]) + [x, y]
        low = vertices.min(axis=(0, 1))
        high = vertices.max(axis=(0, 1))
        front = np.array(row["fronts"][1][:2])
        if not (low[1] > G["min_y"] and high[1] < G["max_y"] and low[0] > front[0] + max(RANGES)):
            raise ValueError("invalid shadow or timber assumption")
        # The entire line segment is between the rails, and the basket is
        # closer than every point of the target. No range ordering is needed.
        counts = {}
        for turn in OFFSETS:
            angle = yaw - 90 + turn
            a = math.radians(angle)
            origin = gate + mount[0] * np.array([math.cos(a), math.sin(a)])
            delta = front - origin
            view = np.abs(wrap(ANGLES - angle)) <= 90
            silhouette = body_rays(vertices, origin) & view
            offset = wrap(ANGLES - math.degrees(math.atan2(delta[1], delta[0])))
            counts[turn] = [
                int(
                    (silhouette & (np.abs(offset) > math.degrees(math.asin(r / np.linalg.norm(delta))))).sum()
                )
                for r in RANGES
            ]
        records.append(
            {
                "time": row["t_s"],
                "pose": [x, y, h],
                "inside_slice": bool(low[0] <= G["head"][1]),
                "near_edge": float(low[0]),
                "rays": counts,
            }
        )
    stats = []
    inside = [e for e in records if e["inside_slice"]]
    for turn in OFFSETS:
        for k, r in enumerate(RANGES):
            rays = [e["rays"][turn][k] for e in records]
            blind = [e for e in inside if not e["rays"][turn][k]]
            stats.append(
                {
                    "turn_deg": turn,
                    "radius_m": r,
                    "visible": sum(v > 0 for v in rays),
                    "min_rays": min(rays),
                    "max_rays": max(rays),
                    "hidden_inside": len(blind),
                    "first_last_hidden_s": [blind[0]["time"], blind[-1]["time"]] if blind else [],
                    "one_way_turn_s": round(trapezoid(math.radians(turn), 1.5, 3.0), 3),
                }
            )
    robot = Robot(library.resolve())
    return {
        "trench": 2,
        "scan_height_m": height,
        "step_deg": STEP,
        "field_of_view_deg": [-90, 90],
        "observer": G["stage"],
        "radii_m": RANGES,
        "summary": stats,
        "samples": len(rows),
        "inside_samples": len(inside),
        "arm": arm_example(robot),
        "camera": optics(robot),
        "entry_body_margin_m": G["mouth"] - x0 - max(math.hypot(*point) for point in STOWED),
        "slice_hull": hull.round(5).tolist(),
        "rows": records,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    result = evaluate(args.trace, args.library)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    if args.html:
        template = Path(__file__).with_suffix(".html").read_text()
        data = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        args.html.write_text(template.replace("/*DATA*/null", data))
    print(result["arm"], result["camera"])
    for d in result["summary"]:
        if d["radius_m"] == 0.1244:
            print(d)
