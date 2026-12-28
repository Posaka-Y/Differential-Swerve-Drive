"""3-wheel PhysX (Isaac Sim) runner for post-trench-entry displaced basket recovery.

Uses the repository's production 3-wheel swerve controller (`FirmwareControl`, `SwervePlant`,
`RollerContact`), lowered-LiDAR USD articulation (`LOWERED_LIDAR_ASSET`), F405 upper-body
arm path (`libupper_arm_path.so` + `KeyboardArm`), real field/basket colliders, and
dynamic PhysX cargo balls.
"""

from __future__ import annotations

import ctypes as ct
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

# Ensure simulation/isaac_sim is importable for drive, opening_four_ball, etc.
ISAAC_DIR = Path(__file__).resolve().parents[1]
if str(ISAAC_DIR) not in sys.path:
    sys.path.insert(0, str(ISAAC_DIR))

from simulation.match_strategy.displaced import head_gap, home, minus, plus, trench_gap, turn
from simulation.match_strategy.geometry import BALL, LANES, RIM, STOWED, transform, walls_gap
from tools.localization.core import rotate

from .config import TrialConfig
from .perception import ScanReport, run_lidar_remeasurement
from .planner import (
    JAW_RADIAL_WINDOW_MM,
    JAW_TANGENT_WINDOW_DEG,
    MAX_TILT_DEG,
    MIN_WOOD_CLEARANCE_M,
    PHASE_LABELS_JA,
    PREGRASP_XY_TOL_M,
    PREGRASP_YAW_TOL_DEG,
    Phase,
    build_grasp_and_exit_segments,
    build_safe_abort_segments,
    build_scan_segments,
    plan_recovery_from_estimate,
    sample_arm_route,
)

DT = 0.002  # 500 Hz PhysX step (matching four_ball_physx.DT & rolling/chassis.py)
BASE_Z = 0.0338
BASKET_HEIGHT_M = 0.245


class ArmPose(ct.Structure):
    _fields_ = [("theta", ct.c_float), ("z", ct.c_float), ("r", ct.c_float), ("gripper", ct.c_float)]


def load_arm_lib(path: Path):
    """Load libupper_arm_path.so for F405 self-collision and segment sampling."""
    if not path.is_file():
        return None, None
    lib = ct.CDLL(str(path))
    lib.arm_segment_clear.argtypes = [ArmPose, ArmPose]
    lib.arm_segment_clear.restype = ct.c_bool
    lib.arm_segment_sample.argtypes = [ArmPose, ArmPose, ct.c_float, ct.c_float, ct.POINTER(ArmPose)]
    lib.arm_segment_sample.restype = ct.c_bool
    return lib, ArmPose


