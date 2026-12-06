"""Compare three yaw schedules at the same trench and grasp pose."""

import argparse
import ctypes
import itertools
import json
import math
import traceback
from pathlib import Path
from time import perf_counter

import numpy as np
from drive import (
    DEFAULT_LIBRARY,
    DEFAULT_URDF,
    DT,
    LOWERED_LIDAR_ASSET,
    chassis_heading,
    open_bench,
    start_app,
)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIELD = HERE / "fields/kantou_haru_robocon_2027.usda"


def courses(out):
    from trench_entry import (
        Clearance,
        align_modules,
        approach_clear,
        clear_curve,
        docking_goals,
        snapshot,
        solve,
    )

    guard = Clearance(ROOT / "tmp/upper-path/host/libupper_arm_path.so", {}, None)
    frame = snapshot(ROOT / "tmp/four-ball-entry/integration-six-repeat/trace.jsonl")
    start = [*frame["pose"][:2], 85.0]
    camps = dict(guard.field.camps)
    camps["RedCamp"] = frame["basket"][:3]
    balls = dict(guard.field.supplies)
    balls.update(frame["balls"])
    obstacles = np.array([p for k, p in balls.items() if k not in frame["stored"]])
    baskets = np.array(list(camps.values()))
    # Apply the actual opening layout as a USD reference layer in physics too.
    from pxr import Gf, Usd, UsdGeom

    stage = Usd.Stage.CreateNew(str(out / "field.usda"))
    root = stage.DefinePrim("/Field", "Xform")
    root.GetReferences().AddReference(str(FIELD))
    stage.SetDefaultPrim(root)
    for key, xyz in {**frame["balls"], "RedCamp": frame["basket"][:3]}.items():
        group = "Baskets" if key == "RedCamp" else "Supplies"
        xf = UsdGeom.Xformable(stage.GetPrimAtPath(f"/Field/{group}/{key}"))
        op = next(
            x
            for x in xf.GetOrderedXformOps()
            if x.GetOpType() == UsdGeom.XformOp.TypeTranslate
        )
        op.Set(Gf.Vec3d(*xyz))
    stage.GetRootLayer().Save()
    trials = []
    for goal, hand in docking_goals(guard, camps["Front3"]):
        if goal[2] == start[2]:
            continue
        for off in (0.0, -0.09, 0.09):
            plans = []
            for mode in ("before", "after", "near"):
                y = 2.481 + off
                angle = start[2]
                target = goal[2]
                # Same spatial waypoints; yaw finishes before entry, during
                # entry-to-dock travel, or at the very end, respectively.
                yaws = {
                    "before": [target] * 3,
                    "after": [angle, angle, target],
                    "near": [angle] * 3,
                }[mode]
                pts = [
                    start,
                    [1.82, y, yaws[0]],
                    [1.962, y, yaws[1]],
                    [2.55, y, yaws[2]],
                    goal,
                ]
                t = perf_counter()
                try:
                    p = solve(pts, 60.0)
                except ValueError:
                    break
                if not clear_curve(guard, p, obstacles, baskets) or not approach_clear(
                    guard, goal, hand["pregrasp_waypoints"], obstacles, baskets
                ):
                    break
                align_modules(p, np.full(3, -np.pi / 2), 60.0)
                plans.append(
                    {
                        "mode": mode,
                        "points": pts,
                        "trajectory": p,
                        "hand": hand,
                        "planning_s": perf_counter() - t,
                    }
                )
            if len(plans) == 3:
                (out / "plans.json").write_text(json.dumps(plans))
                return
        trials.append(goal[2])
    raise RuntimeError(f"No comparable set: {trials}")


