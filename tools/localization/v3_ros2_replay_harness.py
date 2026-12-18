"""Deterministic V3 sensor replay using ROS messages in process, without DDS or devices."""

import argparse
from dataclasses import replace
import json
import math
from pathlib import Path

import numpy as np
from sensor_msgs.msg import LaserScan

from dsd_ros2 import contract_msgs as cm, frames
from dsd_ros2.lidar_detector_node import detect_scan_in_base
from dsd_ros2.localization_node import _status_mode
from dsd_ros2.world_model_node import WorldModelTracker
from tools.localization.adapters import laser_scan
from tools.localization.core import GridMatcher, Localizer, Odom, Pose, rotate
from tools.localization.lidar_objects import BALL_SECTION_R
from tools.localization.outer_frame_map import load_dimensions

DEFAULT_MAP = Path(__file__).resolve().parents[2] / "output/sim-review/outer-frame-20261213/map.json"
RESOLUTION = 0.01
ANGLE_MIN = math.radians(-135)
STEP = math.radians(0.25)
ANGLES = ANGLE_MIN + STEP * np.arange(1081)
MOUNT, ROTATION = frames.lidar_mount()
# Physical ray directions in native beam order, independent of the angle adapter under test.
RAYS = np.column_stack((np.cos(ANGLES), np.sin(ANGLES))) @ ROTATION[:2, :2].T


def _scan(stamp_ns, ranges, limit, beam_dt=0.0):
    msg = LaserScan(angle_min=ANGLE_MIN, angle_max=float(ANGLES[-1]), angle_increment=STEP,
                    range_min=0.05, range_max=limit, scan_time=0.025, time_increment=beam_dt)
    msg.header.frame_id = "lidar_link"
    msg.header.stamp.sec, msg.header.stamp.nanosec = divmod(stamp_ns, 10**9)
    msg.ranges = np.where(ranges <= limit, ranges, np.inf).tolist()
    return msg


def _grid(dimensions):
    # Align the inner wall faces with cell boundaries, leaving room for the local search.
    width, height = (round(d / RESOLUTION) for d in dimensions)
    pad = 30
    free = np.pad(np.ones((height, width), dtype=bool), pad)
    origin = -0.5 * np.array(free.shape[::-1]) * RESOLUTION
    return GridMatcher(~free, free, origin, RESOLUTION)


def _wall_scan(t, truth, dimensions, limit):
    origin = rotate(MOUNT[:2], truth.yaw) + (truth.x, truth.y)
    rays = rotate(RAYS, truth.yaw)
    with np.errstate(divide="ignore"):
        distances = (np.copysign(np.array(dimensions) / 2, rays) - origin) / rays
    raw = _scan(round(t * 1e9), distances.min(axis=1), limit, 0.025 / 1440)
    scan = laser_scan(raw, frame_id="lidar_link", capture_s=t)
    start, step = frames.lidar_scan_angles_to_base(scan.angle_min, scan.angle_increment)
    return replace(scan, angle_min=start, angle_increment=step)


