"""Offline Front3 comparison. Run from repository root in the Isaac Python env.
No motion I/O. Angles in degrees, distances in metres. Static CAD feasibility only.
"""

import argparse
import json
import math
import multiprocessing as mp

import numpy as np
from camp_deposit_bench import HEIGHT, RIM, Dock, yaw_matrix
from front_carry import BASE_Z, ROOT, Clearance, Leg, snapshot
from upper_motion import LINKS

OUT = ROOT / "tmp/front-sequences"
Y = 2.481
PLACE = np.array([4.838, Y, 0.0])
START = np.array([1.462, Y, 90.0])
X_GRID = (2.15, 2.50, 3.50, 4.00)
OFFSETS = (-0.33, -0.25, -0.20, -0.10, 0.0, 0.10, 0.20, 0.25, 0.33)
# Facing toward the target is 90 degrees CAD; 110 degrees looks 20 degrees left.
MODES = {"rear": -90, "flip": -90, "front": 90, "oblique": 110}


def setup():
    global guard, leg, body, stow
    guard = Clearance(ROOT / "tmp/upper-path/host/libupper_arm_path.so", {}, None)
    frame = snapshot(ROOT / "tmp/four-ball-entry/integration-six-repeat/trace.jsonl")
    leg = Leg(guard, frame, {"front_xyz_m": [3.5, Y, 0.0]}, 3, "Red12")
    body, stow = guard.motion.body, guard.stowed


def grip(front, yaw, bearing):
    # Vary the point on the rim so the gripper stays radial. The physical TCP
    # and force direction still require bench calibration.
    rot = yaw_matrix(math.radians(yaw))
    direction = yaw_matrix(math.radians(bearing))[:, 0]
    rim = front - RIM * direction + [0, 0, HEIGHT]
    theta = (bearing - yaw) % 360 - 360
    q = np.array([math.radians(theta), 0.0, -0.04, 0.0])
    tip = body.world(q)[LINKS[-1]][:3, 3]
    pose = np.r_[(rim - rot @ tip)[:2], yaw]
    origin = np.r_[pose[:2], BASE_Z]
    prev, routes = stow, []
    for z in (0.15, 0.0, 0.03):
        target = rot.T @ (rim + [0, 0, z] - origin)
        route = guard.motion.planner.plan(prev, target)
        if (
            not route
            or np.linalg.norm(body.world(route[-1])[LINKS[-1]][:3, 3] - target) > 1e-4
        ):
            raise ValueError("grip IK")
        routes.append(route)
        prev = route[-1]
    return pose, routes


def finish(pose, pre, yaw, *, square_dock=False):
    m = guard.motion
    camps = np.vstack((leg.other_camps, PLACE))
    reset = m.planner.plan(pre, body.world(stow)[LINKS[-1]][:3, 3])
    if not reset:
        raise ValueError("reset IK")
    leg.arm(pose, reset, None, 0.0, camps, "reset")
    q = np.asarray(reset[-1])
    # Shared fixed field release point, 55 mm west of the intended centre.
    if square_dock and yaw != 90:
        head_on = np.r_[pose[:2], 90.0]
        leg.drive(pose, head_on, q, None, 0.0, camps, "square up")
        pose, yaw = head_on, 90
    short = 0.035 if square_dock else 0.055
    dock = np.array([PLACE[0] - 0.485 - short, Y + (0.060 if yaw == -90 else 0.0), yaw])
    leg.drive(pose, dock, q, None, 0.0, camps, "dock")
    rot = yaw_matrix(math.radians(yaw))
    xyz = np.r_[dock[:2], BASE_Z]
    m.dock = Dock(xyz, rot)
    target = np.r_[(rot.T @ (PLACE - xyz - [short, 0, 0]))[:2], m.ball_local(q)[2]]
    drop = list(m.catcher_route(q, target))
    leg.arm(dock, drop, None, 0.0, camps, "deposit")
    release = m.ball_world(np.asarray(drop[-1]))
    assert np.linalg.norm(release[:2] - [PLACE[0] - short, Y]) < 0.00001
    leg.held = None
    leg.arm(dock, drop[::-1], None, 0.0, camps, "retract")
    leg.drive(dock, [START[0], Y, yaw], q, None, 0.0, camps, "exit")
    return release.tolist()


