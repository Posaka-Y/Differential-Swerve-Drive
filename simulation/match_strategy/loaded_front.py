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


def validate_reach(robot, motions, side):
    """Check the entire pre-lift projected CAD against the far edge of our own head."""
    from camp_deposit_bench import yaw_matrix

    g = lane(side, 0)
    pose = g["retake_grasp"]
    r = yaw_matrix(math.radians(pose[2]))
    # This transform is in the team's local frame, including on blue.
    x = pose[0]
    qseq = np.vstack((motions["pregrasp"], motions["grip"]))
    reach = max((robot.outline(q, True) @ r[0]).max() for q in qseq)
    far_edge = 7.0 - g["head"][0]
    if x + reach >= far_edge:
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


def simulate(robot, side):
    from omni.physics.tensors import create_simulation_view
    from omni.physx import get_physx_simulation_interface
    from opening_four_ball import make_stage
    from pxr import Gf, UsdPhysics, UsdUtils

    motions = phases(robot, side)
    reach = validate_reach(robot, motions, side)
    path, wait = track(motions, side)
    stage = make_stage()
    stage.GetPrimAtPath("/World/Pusher").SetActive(False)
    fast.plane_contact(stage)
    enemy = ("Blue", "Red")[side]
    own = ("Red", "Blue")[side]
    index = 1
    loads = []
    for i, xy in enumerate(CARGO):
        g = lane(side, i)
        initial = world_point([path[0, 0], g["y"], 0.0], side)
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
            x, z = path[min(len(path) - 1, max(0, k - start))]
            for i, front in enumerate(fronts):
                g = lane(side, i)
                center = world_point([x, g["y"], z], side)
                pose = np.array([[*center, 0.0, 0.0, 0.0, 1.0]], dtype=np.float32)
                front.set_kinematic_targets(pose, ids)
                if k == release:
                    pt = world_point(np.r_[g["target"], 0.0] + reach["release_offset_m"], side)
                    added[i].set_transforms(np.array([[*pt, 0.0, 0.0, 0.0, 1.0]], np.float32), ids)
                    added[i].set_velocities(np.zeros((1, 6), np.float32), ids)
            engine.simulate(DT, (k + 1) * DT)
            engine.fetch_results()
            if k < start - 1:
                continue
            for i, r in enumerate(result):
                g = lane(side, i)
                center = pos(fronts[i])
                rx, ry = rotate(side, center[:2])
                err = math.dist([rx, ry, center[2]], [x, g["y"], z])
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
            "sides": [simulate(robot, k) for k in (0, 1)],
        }
        args.out.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        status = int(not all(s["success"] for s in data["sides"]))
    except Exception:  # noqa: BLE001 - Kit exits on close before reporting an uncaught error
        import traceback

        traceback.print_exc()
    finally:
        app.close(exit_code=status)


if __name__ == "__main__":
    main()
