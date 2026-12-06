"""Drive a short approach and return on each side of the competition field."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys

import numpy as np

from lowered_lidar import CAD_X_M, CAD_Y_M, CAD_YAW, SCAN_HEIGHT_M
from drive import DEFAULT_LIBRARY, DT, REPO, chassis_heading, open_bench, start_app
sys.path.insert(0, str(REPO))
from tools.localization.core import GridMatcher, Localizer, Odom, Pose, Scan, rotate

FIELD = Path(__file__).parent / "fields/kantou_haru_robocon_2027.usda"
FIELD_ROBOT = REPO / "output/isaac-sim-2026-11-29-lidar/differential_swerve_grounded_physx.usda"
MOUNT = Pose(CAD_X_M, CAD_Y_M, CAD_YAW)
ANGLES = np.linspace(-math.radians(135), math.radians(135), 271)


def timber_occupancy(cell):
    from pxr import Usd, UsdGeom
    stage = Usd.Stage.Open(str(FIELD))
    bounds = UsdGeom.BBoxCache(0, [UsdGeom.Tokens.default_])
    floor = bounds.ComputeWorldBound(stage.GetPrimAtPath("/Field/Floor")).ComputeAlignedRange()
    width, height = np.ceil(np.array(floor.GetMax()[:2]) / cell).astype(int)
    x = (np.arange(width) + .5) * cell
    y = (np.arange(height) + .5) * cell
    grid = np.zeros((height, width), dtype=bool)
    for wall in stage.GetPrimAtPath("/Field/Timber").GetChildren():
        box = bounds.ComputeWorldBound(wall).ComputeAlignedRange()
        low, high = box.GetMin(), box.GetMax()
        if low[2] <= SCAN_HEIGHT_M <= high[2]:
            grid |= ((low[0] <= x) & (x <= high[0])) & ((low[1] <= y) & (y <= high[1]))[:, None]
    return grid


def timber_map():
    grid = timber_occupancy(.01)
    return GridMatcher(grid, ~grid, (0., 0.), .01)


def field_hits(query, laser, height, pitch=0., bearings=ANGLES, *, ignore_supplies=False):
    ranges = np.full(len(bearings), np.inf)
    paths = [""] * len(bearings)
    # Positive pitch raises the forward beam about the laser lateral axis.
    local_xy = np.column_stack((np.cos(bearings) * math.cos(pitch), np.sin(bearings)))
    horizontal = rotate(local_xy, laser.yaw)
    dz = np.cos(bearings) * math.sin(pitch)
    for i, (dx, dy) in enumerate(horizontal):
        hits = []
        def collect(hit):
            if (hit.rigid_body.startswith("/World/Course/")
                    and not (ignore_supplies and "/Supplies/" in hit.rigid_body)):
                hits.append((hit.distance, hit.rigid_body))
            return True
        query.raycast_all((laser.x, laser.y, height), (float(dx), float(dy), float(dz[i])), 6., collect)
        if hits:
            distance, path = min(hits)
            ranges[i] = distance
            paths[i] = path
    return ranges, paths


def ranges_at(query, laser, height, pitch=0., bearings=ANGLES):
    ranges, paths = field_hits(query, laser, height, pitch, bearings)
    timber = np.array(["/Timber/" in path for path in paths], dtype=bool)
    return ranges, timber


def run(side, matcher, controller, height_check=False, round_treads=False, height=SCAN_HEIGHT_M, upright=False, fov=180, blind_sectors=()):
    from omni.physx import get_physx_scene_query_interface
    query = get_physx_scene_query_interface()
    red = side == "red"
    start = Pose(1.35 if red else 5.65, 2.481, math.radians(90 if red else -90))
    localizer = Localizer(matcher, MOUNT)
    # Roll 180 degrees about optical +X reverses beam azimuth in the base plane.
    bearings = ANGLES if upright else -ANGLES
    visible = np.abs(ANGLES) <= math.radians(fov / 2)
    clear = visible.copy()
    for lo, hi in blind_sectors:
        clear &= ~((bearings >= math.radians(lo)) & (bearings <= math.radians(hi)))
    reference = Localizer(matcher, MOUNT)
    full_matches = Counter()
    yaw_errors = []
    rng = np.random.default_rng(72 if red else 73)
    reasons = Counter()
    errors = []
    trajectory = []
    rejected_locations = []
    worst = {}
    endpoints = []
    targets = [(start.x + (.85 if red else -.85), start.y), (start.x, start.y)]
    index = 0
    dwell = 0
    stopped = False
    braking = False
    yaw = 0.
    beams = {}
    with open_bench(FIELD_ROBOT, DEFAULT_LIBRARY, course_usd=FIELD.resolve(),
                    round_treads=round_treads, map_start=(start.x, start.y, math.degrees(start.yaw))) as bench:
        if height_check:
            counts = {}
            for height_mm in sorted({round(height * 1000, 3), 80.5, 85.5, 88.5, 89.5, 95.5}):
                counts[height_mm] = {pitch: ranges_at(query, MOUNT, height_mm / 1000,
                                                       math.radians(pitch), bearings[clear])[1].sum().item()
                                     for pitch in (-.25, 0., .25)}
            return dict(side=side, upright=upright, fov_deg=fov, blind_sectors_deg=blind_sectors, timber_beams_by_height_mm_and_pitch_deg=counts)
        for step in range(16000):
            if step % 10 == 0:
                t = step * DT
                x, y = bench.articulation.get_root_transforms()[0, :2]
                yaw, _ = chassis_heading(bench.articulation, yaw)
                body = Pose(float(x), float(y), math.radians(yaw))
                truth = start.compose(body)
                sample = Odom(t, (1, 0, 5), Pose(x * 1.03 + .0035*t, y * 1.03 - .0025*t,
                                                   body.yaw + math.radians(.14*t)))
                for estimator in (localizer, reference):
                    if not step:
                        estimator.initialize(sample, start)
                    else:
                        estimator.add_odom(sample)
                if step % 100 == 0:
                    laser = body.compose(MOUNT)
                    ranges, timber = ranges_at(query, laser, height, bearings=bearings)
                    n = int(timber[clear].sum())
                    if not step:
                        beams["nominal_timber"] = n
                        beams["raised_timber"] = ranges_at(query, laser, height + .010, bearings=bearings[clear])[1].sum().item()
                    ranges += rng.normal(0., .012, len(ranges))
                    step_angle = bearings[1] - bearings[0]
                    full = Scan(t, bearings[0], step_angle, 0., .1, 6., ranges)
                    full_matches[reference.match_scan(full, t).reason] += 1
                    measured = np.where(clear[visible], ranges[visible], np.inf)
                    scan = Scan(t, bearings[visible][0], step_angle, 0., .1, 6., measured)
                    reason = localizer.match_scan(scan, t).reason
                    reasons[reason] += 1
                    if reason not in ("accepted", "accepted_partial"):
                        rejected_locations.append(dict(t=t, x=truth.x, y=truth.y, reason=reason))
                state = localizer.estimate(t)
                pose = state.map_T_base
                raw = start.compose(sample.pose)
                errors.append([math.hypot(p.x-truth.x, p.y-truth.y) for p in (raw, pose, reference.estimate(t).map_T_base)])
                yaw_errors.append([math.degrees(math.remainder(p.yaw - truth.yaw, math.tau))
                                   for p in (pose, reference.estimate(t).map_T_base)])
                if errors[-1][1] > worst.get("error_m", -1):
                    worst = dict(t=t, x=truth.x, y=truth.y, error_m=errors[-1][1])
                goal = np.array(targets[index])
                delta = goal - (pose.x, pose.y)
                velocity = rotate(delta, -pose.yaw)
                goal_distance = np.linalg.norm(velocity)
                settled = goal_distance < .025 and np.linalg.norm(bench.articulation.get_root_velocities()[0,:2]) < .05
                if step % 100 == 0:
                    trajectory.append(dict(t=t, target_index=index, timber_beams=n, x=truth.x, y=truth.y, goal_distance_m=float(goal_distance),
                                           speed_mps=float(np.linalg.norm(bench.articulation.get_root_velocities()[0,:2]))))

                dwell = dwell + 1 if settled else 0
                if dwell >= 30:
                    endpoints.append(dict(t=t, truth_error_m=math.hypot(goal[0]-truth.x, goal[1]-truth.y)))
                    if index == 1:
                        stopped = True
                        break
                    index += 1
                    dwell = 0
                    braking = False
                velocity *= min(1., .35 / max(goal_distance, 1e-9))
                cmd = (*velocity, .8 * (start.yaw - pose.yaw))
                if controller == "brake":
                    braking = goal_distance < (.025 if braking else .022)
                    if braking:
                        cmd = (0., 0., 0.)
                if step % 100 == 0:
                    trajectory[-1].update(command=list(map(float, cmd)),
                                          wheel_rpm=list(map(float, bench.plant.read_joints()[2::3])),
                                          steer_deg=list(map(float, bench.plant.read_joints()[::3])))
                    if step % 1000 == 0:
                        print(side, round(t, 1), round(goal_distance, 3), trajectory[-1]["speed_mps"], flush=True)
            bench.step(cmd)
    rmse = np.sqrt(np.mean(np.square(errors), axis=0))
    yaw_rmse = np.sqrt(np.mean(np.square(yaw_errors), axis=0))
    return dict(side=side, upright=upright, fov_deg=fov, blind_sectors_deg=blind_sectors, yaw_rmse_deg=yaw_rmse[0],
                reference_270=dict(matches=dict(full_matches), rmse_m=rmse[2], yaw_rmse_deg=yaw_rmse[1]),
                scan_height_m=height, controller=controller, round_treads=round_treads, settled_return=stopped, endpoints=endpoints, matches=dict(reasons),
                odom_rmse_m=rmse[0], fused_rmse_m=rmse[1], initial_beams=beams, worst=worst, trajectory=trajectory,
                rejected_locations=rejected_locations, final_truth_xy_m=[truth.x, truth.y])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--controller", choices=("baseline", "brake"), default="brake")
    parser.add_argument("--height-check", action="store_true", help="Measure static timber visibility only")
    parser.add_argument("--round-treads", action="store_true", help="Compare the existing spherical tread contact model")
    parser.add_argument("--side", choices=("red", "blue", "both"), default="both")
    parser.add_argument("--scan-height-mm", type=float, default=SCAN_HEIGHT_M * 1000,
                        help="Horizontal scan height above floor in driving trials (mm)")
    parser.add_argument("--upright", action="store_true", help="Reproduce the upright mount")
    parser.add_argument("--fov", type=int, choices=(180, 270), default=180,
                        help="Unobstructed centered horizontal field of view in degrees")
    parser.add_argument("--blind-sector", nargs=2, type=float, action="append", default=[],
                        metavar=("MIN_DEG", "MAX_DEG"), help="Additional jig shadow, positive left of optical forward")
    args = parser.parse_args()
    if any(not -135 <= lo <= hi <= 135 for lo, hi in args.blind_sector):
        parser.error("blind-sector must be an ordered interval within [-135, 135]")
    height = args.scan_height_mm / 1000
    if not math.isfinite(height) or height <= 0:
        parser.error("scan height must be positive and finite")
    app = start_app()
    status = 1
    try:
        matcher = None if args.height_check else timber_map()
        results = []
        for side in (("red", "blue") if args.side == "both" else (args.side,)):
            result = run(side, matcher, args.controller, args.height_check, args.round_treads, height, args.upright, args.fov, args.blind_sector)
            results.append(result)
            args.output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
            print(side, result.get("endpoints"), result.get("matches"), flush=True)
        status = 0 if args.height_check or all(r["settled_return"] and r["fused_rmse_m"] < r["odom_rmse_m"]
                        and r["matches"].get("accepted", 0) for r in results) else 1
        return status
    except Exception:
        import traceback
        traceback.print_exc()
        raise
    finally:
        app.close(exit_code=status)


if __name__ == "__main__":
    sys.exit(main())
