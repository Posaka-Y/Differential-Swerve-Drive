"""Benchmark the production drivetrain in batched Isaac Lab PhysX environments."""

import argparse
from contextlib import ExitStack
import ctypes
import json
import math
import sys
from pathlib import Path
import time
import traceback

from drive import (
    DEFAULT_ASSET, DRIVE_RATIO, DT, FirmwareControl, GEAR_EFFICIENCY, REPO,
    RPM_PER_RAD_S, SETTLE_SECONDS, STEER_RATIO, TORQUE_PER_RAW, prepare_robot,
)

sys.path.insert(0, str(REPO / "tools/linux"))
from straight_lateral_control import lateral_steer_offset_deg
from straight_speed_ramp import METRES_PER_DEMAND_RPM_SECOND, distance_rpm

RAMP_FORWARD_DEG = -90.0  # LiDAR front on the grounded CAD model.
RAMP_STOP_LEAD_M = 0.005
RAMP_LIMIT_M = 0.50
RAMP_RATES = (50.0, 100.0)
TRANSLATION_GAIN_LIMIT = 100.0

DEFAULT_LIBRARY = REPO / "tmp/isaac-lab-control-build/libdsd_sim_control.so"
DEFAULT_F405_LIBRARY = REPO / "tmp/isaac-sim-control-build/libdsd_sim_f405.so"
COMMANDS = ("forward", "lateral", "yaw")
ACTION_SECONDS = 0.05
STOP_WEIGHT = 0.35
FAILURE_SCORE = 25.0
COMMAND_SCALE_RANGE = (0.75, 1.25)
DEFAULT_FRICTION = (0.85, 0.40)
DEFAULT_FRICTION_RANGE = (0.25, 0.85)
DEFAULT_TORQUE_SCALE_RANGE = (0.90, 1.10)


class BatchControl:
    def __init__(self, library, geometry, count, stack):
        import numpy as np

        controllers = []
        for _ in range(count):
            controller = FirmwareControl(library, geometry)
            stack.callback(controller.close)
            controllers.append(controller)
        self.handles = (ctypes.c_void_p * count)(*(controller.handle for controller in controllers))
        self.velocity_limits = controllers[0].axis_limits_rad_s()
        self.step = controllers[0].library.dsd_sim_step_batch
        self.step.argtypes = [
            ctypes.POINTER(ctypes.c_void_p), ctypes.c_size_t,
            *(np.ctypeslib.ndpointer(dtype=np.float32, flags="C_CONTIGUOUS") for _ in range(3)),
            np.ctypeslib.ndpointer(dtype=np.int16, flags="C_CONTIGUOUS"),
            np.ctypeslib.ndpointer(dtype=np.uint8, flags="C_CONTIGUOUS"),
        ]
        self.step.restype = None
        self.current = np.zeros((count, 3, 2), dtype=np.int16)
        self.valid = np.ones(count, dtype=np.uint8)
        self._controllers = controllers
        if hasattr(controllers[0].library, "dsd_sim_set_wheel_cap_rpm"):
            fn = controllers[0].library.dsd_sim_set_wheel_cap_rpm
            fn.argtypes = [ctypes.c_void_p, ctypes.c_float]
            fn.restype = ctypes.c_bool
            self._set_wheel_cap = fn
        else:
            self._set_wheel_cap = None

    def set_wheel_cap_rpm(self, max_rpm):
        self.set_wheel_caps([max_rpm] * len(self._controllers))

    def set_wheel_caps(self, caps):
        if self._set_wheel_cap is None:
            raise RuntimeError("libdsd_sim_control.so does not export dsd_sim_set_wheel_cap_rpm")
        for controller, max_rpm in zip(self._controllers, caps, strict=True):
            if not self._set_wheel_cap(controller.handle, float(max_rpm)):
                raise ValueError(f"Invalid wheel cap rpm: {max_rpm}")

    def currents(self, command, feedback, heading):
        self.step(self.handles, len(self.handles), command, feedback, heading, self.current, self.valid)
        return self.current