def localization(*, corridor):
    """Recover from a biased odom frame. In the trench the ends are beyond range."""
    dimensions, limit = ((10., 1.6), 3.) if corridor else ((6., 4.), 8.)
    matcher = _grid(dimensions)
    # Legacy 100 mm / 3 deg search-window benchmark exceeds the stage-1 EKF prior.
    localizer = Localizer(matcher, Pose(*MOUNT[:2], 0.), filter="fixed_gain")
    start = Pose(-0.45, 0.13, 0.18)
    biased = Pose(start.x + 0.08, start.y - 0.06, start.yaw + math.radians(3))
    offset_mm = 1000 * (biased.x - start.x)
    initial_mm = 1000 * math.hypot(biased.x - start.x, biased.y - start.y)
    odom_T_map = biased.compose(start.inverse())
    localizer.initialize(Odom(0., (0, 0, 0), biased), biased)

    def truth(t):
        # Translation along the trench does not change side-wall ranges during a sweep.
        return replace(start, x=start.x + (0.8 * t if corridor else 0.))

    errors, reasons, modes = [], [], []
    tick = 0
    for i in range(10):
        scan = _wall_scan(i / 40, truth(i / 40), dimensions, limit)
        while tick / 100 < scan.end:
            tick += 1
            now = tick / 100
            localizer.add_odom(Odom(now, (0, 0, 0), odom_T_map.compose(truth(now))))
        match = localizer.match_scan(scan, now)
        estimate = localizer.estimate(now)
        reasons.append(match.reason)
        modes.append(_status_mode(estimate.status))
        p, ref = estimate.map_T_base, truth(now)
        errors.append(((p.x - ref.x) * 1000, (p.y - ref.y) * 1000, math.degrees(p.yaw - ref.yaw)))

    expected = cm.MODE_PARTIAL_WALL if corridor else cm.MODE_FULL
    reason = "accepted_partial" if corridor else "accepted"
    dx, dy, yaw = errors[-1]
    result = dict(mode=modes[-1], scans=len(errors), accepted=reasons.count(reason),
                  correct_modes=modes.count(expected), yaw_error_deg=abs(yaw))
    ok = result["correct_modes"] == result["accepted"] == len(errors) and abs(yaw) < 0.1
    if corridor:
        result.update(max_along_drift_mm=max(abs(x - offset_mm) for x, _, _ in errors),
                      normal_error_mm=abs(dy), max_normal_mm=max(abs(y) for _, y, _ in errors),
                      max_yaw_deg=max(abs(a) for _, _, a in errors))
        ok = (ok and result["max_along_drift_mm"] < 1 and abs(dy) < 5
              and result["max_normal_mm"] < 60 and result["max_yaw_deg"] < 3)
    else:
        result.update(initial_error_mm=initial_mm, position_error_mm=math.hypot(dx, dy))
        ok = ok and result["position_error_mm"] < 5
    return dict(result, passed=bool(ok))


def _robot(t):
    yaw = 0.6 * t
    return Pose(math.sin(yaw), 1 - math.cos(yaw), yaw)


VELOCITY = (0.18, -0.09)


def _balls(t):
    return {cm.COLOR_RED: (1.35 + VELOCITY[0] * t, 0.4 + VELOCITY[1] * t),
            cm.COLOR_BLUE: (1.15, -0.28)}


def _detections(ms, camera):
    t = ms / 1000
    pose = _robot(t)
    centers = {color: rotate(np.array(xy) - (pose.x, pose.y), -pose.yaw)
               for color, xy in _balls(t).items()}
    if camera:
        # Small projection bias, with color labels available only at camera exposures.
        objects = [cm.DetectedObjectData(cm.KIND_BALL, color, cm.SOURCE_CAMERA,
                                         float(x + .002), float(y - .001))
                   for color, (x, y) in centers.items()]
        return cm.DetectedObjectArrayData(ms * 10**6, "base_link", objects)

    # Instantaneous scans isolate capture-time fusion from intra-sweep deskew.
    ranges = np.full(len(RAYS), np.inf)
    for center in centers.values():
        delta = center - MOUNT[:2]
        along = RAYS @ delta
        discriminant = along**2 - delta @ delta + BALL_SECTION_R**2
        hit = (along > 0) & (discriminant >= 0)
        ranges[hit] = np.minimum(ranges[hit], along[hit] - np.sqrt(discriminant[hit]))
    return detect_scan_in_base(_scan(ms * 10**6, ranges, 5.))