def recenter(goal, front, yaw, bearing, lift, final_bearing):
    """Translate the basket along a line while rotating it with the theta axis.
    The chassis follows the exact tip offset with fixed heading. The first
    and last 4 mm are also checked. Samples do not validate servo tracking.
    """
    end, (_, close2, lift2) = grip(PLACE, yaw, final_bearing)
    qa, qb = map(np.asarray, (lift[-1], lift2[-1]))
    if abs(qa[0] - qb[0]) > math.pi or np.max(abs(qa[1:] - qb[1:])) > 1e-4:
        raise ValueError("discontinuous arm")
    rot = yaw_matrix(math.radians(yaw))
    travel = np.linalg.norm(PLACE - front) + 1.6 * abs(qa[0] - qb[0])
    n = math.ceil(travel / 0.004)
    for i in range(n + 1):
        u = i / n
        q = qa * (1 - u) + qb * u
        basket = front * (1 - u) + PLACE * u
        axis = yaw_matrix(math.radians(bearing * (1 - u) + final_bearing * u))[:, 0]
        xyz = (
            basket
            - axis * RIM
            + [0, 0, HEIGHT + 0.03]
            - rot @ body.world(q)[LINKS[-1]][:3, 3]
        )
        pose = np.r_[xyz[:2], yaw]
        assert abs(xyz[2] - BASE_Z) < 1e-4
        if i in (0, n):
            assert np.linalg.norm(pose - (goal if i == 0 else end)) < 1e-4
        reasons = leg.clear(pose, q, travel / (2 * n), basket, 0.03, leg.other_camps)
        if reasons:
            raise RuntimeError("recenter: " + str(reasons))
    return end, close2, lift2


def camera_transfer(goal, pre, cs, yaw, bearing, extension=0.295):
    # Opposite tip, biased to see past the supply. Keep the chassis fixed.
    bias = -12 if yaw == -90 else 12
    theta = (180 - yaw + bearing + bias) % 360 - 360
    pose = np.array([np.deg2rad(theta), 0.199999, extension, 0.0])
    result = {"theta": theta}
    prev = stow
    for label, end in [("inspect", pose), ("transfer", np.asarray(pre[-1]))]:
        tip = body.world(end)[LINKS[-1]][:3, 3]
        route = guard.motion.planner.plan(prev, tip)
        if not route or np.linalg.norm(end - route[-1]) > 0.0001:
            raise ValueError(label + " IK")
        result[label] = leg.arm(goal, route, None, 0.0, cs, label)["estimate_s"]
        prev = route[-1]
    return result