class ThreeWheelDriver:
    """3-wheel physical drive wrapper around FirmwareControl + SwervePlant + RollerContact + KeyboardArm."""

    def __init__(self, control_lib: Path, start_pose: np.ndarray, start_arm: np.ndarray):
        self.control_lib = control_lib
        self.start_pose = np.asarray(start_pose, dtype=float)
        self.start_arm = np.asarray(start_arm, dtype=float)
        self.controller = None
        self.art = None
        self.plant = None
        self.contact = None
        self.upper = None
        self.yaw = float(self.start_pose[2])
        self.peak_xy_err_m = 0.0
        self.peak_yaw_err_rad = 0.0
        self.peak_tilt_rad = 0.0
        self.peak_current_raw = 0.0

    def mount(self, stage):
        from drive import DEFAULT_URDF, LOWERED_LIDAR_ASSET, prepare_robot
        from keyboard_arm import KeyboardArm
        from odom_roller_contact import prepare_contacts
        from pxr import Gf, PhysxSchema, UsdGeom, UsdPhysics, UsdShade

        self.floor = stage.GetPrimAtPath("/World/GroundContact")
        if not self.floor:
            raise ValueError("GroundContact plane missing from stage")
        root = UsdGeom.Xform.Define(stage, "/World/Drive")
        root.GetPrim().GetReferences().AddReference(str(LOWERED_LIDAR_ASSET))
        body, self.geometry, self.zeros, self.signs, self.names, z, treads = prepare_robot(
            stage, root.GetPrim(), round_treads=True, solver_iterations=(16, 4)
        )
        self.body_path = str(body.GetPath())
        self.rollers = prepare_contacts(stage, root)
        self.upper = KeyboardArm(DEFAULT_URDF, LOWERED_LIDAR_ASSET)
        self.upper.home[:3] = self.start_arm
        self.upper.speed[:] = [3.0, 0.35, 0.35]
        self.upper.configure(root.GetPrim())
        root.AddTranslateOp().Set(Gf.Vec3d(float(self.start_pose[0]), float(self.start_pose[1]), z))

        surface = UsdShade.Material.Define(stage, "/World/Tread")
        mat = UsdPhysics.MaterialAPI.Apply(surface.GetPrim())
        mat.CreateStaticFrictionAttr(0.45)
        mat.CreateDynamicFrictionAttr(0.45)
        PhysxSchema.PhysxMaterialAPI.Apply(surface.GetPrim()).CreateFrictionCombineModeAttr("average")
        for tread in treads:
            UsdShade.MaterialBindingAPI.Apply(tread).Bind(surface, materialPurpose="physics")

    def begin(self, tensor):
        from drive import FirmwareControl, SwervePlant
        from odom_roller_contact import RollerContact

        self.art = tensor.create_articulation_view(self.body_path)
        self.controller = FirmwareControl(self.control_lib, self.geometry)
        self.plant = SwervePlant(self.art, self.controller, self.zeros, self.signs, self.names)
        self.contact = RollerContact(tensor, self.art, self.rollers, self.floor, 0.45)
        self.upper.bind(self.plant)
        self.yaw = float(self.start_pose[2])

        pos = self.art.get_dof_positions().copy()
        for (steer, _), zero, sign in zip(self.plant.dofs, self.zeros, self.signs):
            pos[0, steer] = sign * math.remainder(-math.radians(zero), 2.0 * math.pi)
        self.art.set_dof_positions(pos, self.plant.indices)
        self.art.set_dof_velocities(np.zeros_like(pos), self.plant.indices)

        base = self.art.get_root_transforms().copy()
        base[0, :2] = self.start_pose[:2]
        base[0, 2] = BASE_Z
        base[0, 3:] = Rotation.from_euler("z", self.yaw).as_quat()
        self.art.set_root_transforms(base, self.plant.indices)
        self.art.set_root_velocities(np.zeros((1, 6), np.float32), self.plant.indices)

    def state(self) -> tuple[np.ndarray, np.ndarray]:
        root = self.art.get_root_transforms()[0]
        roll, pitch, h = Rotation.from_quat(root[3:]).as_euler("xyz")
        self.peak_tilt_rad = max(self.peak_tilt_rad, math.hypot(roll, pitch))
        self.yaw += math.remainder(h - self.yaw, math.tau)
        vel = self.art.get_root_velocities()[0]
        return (
            np.array([float(root[0]), float(root[1]), self.yaw], dtype=float),
            np.array([float(vel[0]), float(vel[1]), float(vel[5])], dtype=float),
        )

    def arm_position(self) -> np.ndarray:
        return np.asarray(self.upper.position()[:3], dtype=float)

    def wheels_state(self) -> list[list[float]]:
        q = self.art.get_dof_positions()[0]
        return [
            [round(math.radians(zero) + float(q[steer]) * sign, 4), round(float(q[wheel]), 4)]
            for (steer, wheel), sign, zero in zip(self.plant.dofs, self.signs, self.zeros)
        ]

    def step(self, ref_pose: np.ndarray, ref_vel: np.ndarray, arm_goal: np.ndarray):
        p, v = self.state()
        err = ref_pose - p
        err[2] = math.remainder(float(err[2]), math.tau)
        self.peak_xy_err_m = max(self.peak_xy_err_m, float(np.linalg.norm(err[:2])))
        self.peak_yaw_err_rad = max(self.peak_yaw_err_rad, abs(float(err[2])))

        cmd = ref_vel + np.array([4.5, 4.5, 4.5], dtype=float) * err
        lin_norm = float(np.linalg.norm(cmd[:2]))
        if lin_norm > 1.05:
            cmd[:2] *= 1.05 / lin_norm
        cmd[2] = float(np.clip(cmd[2], -2.2, 2.2))
        cmd[:2] = rotate(cmd[:2], -p[2])

        # Apply measured 8.8 mm Z gravity compensation (matching rolling/chassis.py)
        self.upper.target[:3] = np.clip(arm_goal + np.array([0.0, 0.0088, 0.0]), *self.upper.limits[:3].T)
        self.upper.apply_target()

        joints = self.plant.read_joints()
        heading = np.degrees([p[2], v[2]])
        sub_steps = max(1, round(DT / 0.001))
        currents = [list(self.controller.currents(cmd, joints, heading)) for _ in range(sub_steps)]
        peak = self.plant.apply_currents(np.mean(currents, axis=0))
        self.peak_current_raw = max(self.peak_current_raw, float(peak))
        self.contact.apply(DT)

    def close(self):
        if self.controller is not None:
            self.controller.close()
            self.controller = None