def run(plan, out):
    from camp_deposit_bench import yaw_matrix
    from keyboard_arm import KeyboardArm
    from omni.physx import get_physx_interface
    from pxr import Sdf
    from scipy.spatial.transform import Rotation
    from upper_motion import LINKS, link_paths

    p = plan["trajectory"]
    start = np.array(plan["points"][0])
    goal = np.array(plan["points"][-1])
    arm = KeyboardArm(DEFAULT_URDF, LOWERED_LIDAR_ASSET)
    route = np.array(plan["hand"]["pregrasp_waypoints"])
    arm.home = route[0].copy()
    tvec = np.array(p["sample_t_s"])
    ref = np.array(p["pose_xy_rad"])
    ff = np.gradient(ref, tvec, axis=0)
    rot = yaw_matrix(math.radians(start[2]))[:2, :2]
    target = np.array(plan["hand"]["rim_xyz_m"]) + [0, 0, 0.15]
    settle = 0
    done = None
    hist = []
    with open_bench(
        LOWERED_LIDAR_ASSET,
        DEFAULT_LIBRARY,
        course_usd=out / "field.usda",
        map_start=start,
        round_treads=True,
        initial_steer_deg=-90.0,
        arm=arm,
    ) as b:
        physics = get_physx_interface()
        tippath = str(link_paths(Sdf.Path("/World/Robot"))[LINKS[-1]])

        def read_body(path):
            pose = physics.get_rigidbody_transformation(path)
            if not pose["ret_val"]:
                raise ValueError(f"Missing PhysX body {path}")
            return np.array(pose["position"]), np.array(pose["rotation"])

        pre = p["presteer"]
        duration = pre["duration_s"]
        cmd = (0.0, 0.0, 0.0)
        for i in range(int((duration + tvec[-1] + 12) / DT)):
            t = i * DT
            if i % 10 == 0:
                xyz = b.articulation.get_root_transforms()[0, :3]
                xy = start[:2] + rot @ xyz[:2]
                angle = math.radians(chassis_heading(b.articulation, 0.0)[0] + start[2])
                v = b.articulation.get_root_velocities()[0]
                clock = np.clip(t - duration, 0, tvec[-1])
                desired = np.array([np.interp(clock, tvec, col) for col in ref.T])
                speed = (
                    np.array([np.interp(clock, tvec, col) for col in ff.T])
                    if 0 < t - duration < tvec[-1]
                    else np.zeros(3)
                )
                err = desired - np.r_[xy, angle]
                err[2] = math.remainder(err[2], math.tau)
                speed += err * [1.6, 1.6, 2.0]
                cmd = (
                    *np.clip(yaw_matrix(-angle)[:2, :2] @ speed[:2], -0.6, 0.6),
                    np.clip(speed[2], -1.5, 1.5),
                )
                settled = (
                    t >= duration + tvec[-1]
                    and np.linalg.norm(xy - goal[:2]) < 0.025
                    and abs(err[2]) < math.radians(3)
                    and np.linalg.norm(v[:2]) < 0.05
                    and abs(v[5]) < 0.08
                )
                settle = settle + 1 if settled else 0
                if settle >= 30 and done is None:
                    done = t
                if done is not None:
                    # Actual joint position control and the production approach waypoints.
                    elapsed = t - done
                    q = route[0]
                    for a, z in itertools.pairwise(route):
                        span = max(
                            0.01, 1.5 * np.max(abs(z - a) / np.r_[arm.speed, 0.15])
                        )
                        f = min(1.0, elapsed / span)
                        q = a + (z - a) * f * f * (3 - 2 * f)
                        elapsed -= span
                        if elapsed <= 0:
                            break
                    arm.target[:] = q
                    arm.apply_target()

                tip_sim, _ = read_body(tippath)
                basket_sim, basket_rot = read_body("/World/Course/Baskets/Front3")
                tip = np.r_[start[:2] + rot @ tip_sim[:2], tip_sim[2]]
                measured = basket_sim + Rotation.from_quat(basket_rot).apply(
                    [-0.1475, 0, 0.50]
                )
                target = np.r_[start[:2] + rot @ measured[:2], measured[2]]
                hist.append(
                    [
                        t,
                        *xy,
                        angle,
                        *tip,
                        np.linalg.norm(v[:2]),
                        *arm.position(),
                        *target,
                    ]
                )
                if done is not None and elapsed >= 0.5:
                    break
            if t < duration:
                f = t / duration
                a = np.asarray(pre["start_rad"])
                z = np.asarray(pre["end_rad"])
                # module target layout is per wheel (angle, angular rate, angular acceleration, wheel rpm).
                vec = np.column_stack(
                    [
                        np.rad2deg(a + (z - a) * f * f * (3 - 2 * f)),
                        np.rad2deg((z - a) * 6 * f * (1 - f) / duration),
                        np.rad2deg((z - a) * 6 * (1 - 2 * f) / duration**2),
                        np.zeros(3),
                    ]
                )
                b.plant.step_module_targets(
                    vec.astype("float32").ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                )
                b.advance()
            else:
                b.step(cmd)
    return {
        "mode": plan["mode"],
        "settled_s": done,
        "pregrasp_error_m": float(np.linalg.norm(np.array(hist[-1][4:7]) - target)),
        "history": np.asarray(hist, dtype=float).tolist(),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["plan", "run"])
    p.add_argument("output", type=Path)
    args = p.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.action == "plan":
        courses(out)
    else:
        app = start_app(cpu_threads=2)
        try:
            for plan in json.loads((out / "plans.json").read_text()):
                result = run(plan, out)
                (out / (plan["mode"] + ".json")).write_text(
                    json.dumps(result, allow_nan=False)
                )
                print(plan["mode"], result["settled_s"], flush=True)
        except Exception:
            traceback.print_exc()
            app.close(exit_code=1)
            raise
        app.close()