def trial(args, *, square_dock=False):
    mode, x, dy, adaptive, camera, extension = args
    yaw = MODES[mode]
    front = np.array([x, Y + dy, 0.0])
    leg.held = "Red12"
    cs = np.vstack((leg.other_camps, front))
    row = {
        "extension": extension,
        "camera": camera,
        "adaptive": adaptive,
        "mode": mode,
        "x": x,
        "dy": dy,
        "attempts": [],
    }
    pivot = START.copy()
    try:
        if mode == "flip" or (square_dock and yaw != 90):
            pivot[0] = max(START[0], x - 0.75) if square_dock else x - 0.75
            leg.drive(START, pivot, stow, None, 0.0, cs, "search")
        if yaw != 90:
            leg.drive(pivot, [*pivot[:2], yaw], stow, None, 0.0, cs, "turn")
        pivot[2] = yaw
    except RuntimeError as err:
        row["error"] = str(err)
        return row
    # Start with minimal lateral displacement. Do not treat one failed IK as
    # proof that the basket cannot be grasped.
    bearings = [-10, -3, -18] if yaw == 90 else [0, -10, 10, -18, 18]
    if adaptive:
        bearings = [-3, -10, -18, -24] if yaw == 90 else [0, -10, 10, -18, 18]
    if extension != 0.295:
        bearings = [0, -10, 10, -18, 18, -22, 22, -25]
    if square_dock:
        bearings = [
            b
            for b in [-25, -22, -18, -10, -5, -3, 0, 3, 6, 10, 14, 18, 21, 22]
            if b - yaw <= -93
        ]
    for bearing in sorted(
        bearings, key=lambda b: abs(dy - 0.652 * math.sin(math.radians(b)))
    ):
        leg.held = "Red12"
        result = {"bearing": bearing}
        row["attempts"].append(result)
        try:
            goal, (pre, close, lift) = grip(front, yaw, bearing)
            result["goal"] = goal.tolist()
            leg.drive(pivot, goal, stow, None, 0.0, cs, "approach")
            if camera:
                result.update(camera_transfer(goal, pre, cs, yaw, bearing, extension))
            else:
                result["pre_s"] = leg.arm(goal, pre, None, 0.0, cs, "pregrasp")[
                    "estimate_s"
                ]
            result["close_s"] = leg.arm(
                goal, close, None, 0.0, leg.other_camps, "close"
            )["estimate_s"]
            leg.arm(goal, lift, front, 0.0, leg.other_camps, "lift")
            place = goal + PLACE - front
            final_bearing = -3 if yaw == 90 else 0
            if adaptive and bearing != final_bearing:
                place, close, lift = recenter(
                    goal, front, yaw, bearing, lift, final_bearing
                )
                pre = [close[0]]
            else:
                leg.drive(
                    goal,
                    place,
                    np.asarray(lift[-1]),
                    front[:2] - goal[:2],
                    0.03,
                    leg.other_camps,
                    "transport",
                )
            leg.arm(place, lift[::-1], PLACE, 0.0, leg.other_camps, "lower")
            leg.arm(place, close[::-1], None, 0.0, leg.other_camps, "release")
            result["placed"] = True
            result["release"] = finish(
                place, np.asarray(pre[-1]), yaw, square_dock=square_dock
            )
            row["passed"] = True
            break
        except (RuntimeError, ValueError) as err:
            result["error"] = str(err)
    return row


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--adaptive", action="store_true")
    parser.add_argument("--camera", action="store_true")
    parser.add_argument("--refine", action="store_true")
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    camera = args.camera or args.refine or args.holdout
    adaptive = args.adaptive or camera
    if camera:
        MODES["oblique25"] = 115
    filename = (
        "transfer.jsonl"
        if camera
        else ("adaptive.jsonl" if adaptive else "trials.jsonl")
    )
    setup()
    jobs = [
        (mode, x, dy, adaptive, camera, 0.295)
        for x in X_GRID
        for dy in OFFSETS
        for mode in MODES
    ]
    if args.refine:
        filename = "refine.jsonl"
        jobs = [
            ("oblique25", x, dy, True, True, r)
            for x in X_GRID
            for dy in (*OFFSETS, -0.3, 0.3)
            for r in (0.300, 0.304)
        ]
    if args.holdout:
        filename = "holdout.jsonl"
        rng = np.random.default_rng(13512)
        jobs = [
            (
                "oblique25",
                rng.uniform(2.15, 4.0),
                rng.uniform(-0.25, 0.25),
                True,
                True,
                0.304,
            )
            for _ in range(60)
        ]
    # Linux fork shares read-only mesh data. No USD operations in workers.
    with mp.get_context("fork").Pool(10) as pool, (OUT / filename).open("w") as log:
        for row in pool.imap_unordered(trial, jobs):
            print(json.dumps(row), file=log, flush=True)
