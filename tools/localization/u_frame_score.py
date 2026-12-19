"""Score U-frame (コの字) runs at every static stop, and keep a campaign ledger.

Generalizes the 2026-12-07 three-face closure scorer
(.local/sim-real-lab/u-frame-20261207/inward-roundtrip/score.py):

* Every rest step of the plan is scored, not only the return.  The far stop
  usually sees only the back face, which still gives X and yaw.  Out-and-back
  closure cancels symmetric errors (effective wheel diameter, IMU scale), the
  far stop does not.
* Lines are associated by the F405 prior (gate only); the pose itself comes
  from the LiDAR lines.  Unobservable axes are reported as null instead of
  being forced (one face = 1 translation axis + yaw).
* Optional session reference: score every run against one fixed departure
  scan, so start-placement drift and run order are visible.
* `score --ledger` appends one row per run with condition labels (pose_fb
  mode, plan SHA, run order); `report` groups rows by condition.

Usage:
  python -m tools.localization.u_frame_score score RUN_DIR [--reference RUN_DIR]
        [--ledger campaign.jsonl --condition NAME --pose-fb off|shadow|on]
  python -m tools.localization.u_frame_score report campaign.jsonl [--plot out.png]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import warnings

import numpy as np

warnings.filterwarnings("ignore", "All-NaN slice", RuntimeWarning)
MOUNT = dict(translation_xy_m=[0.275, 0.0])     # CAD LiDAR horizontal offset (2026-12-07 runs)
STATIC_AFTER_S = .65                            # skip settling after the rest starts
STATIC_UNTIL_S = 2.55
RANGE_M = (.12, 3.0)
REFERENCE_RANGE_M = .75                          # reference = the three U faces around the departure
BEARING_DEG = 100.0
MIN_LINE_M = .20
GATE_ANGLE_DEG = 4.0
GATE_DISTANCE_M = .10
MAX_RESIDUAL_M = .025
MAX_YAW_SPREAD_DEG = 3.0
OVERLAP_MARGIN_M = .05                           # shared length needed along the face
PARALLEL_DEG = 25.0
MIN_FACES_XY = 3                                 # a 2D fix needs back + both sides (redundant)                              # normals closer than this give only one axis


@dataclass(frozen=True)
class Face:
    normal: np.ndarray   # unit, pointing away from the body origin
    distance: float      # normal . p for points p on the line [m]
    length: float
    center: np.ndarray = None   # body-frame midpoint, for segment overlap


def extract_faces(points, min_length=MIN_LINE_M):
    from tools.localization.timber_lines import TimberLineMatcher
    faces = []
    for line in TimberLineMatcher(())._extract(points):
        if line.length < min_length:
            continue
        normal = np.array([-line.direction[1], line.direction[0]])
        if normal @ line.center < 0:
            normal = -normal
        faces.append(Face(normal, float(normal @ line.center), float(line.length), np.asarray(line.center, float)))
    return faces


def rot(yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[c, -s], [s, c]])


def predict(face, pose):
    """Reference face seen from a body at pose (x, y, yaw) in the reference frame."""
    normal = rot(-pose[2]) @ face.normal
    distance = face.distance - face.normal @ np.asarray(pose[:2])
    if distance < 0:
        normal, distance = -normal, -distance
    return normal, distance


def associate(reference, measured, prior):
    pairs = []
    for ref in reference:
        n_pred, d_pred = predict(ref, prior)
        best = None
        for face in measured:
            angle = math.degrees(math.acos(max(-1.0, min(1.0, float(n_pred @ face.normal)))))
            shift = abs(face.distance - d_pred)
            if angle <= GATE_ANGLE_DEG and shift <= GATE_DISTANCE_M and overlaps(ref, face, prior) \
                    and (best is None or shift < best[1]):
                best = (face, shift)
        if best is not None:
            pairs.append((ref, best[0]))
    return pairs


def overlaps(ref, face, prior, margin=OVERLAP_MARGIN_M):
    """The measured segment must cover the same part of the face as the reference segment."""
    if ref.center is None or face.center is None:
        return True
    center = rot(prior[2]) @ face.center + np.asarray(prior[:2])
    direction = np.array([-ref.normal[1], ref.normal[0]])
    return abs(direction @ (center - ref.center)) <= (ref.length + face.length) / 2 - margin


def solve(pairs):
    """Pose of the measured body in the reference frame; unobservable axes are NaN."""
    if not pairs:
        return None
    turns = np.array([math.atan2(r.normal[1], r.normal[0]) - math.atan2(m.normal[1], m.normal[0])
                      for r, m in pairs])
    turns = (turns + math.pi) % (2 * math.pi) - math.pi
    weights = np.square([min(r.length, m.length) for r, m in pairs])
    yaw = float(np.average(turns, weights=weights))
    if np.max(np.abs(turns - yaw)) > math.radians(MAX_YAW_SPREAD_DEG):
        return None
    normals = np.array([r.normal for r, _ in pairs])
    rhs = np.array([r.distance - m.distance for r, m in pairs])
    angles = np.degrees(np.arctan2(normals[:, 1], normals[:, 0]))
    spread = max(abs(((a - b + 90) % 180) - 90) for a in angles for b in angles)
    if spread >= PARALLEL_DEG and len(pairs) < MIN_FACES_XY:
        # Too few faces to cross-check a 2D fix: keep the strongest face's direction only.
        main = normals[int(np.argmax(weights))]
        keep = np.abs(normals @ main) > math.cos(math.radians(PARALLEL_DEG))
        normals, rhs, weights = normals[keep], rhs[keep], weights[keep]
        spread = 0.0
    if spread >= PARALLEL_DEG:
        xy = np.linalg.lstsq(normals, rhs, rcond=None)[0]
        if np.max(np.abs(normals @ xy - rhs)) > MAX_RESIDUAL_M:
            return None
        return np.array([xy[0], xy[1], yaw])
    # One direction only: the component along the mean normal; report it on the
    # body axis it mostly measures, the other axis stays unknown.
    mean = np.average(normals, axis=0, weights=weights)
    mean /= np.linalg.norm(mean)
    along = float(np.average(rhs * (normals @ mean), weights=weights))
    if np.max(np.abs(normals @ (mean * along) - rhs)) > MAX_RESIDUAL_M:
        return None
    pose = np.array([np.nan, np.nan, yaw])
    axis = 0 if abs(mean[0]) >= abs(mean[1]) else 1
    pose[axis] = along / mean[axis]
    return pose


# --------------------------------------------------------------------------- run loading

def load_run(folder: Path, deskew="off"):
    from tools.localization import scan_map as sm
    steps, kinds = {}, {}
    with (folder / "manual.jsonl").open() as stream:
        for line in stream:
            record = json.loads(line)
            if record.get("event") == "float_step":
                steps[record["index"]] = record["t"]
                kinds[record["index"]] = record["kind"]
    with (folder / "lidar.jsonl").open() as stream:
        header = json.loads(next(stream))
        if header.get("ranges_frame") != "level_laser" or not header.get("mount_inverted") \
                or header.get("mount_yaw_deg") != 0:
            raise ValueError(f"{folder}: unexpected LiDAR mount header")
        frames = sm.scan_frames(stream, header["n_ranges"], -np.inf, np.inf)
    model = sm.scan_model(header, MOUNT, SimpleNamespace(deskew=deskew, scan_duration_s=.01875,
                                                       time_offset_s=0.0))
    _, absolute = sm.read_odometry_free(folder / "manual.jsonl")
    odom, start, end = sm.rebase_free({"auto_origin": steps[0]}, absolute, frames)
    run = sm.FreeRun(folder.name, {"auto_origin": steps[0]}, odom, frames, model, start, end)
    return run, steps, kinds


def points(run, ranges, max_range=RANGE_M[1]):
    pts = run.model.coordinates(0, ranges, None)
    keep = (ranges > RANGE_M[0]) & (ranges < max_range) & (np.abs(run.model.bearing) <= math.radians(BEARING_DEG))
    pts[~keep] = np.nan
    return pts


def static_windows(steps, kinds, run, planned_steps=()):
    ordered = sorted(steps)
    out = []
    for position, index in enumerate(ordered):
        if kinds[index] != "rest":
            continue
        t0 = steps[index]
        t1 = steps[ordered[position + 1]] if position + 1 < len(ordered) else math.inf
        if index < len(planned_steps) and planned_steps[index]["kind"] == "rest":
            t1 = min(t1, t0 + planned_steps[index]["seconds"])
        frames = [(t, r) for t, r in run.frames
                  if t0 + STATIC_AFTER_S <= t <= min(t0 + STATIC_UNTIL_S, t1 - .1)]
        if frames:
            out.append((index, frames))
    return out


def score_run(folder: Path, reference_folder: Path | None = None):
    from tools.localization import scan_map as sm
    run, steps, kinds = load_run(folder)
    plan_path = folder / "plan.json"
    planned_steps = json.loads(plan_path.read_text())["steps"] if plan_path.exists() else ()
    windows = static_windows(steps, kinds, run, planned_steps)
    if not windows or windows[0][0] != 0:
        raise ValueError(f"{folder}: no departure rest window")
    if reference_folder is None:
        ref_run, ref_frames = run, windows[0][1]
    else:
        ref_run, ref_steps, ref_kinds = load_run(reference_folder)
        ref_plan = reference_folder / "plan.json"
        ref_planned_steps = json.loads(ref_plan.read_text())["steps"] if ref_plan.exists() else ()
        ref_frames = static_windows(ref_steps, ref_kinds, ref_run, ref_planned_steps)[0][1]
    reference = extract_faces(points(ref_run, np.median([r for _, r in ref_frames], axis=0), REFERENCE_RANGE_M))
    if not reference:
        raise ValueError("reference scan has no faces")
    origin_f405 = np.median([run.odom.at(t) for t, _ in windows[0][1]], axis=0)
    start_fix = None
    if reference_folder is not None:
        start_fix = _median_fix(run, windows[0][1], reference, np.zeros(3))
    stops = []
    for index, frames in windows:
        f405 = np.median([run.odom.at(t) for t, _ in frames], axis=0)
        f405_rel = sm.relative(origin_f405, f405)
        f405_rel[2] = sm.wrap(f405_rel[2])
        # Session reference: the run's own start is unknown relative to it, so
        # the prior is the departure LiDAR fix composed with F405 motion.
        prior = f405_rel
        poses, used = [], 0
        if reference_folder is not None:
            if start_fix is None or np.isnan(start_fix).any():
                raise ValueError(f"{folder}: departure does not match the session reference")
            prior = sm.compose(start_fix, f405_rel)
        for _, ranges in frames:
            pairs = associate(reference, extract_faces(points(run, ranges)), prior)
            pose = solve(pairs)
            used += 1
            if pose is not None:
                poses.append(pose)
        row = dict(step=index, scans=used, matched=len(poses),
                   f405_mm_deg=_units(f405_rel))
        if poses:
            poses = np.array(poses)
            lidar = np.nanmedian(poses, axis=0)
            row["observable"] = [bool(np.isfinite(poses[:, k]).mean() > .5) for k in range(3)]
            if start_fix is not None:
                row["lidar_in_reference_mm_deg"] = _units(lidar)
                lidar = own_start(start_fix, lidar)
            row["lidar_mm_deg"] = _units(lidar)
            row["lidar_p5_p95"] = [_units(np.nanpercentile(poses, q, axis=0)) for q in (5, 95)]
            diff = _units(np.array(lidar) - f405_rel)
            diff[2] = round(float(np.rad2deg(sm.wrap(np.deg2rad(diff[2])))), 3)
            row["lidar_minus_f405"] = diff
        stops.append(row)
    result = dict(run=str(folder), reference=str(reference_folder or folder),
                  plan_sha256=_sha(folder / "plan.json"), stops=stops)
    if start_fix is not None:
        result["start_in_reference_mm_deg"] = _units(start_fix)
    final = stops[-1]
    if "lidar_mm_deg" in final and final["step"] != 0:
        x, y, yaw = final["lidar_mm_deg"]
        result["closure_xy_mm"] = None if math.isnan(x) or math.isnan(y) else round(math.hypot(x, y), 2)
        result["closure_yaw_deg"] = yaw
    far = max((s for s in stops if "lidar_mm_deg" in s and s["observable"][0] and abs(s["f405_mm_deg"][2]) < 10),
              key=lambda s: abs(s["f405_mm_deg"][0]), default=None)
    if far is not None and abs(far["f405_mm_deg"][0]) > 300:
        result["far_stop"] = dict(step=far["step"], lidar_x_mm=far["lidar_mm_deg"][0],
                                  f405_x_mm=far["f405_mm_deg"][0],
                                  scale=round(far["lidar_mm_deg"][0] / far["f405_mm_deg"][0], 5),
                                  yaw_lidar_minus_f405_deg=far["lidar_minus_f405"][2])
    return result


def own_start(start_fix, pose):
    """Session-frame pose -> pose relative to this run's own departure.

    With an unobservable axis the rotation would spread NaN; the small-yaw
    difference is used instead (error ~ yaw x offset, < 0.2 mm here)."""
    from tools.localization import scan_map as sm
    if np.isnan(pose).any():
        out = np.asarray(pose, float) - start_fix
    else:
        out = sm.relative(start_fix, np.asarray(pose, float))
    out[2] = sm.wrap(out[2])
    return out


def _median_fix(run, frames, reference, prior):
    poses = [p for _, r in frames if (p := solve(associate(reference, extract_faces(points(run, r)), prior))) is not None]
    return np.nanmedian(poses, axis=0) if poses else None


def _units(pose):
    return [round(float(v), 3) for v in np.asarray(pose, float) * [1000, 1000, 180 / math.pi]]


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.exists() else None


# --------------------------------------------------------------------------- campaign report

def report(rows):
    """Group ledger rows by condition: n, mean, sample SD, 95% CI half width (t)."""
    t95 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26}
    groups = {}
    for row in rows:
        groups.setdefault(row["condition"], []).append(row)
    out = {}
    for condition, members in groups.items():
        stats = {}
        for key in ("closure_xy_mm", "closure_yaw_deg", "far_scale", "far_yaw_diff_deg"):
            values = np.array([m[key] for m in members if m.get(key) is not None], float)
            if not len(values):
                continue
            sd = float(values.std(ddof=1)) if len(values) > 1 else math.nan
            half = t95.get(len(values) - 1, 1.96) * sd / math.sqrt(len(values)) if len(values) > 1 else math.nan
            stats[key] = dict(n=len(values), mean=round(float(values.mean()), 4),
                              sd=round(sd, 4), ci95=round(half, 4))
        out[condition] = dict(runs=[m["order"] for m in members], **stats)
    return out


def ledger_row(result, condition, pose_fb, order):
    far = result.get("far_stop") or {}
    return dict(order=order, run=result["run"], condition=condition, pose_fb=pose_fb,
                plan_sha256=result["plan_sha256"], reference=result["reference"],
                closure_xy_mm=result.get("closure_xy_mm"), closure_yaw_deg=result.get("closure_yaw_deg"),
                far_scale=far.get("scale"), far_yaw_diff_deg=far.get("yaw_lidar_minus_f405_deg"))


def plot(rows, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "Noto Sans CJK JP", "font.size": 10, "axes.unicode_minus": False})
    conditions = sorted({r["condition"] for r in rows})
    palette = ("#176b87", "#ba522c", "#5b8c3a", "#7a4fa0", "#b08a1e", "#c44569", "#2c786c", "#6c5ce7")
    colors = {c: palette[i % len(palette)] for i, c in enumerate(conditions)}
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), layout="constrained")
    for ax, key, label in zip(axes, ("closure_xy_mm", "closure_yaw_deg", "far_scale"),
                              ("帰着XY距離 [mm]", "帰着方位 [°]", "遠点 LiDAR/F405 距離比")):
        for c in conditions:
            pts = [(r["order"], r[key]) for r in rows if r["condition"] == c and r.get(key) is not None]
            if pts:
                ax.plot(*zip(*pts), "o", color=colors[c], label=c)
        ax.set(xlabel="実施順", title=label)
        ax.grid(alpha=.25)
    axes[0].legend(fontsize=8)
    fig.savefig(path, dpi=150)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("score")
    s.add_argument("run", type=Path)
    s.add_argument("--reference", type=Path, help="session reference run (its departure scan)")
    s.add_argument("--ledger", type=Path)
    s.add_argument("--condition")
    s.add_argument("--pose-fb", choices=("off", "shadow", "on"), default="off")
    r = sub.add_parser("report")
    r.add_argument("ledger", type=Path)
    r.add_argument("--plot", type=Path)
    a = parser.parse_args(argv)
    if a.command == "score":
        result = score_run(a.run, a.reference)
        (a.run / "u_frame_score.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
        if a.ledger:
            if not a.condition:
                parser.error("--ledger needs --condition")
            rows = [json.loads(x) for x in a.ledger.read_text().splitlines()] if a.ledger.exists() else []
            if any(row["run"] == result["run"] for row in rows):
                parser.error(f"{a.run} is already in the ledger")
            row = ledger_row(result, a.condition, a.pose_fb, len(rows) + 1)
            with a.ledger.open("a") as f:
                f.write(json.dumps(row) + "\n")
    else:
        rows = [json.loads(x) for x in a.ledger.read_text().splitlines() if x.strip()]
        print(json.dumps(report(rows), indent=2, ensure_ascii=False))
        if a.plot:
            plot(rows, a.plot)


if __name__ == "__main__":
    main()
