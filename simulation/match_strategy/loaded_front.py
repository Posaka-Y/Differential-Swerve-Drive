"""Isolated retake test. Only the basket is driven, every stored supply is dynamic.

Use the scene's original basket and ball colliders and plane-contact control.
A prescribed rigid grasp is a boundary condition, never a measure of grip force.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

from .displaced import SPIN_A, SPIN_V, home, plus, route
from .geometry import BALL, COURSE, RIM, lane, rotate, trapezoid
from .physical import DT, drive_sample, fast, joints, world_point

# Four separate loads. Each tuple contains local XY offsets, in millimetres.
CARGO = (((0, 0),), ((-70, 0),), ((-42, 0), (42, 0)), ((-45, -33), (45, -33), (0, 45)))
NAMES = ("center", "edge", "pair", "three")
SIDE = ("red", "blue")


def phases(robot, side):
    """A centered home-head grasp, carried at the same speed as the match plan."""
    g = lane(side, 0)
    q = np.array(g["arm_routes"]["pregrasp"][0][:3])
    motions = {}
    for name, key in (
        ("pregrasp", None),
        ("grip", "close_on_rim"),
        ("raise", "lift_front"),
        ("lower", "lower_front"),
        ("release_grip", "release_rim"),
        ("stow", "stow_with_supply"),
        ("over_front", "catcher_over_front"),
    ):
        seconds = g["fast_turn"][key] if key else g["fast_pre"]
        times = np.minimum(np.arange(1, math.ceil(seconds / DT - 1e-7) + 1) * DT, seconds)
        seq, _ = joints(robot, {"name": name, "i": 0, "duration": seconds}, side, q, times)
        q = seq[-1]
        motions[name] = seq
    return motions


def validate_reach(robot, motions, side, pickup=None):
    """Check the entire pre-lift projected CAD against the far edge of our own head."""
    from camp_deposit_bench import yaw_matrix

    g = lane(side, 0)
    pose = g["retake_grasp"] if pickup is None else pickup
    r = yaw_matrix(math.radians(pose[2]))
    # This transform is in the team's local frame, including on blue.
    x = pose[0]
    qseq = np.vstack((motions["pregrasp"], motions["grip"]))
    reach = max((robot.outline(q, True) @ r[0]).max() for q in qseq)
    far_edge = 7.0 - g["head"][0]
    if x + reach >= far_edge and pickup is None:
        raise ValueError("Arm would leave own head before the lift")
    # Compute the actual release point, rather than dropping directly at centre.
    q = motions["over_front"][-1]
    drop = g["turn_dock"]
    tip = yaw_matrix(math.radians(drop[2])) @ robot.tip(q) + [
        drop[0],
        drop[1],
        fast.BASE_Z,
    ]
    delta = tip - [*g["target"], 0.0]
    if not (delta[2] > robot.height + BALL and np.linalg.norm(delta[:2]) + BALL < RIM):
        raise ValueError("Release does not clear the rim")
    return {
        "prelift_head_gap_mm": round(1000 * float(far_edge - x - reach), 3),
        "before_lift_samples": len(qseq),
        "release_offset_m": delta.tolist(),
    }


def track(motions, side):
    """2 ms sample grid for a loaded transfer from our head to the opposite one."""
    g = lane(side, 0)
    start, end = g["retake_grasp"], g["place"]
    arm0 = g["arm_routes"]["lift_front"][0][1]
    n = math.ceil(g["retake_carry"] / DT)
    times = np.minimum(np.arange(1, n + 1) * DT, g["retake_carry"])
    body = drive_sample(
        {"path": [[0, *start], [1, *end]], "duration": g["retake_carry"], "name": "transport"},
        times,
    )
    rise = motions["raise"][:, 1] - arm0
    lower = motions["lower"][:, 1] - arm0
    # Use the same gripper-to-front XY offset for the entire transfer.
    x0 = 3.5 + start[0] - g["grasp"][0]
    x1 = 3.5 + end[0] - g["grasp"][0]
    ascent = np.column_stack([np.full(len(rise), x0), rise])
    across = np.column_stack([body[:, 0] + 3.5 - g["grasp"][0], np.full(n, rise[-1])])
    down = np.column_stack([np.full(len(lower), x1), lower])
    path = np.vstack([ascent, across, down])
    seconds = g["fast_turn"]["release_rim"] + g["fast_turn"]["stow_with_supply"]
    seconds += max(g["fast_turn"]["turn_for_drop"], trapezoid(math.pi / 2, 1.5, 3.0))
    seconds += g["fast_turn"]["catcher_over_front"]
    return path, math.ceil(seconds / DT)


def profile(distance, v, a):
    """Discrete rest-to-rest progress for the lift-in-place turn and transfer."""
    if distance < 1e-9:
        return np.empty(0)
    v = min(v, math.sqrt(distance * a))
    total = trapezoid(distance, v, a)
    t = np.minimum(np.arange(1, math.ceil(total / DT) + 1) * DT, total)
    return (
        np.where(
            t < v / a,
            0.5 * a * t * t,
            np.where(t < total - v / a, v * (t - 0.5 * v / a), distance - 0.5 * a * (total - t) ** 2),
        )
        / distance
    )


def offset_track(motions, side, case):
    """Measured pose drives the robot. Propagate the unknown initial error through the grip."""
    dx, dy, ex, ey = case
    g = lane(side, 0)
    truth = plus(home(g), (dx / 1000, dy / 1000))
    observed = plus(truth, (ex / 1000, ey / 1000))
    p = route(3 if side else 0, observed)
    if not p.allowed() or p.swept_front_gap(truth) < 0.005 - 1e-8:
        raise ValueError(f"unverified front path {case}")
    z0 = motions["raise"][:, 1] - g["arm_routes"]["lift_front"][0][1]
    z1 = motions["lower"][:, 1] - g["arm_routes"]["lower_front"][-1][1]

    def still(center, z, yaw):
        return np.column_stack(
            [np.full(len(z), center[0]), np.full(len(z), center[1] - g["y"]), z, np.full(len(z), yaw)]
        )

    t = profile(abs(p.angle), SPIN_V, SPIN_A)
    d = -t * p.angle
    rx, ry = np.subtract(truth, p.pickup[:2])
    arc = np.column_stack(
        [
            p.pickup[0] + rx * np.cos(d) - ry * np.sin(d),
            p.pickup[1] - g["y"] + rx * np.sin(d) + ry * np.cos(d),
            np.full_like(d, z0[-1]),
            d,
        ]
    )
    aligned = p.basket_at(p.aligned, truth)
    last = p.basket_at(g["place"], truth)
    t = profile(math.dist(aligned, last), COURSE["speed"], COURSE["accel"])
    across = still(aligned, np.full_like(t, z0[-1]), -p.angle)
    across[:, :2] += np.outer(t, np.subtract(last, aligned))
    return p, np.vstack([still(truth, z0, 0.0), arc, across, still(last, z1, -p.angle)])


def simulate(robot, side, case=None, capture=None):
    from omni.physics.tensors import create_simulation_view
    from omni.physx import get_physx_simulation_interface
    from opening_four_ball import make_stage
    from pxr import Gf, UsdPhysics, UsdUtils

    motions = phases(robot, side)
    path, wait = track(motions, side)
    if case is None:
        reach = validate_reach(robot, motions, side)
        path = np.column_stack([path[:, 0], np.zeros(len(path)), path[:, 1], np.zeros(len(path))])
    else:
        approach, path = offset_track(motions, side, case)
        reach = validate_reach(robot, motions, side, approach.pickup)
        if abs(case[0]) > 52.5:
            reach["prelift_head_gap_mm"] = None
        elif reach["prelift_head_gap_mm"] <= 0:
            raise ValueError("Pre-lift pose left the home head")
        print("loaded retake", side, case, flush=True)
    stage = make_stage()
    stage.GetPrimAtPath("/World/Pusher").SetActive(False)
    fast.plane_contact(stage)
    enemy = ("Blue", "Red")[side]
    own = ("Red", "Blue")[side]
    index = 1
    loads = []
    for i, xy in enumerate(CARGO):
        g = lane(side, i)
        initial = world_point([path[0, 0], g["y"] + path[0, 1], 0.0], side)
        f = stage.GetPrimAtPath(f"/World/Field/Baskets/Front{i + 1}")
        f.GetAttribute("xformOp:translate").Set(Gf.Vec3d(*initial))
        UsdPhysics.RigidBodyAPI(f).CreateKinematicEnabledAttr(True)
        load = []
        for dx, dy in xy:
            ball = f"{enemy}{index:02d}"
            index += 1
            pos = initial + np.array([(1 - 2 * side) * dx / 1000, (1 - 2 * side) * dy / 1000, BALL + 0.01])
            b = stage.GetPrimAtPath(f"/World/Field/Supplies/{ball}")
            b.GetAttribute("xformOp:translate").Set(Gf.Vec3d(*pos))
            load.append(ball)
        loads.append(load)
    for team in (own, enemy):
        fast.calm_contacts(stage, team + "Camp", [f"{team}{j:02d}" for j in range(1, 16)])
    cache = UsdUtils.StageCache.Get()
    cid = cache.Insert(stage)
    engine = get_physx_simulation_interface()
    if not engine.attach_stage(cid.ToLongInt()):
        raise RuntimeError("Cannot attach retake test scene")
    try:
        engine.simulate(DT, 0)
        engine.fetch_results()
        tensor = create_simulation_view("numpy", stage_id=cid.ToLongInt())

        def view(name):
            v = tensor.create_rigid_body_view("/World/Field/" + name)
            if v.count != 1:
                raise ValueError(name)
            return v

        fronts = [view(f"Baskets/Front{i + 1}") for i in range(4)]
        added = [view(f"Supplies/{own}{i + 1:02d}") for i in range(4)]
        cargo = [[view("Supplies/" + k) for k in load] for load in loads]
        ids = np.array([0], np.int32)

        def pos(obj):
            return obj.get_transforms()[0, :3].copy()

        def contained(b, center):
            p = pos(b) - center
            radial = math.hypot(p[0], p[1]) + BALL
            top = float(p[2]) + BALL
            # The mesh's bottom thickness is positive. Allow 1 mm of
            # solver penetration here, flag every escape from the rim.
            ok = radial <= RIM * math.cos(math.pi / 32) and p[2] >= BALL - 0.001 and top <= robot.height
            return bool(ok), top

        start = round(1.0 / DT)
        release = start + len(path) + wait
        result = [
            {
                "lane": i + 1,
                "load": NAMES[i],
                "rival_balls": len(load),
                "max_top_mm": 0.0,
                "inside": True,
                "contains_extra": False,
                "minimum_head_mm": 1e3,
                "max_motion_error_mm": 0.0,
            }
            for i, load in enumerate(loads)
        ]
        for k in range(release + round(1.35 / DT)):
            x, yshift, z, yaw = path[min(len(path) - 1, max(0, k - start))]
            for i, front in enumerate(fronts):
                g = lane(side, i)
                center = world_point([x, g["y"] + yshift, z], side)
                pose = np.array([[*center, 0.0, 0.0, math.sin(yaw / 2), math.cos(yaw / 2)]], dtype=np.float32)
                front.set_kinematic_targets(pose, ids)
                if k == release:
                    pt = world_point(np.r_[g["target"], 0.0] + reach["release_offset_m"], side)
                    added[i].set_transforms(np.array([[*pt, 0.0, 0.0, 0.0, 1.0]], np.float32), ids)
                    added[i].set_velocities(np.zeros((1, 6), np.float32), ids)
            engine.simulate(DT, (k + 1) * DT)
            engine.fetch_results()
            if k < start - 1:
                continue
            if capture is not None:
                capture.append(
                    (
                        fronts[0].get_transforms()[0].copy(),
                        pos(cargo[0][0]),
                        pos(added[0]) if k >= release else None,
                    )
                )
            for i, r in enumerate(result):
                g = lane(side, i)
                center = pos(fronts[i])
                rx, ry = rotate(side, center[:2])
                err = math.dist([rx, ry, center[2]], [x, g["y"] + yshift, z])
                r["max_motion_error_mm"] = max(r["max_motion_error_mm"], 1000 * err)
                margin = (
                    min(
                        rx - g["mouth"],
                        7 - g["mouth"] - rx,
                        ry - g["min_y"],
                        g["max_y"] - ry,
                    )
                    - RIM
                )
                if case is not None:
                    r["min_trench_mm"] = min(r.get("min_trench_mm", 1e3), 1000 * float(margin))
                if margin <= 0 or err > 0.001:
                    raise ValueError("Basket crossed trench or did not follow reference")
                if k >= start + len(path):
                    h = (
                        min(
                            rx - g["head"][0],
                            g["head"][1] - rx,
                            ry - g["min_y"],
                            g["max_y"] - ry,
                        )
                        - RIM
                    )
                    r["minimum_head_mm"] = min(r["minimum_head_mm"], 1000 * float(h))

                for ball in cargo[i]:
                    ok, top = contained(ball, center)
                    r["inside"] &= ok
                    r["max_top_mm"] = max(r["max_top_mm"], 1000 * top)
                if k >= release + math.ceil(0.6 / DT):
                    ok, _ = contained(added[i], center)
                    r["contains_extra"] = ok and (k == release + math.ceil(0.6 / DT) or r["contains_extra"])
        return {
            "side": SIDE[side],
            **(
                {"offset_error_mm": list(case), "turn_deg": math.degrees(approach.angle)}
                if case is not None
                else {}
            ),
            "lift_to_land_s": len(path) * DT,
            "land_to_release_s": wait * DT,
            "reach": reach,
            "tests": result,
            "success": all(t["inside"] and t["contains_extra"] and t["minimum_head_mm"] > 0 for t in result),
        }
    finally:
        engine.detach_stage()
        cache.Erase(cid)


def main():
    from drive import start_app

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument(
        "--displaced", action="store_true", help="adversarial placements including biased estimates"
    )
    args = ap.parse_args()
    app = start_app(cpu_threads=4)
    status = 1
    try:
        robot = fast.Robot(args.library.resolve())
        data = {
            "scenario": "home-head retake, plane contact, kinematic basket, free spheres",
            "dt": DT,
            "speed": COURSE["speed"],
            "accel": COURSE["accel"],
            "sides": [],
        }
        cases = (
            (
                (-45, 325, 0, 0),
                (45, -325, 0, 0),
                (-45, -325, 0, 0),
                (45, 325, 0, 0),
                (40, 300, 3, -3),
                (-40, -300, -3, 3),
                (80, -250, 0, 0),
                (500, 300, 0, 0),
                (1338, -300, 0, 0),
                (2000, 300, 0, 0),
                (2600, -325, 0, 0),
                (2600, 325, 0, 0),
            )
            if args.displaced
            else (None,)
        )
        for case in cases:
            for side in (0, 1):
                data["sides"].append(simulate(robot, side, case))
                args.out.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        status = int(not all(s["success"] for s in data["sides"]))
    except Exception:  # noqa: BLE001 - Kit exits on close before reporting an uncaught error
        import traceback

        traceback.print_exc()
    finally:
        app.close(exit_code=status)


if __name__ == "__main__":
    main()