def _ball_contained(ball_xyz: np.ndarray, basket_xyz: np.ndarray) -> bool:
    rel = ball_xyz - basket_xyz
    radial = math.hypot(float(rel[0]), float(rel[1])) + BALL
    top = float(rel[2]) + BALL
    return bool(radial <= RIM * math.cos(math.pi / 32.0) and float(rel[2]) >= BALL - 0.002 and top <= BASKET_HEIGHT_M)


def run_single_trial_in_stage(
    cfg: TrialConfig,
    control_lib: Path,
    arm_lib_path: Path,
    trace_out: Path | None = None,
) -> dict:
    """Execute one full 3-wheel PhysX trial inside an active Isaac Sim Kit process."""
    import fast_four_ball as fast
    from omni.physics.tensors import create_simulation_view
    from omni.physx import get_physx_simulation_interface
    from opening_four_ball import make_stage
    from pxr import Gf, UsdPhysics, UsdUtils

    t_wall0 = time.perf_counter()
    g = LANES[cfg.lane_index]
    ar = g["arm_routes"]
    stowed_arm = np.array(ar["pregrasp"][0][:3], dtype=float)
    stage_pose = np.array([g["stage"][0], g["stage"][1], math.radians(g["stage"][2])], dtype=float)

    true_basket_xy = plus(home(g), (cfg.dx_mm * 0.001, cfg.dy_mm * 0.001))
    basket_yaw_rad = math.radians(cfg.yaw_deg)

    arm_lib, pose_cls = load_arm_lib(arm_lib_path)

    # Build clean USD stage with field + ground plane + 3-wheel robot + basket + cargo balls
    stage = make_stage()
    stage.GetPrimAtPath("/World/Pusher").SetActive(False)
    fast.plane_contact(stage)

    # Move all unused supply balls outside the trench so only configured cargo balls interact
    active_ball_names = [f"Blue{i + 1:02d}" for i in range(len(cfg.cargo_balls))]
    park_idx = 0
    for team in ("Red", "Blue"):
        for j in range(1, 16):
            bname = f"{team}{j:02d}"
            prim = stage.GetPrimAtPath(f"/World/Field/Supplies/{bname}")
            if not prim:
                continue
            if bname in active_ball_names:
                k = active_ball_names.index(bname)
                bx, by = cfg.cargo_balls[k]
                # Rotate local cargo offset by basket yaw
                rx, ry = turn((bx * 0.001, by * 0.001), basket_yaw_rad)
                prim.GetAttribute("xformOp:translate").Set(
                    Gf.Vec3d(true_basket_xy[0] + rx, true_basket_xy[1] + ry, BALL + 0.012)
                )
            else:
                prim.GetAttribute("xformOp:translate").Set(
                    Gf.Vec3d(9.5 + 0.12 * (park_idx % 8), 0.5 + 0.12 * (park_idx // 8), 0.05)
                )
                park_idx += 1

    # Position active Front basket (kinematic when resting or held by virtual grasp constraint)
    active_front_name = f"Front{cfg.lane_index + 1}"
    for i in range(4):
        fprim = stage.GetPrimAtPath(f"/World/Field/Baskets/Front{i + 1}")
        if not fprim:
            continue
        UsdPhysics.RigidBodyAPI(fprim).CreateKinematicEnabledAttr(True)
        if i == cfg.lane_index:
            fprim.GetAttribute("xformOp:translate").Set(Gf.Vec3d(true_basket_xy[0], true_basket_xy[1], 0.0))
        else:
            # Keep other lanes' fronts out of the active lane
            other_g = LANES[i]
            fprim.GetAttribute("xformOp:translate").Set(Gf.Vec3d(3.5, other_g["y"], 0.0))

    for team in ("Red", "Blue"):
        fast.calm_contacts(stage, team + "Camp", [f"{team}{j:02d}" for j in range(1, 16)])

    driver = ThreeWheelDriver(control_lib, stage_pose, stowed_arm)
    driver.mount(stage)

    # Filter direct PhysX collision between the robot articulation (all descendant colliders)
    # and the virtually-grasped kinematic basket using UsdPhysics.CollisionGroup.
    # Dynamic cargo balls still collide fully with the basket mesh, and the chassis collides
    # with the floor and all timber walls.
    active_front_prim = stage.GetPrimAtPath(f"/World/Field/Baskets/{active_front_name}")
    drive_prim = stage.GetPrimAtPath("/World/Drive")
    if active_front_prim and drive_prim:
        g_robot = UsdPhysics.CollisionGroup.Define(stage, "/World/CollisionGroupRobot")
        g_robot.GetCollidersCollectionAPI().CreateIncludesRel().AddTarget(drive_prim.GetPath())
        g_basket = UsdPhysics.CollisionGroup.Define(stage, "/World/CollisionGroupBasket")
        g_basket.GetCollidersCollectionAPI().CreateIncludesRel().AddTarget(active_front_prim.GetPath())
        g_basket.CreateFilteredGroupsRel().AddTarget(g_robot.GetPath())
        g_robot.CreateFilteredGroupsRel().AddTarget(g_basket.GetPath())

    cache = UsdUtils.StageCache.Get()
    cid = cache.Insert(stage)
    engine = get_physx_simulation_interface()
    if not engine.attach_stage(cid.ToLongInt()):
        cache.Erase(cid)
        raise RuntimeError(f"Failed to attach PhysX stage for {cfg.name}")

    trace_records: list[dict] = []
    scan_report: ScanReport | None = None
    outcome = "failure"
    abort_reason: str | None = None
    failure_reason: str | None = None
    plan = None

    try:
        engine.simulate(DT, 0)
        engine.fetch_results()
        tensor = create_simulation_view("numpy", stage_id=cid.ToLongInt())
        driver.begin(tensor)

        front_view = tensor.create_rigid_body_view(f"/World/Field/Baskets/{active_front_name}")
        cargo_views = [tensor.create_rigid_body_view(f"/World/Field/Supplies/{n}") for n in active_ball_names]
        ids = np.array([0], dtype=np.int32)
        zero_vel = np.zeros((1, 6), dtype=np.float32)

        # Initialize basket transform with yaw
        basket_pose = np.array(
            [true_basket_xy[0], true_basket_xy[1], 0.0, *Rotation.from_euler("z", basket_yaw_rad).as_quat()],
            dtype=np.float32,
        )
        front_view.set_transforms(basket_pose[None, :], ids)

        # State machine execution loop
        segments = build_scan_segments(cfg.lane_index)
        seg_idx = 0
        seg_t = 0.0
        sim_t = 0.0
        step_count = 0

        basket_held = False
        grip_offset_body = np.zeros(2, dtype=float)
        grip_yaw_rel = 0.0
        grip_z_base = float(stowed_arm[1])
        grasp_metrics: dict = {}
        min_wood_clearance_m = math.inf
        min_trench_basket_gap_m = math.inf
        cargo_all_contained = True
        peak_cargo_z_m = 0.0
        scan_done = False
        pregrasp_checked = False
        aborted_flag = False
        phase_times: dict[str, float] = {}

        while seg_idx < len(segments):
            seg = segments[seg_idx]
            if seg.phase.value not in phase_times:
                phase_times[seg.phase.value] = round(sim_t, 4)

            ref_pose, ref_vel = seg.eval_base(seg_t)
            if seg.arm_phase_key is not None:
                dwell_start = 0.74 if seg.arm_phase_key == "release_rim" else 0.0
                dwell_end = 0.74 if seg.arm_phase_key == "close_on_rim" else 0.0
                arm_goal = sample_arm_route(
                    arm_lib,
                    pose_cls,
                    ar[seg.arm_phase_key],
                    seg.duration,
                    seg_t,
                    dwell_start_s=dwell_start,
                    dwell_end_s=dwell_end,
                )
            else:
                u = min(1.0, seg_t / max(seg.duration, 1e-6))
                arm_goal = seg.arm_start + u * (seg.arm_end - seg.arm_start)

            # Handle virtual grasp attachment on entry to LIFT
            if seg.basket_held and not basket_held:
                p_now, _ = driver.state()
                arm_now = driver.arm_position()
                b_now = front_view.get_transforms()[0]
                grip_offset_body = rotate(b_now[:2] - p_now[:2], -p_now[2])
                grip_yaw_rel = basket_yaw_rad - p_now[2]
                grip_z_base = float(arm_now[1])
                basket_held = True
            elif not seg.basket_held and basket_held:
                # Release basket cleanly on the floor at final XY
                b_now = front_view.get_transforms()[0].copy()
                b_now[2] = 0.0
                front_view.set_kinematic_targets(b_now[None, :], ids)
                basket_held = False

            # Step 3-wheel controller & upper body
            driver.step(ref_pose, ref_vel, arm_goal)

            # Update carried basket from actual PhysX robot base pose + actual arm Z
            if basket_held:
                p_now, _ = driver.state()
                arm_now = driver.arm_position()
                b_xy = p_now[:2] + rotate(grip_offset_body, p_now[2])
                b_z = max(0.0, float(arm_now[1]) - grip_z_base)
                b_yaw = p_now[2] + grip_yaw_rel
                q_b = Rotation.from_euler("z", b_yaw).as_quat()
                carried = np.array([b_xy[0], b_xy[1], b_z, *q_b], dtype=np.float32)
                front_view.set_kinematic_targets(carried[None, :], ids)
                min_trench_basket_gap_m = min(min_trench_basket_gap_m, float(trench_gap(g, (b_xy[0], b_xy[1]))))

            engine.simulate(DT, 0)
            engine.fetch_results()

            step_count += 1
            sim_t = step_count * DT
            seg_t += DT

            # Periodic safety & telemetry monitoring (every 10 steps = 20 ms, or at segment end)
            p_now, v_now = driver.state()
            if step_count % 10 == 0 or seg_t >= seg.duration - 1e-9:
                wood_gap = walls_gap(transform((float(p_now[0]), float(p_now[1]), math.degrees(p_now[2]))))
                min_wood_clearance_m = min(min_wood_clearance_m, float(wood_gap))

                b_tr = front_view.get_transforms()[0]
                ball_xyzs = [bv.get_transforms()[0, :3].copy() for bv in cargo_views]
                for bxyz in ball_xyzs:
                    peak_cargo_z_m = max(peak_cargo_z_m, float(bxyz[2]))
                    if not _ball_contained(bxyz, b_tr[:3]):
                        cargo_all_contained = False

                if trace_out is not None and (step_count % 16 == 0 or seg_t >= seg.duration - 1e-9):
                    arm_now = driver.arm_position()
                    trace_records.append(
                        {
                            "t_s": round(sim_t, 4),
                            "phase": seg.phase.value,
                            "label": PHASE_LABELS_JA.get(seg.phase, seg.phase.value),
                            "pose": [round(float(p_now[0]), 4), round(float(p_now[1]), 4), round(float(p_now[2]), 4)],
                            "ref_pose": [round(float(ref_pose[0]), 4), round(float(ref_pose[1]), 4), round(float(ref_pose[2]), 4)],
                            "arm": [round(float(arm_now[0]), 4), round(float(arm_now[1]), 4), round(float(arm_now[2]), 4)],
                            "wheels": driver.wheels_state(),
                            "basket": [round(float(v), 4) for v in b_tr[:3]],
                            "basket_held": basket_held,
                            "balls": [[round(float(u), 4) for u in bxyz] for bxyz in ball_xyzs],
                            "wood_mm": round(float(wood_gap) * 1000.0, 2),
                            "tilt_deg": round(math.degrees(driver.peak_tilt_rad), 2),
                        }
                    )

            # Segment transition & decision gates
            if seg_t >= seg.duration - 1e-9:
                if seg.phase == Phase.LIDAR_SCAN and not scan_done:
                    scan_done = True
                    p_actual, _ = driver.state()
                    scan_report = run_lidar_remeasurement(
                        actual_robot_pose=(float(p_actual[0]), float(p_actual[1]), float(p_actual[2])),
                        nominal_robot_pose=(float(seg.end[0]), float(seg.end[1]), float(seg.end[2])),
                        true_basket_xy=true_basket_xy,
                        cfg=cfg,
                    )
                    if not scan_report.accepted:
                        aborted_flag = True
                        abort_reason = scan_report.abort_reason
                        segments = segments[: seg_idx + 1] + build_safe_abort_segments(cfg.lane_index, p_actual)
                    else:
                        plan, plan_err = plan_recovery_from_estimate(
                            cfg.lane_index,
                            scan_report.estimated_xy,
                            uncertainty_m=cfg.uncertainty_m,
                            arm_lib=arm_lib,
                            pose_cls=pose_cls,
                        )
                        if plan is None:
                            aborted_flag = True
                            abort_reason = plan_err
                            segments = segments[: seg_idx + 1] + build_safe_abort_segments(cfg.lane_index, p_actual)
                        else:
                            segments = segments[: seg_idx + 1] + build_grasp_and_exit_segments(cfg.lane_index, plan)

                elif seg.phase == Phase.PREGRASP_CHECK and not pregrasp_checked:
                    pregrasp_checked = True
                    p_actual, _ = driver.state()
                    xy_err = float(np.linalg.norm(p_actual[:2] - seg.end[:2]))
                    yaw_err_deg = abs(math.degrees(math.remainder(float(p_actual[2] - seg.end[2]), math.tau)))
                    tilt_deg = math.degrees(driver.peak_tilt_rad)
                    if xy_err > PREGRASP_XY_TOL_M or yaw_err_deg > PREGRASP_YAW_TOL_DEG or tilt_deg > MAX_TILT_DEG:
                        aborted_flag = True
                        abort_reason = f"pregrasp_guard(xy={xy_err * 1000:.1f}mm,yaw={yaw_err_deg:.2f}deg)"
                        segments = segments[: seg_idx + 1] + build_safe_abort_segments(cfg.lane_index, p_actual)
                    else:
                        # Score true rim alignment at actual PhysX pose (relative shift from planned pickup)
                        pose_delta = p_actual[:2] - seg.end[:2]
                        effective_truth = minus(true_basket_xy, (float(pose_delta[0]), float(pose_delta[1])))
                        grasp_metrics = plan.errors(effective_truth)
                        grasp_metrics["base_xy_err_mm"] = round(xy_err * 1000.0, 3)
                        grasp_metrics["base_yaw_err_deg"] = round(yaw_err_deg, 3)
                        if (
                            grasp_metrics["radial_mm"] > JAW_RADIAL_WINDOW_MM
                            or grasp_metrics["tangent_deg"] > JAW_TANGENT_WINDOW_DEG
                        ):
                            failure_reason = (
                                f"jaw_window_exceeded(r={grasp_metrics['radial_mm']:.2f}mm,"
                                f"t={grasp_metrics['tangent_deg']:.2f}deg)"
                            )

                seg_idx += 1
                seg_t = 0.0

        # Final evaluation
        final_pose, _ = driver.state()
        final_basket = front_view.get_transforms()[0, :3].copy()
        final_head_margin_mm = float(head_gap(g, (float(final_basket[0]), float(final_basket[1])))) * 1000.0
        robot_back_x = max(u for u, _ in transform((float(final_pose[0]), float(final_pose[1]), math.degrees(final_pose[2])), STOWED))
        exit_clearance_mm = (g["mouth"] - robot_back_x) * 1000.0
        tilt_deg = math.degrees(driver.peak_tilt_rad)

        if aborted_flag:
            outcome = "safe_abort"
        else:
            ok = (
                failure_reason is None
                and final_head_margin_mm > 0.0
                and cargo_all_contained
                and exit_clearance_mm > 0.0
                and min_wood_clearance_m >= 0.0
                and tilt_deg <= MAX_TILT_DEG
            )
            if ok:
                outcome = "success"
            else:
                outcome = "failure"
                if failure_reason is None:
                    reasons = []
                    if final_head_margin_mm <= 0.0:
                        reasons.append(f"head_margin={final_head_margin_mm:.1f}mm")
                    if not cargo_all_contained:
                        reasons.append("cargo_escaped")
                    if exit_clearance_mm <= 0.0:
                        reasons.append(f"exit_clearance={exit_clearance_mm:.1f}mm")
                    if min_wood_clearance_m < 0.0:
                        reasons.append("wood_contact")
                    if tilt_deg > MAX_TILT_DEG:
                        reasons.append(f"tilt={tilt_deg:.1f}deg")
                    failure_reason = ",".join(reasons)

        summary = {
            "name": cfg.name,
            "description": cfg.description,
            "lane": cfg.lane_index + 1,
            "dx_mm": cfg.dx_mm,
            "dy_mm": cfg.dy_mm,
            "yaw_deg": cfg.yaw_deg,
            "cargo_count": len(cfg.cargo_balls),
            "occluder": cfg.occluder_ball_rel_m is not None,
            "opponent": cfg.opponent.label if cfg.opponent is not None else None,
            "basket_moving_mm": cfg.basket_moving_mm,
            "range_bias": cfg.range_bias,
            "expected_outcome": cfg.expected_outcome,
            "outcome": outcome,
            "matched_expectation": outcome == cfg.expected_outcome,
            "abort_reason": abort_reason,
            "failure_reason": failure_reason,
            "elapsed_sim_s": round(sim_t, 3),
            "wall_s": round(time.perf_counter() - t_wall0, 2),
            "lidar_accepted": bool(scan_report.accepted) if scan_report else False,
            "lidar_error_mm": round(float(scan_report.error_mm), 3) if (scan_report and scan_report.error_mm is not None) else None,
            "lidar_estimated_xy": [round(v, 4) for v in scan_report.estimated_xy] if (scan_report and scan_report.estimated_xy) else None,
            "true_basket_xy": [round(v, 4) for v in true_basket_xy],
            "oblique_yaw_deg": round(math.degrees(plan.angle), 2) if plan is not None else None,
            "grasp_radial_mm": round(float(grasp_metrics["radial_mm"]), 3) if "radial_mm" in grasp_metrics else None,
            "grasp_tangent_deg": round(float(grasp_metrics["tangent_deg"]), 3) if "tangent_deg" in grasp_metrics else None,
            "pregrasp_base_xy_err_mm": grasp_metrics.get("base_xy_err_mm"),
            "pregrasp_base_yaw_err_deg": grasp_metrics.get("base_yaw_err_deg"),
            "peak_xy_err_mm": round(driver.peak_xy_err_m * 1000.0, 2),
            "peak_yaw_err_deg": round(math.degrees(driver.peak_yaw_err_rad), 2),
            "peak_tilt_deg": round(tilt_deg, 2),
            "peak_current_raw": round(driver.peak_current_raw, 1),
            "min_wood_clearance_mm": round(min_wood_clearance_m * 1000.0, 2) if math.isfinite(min_wood_clearance_m) else None,
            "min_trench_basket_gap_mm": round(min_trench_basket_gap_m * 1000.0, 2) if math.isfinite(min_trench_basket_gap_m) else None,
            "final_head_margin_mm": round(final_head_margin_mm, 2) if not aborted_flag else None,
            "cargo_contained": cargo_all_contained,
            "exit_clearance_mm": round(exit_clearance_mm, 2),
            "phase_times": phase_times,
        }

        if trace_out is not None:
            trace_payload = {
                "config": cfg.to_dict(),
                "summary": summary,
                "lane_geometry": {
                    "y": g["y"],
                    "min_y": g["min_y"],
                    "max_y": g["max_y"],
                    "mouth": g["mouth"],
                    "head": g["head"],
                    "own_head": [g["mouth"], g["mouth"] + 0.4],
                },
                "scan_points_xy": scan_report.scan_points_xy if scan_report else [],
                "frames": trace_records,
            }
            trace_out.parent.mkdir(parents=True, exist_ok=True)
            trace_out.write_text(json.dumps(trace_payload, ensure_ascii=False, allow_nan=False) + "\n")

        return summary
    finally:
        driver.close()
        engine.detach_stage()
        cache.Erase(cid)
