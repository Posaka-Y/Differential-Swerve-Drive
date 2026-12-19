"""Generate a red-side approach to a selected front using a static sim snapshot."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from pxr import UsdGeom
from camp_deposit_bench import HEIGHT, RIM, yaw_matrix
from diamond_clearance import clear_curve
from diamond_planner import align_modules, solve
from four_ball_physx import BASE_Z
from opening_four_ball import Clearance
from upper_motion import LINKS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def snapshot(trace):
    with trace.open() as stream:
        for line in stream:
            frame = json.loads(line)
            if frame["phase"] == "complete":
                return frame
    raise ValueError("Opening trace contains no completed opening")


def docking_goals(guard, front, heading=-90.0):
    # Red approaches the west rim. Compute the chassis pose by placing the
    # gripper link origin at that rim point. Real jaw TCP calibration is pending.
    rim = front + [-RIM, 0, HEIGHT]
    if np.isclose(heading, -90.0):
        poses = ((-90, -270), (-90, -250), (-90, -290), (90, -100), (105, -110),
                 (75, -100), (100, -135), (180, -180))
    else:
        # Skewed rear-first entry: the rim lies east, at chassis bearing -heading.
        # theta = bearing - 360 in the negative continuous CAD angle.
        base = -heading - 360.0
        poses = tuple((heading, base + d) for d in (0.0, -20.0, 20.0))
    for heading, theta in poses:
        rot = yaw_matrix(np.deg2rad(heading))
        q = np.array([np.deg2rad(theta), 0.0, -0.04, 0.0])
        tip = guard.motion.body.world(q)[LINKS[-1]][:3, 3]
        chassis = np.r_[rim[:2] - (rot @ tip)[:2], BASE_Z]
        arm = []
        prev = guard.stowed
        for height in (0.15, 0.0, 0.03):
            target = rot.T @ (rim + [0, 0, height] - chassis)
            route = guard.motion.planner.plan(prev, target)
            if (
                not route
                or np.linalg.norm(
                    guard.motion.body.world(route[-1])[LINKS[-1]][:3, 3] - target
                )
                > 1e-4
            ):
                break
            arm.append([p.tolist() for p in route])
            prev = route[-1]
        if len(arm) == 3:
            yield (
                [*chassis[:2], heading],
                dict(
                    rim_xyz_m=rim.tolist(),
                    pregrasp_height_m=0.15,
                    pregrasp_waypoints=arm[0],
                    rim_ik_waypoints=arm[1],
                    lift_ik_waypoints=arm[2],
                    contact_verified=False,
                ),
            )


def approach_clear(guard, goal, route, balls, baskets):
    """Verify the arm sweep up to the non-contact handoff above the rim."""
    xyz = np.r_[goal[:2], BASE_Z]
    rotation = yaw_matrix(np.deg2rad(goal[2]))
    for a, b in zip(route, route[1:]):
        delta = abs(np.subtract(b, a))
        travel = guard.motion.body.rotation_radius * delta[0] + sum(delta[1:])
        count = max(1, int(np.ceil(travel / 0.008)))
        padding = np.full(3, guard.margin + travel / (2 * count))
        for k in range(count):
            joints = np.array(a) + (np.subtract(b, a) * (k + 0.5) / count)
            boxes = guard.bounds.boxes(guard.motion.body.world(joints), rotation, xyz)
            if not guard.check(*boxes, padding, balls, baskets, None):
                return False
    return True


def generate(
    guard,
    frame,
    start,
    steer,
    number,
    front,
    limit,
    blocked=False,
    *,
    entry_yaw_deg=None,
):
    begin = perf_counter()
    if (
        not 1 <= number <= 4
        or not np.isfinite([*start, *steer, *front, limit]).all()
        or (entry_yaw_deg is not None and not np.isfinite(entry_yaw_deg))
        or limit <= 0
    ):
        raise ValueError("Invalid trench, pose or speed limit")
    name = f"Front{number}"
    initial = guard.field.camps[name]
    # Read the west mouth from the field mesh, at its original lane centre.
    edge = guard.field.stage.GetPrimAtPath(f"/Field/Tape/Trench{number}_West")
    west = (
        UsdGeom.BBoxCache(0, ["default"]).ComputeWorldBound(edge).ComputeAlignedRange()
    )
    x, ymin, _ = west.GetMin()
    _, ymax, _ = west.GetMax()
    if not ymin + RIM <= front[1] <= ymax - RIM or front[0] - RIM <= x:
        raise ValueError("Front outside the selected entry corridor")
    camps = dict(guard.field.camps)
    camps["RedCamp"] = frame["basket"][:3]
    camps[name] = front
    positions = dict(guard.field.supplies)
    positions.update(frame["balls"])
    balls = [v for k, v in positions.items() if k not in frame["stored"]]
    if blocked:
        # A row of observed balls across the mouth.
        balls.extend([[x, y, 0.0325] for y in np.arange(ymin, ymax, 0.06)])
    balls = np.asarray(balls)
    baskets = np.asarray(list(camps.values()))
    count = 0
    candidates = []
    # Map +X is into the west mouth. CAD +Y is the rear of the robot.
    # Rear-first entry: CAD yaw -90 deg, or skewed up to 45 deg toward the
    # south (yaw -90..-45) so the catcher can also reach the placed front.
    yaw = -90.0
    if entry_yaw_deg is not None:
        yaw = (entry_yaw_deg + 180) % 360 - 180
        if not -90.0 - 1e-6 <= yaw <= -45.0:
            raise ValueError("The west mouth requires a rear-first entry, CAD yaw -90 to -45 deg")
    skew = np.deg2rad(abs(yaw + 90.0))
    lanes = [
        initial[1] + offset
        for offset in (0.0, -0.09, 0.09)
        if clear_curve(
            guard, {"hold_pose": [float(x), initial[1] + offset, yaw]}, balls, baskets
        )
    ]
    for goal, handoff in docking_goals(guard, front, yaw):
        for y in lanes:
            for turn_x in (x - 0.50, x - 0.59):
                for turn_sign in (1, -1):
                    turn = (yaw - start[2] + 180) % 360 - 180
                    if abs(turn) < 1e-6 and turn_sign < 0:
                        continue
                    sweep = turn if turn_sign == 1 else turn - np.sign(turn) * 360
                    turn_yaw = start[2] + sweep / 2
                    lane = [
                        [x - 0.25, y, yaw],
                        [float(x), y, yaw],
                        [x + 0.30, y, yaw],
                    ]
                    # A front pushed back toward the mouth docks short of the
                    # straight lane; keep only the lane points before the goal.
                    lane = [p for p in lane if p[0] < goal[0] - 0.10]
                    path = [
                        start,
                        [turn_x, (start[1] + y) / 2, turn_yaw],
                        [turn_x, y, yaw],
                        *lane,
                        goal,
                    ]
                    distance = sum(
                        np.linalg.norm(np.subtract(b[:2], a[:2]))
                        for a, b in zip(path, path[1:])
                    )
                    turn_to_grasp = abs((goal[2] - yaw + 180) % 360 - 180)
                    candidates.append(
                        (
                            distance + 0.27 * np.deg2rad(abs(sweep) + turn_to_grasp),
                            path,
                            handoff,
                        )
                    )
    for _, path, handoff in sorted(candidates, key=lambda row: row[0]):
        count += 1
        try:
            plan = solve(path, limit)
        except ValueError:
            continue
        # Reject a spline that crosses the entrance early or enters sideways.
        samples = np.asarray(plan["pose_xy_rad"])
        crossings = np.flatnonzero((samples[:-1, 0] < x) & (samples[1:, 0] >= x))
        if len(crossings) != (1 if path[-1][0] >= x else 0):
            continue
        if len(crossings):
            i = crossings[0]
            rear = np.array([-np.sin(samples[i, 2]), np.cos(samples[i, 2])])
            travel = samples[i + 1, :2] - samples[i, :2]
            if rear[0] < np.cos(skew) - 0.001 or travel @ rear < 0.99 * np.cos(skew) * np.linalg.norm(travel):
                continue
        if not clear_curve(guard, plan, balls, baskets):
            continue
        if not approach_clear(
            guard, path[-1], handoff["pregrasp_waypoints"], balls, baskets
        ):
            continue
        align_modules(plan, np.deg2rad(steer), limit)
        return dict(
            status="ready",
            front=name,
            start=start,
            waypoints=path,
            entry_yaw_deg=yaw,
            entry_mode="reverse",
            front_xyz_m=front.tolist(),
            handoff=handoff,
            trajectory=plan,
            candidates_checked=count,
            planning_s=perf_counter() - begin,
        )
    return dict(
        status="no_route",
        front=name,
        start=start,
        candidates_checked=count,
        planning_s=perf_counter() - begin,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", nargs=3, type=float, metavar=("X", "Y", "YAW_DEG"))
    parser.add_argument("--steer-deg", nargs=3, type=float, default=[-90.0] * 3)
    parser.add_argument("--trench", type=int, choices=range(1, 5), default=3)
    parser.add_argument(
        "--entry-yaw-deg", type=float, help="West entrance CAD yaw, -90 deg modulo 360"
    )
    parser.add_argument("--front-xy", nargs=2, type=float)
    parser.add_argument("--motor-rpm", type=float, default=60.0)
    parser.add_argument("--blocked", action="store_true")
    parser.add_argument(
        "--trace",
        type=Path,
        default=ROOT / "tmp/four-ball-entry/integration-six-repeat/trace.jsonl",
    )
    parser.add_argument(
        "--library",
        type=Path,
        default=ROOT / "tmp/upper-path/host/libupper_arm_path.so",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    frame = snapshot(args.trace)
    guard = Clearance(args.library, {}, None)
    front = guard.field.camps[f"Front{args.trench}"].copy()
    if args.front_xy:
        front[:2] = args.front_xy
    result = generate(
        guard,
        frame,
        args.start or frame["pose"],
        args.steer_deg,
        args.trench,
        front,
        args.motor_rpm,
        args.blocked,
        entry_yaw_deg=args.entry_yaw_deg,
    )
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, allow_nan=False))
    print({k: v for k, v in result.items() if k not in ("handoff", "trajectory")})
    raise SystemExit(result["status"] != "ready")