def build_cases(args):
    import numpy as np

    if args.randomize:
        # Keep the direction mix balanced even in a small batch. Pair each direction
        # with an independent draw from the same simulated parameter ranges.
        directions = ((0, 1), (0, -1), (1, 1), (1, -1), (2, 1), (2, -1))
        if args.forward_only:
            directions = directions[:1]
        rng = np.random.default_rng(args.seed)
        cases = []
        for index in range(args.num_envs):
            axis, sign = directions[index % len(directions)]
            speed_range = (0.30, 0.52) if axis == 2 else (0.12, 0.18)
            cases.append({
                "environment": index,
                "axis": COMMANDS[axis],
                "setpoint": sign * rng.uniform(*speed_range),
                "friction": rng.uniform(*args.friction_range),
                "torque_scale": rng.uniform(*args.torque_scale_range),
            })
        return cases

    commands = [(0, 0.16)] if args.forward_only else [(0, 0.16), (0, -0.16), (1, 0.14), (2, 0.44)]
    preset = [{"axis": COMMANDS[axis], "setpoint": speed, "friction": friction, "torque_scale": 1.0}
              for friction in args.friction for axis, speed in commands]
    return [{"environment": index, **preset[index % len(preset)]} for index in range(args.num_envs)]


def build_scene(stage, usd, cases):
    from pxr import Gf, PhysxSchema, UsdGeom, UsdPhysics, UsdShade

    UsdGeom.Xform.Define(stage, "/World/envs")
    materials = {}
    width = math.ceil(math.sqrt(len(cases)))
    roots, origins = [], {}
    extent = max((case.get("distance_m", 0.0) + RAMP_LIMIT_M for case in cases), default=0)
    spacing = max(4.0, 2 * extent + 1.0)
    for index, case in enumerate(cases):
        origin = (index % width * spacing, index // width * spacing, 0.0)
        lane = f"/World/envs/env_{index:05d}"
        UsdGeom.Xform.Define(stage, lane).AddTranslateOp().Set(Gf.Vec3d(*origin))
        floor = UsdGeom.Cube.Define(stage, f"{lane}/Floor")
        floor.CreateSizeAttr(1.0)
        floor_width = spacing - 1.0
        floor_thickness = 0.1 if floor_width <= 6.0 else round(floor_width * 0.1, 3)
        floor.AddTranslateOp().Set(Gf.Vec3d(0, 0, -0.5 * floor_thickness))
        floor.AddScaleOp().Set(Gf.Vec3d(floor_width, floor_width, floor_thickness))
        UsdPhysics.CollisionAPI.Apply(floor.GetPrim())
        robot = UsdGeom.Xform.Define(stage, f"{lane}/Robot")
        robot.GetPrim().GetReferences().AddReference(str(usd))
        root, geometry, zeros, signs, names, spawn_z, treads = prepare_robot(stage, robot.GetPrim())
        robot.AddTranslateOp().Set(Gf.Vec3d(0, 0, spawn_z))
        roots.append(str(root.GetPath()))
        origins[roots[-1]] = origin
        friction = case["friction"]
        if friction not in materials:
            material = UsdShade.Material.Define(stage, f"/World/ContactMaterial_{len(materials)}")
            contact = UsdPhysics.MaterialAPI.Apply(material.GetPrim())
            contact.CreateStaticFrictionAttr(friction)
            contact.CreateDynamicFrictionAttr(friction)
            PhysxSchema.PhysxMaterialAPI.Apply(material.GetPrim()).CreateFrictionCombineModeAttr("average")
            materials[friction] = material
        for collider in (floor.GetPrim(), *treads):
            UsdShade.MaterialBindingAPI.Apply(collider).Bind(materials[friction], materialPurpose="physics")
    return roots, origins, geometry, zeros, signs, names


def run(args):
    import numpy as np
    import omni.physics.tensors
    from pxr import UsdUtils
    import torch

    from isaaclab.sim import SimulationCfg, SimulationContext
    from isaaclab_physx.physics.physx_manager_cfg import PhysxCfg

    cases = build_cases(args) if args.cases is None else args.cases
    startup = time.perf_counter()
    sim = SimulationContext(SimulationCfg(
        device=args.device, dt=DT, physics_prim_path="/World/PhysicsScene",
        physics=PhysxCfg(), create_stage_in_memory=True,
    ))
    roots, origins, geometry, zeros, signs, names = build_scene(sim.stage, args.usd, cases)
    sim.reset()
    sim.step(render=False)
    stage_id = UsdUtils.StageCache.Get().GetId(sim.stage).ToLongInt()
    tensor = omni.physics.tensors.create_simulation_view("torch", stage_id=stage_id)
    pattern = roots[0].replace("/env_00000/", "/env_*/")
    view = tensor.create_articulation_view(pattern)
    paths = list(view.prim_paths)
    if set(paths) != set(roots) or len(paths) != len(roots):
        raise RuntimeError(f"Expected {len(roots)} articulations, got {len(paths)}")
    by_path = dict(zip(roots, cases))
    cases = [by_path[path] for path in paths]
    origins = np.asarray([origins[path] for path in paths])
    translation = [i for i, case in enumerate(cases) if "travel_angle_deg" in case]
    odometry = None
    count = len(cases)
    steer = [view.shared_metatype.dof_names.index(pair[0]) for pair in names]
    wheel = [view.shared_metatype.dof_names.index(pair[1]) for pair in names]
    steer_index = torch.tensor(steer, device=args.device)
    wheel_index = torch.tensor(wheel, device=args.device)
    ids = torch.arange(count, dtype=torch.int32, device=args.device)
    efforts = torch.zeros_like(view.get_dof_positions())
    feedback = np.empty((count, 3, 3), dtype=np.float32)
    heading = np.zeros((count, 2), dtype=np.float32)
    continuous_yaw = np.zeros(count)
    signs = np.array(signs)
    torque_scale = np.array([case["torque_scale"] for case in cases])[:, None]
    steer_torque_per_raw = torque_scale * (TORQUE_PER_RAW * GEAR_EFFICIENCY / STEER_RATIO)
    wheel_torque_per_raw = torque_scale * (TORQUE_PER_RAW * GEAR_EFFICIENCY / DRIVE_RATIO)
    zero_command = np.zeros((count, 3), dtype=np.float32)
    command = zero_command.copy()
    for i, case in enumerate(cases):
        command[i, COMMANDS.index(case["axis"])] = case["setpoint"]
    scales = np.asarray([case.get("command_scale", 1.0) for case in cases], dtype=np.float32)
    drive_command = command * scales[:, None]
    norm = np.broadcast_to([0.15, 0.15, 0.45], command.shape).copy()
    norm[command != 0] = np.abs(command[command != 0])
    tracking = np.zeros(count)
    stopping = np.zeros(count)
    peak = np.zeros(count, dtype=np.int32)
    failed = np.zeros(count, dtype=bool)
    tick = 0
    ramp_indices = [i for i, case in enumerate(cases) if "distance_m" in case]
    ramp_distance = np.asarray([case.get("distance_m", 0.0) for case in cases])
    signed_direction = np.sign(command[:, 0])
    course_angle = np.deg2rad([case.get("travel_angle_deg", 0.0) for case in cases])
    body_angle = math.radians(RAMP_FORWARD_DEG) + course_angle
    body_forward = np.column_stack((np.cos(body_angle), np.sin(body_angle)))
    odom_left = np.column_stack((-np.sin(course_angle[translation]), np.cos(course_angle[translation])))
    estimate_peak_error = np.zeros(count)
    lateral_square_sum = np.zeros(count)
    moving_samples = np.zeros(count, dtype=int)
    peak_correction = np.zeros(count)
    lane_limit = np.where(ramp_distance > 0, ramp_distance + RAMP_LIMIT_M, 1.2)
    cross_limit = np.where(ramp_distance > 0, lane_limit, 1.2)
    peak_yaw = np.zeros(count)
    peak_lateral = np.zeros(count)
    peak_wheel = np.zeros(count)
    peak_wheel_time = np.zeros(count)
    peak_wheel_50ms = np.zeros(count)
    wheel_window_sum = np.zeros(count)
    wheel_window_count = 0
    wheel_samples = []
    recording_ramp = False
    ramp_start_tick = 0
    arrival = np.full(count, np.nan)
    stop_time = np.full(count, np.nan)

    def step(target, control):
        nonlocal tick, continuous_yaw, wheel_window_count
        if tick % 5 == 0:
            x, y, z, w = view.get_root_transforms().cpu().numpy()[:, 3:].astype(float).T
            wrapped = np.rad2deg(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
            continuous_yaw += (wrapped - continuous_yaw + 180.0) % 360.0 - 180.0
            heading[:, 0] = continuous_yaw
            heading[:, 1] = np.rad2deg(view.get_root_velocities().cpu().numpy()[:, 5])
        pos = view.get_dof_positions().cpu().numpy()
        vel = view.get_dof_velocities().cpu().numpy()
        if odometry is not None:
            odometry.update(pos, np.deg2rad(heading[:, 1]))
            failed[translation] |= odometry.fault
        feedback[:, :, 0] = zeros + signs * np.rad2deg(pos[:, steer])
        feedback[:, :, 1] = signs * vel[:, steer] * RPM_PER_RAD_S
        feedback[:, :, 2] = vel[:, wheel] * RPM_PER_RAD_S
        if ramp_indices and recording_ramp:
            wheel_abs = np.max(np.abs(feedback[:, :, 2]), axis=1)
            improved_peak = wheel_abs > peak_wheel
            peak_wheel[improved_peak] = wheel_abs[improved_peak]
            peak_wheel_time[improved_peak] = (tick - ramp_start_tick) * DT
            np.add(wheel_window_sum, wheel_abs, out=wheel_window_sum)
            wheel_window_count += 1
            wheel_samples.append(wheel_abs.copy())
        raw = control.currents(target, feedback, heading).astype(np.int32)
        failed[:] |= control.valid == 0
        np.maximum(peak, np.max(np.abs(raw), axis=(1, 2)), out=peak)
        motor1, motor2 = raw[:, :, 0], raw[:, :, 1]
        steer_effort = signs * (motor1 + motor2) * steer_torque_per_raw
        wheel_effort = (motor1 - motor2) * wheel_torque_per_raw
        efforts[:, steer_index] = torch.as_tensor(steer_effort, dtype=efforts.dtype, device=args.device)
        efforts[:, wheel_index] = torch.as_tensor(wheel_effort, dtype=efforts.dtype, device=args.device)
        view.set_dof_actuation_forces(efforts, ids)
        sim.step(render=False)
        tick += 1

    def observe():
        pose = view.get_root_transforms().cpu().numpy().astype(float)
        speed = view.get_root_velocities().cpu().numpy().astype(float)
        local_xyz = pose[:, :3] - origins
        failed[:] |= (~np.isfinite(pose).all(axis=1) | ~np.isfinite(speed).all(axis=1)
                      | (local_xyz[:, 2] <= 0) | (local_xyz[:, 2] >= 0.3)
                      | (np.abs(local_xyz[:, 0]) > lane_limit) | (np.abs(local_xyz[:, 1]) > cross_limit)
                      | (np.sum(pose[:, 3:5] ** 2, axis=1) > 0.1))
        q = -pose[:, 3:6]
        w = pose[:, 6:7]
        linear, angular = speed[:, :3], speed[:, 3:]
        cross_linear, cross_angular = 2 * np.cross(q, linear), 2 * np.cross(q, angular)
        linear = linear + w * cross_linear + np.cross(q, cross_linear)
        angular = angular + w * cross_angular + np.cross(q, cross_angular)
        return np.column_stack((linear[:, :2], angular[:, 2])), local_xyz

    with ExitStack() as stack:
        control = BatchControl(args.library, geometry, count, stack)
        limits = view.get_dof_max_velocities().clone()
        limits[:, steer], limits[:, wheel] = control.velocity_limits
        view.set_dof_max_velocities(limits, ids.to(limits.device))
        initialization_seconds = time.perf_counter() - startup
        for _ in range(round(SETTLE_SECONDS / DT)):
            sim.step(render=False)
        for _ in range(round(0.25 / DT)):
            step(zero_command, control)
        _, start_xyz = observe()
        start_yaw = continuous_yaw.copy()
        if translation:
            from lab_translation_odometry import TranslationOdometry

            odometry = TranslationOdometry(args.f405_library, view, translation, stack)
            # Match the passive encoder wheel ceilings used by the existing F405 Lab trials.
            lanes = torch.as_tensor(translation, device=limits.device)
            odom_dofs = torch.as_tensor(odometry.dofs, device=limits.device)
            limits[lanes[:, None], odom_dofs[None, :]] = 7500 * math.tau / 60
            view.set_dof_max_velocities(limits, ids.to(limits.device))
            odometry.update(view.get_dof_positions().cpu().numpy(), np.deg2rad(heading[:, 1]))
        world_angle = np.deg2rad(start_yaw) + body_angle
        world_forward = np.column_stack((np.cos(world_angle), np.sin(world_angle)))
        world_left = np.column_stack((-world_forward[:, 1], world_forward[:, 0]))
        forward_m = np.zeros(count)
        peak_wheel.fill(0)
        peak_wheel_time.fill(0)
        peak_wheel_50ms.fill(0)
        wheel_window_sum.fill(0)
        wheel_window_count = 0
        wheel_samples.clear()
        recording_ramp = True
        ramp_start_tick = tick
        milliseconds = round(ACTION_SECONDS / DT)
        active_steps = round(args.duration / ACTION_SECONDS)
        stop_steps = round(args.stop / ACTION_SECONDS)
        measured_start = time.perf_counter()
        target = drive_command.copy()
        after_stop = start_xyz
        quiet_seconds = np.zeros(count)
        for interval in range(active_steps + stop_steps):
            elapsed_s = interval * milliseconds * DT
            target[:] = drive_command if interval < active_steps else zero_command
            for i in ramp_indices:
                case = cases[i]
                remaining = ramp_distance[i] - RAMP_STOP_LEAD_M - forward_m[i]
                if interval <= active_steps and remaining <= 0 and np.isnan(arrival[i]):
                    arrival[i] = elapsed_s
                if interval >= active_steps or failed[i] or not np.isnan(arrival[i]):
                    target[i] = 0
                else:
                    target[i, :2] = body_forward[i] * signed_direction[i] * METRES_PER_DEMAND_RPM_SECOND * distance_rpm(
                        case["cruise_rpm"], elapsed_s, remaining,
                        accel_rpm_s=case["accel_rpm_s"], brake_rpm_s=case["brake_rpm_s"],
                        s_curve_s=case.get("s_curve_s", 0.0))
            if odometry is not None:
                lateral_estimate = np.sum(odometry.pose[:, :2] * odom_left, axis=1) / 1000.0
                for j, i in enumerate(translation):
                    case = cases[i]
                    cross_track_error = signed_direction[i] * lateral_estimate[j]
                    gain = case["lateral_gain_deg_per_m"]
                    if case.get("course_yaw_compensation"):
                        offset = -gain * cross_track_error - math.degrees(odometry.pose[j, 2])
                        offset = max(-6.0, min(6.0, offset))
                    else:
                        offset = lateral_steer_offset_deg(cross_track_error, gain)
                    speed_m_s = np.linalg.norm(target[i, :2])
                    angle = body_angle[i] + math.radians(offset + case.get("test_steer_bias_deg", 0.0))
                    target[i, :2] = speed_m_s * signed_direction[i] * np.array([math.cos(angle), math.sin(angle)])
                    if speed_m_s > 0:
                        peak_correction[i] = max(peak_correction[i], abs(offset))
            wheel_window_sum.fill(0)
            wheel_window_count = 0
            for _ in range(milliseconds):
                step(target, control)
            if ramp_indices and wheel_window_count > 0:
                np.maximum(peak_wheel_50ms, wheel_window_sum / wheel_window_count, out=peak_wheel_50ms)
            measured, after_stop = observe()
            if interval < active_steps:
                tracking += np.sum(((measured - command) / norm) ** 2, axis=1)
                before_stop = after_stop
            else:
                stopping += np.sum((measured / norm) ** 2, axis=1)
            if ramp_indices:
                np.maximum(peak_yaw, np.abs(continuous_yaw - start_yaw), out=peak_yaw)
                displacement = after_stop[:, :2] - start_xyz[:, :2]
                forward_m = signed_direction * np.sum(displacement * world_forward, axis=1)
                cross_track = np.sum(displacement * world_left, axis=1)
                lateral_m = np.abs(cross_track)
                if odometry is not None:
                    error = np.sum(odometry.pose[:, :2] * odom_left, axis=1) / 1000.0 - cross_track[translation]
                    estimate_peak_error[translation] = np.maximum(
                        estimate_peak_error[translation], np.abs(error))
                    moving = np.asarray([i for i in translation if np.isnan(arrival[i])], dtype=int)
                    lateral_square_sum[moving] += lateral_m[moving] ** 2
                    moving_samples[moving] += 1
                failed[ramp_indices] |= lateral_m[ramp_indices] > RAMP_LIMIT_M
                np.maximum(peak_lateral, lateral_m, out=peak_lateral)
                quiet = (np.isfinite(arrival) & (np.linalg.norm(measured[:, :2], axis=1) < 0.025)
                         & (np.abs(measured[:, 2]) < math.radians(3)))
                quiet_seconds = np.where(quiet, quiet_seconds + milliseconds * DT, 0.0)
                just_stopped = (quiet_seconds >= 0.20 - 1e-9) & np.isnan(stop_time)
                stop_time[just_stopped] = elapsed_s + milliseconds * DT
                stop_time[~quiet] = np.nan
        elapsed = time.perf_counter() - measured_start

    scores = tracking / active_steps + STOP_WEIGHT * stopping / stop_steps
    for i, case in enumerate(cases):
        cases[i] = {
            **case, "failed": bool(failed[i]), "score": FAILURE_SCORE if failed[i] else float(scores[i]),
            "tracking_rms": None if failed[i] else math.sqrt(tracking[i] / active_steps),
            "stop_rms": None if failed[i] else math.sqrt(stopping[i] / stop_steps),
            "post_release_distance_m": None if failed[i] else float(np.linalg.norm(after_stop[i, :2] - before_stop[i, :2])),
            "peak_current_raw": int(peak[i]),
        }
    wheel_p99 = (np.percentile(np.asarray(wheel_samples), 99, axis=0)
                 if ramp_indices and wheel_samples else np.zeros(count))
    for i in ramp_indices:
        case = cases[i]
        stop_error = abs(ramp_distance[i] - forward_m[i])
        ramp_failed = bool(failed[i] or not np.isfinite(stop_time[i]))
        case.update(
            failed=ramp_failed,
            score=FAILURE_SCORE if ramp_failed else float(
                stop_time[i] + 10 * stop_error + 5 * peak_lateral[i] + 0.1 * peak_yaw[i]),
            stop_time_s=None if ramp_failed else float(stop_time[i]),
            stop_error_m=None if ramp_failed else float(stop_error),
            peak_lateral_m=None if ramp_failed else float(peak_lateral[i]),
            peak_yaw_deg=None if ramp_failed else float(peak_yaw[i]),
            peak_wheel_rpm=None if ramp_failed else float(peak_wheel[i]),
            peak_wheel_rpm_50ms=None if ramp_failed else float(peak_wheel_50ms[i]),
            wheel_rpm_p99=None if ramp_failed else float(wheel_p99[i]),
            peak_wheel_rpm_time_s=None if ramp_failed else float(peak_wheel_time[i]),
        )
    for i in translation:
        case = cases[i]
        valid = not case["failed"]
        rms = math.sqrt(lateral_square_sum[i] / max(1, moving_samples[i]))
        case.update(cross_track_rms_m=rms if valid else None,
                    estimate_peak_error_m=float(estimate_peak_error[i]) if valid else None,
                    peak_correction_deg=float(peak_correction[i]) if valid else None,
                    score=float(100 * (case["peak_lateral_m"] + rms)) if valid else FAILURE_SCORE)
    return {
        "device": args.device, "num_envs": count, "batch_seconds": elapsed,
        "startup_seconds": initialization_seconds,
        "environment_steps_per_second": count * milliseconds * (active_steps + stop_steps) / elapsed,
        "randomization": {
            "seed": args.seed, "friction_range": args.friction_range,
            "torque_scale_range": args.torque_scale_range,
        } if args.randomize else None,
        "cases": sorted(cases, key=lambda case: case["environment"]),
    }


def main():
    from isaaclab.app import AppLauncher

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--num-envs", type=int, default=1)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--f405-library", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--friction", type=float, nargs="+", help="fixed contact coefficients")
    mode.add_argument("--randomize", action="store_true", help="sample contact and actuator parameters per environment")
    mode.add_argument("--cases", type=Path, help="explicit environment cases JSON")
    parser.add_argument("--seed", type=int, help="domain randomization seed (default: 42)")
    parser.add_argument("--friction-range", type=float, nargs=2, metavar=("MIN", "MAX"))
    parser.add_argument("--torque-scale-range", type=float, nargs=2, metavar=("MIN", "MAX"))
    parser.add_argument("--duration", type=float, default=1.2)
    parser.add_argument("--stop", type=float, default=0.5)
    parser.add_argument("--forward-only", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    if not args.randomize and any(value is not None for value in
                                  (args.seed, args.friction_range, args.torque_scale_range)):
        parser.error("seed and parameter ranges require --randomize")
    args.friction = args.friction or DEFAULT_FRICTION
    if args.num_envs < 1 or not all(math.isfinite(v) and v >= 0 for v in args.friction):
        parser.error("environment count must be positive and friction finite and nonnegative")
    if args.randomize:
        args.seed = 42 if args.seed is None else args.seed
        args.friction_range = args.friction_range or DEFAULT_FRICTION_RANGE
        args.torque_scale_range = args.torque_scale_range or DEFAULT_TORQUE_SCALE_RANGE
        friction_low, friction_high = args.friction_range
        torque_low, torque_high = args.torque_scale_range
        if (args.seed < 0 or not all(map(math.isfinite, (*args.friction_range, *args.torque_scale_range)))
                or not 0 <= friction_low <= friction_high or not 0 < torque_low <= torque_high):
            parser.error("seed must be nonnegative and randomization ranges finite and ordered "
                         "(friction >= 0, torque scale > 0)")
    if not all(math.isfinite(v) and v >= ACTION_SECONDS for v in (args.duration, args.stop)):
        parser.error("duration and stop must be finite and at least 0.05 seconds")
    if args.cases is not None:
        try:
            args.cases = load_cases(args.cases)
            if any("travel_angle_deg" in case for case in args.cases):
                if args.f405_library is None:
                    raise ValueError("translation cases require --f405-library")
                args.f405_library = args.f405_library.resolve(strict=True)
        except (TypeError, ValueError, KeyError, OSError) as error:
            parser.error(str(error))
    args.usd = args.usd.resolve(strict=True)
    args.library = args.library.resolve(strict=True)
    launcher = AppLauncher(args)
    exit_code = 0
    try:
        result = run(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        print(json.dumps({k: v for k, v in result.items() if k != "cases"}), flush=True)
    except Exception:
        exit_code = 1
        traceback.print_exc()
    finally:
        launcher.app.close(exit_code=exit_code)
    return exit_code


def load_cases(path):
    cases = json.loads(path.read_text())
    if not isinstance(cases, list) or not cases:
        raise ValueError("cases must be a nonempty list")
    for index, case in enumerate(cases):
        axis = case["axis"]
        setpoint, friction, torque = (case[key] for key in ("setpoint", "friction", "torque_scale"))
        scale = case.get("command_scale", 1.0)
        limit = 0.60 if axis == "yaw" else 0.20
        if "distance_m" in case:
            rpm, distance, accel, brake = (case[key] for key in
                ("cruise_rpm", "distance_m", "accel_rpm_s", "brake_rpm_s"))
            s_curve = case.get("s_curve_s", 0.0)
            if (axis != "forward" or not all(map(math.isfinite, (rpm, distance, accel, brake, s_curve)))
                    or not 100 <= rpm <= 200 or not 0.5 <= distance <= 3.0
                    or not all(RAMP_RATES[0] <= rate <= RAMP_RATES[1] for rate in (accel, brake))
                    or not 0.0 <= s_curve <= 1.0
                    or scale != 1.0 or not math.isclose(abs(setpoint), rpm * METRES_PER_DEMAND_RPM_SECOND)):
                raise ValueError(f"case {index} has an invalid distance ramp")
            limit = 200 * METRES_PER_DEMAND_RPM_SECOND
        if "travel_angle_deg" in case or "lateral_gain_deg_per_m" in case:
            angle, gain = (case[key] for key in ("travel_angle_deg", "lateral_gain_deg_per_m"))
            if ("distance_m" not in case or not math.isfinite(angle) or not -180 <= angle <= 180
                    or not 0 <= gain <= TRANSLATION_GAIN_LIMIT):
                raise ValueError(f"case {index} has an invalid translation controller")
        if "course_yaw_compensation" in case or "test_steer_bias_deg" in case:
            if ("lateral_gain_deg_per_m" not in case
                    or not isinstance(case.get("course_yaw_compensation", False), bool)
                    or not abs(case.get("test_steer_bias_deg", 0.0)) <= 2.0):
                raise ValueError(f"case {index} has an invalid course diagnostic")
        if (axis not in COMMANDS or not all(map(math.isfinite, (setpoint, friction, torque, scale)))
                or not 0 < abs(setpoint) <= limit or friction < 0 or torque <= 0
                or not COMMAND_SCALE_RANGE[0] <= scale <= COMMAND_SCALE_RANGE[1]):
            raise ValueError(f"case {index} exceeds the supported benchmark bounds")
        case["environment"] = index
    return cases


if __name__ == "__main__":
    raise SystemExit(main())