def fusion():
    tracker = WorldModelTracker()
    ids = {}
    position_errors, velocity_errors = [], []
    associated = classified = 0
    odom_ms = 0
    # 40 Hz scans, 20 Hz camera offset by 12 ms. Deliver both after 40 ms of odom.
    events = sorted([(ms, False) for ms in range(0, 800, 25)]
                    + [(ms, True) for ms in range(12, 800, 50)])
    for ms, camera in events:
        while odom_ms <= ms + 40:
            pose = _robot(odom_ms / 1000)
            tracker.add_odom(odom_ms * 10**6, pose.x, pose.y, pose.yaw)
            odom_ms += 10
        batch = _detections(ms, camera)
        snapshot = tracker.ingest(batch)
        if ms == 0:
            lidar_only = (len(snapshot.targets) == 2 and all(
                t.color == cm.COLOR_UNKNOWN and t.source_mask == cm.SOURCE_LIDAR
                for t in snapshot.targets))
            continue
        truth = _balls(ms / 1000)
        tracks = {t.color: t for t in snapshot.targets}
        if (snapshot.frame_id != "odom" or len(snapshot.targets) != 2 or tracks.keys() != truth.keys()
                or any(t.kind != cm.KIND_BALL or t.source_mask != cm.SOURCE_FUSED
                       or t.last_seen_ns != ms * 10**6 for t in snapshot.targets)):
            continue
        current = {color: t.track_id for color, t in tracks.items()}
        if not ids:
            ids = current
        if current != ids:
            continue
        associated += 1
        for color, track in tracks.items():
            position_errors.append(1000 * math.dist((track.x, track.y), truth[color]))
        if ms >= 300:  # Let the alpha-beta velocity estimate settle.
            red = tracks[cm.COLOR_RED]
            velocity_errors.append(math.dist((red.vx, red.vy), VELOCITY))
            classified += int(not red.stationary and tracks[cm.COLOR_BLUE].stationary)

    pos = max(position_errors, default=None)
    vel = max(velocity_errors, default=None)
    rms = math.sqrt(sum(e**2 for e in velocity_errors) / len(velocity_errors)) if velocity_errors else None
    # Require RMS below 10% of nominal rolling speed and peaks below the stationary threshold.
    passed = (lidar_only and associated == len(events) - 1 and classified == len(velocity_errors)
              and pos is not None and pos < 15 and vel is not None
              and vel < tracker.stationary_speed_mps and rms < 0.02)
    return dict(lidar_only_start=lidar_only, associated_frames=associated, classified_frames=classified,
                max_position_error_mm=pos, max_velocity_error_mps=vel,
                rms_velocity_error_mps=rms, passed=passed)


def map_compatibility(path):
    try:
        dims = load_dimensions(path)
        grid = _grid(dims)
        return dict(dimensions_m=dims, resolution_m=grid.resolution, shape_yx=list(grid.free.shape),
                    passed=bool(grid.is_free((0., 0.)) and grid.is_free(MOUNT[:2])))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return dict(passed=False, error=str(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map-json", nargs="?", type=Path, const=DEFAULT_MAP,
                        help="validate a rectangle map (defaults to the 20261213 outer frame)")
    parser.add_argument("--json-only", action="store_true")
    args = parser.parse_args()
    results = {"A_full": localization(corridor=False), "B_corridor": localization(corridor=True),
               "C_fusion": fusion()}
    if args.map_json:
        results["map"] = map_compatibility(args.map_json)
    passed = all(row["passed"] for row in results.values())
    if not args.json_only:
        print("Scenario      Result  Metrics")
        for name, row in results.items():
            metrics = []
            for key, value in row.items():
                if key in ("passed", "scans", "correct_modes", "max_normal_mm", "max_yaw_deg",
                           "initial_error_mm", "lidar_only_start", "classified_frames"):
                    continue
                display = f"{value:.6g}" if isinstance(value, float) else str(value)
                metrics.append(f"{key}={display}")
            print(f"{name:13} {'PASS' if row['passed'] else 'FAIL':6}  {'  '.join(metrics)}")
    print(json.dumps(dict(passed=passed, results=results), allow_nan=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
