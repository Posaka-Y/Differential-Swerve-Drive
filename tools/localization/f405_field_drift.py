"""Replay recorded F405 pose against stationary, independently fitted walls.

Works offline. Fixed 2026-12 field campaigns only, no map shared across runs.
Coordinates in mm, radians and monotonic seconds unless named otherwise.
"""

import argparse
import hashlib
import itertools
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.localization import scan_map as sm
from tools.localization.timber_lines import TimberLineMatcher

LASER_X = 275.0
MM_PER_COUNT = 58 * math.pi / 8192
FRONT = 0
RIGHT = -90
LEFT = 90
PRIMARY = 9  # repeat the ±9° front-wall check of Dec 7
TRAIN = {"inward-roundtrip", "inward-roundtrip-r2", "inward-roundtrip-r3"}


def wrap(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi


def unit(angle):
    return np.stack((np.cos(angle), np.sin(angle)), axis=-1)


@dataclass(frozen=True)
class Plane:
    normal: float
    distance: float
    scans: int
    split_mm: float
    points: np.ndarray | None = None


def fit_plane(angles, ranges, bearing=FRONT, half_angle=PRIMARY):
    """Fit one line per scan, independently of F405. Discard weak sectors.

    Ranges are in metres. Project a level scan into base coordinates first.
    Fit normal distance as a function of tangential position. Frames of a
    single stop are not independent trials. A split-window check rejects
    changes during the stop, but cannot detect a different parallel wall.
    """
    sector = np.abs(angles - math.radians(bearing)) <= math.radians(half_angle) + 1e-7
    if sector.sum() < 20 or len(ranges) < 12:
        return None
    r = ranges[:, sector] * 1000.0
    n = unit(math.radians(bearing))
    c, s = unit(angles[sector]).T
    x = r * c + LASER_X
    y = r * s
    a, b = x * n[0] + y * n[1], y * n[0] - x * n[1]
    valid = (r > 120) & (r < 2500) & np.isfinite(r)
    count = valid.sum(1)
    a = np.where(valid, a, 0)
    b = np.where(valid, b, 0)
    mean_a = a.sum(1) / count.clip(1)
    mean_b = b.sum(1) / count.clip(1)
    db = (b - mean_b[:, None]) * valid
    norm = (db**2).sum(1)
    slope = (db * a).sum(1) / norm.clip(1)
    intercept = mean_a - slope * mean_b
    err = (a - intercept[:, None] - b * slope[:, None]) * valid
    rms = np.sqrt((err**2).sum(1) / count.clip(1))
    ok = (count >= half_angle * 5) & (norm > 1) & (np.abs(slope) < 0.15) & (rms < 12) & (intercept > 0)
    split = len(r) // 2
    if ok.sum() < max(10, 0.6 * len(r)) or min(ok[:split].sum(), ok[split:].sum()) < 4:
        return None
    distance = intercept / np.hypot(1, slope)
    diff = abs(np.median(distance[:split][ok[:split]]) - np.median(distance[split:][ok[split:]]))
    if diff > 5:
        return None
    keep = valid & ok[:, None]
    points = np.column_stack((x[keep], y[keep]))
    return Plane(
        float(math.radians(bearing) - np.arctan(np.median(slope[ok]))),
        float(np.median(distance[ok])),
        int(ok.sum()),
        float(diff),
        points,
    )


def wall_change(start, end, delta):
    """Residual along the one observable translation axis. No along-wall truth."""
    expected = unit(start.normal) @ delta[:2]
    observed = start.distance - end.distance
    turn = wrap(start.normal - end.normal)
    return {
        "projected_mm": float(expected),
        "wall_mm": observed,
        "error_mm": float(expected - observed),
        "yaw_error_deg": math.degrees(wrap(delta[2] - turn)),
        "split_mm": max(start.split_mm, end.split_mm),
    }


def unrotate(xy, angle):
    c, s = np.cos(angle), np.sin(angle)
    x, y = xy.T
    return np.stack((c * x + s * y, -s * x + c * y), axis=-1)


def displacement(poses):
    """End minus start, plus the part due to longitudinal body motion.

    A constant scale on local X changes the vector by (scale-1)*longitudinal.
    Never scale global X, lateral translation, rotation or LiDAR distances.
    """
    xy = poses[:, :2] - poses[0, :2]
    angles = poses[:, 2] - poses[0, 2]
    increments = np.diff(xy, axis=0)
    mid = (angles[1:] + angles[:-1]) * 0.5
    direction = unit(mid)
    axial = (unrotate(increments, poses[0, 2]) * direction).sum(1)
    delta = np.r_[unrotate(xy[-1], poses[0, 2]), angles[-1]]
    return delta, axial @ direction


def replay_counts(counts, yaw):
    """J4/J5/J6 from 0x344 with the recorded yaw, not a raw IMU replay."""
    d = np.diff(np.asarray(counts, dtype=np.int64), axis=0)
    d = (d + 2**31) % 2**32 - 2**31
    j4, j5, j6 = (d * MM_PER_COUNT).T
    angle = np.diff(yaw)
    mid = (yaw[1:] + yaw[:-1]) * 0.5 - yaw[0]
    dx, dy = (j6 - j5) * 0.5, -j4 - 200 * angle
    local = np.column_stack((dx, dy)) * np.sinc(angle[:, None] / (2 * math.pi))
    return unrotate(local, -mid).sum(0)


def coverage(stamps, poses):
    """On-board time only. A missing stream is explicit, never a zero error."""
    start, end = poses[0, 1], poses[-1, 1]
    times = stamps[(stamps >= start) & (stamps <= end)]
    if not len(times):
        return {"samples": 0, "max_gap_ms": None}
    return {"samples": len(times), "max_gap_ms": float(np.diff(np.r_[start, times, end]).max() / 1000)}


@dataclass
class Trial:
    events: list
    poses: np.ndarray
    counts: np.ndarray
    angles: np.ndarray
    scans: list
    imu_stamps: tuple = ()

    def rest(self, start, end, *, require_lidar=True):
        if end - start < 0.45:
            raise ValueError("short_rest")
        p = self.poses
        idx = np.flatnonzero((p[:, 0] >= start) & (p[:, 0] <= end))
        if len(idx) < 20 or p[idx[0], 0] > start + 0.08 or p[idx[-1], 0] < end - 0.08:
            raise ValueError("missing_pose_at_rest")
        if np.any(np.ptp(p[idx, 2:4], axis=0) > 2) or np.ptp(p[idx, 4]) > math.radians(0.15):
            raise ValueError("not_stationary")
        scans = [(t, r) for t, r in self.scans if start <= t <= end]
        if require_lidar and (len(scans) < 12 or scans[-1][0] - scans[0][0] < 0.4):
            raise ValueError("missing_lidar_at_rest")
        return Stop(
            int(idx[len(idx) // 2]),
            np.median(p[idx, 2:], axis=0),
            self.angles,
            np.array([r for t, r in scans]),
        )

    def travel(self, a, b):
        p = self.poses[a.index : b.index + 1].copy()
        if len(p) < 2 or np.any(np.diff(p[:, 0]) > 0.1) or np.any(np.diff(p[:, 1]) > 100000):
            raise ValueError("pose_gap")
        p[0, 2:], p[-1, 2:] = a.pose, b.pose
        delta, axial = displacement(p[:, 2:])
        data = {
            "f405": delta.tolist(),
            "elapsed_s": float(p[-1, 0] - p[0, 0]),
            "path_m": float(np.linalg.norm(np.diff(p[:, 2:4], axis=0), axis=1).sum() / 1000),
        }
        data["streams"] = {
            "0x304": coverage(p[:, 1], p),
            "0x314": coverage(np.asarray(self.imu_stamps), p),
            "0x344": coverage(self.counts[:, 1] if len(self.counts) else np.array([]), p),
        }
        if len(self.counts):
            c = self.counts
            c = c[(p[0, 1] <= c[:, 1]) & (c[:, 1] <= p[-1, 1])]
            gaps = np.diff(np.r_[p[0, 1], c[:, 1], p[-1, 1]])
            if len(c) > 1 and gaps.max() <= 100000:
                yaw = np.interp(c[:, 1], p[:, 1], p[:, 4])
                xy = replay_counts(c[:, 2:], yaw)
                data["count_check_mm"] = float(np.linalg.norm(xy - delta[:2]))
        return data, delta, axial


@dataclass
class Stop:
    index: int
    pose: np.ndarray
    angles: np.ndarray
    ranges: np.ndarray

    def wall(self, bearing, half_angle):
        return fit_plane(self.angles, self.ranges, bearing, half_angle)


def read_trial(path, *, odometry_only=False, expected_revision=5):
    """Read one generation. Config 6 keeps the pose/count layout and changes IMU timing.

    Require an explicit opt-in for the 20 ms averaged IMU. Existing config 5
    comparisons must not silently mix the two acquisition modes.
    """
    samples = {"0x304": [], "0x344": []}
    generations, events, imu = set(), [], []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if '"odom_rec"' not in line and '"event"' not in line:
                continue
            row = json.loads(line)
            if row.get("event") in {
                "auto_origin",
                "auto_leg_end",
                "auto_done",
                "float_step",
                "float_profile_done",
            }:
                events.append(row)
            rec = row.get("odom_rec") or {}
            kind = rec.get("id")
            if kind not in samples and kind != "0x314":
                continue
            generations.add(tuple(rec.get(k) for k in ("boot", "frame_epoch", "config_revision")))
            v = rec["value"]
            if kind == "0x314":
                if v.get("validity", 0) & 63 == 63:
                    imu.append(rec["capture_us"])
                continue
            if kind == "0x304":
                if v.get("validity", 0) & 7 != 7:
                    raise ValueError("invalid_pose")
                xyz = v["x_mm"], v["y_mm"], math.radians(v["yaw_deg"])
            else:
                xyz = v["counts"]
                if len(xyz) != 3 or any(type(x) is not int for x in xyz):
                    raise ValueError("invalid_counts")
            samples[kind].append((rec["received_monotonic_s"], rec["capture_us"], *xyz))
    if not samples["0x304"]:
        raise ValueError("no_pose")
    if len(generations) != 1 or any(type(x) is not int for x in next(iter(generations))):
        raise ValueError("generation_change")
    if expected_revision not in (5, 6) or next(iter(generations))[2] != expected_revision:
        raise ValueError("unconfirmed_revision")
    poses, counts = (np.array(rows, float) for rows in samples.values())
    for rows in poses, counts:
        if len(rows) and (
            not np.isfinite(rows).all() or np.any(np.diff(rows[:, 0]) < 0) or np.any(np.diff(rows[:, 1]) <= 0)
        ):
            raise ValueError("invalid_time_or_data")
    if imu and (not np.isfinite(imu).all() or np.any(np.diff(imu) <= 0)):
        raise ValueError("imu_clock")
    poses[:, 4] = np.unwrap(poses[:, 4])
    if odometry_only:
        return Trial(events, poses, counts, np.array([]), [], tuple(imu))
    with path.with_name("lidar.jsonl").open(encoding="utf-8") as stream:
        h = json.loads(next(stream))
        if (
            h.get("event") != "lidar_start"
            or h.get("mount_inverted") is not True
            or h.get("ranges_frame") != "level_laser"
            or h.get("mount_yaw_deg") != 0
            or h.get("n_ranges") != 1081
            or not math.isclose(h["angle_min"], math.radians(-135), abs_tol=1e-6)
            or not math.isclose(h["angle_increment"], math.radians(0.25), abs_tol=1e-7)
        ):
            raise ValueError("unconfirmed_lidar_frame")
        angles = h["angle_min"] + np.arange(h["n_ranges"]) * h["angle_increment"]
        scans = sm.scan_frames(stream, len(angles), poses[0, 0], poses[-1, 0])
        if any(a[0] >= b[0] for a, b in itertools.pairwise(scans)):
            raise ValueError("duplicate_lidar_stamp")
    return Trial(events, poses, counts, angles, scans, tuple(imu))


def directional_leg(trial, start, end, bearing, widths):
    result, delta, axial = trial.travel(start, end)
    result["walls"] = {}
    for width in widths:
        a, b = start.wall(bearing, width), end.wall(bearing, width)
        if a and b:
            r = wall_change(a, b, delta)
            r["longitudinal_mm"] = float(unit(a.normal) @ axial)
            result["walls"][str(width)] = r
    return result


def rest_window(trial, step):
    t = step["t"]
    return trial.rest(t + 0.65, t + min(2.55, step["seconds"] - 0.15))


def box_legs(trial, plan):
    """Only rested straight legs. Do not bridge the 0.2 s high-speed stops."""
    steps = [e for e in trial.events if e["event"] == "float_step"]
    if (
        not any(e["event"] == "float_profile_done" for e in trial.events)
        or len(steps) != len(plan["steps"])
        or len(steps) < 3
        or steps[0]["kind"] != "rest"
        or steps[-1]["kind"] != "rest"
    ):
        raise ValueError("unfinished")
    first, last = rest_window(trial, steps[0]), rest_window(trial, steps[-1])
    out = {}
    if steps[1]["kind"] == "drive" and steps[-2]["kind"] == "drive" and "route" not in plan:
        back_start = next(s for s in steps[-3::-1] if s["kind"] == "rest")
        for name, left, right in [("out", steps[0], steps[2]), ("back", back_start, steps[-1])]:
            if left["kind"] != "rest" or right["kind"] != "rest":
                out[name] = {"skip": "no_rest"}
                continue
            try:
                a, b = rest_window(trial, left), rest_window(trial, right)
                out[name] = directional_leg(trial, a, b, FRONT, (PRIMARY, 7, 11))
            except ValueError as exc:
                out[name] = {"skip": str(exc)}
    out["closure"] = box_closure(trial, first, last)
    return out


def static_cloud(stop):
    """Median scan in base coordinates. Exclude the rear self-returns.

    Use a wider normal stencil for the near face (at ~180 mm the spacing
    between rays is below the quantisation step of the range readings).
    """
    angles = stop.angles
    r = np.median(stop.ranges, axis=0)
    xy = r[:, None] * unit(angles) + [LASER_X / 1000, 0]
    good = (r > 0.12) & (r < 6) & (np.abs(angles) <= math.radians(95))
    tangent = xy[8:] - xy[:-8]
    width = np.linalg.norm(tangent, axis=1)
    mask = (
        good[4:-4] & good[8:] & good[:-8] & (width > 0.004) & (width < 0.25) & (np.abs(r[8:] - r[:-8]) < 0.18)
    )
    normals = np.column_stack((-tangent[:, 1], tangent[:, 0]))[mask] / width[mask, None]
    return xy[4:-4][mask], normals


def scan_closure(a, b):
    """Zero initial guess, same-run scans only. Forward and inverse must agree."""
    clouds = [static_cloud(stop) for stop in (a, b)]
    if any(len(xy) < 100 for xy, _ in clouds):
        return {"skip": "too_few_points"}
    poses, errors = [], []
    for ref, query in (clouds, clouds[::-1]):
        tile = sm.make_tile([sm.Keyframe(np.zeros(3), *ref)])
        pose, rms, reason = sm.icp(tile, query[0], np.zeros(3), correction_m=0.18, correction_rad=0.09)
        if reason != "ok":
            return {"skip": reason}
        poses.append(pose)
        errors.append(rms * 1000)
    error = sm.compose(*poses)
    loop_mm = float(np.linalg.norm(error[:2]) * 1000)
    loop_deg = math.degrees(abs(error[2]))
    if loop_mm > 5 or loop_deg > 0.3:
        return {"skip": "inconsistent_directions", "loop_mm": loop_mm, "loop_deg": loop_deg}
    return {
        "xy_mm": (poses[0][:2] * 1000).tolist(),
        "yaw_rad": float(poses[0][2]),
        "rms_mm": max(errors),
        "loop_mm": loop_mm,
        "loop_deg": loop_deg,
    }


def add_scan_result(result, a, b):
    ref = scan_closure(a, b)
    if "skip" not in ref:
        delta = np.array(result["f405"])
        ref["error_mm"] = (delta[:2] - ref["xy_mm"]).tolist()
        ref["yaw_error_deg"] = math.degrees(wrap(delta[2] - ref["yaw_rad"]))
        # Propagate the *relative* pose difference to a point 485 mm forward.
        lever = 485 * (unit(delta[2]) - unit(ref["yaw_rad"]))
        ref["at_485_mm"] = (ref["error_mm"] + lever).tolist()
    result["scan"] = ref


def panel_faces(stop, sector=None):
    """Identify each face from the scan alone in the Dec 7/11 home area."""
    r = np.median(stop.ranges, axis=0)
    # Ignore rear chassis returns. No prior from the estimated trajectory.
    keep = (r > 0.12) & (r < 1.5) & (np.abs(stop.angles) < math.radians(100))
    if sector == RIGHT:
        keep &= stop.angles < math.radians(-12)
    if sector == LEFT:
        keep &= stop.angles > math.radians(12)
    points = r[:, None] * unit(stop.angles) + [LASER_X / 1000, 0]
    points[~keep] = np.nan
    matcher = TimberLineMatcher((), cluster_distance_m=0.08, min_points=9)
    faces = {}
    for line in matcher._extract(points):
        n = np.array([-line.direction[1], line.direction[0]])
        if n @ line.center < 0:
            n = -n
        d = float(n @ line.center * 1000)
        angle = math.atan2(n[1], n[0])
        for axis in (FRONT, RIGHT, LEFT):
            if abs(wrap(angle - math.radians(axis))) > math.radians(10):
                continue
            if line.length < (0.45 if axis == FRONT else 0.2) or not (120 < d < 1200):
                continue
            # Multiple plausible panels on one side make only that side unusable.
            faces[axis] = (
                None if axis in faces else Plane(angle, d, len(stop.ranges), 0.0, line.points * 1000)
            )
    return {k: v for k, v in faces.items() if v is not None}


def apply_wall(delta, before, after):
    """Use the measured normal component, keep tangential motion and yaw."""
    updated = np.asarray(delta, float).copy()
    updated[:2] -= unit(before.normal) * wall_change(before, after, delta)["error_mm"]
    return updated


def yaw_constrained(delta, before, after):
    """Orient the final wall by the *relative* gyro yaw, without left-side data."""
    angle = before.normal
    at_end = angle - delta[2]
    d0 = float(np.median(before.points @ unit(angle)))
    d1 = float(np.median(after.points @ unit(at_end)))
    return apply_wall(delta, Plane(angle, d0, 1, 0.0), Plane(at_end, d1, 1, 0.0))


def score_side(delta, start, end, side=RIGHT):
    """No front pose, fit coefficient, opposite-side gate or ICP in the correction."""
    if side not in start or side not in end:
        return {"skip": "anchor_unavailable"}
    fixed = apply_wall(delta, start[side], end[side])
    gyro = yaw_constrained(delta, start[side], end[side])
    other = -side
    if other not in start or other not in end:
        return {"skip": "score_unavailable"}
    return {
        "before_mm": wall_change(start[other], end[other], delta)["error_mm"],
        "after_mm": wall_change(start[other], end[other], fixed)["error_mm"],
        "gyro_mm": wall_change(start[other], end[other], gyro)["error_mm"],
        "shift_mm": (fixed[:2] - delta[:2]).tolist(),
        "gyro_shift_mm": (gyro[:2] - delta[:2]).tolist(),
        "turn_diff_deg": wall_change(start[side], end[side], delta)["yaw_error_deg"],
    }


def three_faces(a, b):
    """Cross-check lateral displacement without ICP or a F405 initial guess."""
    for faces in a, b:
        if len(faces) != 3 or not (900 < faces[LEFT].distance + faces[RIGHT].distance < 1100):
            return None
    axes = FRONT, RIGHT, LEFT
    normals = np.array([unit(a[k].normal) for k in axes])
    shift = np.array([a[k].distance - b[k].distance for k in axes])
    turns = np.array([wrap(a[k].normal - b[k].normal) for k in axes])
    xy = np.linalg.lstsq(normals, shift, rcond=None)[0]
    if np.max(np.abs(normals @ xy - shift)) > 5 or np.ptp(turns) > math.radians(2):
        return None
    return xy


def masked_sides(stop):
    """Remove the opposite half and central ±12° before extracting each panel."""
    sides = {}
    for k in (RIGHT, LEFT):
        faces = panel_faces(stop, k)
        if k in faces:
            sides[k] = faces[k]
    return sides


def box_closure(trial, a, b):
    result, delta, _ = trial.travel(a, b)
    add_scan_result(result, a, b)
    f, g = a.wall(FRONT, 16), b.wall(FRONT, 16)
    if f and g and 300 <= f.distance <= 1200 and 300 <= g.distance <= 1200:
        result["front"] = wall_change(f, g, delta)
    start, end = panel_faces(a), panel_faces(b)
    first, last = masked_sides(a), masked_sides(b)
    result["side_test"] = score_side(delta, first, last, RIGHT)
    result["reverse_test"] = score_side(delta, first, last, LEFT)
    xy = three_faces(start, end)
    if xy is not None:
        result["xy_ref_mm"] = xy.tolist()
        result["xy_error_mm"] = (delta[:2] - xy).tolist()
    return result


def corridor_legs(trial):
    end = [e for e in trial.events if e["event"] == "auto_leg_end"]
    orig = [e["t"] for e in trial.events if e["event"] == "auto_origin"]
    if (
        len(orig) != 1
        or [e["leg"] for e in end] != ["out", "back"]
        or not any(e["event"] == "auto_done" for e in trial.events)
    ):
        raise ValueError("unfinished")
    a = trial.rest(orig[0] - 2.3, orig[0] - 0.45)
    b, c = [trial.rest(e["t"] + 0.65, e["t"] + 2.55) for e in end]
    result = {
        name: directional_leg(trial, left, right, RIGHT, (8, 10, 12, 16))
        for name, left, right in [("out", a, b), ("back", b, c), ("closure", a, c)]
    }
    closure = result["closure"]
    add_scan_result(closure, a, c)
    for width in (8, 10):
        right, final = a.wall(RIGHT, width), c.wall(RIGHT, width)
        if right and final:
            closure["right_" + str(width)] = apply_wall(closure["f405"], right, final)[:2].tolist()
            closure["gyro_" + str(width)] = yaw_constrained(closure["f405"], right, final)[:2].tolist()
    return result


def fit_scale(training):
    if (
        {r["label"] for r in training} != TRAIN
        or len(training) != 3
        or len({r["sha256"] for r in training}) != 3
        or any("skip" in r for r in training)
    ):
        raise ValueError("training must contain exactly the three Dec 7 round trips")
    ratios = []
    for r in training:
        for leg in ("out", "back"):
            w = r[leg].get("walls", {}).get(str(PRIMARY))
            if not w or abs(w["longitudinal_mm"]) < 1000:
                raise ValueError("unexpected short training leg")
            ratios.append(1 - w["error_mm"] / w["longitudinal_mm"])
    return float(np.median(ratios))


def catalog(root):
    frame = root / "u-frame-20261207"
    for name in sorted(TRAIN):
        yield "fit", frame / name / "manual.jsonl"
    for p in sorted(frame.glob("inward-*/manual.jsonl")):
        if p.parent.name not in TRAIN:
            yield "blind", p
    for p in sorted(frame.glob("pose-fb-ab/*/manual.jsonl")):
        yield "speed", p
    for p in sorted(root.glob("motion/*/roundtrip.jsonl")):
        yield "corridor", p
    for pattern in ("u-frame-20261207/trajectory/*", "trajectory-*/**", "20261211-*/**"):
        for p in sorted(root.glob(pattern + "/manual.jsonl")):
            yield "route", p
    for p in sorted(frame.glob("routes/*/manual.jsonl")):
        yield "extra", p


def floor_marks(root):
    marks = {}
    for path in root.glob("motion-series/*/floor-reference.json"):
        data = json.loads(path.read_text())
        if data["frame"] != "start body, X forward / Y left, mm":
            raise ValueError("unknown floor coordinates")
        for observation in data["runs"]:
            marks[observation["job_id"]] = observation["floor_mm"]
    return marks


def evaluate(path, group, marks):
    p = json.loads(path.with_name("plan.json").read_text())
    trial = read_trial(path)
    if group == "corridor":
        config = p["trials"][0]
        data = corridor_legs(trial)
        if path.parent.name in marks:
            data["floor_mm"] = marks[path.parent.name]
        return dict(
            rpm=config["wheel_rpm"],
            length_m=config["leg_m"],
            soft=config.get("soft_start_stop", False),
            **data,
        )
    if group == "extra":
        return dict(route=p["route"], **box_legs(trial, p))
    if group == "route":
        route = p.get("trajectory", {})
        points = route.get("waypoints", [])
        if (
            not points
            or math.hypot(points[0]["x_m"] - points[-1]["x_m"], points[0]["y_m"] - points[-1]["y_m"]) > 0.05
        ):
            raise ValueError("not_a_closed_course")
        return dict(
            route=p.get("route", route.get("route", "")),
            v_max=route.get("constraints", {}).get("v_max_mps"),
            a_lat=route.get("constraints", {}).get("a_lat_max_mps2"),
            **box_legs(trial, p),
        )
    drive = p["steps"][1]
    return dict(rpm=abs(drive["rpm"]), length_m=drive["target_distance_m"], **box_legs(trial, p))


def summarize(records, factor):
    """Count independent runs. Never impute an unobserved side or leg."""
    kept = [r for r in records if "skip" not in r]
    eights = [r for r in kept if r.get("route", "").startswith("rear-figure-eight")]
    extra = [r for r in kept if r["group"] == "extra"]
    floor = [r for r in kept if "floor_mm" in r]

    def stats(rows):
        if not rows:
            return {"count": 0}
        a = np.abs(rows)
        return {
            "count": len(rows),
            "mae_mm": a.mean(0).tolist(),
            "max_mm": a.max(0).tolist(),
            "improved_vs_first": (a[:, 1:] < a[:, :1]).sum(0).tolist(),
        }

    def sides(group, key):
        pairs = [r["closure"][key] for r in group]
        return stats([[p[k] for k in ("before_mm", "after_mm", "gyro_mm")] for p in pairs if "skip" not in p])

    def front(group, leg):
        walls = [r[leg].get("walls", {}).get(str(PRIMARY)) for r in kept if r["group"] == group]
        return stats(
            [[w["error_mm"], w["error_mm"] + (factor - 1) * w["longitudinal_mm"]] for w in walls if w]
        )

    return {
        "files": len(records),
        "completed": len(kept),
        "side_order": ["f405", "wall", "wall_and_f405_yaw"],
        "eight_right_to_left": sides(eights, "side_test"),
        "eight_left_to_right": sides(eights, "reverse_test"),
        "extra_right_to_left": sides(extra, "side_test"),
        "floor_xy": [
            stats(
                [
                    [r["closure"][key][i] - r["floor_mm"][i] for key in ("f405", "right_8", "gyro_8")]
                    for r in floor
                    if "gyro_8" in r["closure"]
                ]
            )
            for i in (0, 1)
        ],
        "front_order": ["f405", "scaled"],
        "front_mm": {
            group: {leg: front(group, leg) for leg in ("out", "back")} for group in ("fit", "blind", "speed")
        },
    }


def run(root):
    records, seen, factor = [], set(), None
    marks = floor_marks(root)
    for group, path in catalog(root):
        if group != "fit" and factor is None:
            factor = fit_scale(records)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        row = {
            "group": group,
            "label": path.parent.name,
            "path": str(path.relative_to(root)),
            "sha256": digest,
        }
        if digest in seen:
            row["skip"] = "duplicate"
        elif not path.with_name("lidar.jsonl").is_file():
            row["skip"] = "missing_lidar"
        else:
            seen.add(digest)
            row["lidar_sha256"] = hashlib.sha256(path.with_name("lidar.jsonl").read_bytes()).hexdigest()
            row["plan_sha256"] = hashlib.sha256(path.with_name("plan.json").read_bytes()).hexdigest()
            try:
                row.update(evaluate(path, group, marks))
            except ValueError as exc:
                row["skip"] = str(exc)
        records.append(row)
    if factor is None:
        factor = fit_scale(records)
    return {"factor": factor, "summary": summarize(records, factor), "records": records}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path(".local/sim-real-lab"))
    ap.add_argument("--session", type=Path, help="score one U-frame home return or right-wall round trip")
    ap.add_argument("--output", type=Path, required=True, help="local JSON, includes private log paths")
    args = ap.parse_args()
    if args.session:
        logs = [p for p in (args.session / "manual.jsonl", args.session / "roundtrip.jsonl") if p.is_file()]
        if len(logs) != 1:
            ap.error("expected one manual.jsonl or roundtrip.jsonl")
        trial = read_trial(logs[0])
        if logs[0].name == "manual.jsonl":
            plan = json.loads((args.session / "plan.json").read_text())
            data = box_legs(trial, plan)
        else:
            data = corridor_legs(trial)
        print("F405 coverage", data["closure"]["streams"])
        print("Stopped scan comparison", data["closure"]["scan"])
    else:
        data = run(args.root)
        print(f"{data['summary']['completed']}/{len(data['records'])} logs, trial scale {data['factor']:.7f}")
        for key in ("eight_right_to_left", "eight_left_to_right", "extra_right_to_left"):
            print(key, "MAE [F405, wall, wall with yaw] mm", data["summary"][key].get("mae_mm"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, indent=2, allow_nan=False, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
