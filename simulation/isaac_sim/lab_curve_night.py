"""Nightly Isaac Lab CUDA Optuna optimizer for G2 continuous-corner trajectory tracking."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime
import json
import math
from pathlib import Path
import shutil
import sys
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(REPO / "tools/linux") not in sys.path:
    sys.path.insert(0, str(REPO / "tools/linux"))

from drive import (
    DEFAULT_ASSET, DRIVE_RATIO, DT, GEAR_EFFICIENCY, RPM_PER_RAD_S,
    SETTLE_SECONDS, STEER_RATIO, TORQUE_PER_RAW,
)
from lab_batch import BatchControl, DEFAULT_F405_LIBRARY, DEFAULT_LIBRARY, RAMP_FORWARD_DEG, build_scene
from night_resources import save
from path_planner import plan_from_dict, preset_spec
from trajectory_follower import TrajectoryFollower, TrajectoryStop

PRESETS = ("high_speed_oval", "high_speed_spin_loop", "high_speed_s_curve")
SPEEDS_MPS = (2.04, 3.06)  # ~600 rpm and ~900 rpm at 65 mm wheel diameter
FRICTIONS = (0.45, 0.65, 0.80)
CONTROL_DT_S = 0.02  # Fixed Lab control step. Field host timestamps are irregular.
SETTLE_EXTRA_S = 1.0
MAX_POS_GUARD_M = 0.50
MAX_YAW_GUARD_DEG = 30.0
WHEEL_MAX_RPM = 1050.0
FAILURE_PENALTY = 5.0

BASELINE_PARAMS = {
    "lead_time_s": 0.075,
    "kv_accel_ff_s": 0.015,
    "kp_xy": 2.0,
    "kp_yaw": 2.5,
    "damping_ratio": 0.75,
    "speed_gain_schedule": True,
}


def build_curve_cases(smoke: bool = False) -> list[dict]:
    """Build evaluation cases across continuous-corner presets, speeds, and frictions."""
    presets = PRESETS
    speeds = SPEEDS_MPS
    frictions = (0.65,) if smoke else FRICTIONS
    cases = []
    index = 0
    for preset in presets:
        for v_max in speeds:
            for friction in frictions:
                cases.append({
                    "environment": index,
                    "preset": preset,
                    "v_max_mps": v_max,
                    "friction": friction,
                    "torque_scale": 1.0,
                    "distance_m": 8.0,  # ensures build_scene spacing >= 17.0 m for 7.0 m high-speed courses
                })
                index += 1
    return cases


def follower_config_from_params(params: dict) -> dict:
    return {
        "mode": "on",
        "kp_xy": float(params["kp_xy"]),
        "kp_yaw": float(params["kp_yaw"]),
        "max_vel_corr_mps": 0.80,
        "max_omega_corr_rad_s": 1.50,
        "max_pos_err_m": MAX_POS_GUARD_M,
        "max_yaw_err_deg": MAX_YAW_GUARD_DEG,
        "end_pos_tol_m": 0.015,
        "end_yaw_tol_deg": 1.0,
        "settle_timeout_s": SETTLE_EXTRA_S,
        "end_settle_s": 0.05,
        "lead_time_s": float(params["lead_time_s"]),
        "kv_accel_ff_s": float(params["kv_accel_ff_s"]),
        "pose_delay_s": 0.0,
        "speed_gain_schedule": bool(params["speed_gain_schedule"]),
        "damping_ratio": float(params["damping_ratio"]),
        "speed_schedule_ref_mps": 3.06,
        "min_kp_xy": 0.5,
    }


def score_case(row: dict) -> float:
    if row["failed"]:
        return FAILURE_PENALTY
    return (
        row["xy_rms_m"]
        + 0.35 * row["xy_peak_m"]
        + 0.005 * row["yaw_rms_deg"]
        + 0.50 * row["end_xy_m"]
    )


def aggregate_trial(case_rows: list[dict]) -> dict:
    valid = [r for r in case_rows if not r["failed"]]
    failures = len(case_rows) - len(valid)
    objective = sum(score_case(r) for r in case_rows) / max(1, len(case_rows))
    by_preset = {}
    for preset in PRESETS:
        subset = [r for r in case_rows if r["preset"] == preset]
        ok = [r for r in subset if not r["failed"]]
        by_preset[preset] = {
            "runs": len(subset),
            "failures": len(subset) - len(ok),
            "mean_xy_rms_mm": round(1000.0 * sum(r["xy_rms_m"] for r in ok) / len(ok), 2) if ok else None,
            "mean_xy_peak_mm": round(1000.0 * sum(r["xy_peak_m"] for r in ok) / len(ok), 2) if ok else None,
            "mean_yaw_rms_deg": round(sum(r["yaw_rms_deg"] for r in ok) / len(ok), 3) if ok else None,
            "mean_end_xy_mm": round(1000.0 * sum(r["end_xy_m"] for r in ok) / len(ok), 2) if ok else None,
            "max_wheel_rpm": round(max(r["peak_wheel_rpm"] for r in ok), 1) if ok else None,
        }
    by_speed = {}
    for v_max in sorted({r["v_max_mps"] for r in case_rows}):
        subset = [r for r in case_rows if r["v_max_mps"] == v_max]
        ok = [r for r in subset if not r["failed"]]
        by_speed[f"{v_max:.2f}"] = {
            "runs": len(subset),
            "failures": len(subset) - len(ok),
            "mean_xy_rms_mm": round(1000.0 * sum(r["xy_rms_m"] for r in ok) / len(ok), 2) if ok else None,
            "mean_xy_peak_mm": round(1000.0 * sum(r["xy_peak_m"] for r in ok) / len(ok), 2) if ok else None,
            "mean_yaw_rms_deg": round(sum(r["yaw_rms_deg"] for r in ok) / len(ok), 3) if ok else None,
            "mean_end_xy_mm": round(1000.0 * sum(r["end_xy_m"] for r in ok) / len(ok), 2) if ok else None,
            "max_wheel_rpm": round(max(r["peak_wheel_rpm"] for r in ok), 1) if ok else None,
        }
    return {
        "runs": len(case_rows),
        "failures": failures,
        "objective": round(objective, 6),
        "mean_xy_rms_mm": round(1000.0 * sum(r["xy_rms_m"] for r in valid) / len(valid), 2) if valid else None,
        "mean_xy_peak_mm": round(1000.0 * sum(r["xy_peak_m"] for r in valid) / len(valid), 2) if valid else None,
        "mean_yaw_rms_deg": round(sum(r["yaw_rms_deg"] for r in valid) / len(valid), 3) if valid else None,
        "mean_end_xy_mm": round(1000.0 * sum(r["end_xy_m"] for r in valid) / len(valid), 2) if valid else None,
        "max_wheel_rpm": round(max(r["peak_wheel_rpm"] for r in valid), 1) if valid else None,
        "by_preset": by_preset,
        "by_speed": by_speed,
    }


def suggest_params(trial) -> dict:
    return {
        "lead_time_s": trial.suggest_float("lead_time_s", 0.0, 0.16, step=0.005),
        "kv_accel_ff_s": trial.suggest_float("kv_accel_ff_s", 0.0, 0.08, step=0.005),
        "kp_xy": trial.suggest_float("kp_xy", 0.8, 5.0, step=0.1),
        "kp_yaw": trial.suggest_float("kp_yaw", 0.8, 5.0, step=0.1),
        "damping_ratio": trial.suggest_float("damping_ratio", 0.45, 1.30, step=0.05),
        "speed_gain_schedule": trial.suggest_categorical("speed_gain_schedule", [False, True]),
    }


def publish_summary(output: Path, status: str, started_at: float, cases_count: int,
                    baseline: dict | None, best: dict | None, history: list[dict]) -> None:
    completed_trials = len(history)
    completed_runs = completed_trials * cases_count
    elapsed = max(1e-6, time.time() - started_at)
    save(output / "summary.json", {
        "status": status,
        "task_id": "curve_tracking",
        "backend": f"Isaac Lab CUDA {cases_count}",
        "completed_trials": completed_trials,
        "completed_runs": completed_runs,
        "runs_per_hour": round(completed_runs * 3600.0 / elapsed, 1),
        "elapsed_seconds": round(elapsed, 1),
        "baseline": baseline,
        "best": best,
        "recent_trials": history[-10:],
    })


def run_optimizer(args) -> None:
    import numpy as np
    import omni.physics.tensors
    import optuna
    from pxr import UsdUtils
    import torch

    from isaaclab.sim import SimulationCfg, SimulationContext
    from isaaclab_physx.physics.physx_manager_cfg import PhysxCfg
    from lab_translation_odometry import TranslationOdometry

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    trajectories = {}
    if args.validation:
        import curve_validation as validation
        cases = validation.build_cases()
        trajectories = {name: plan_from_dict(validation.plan_spec(name)) for name in validation.ROUTES}
    else:
        cases = build_curve_cases(smoke=args.smoke)
        for case in cases:
            key = (case["preset"], case["v_max_mps"])
            if key not in trajectories:
                spec = preset_spec(
                    case["preset"],
                    constraints={"v_max_mps": case["v_max_mps"], "wheel_max_rpm": WHEEL_MAX_RPM, "steer_max_dps": 480.0},
                )
                trajectories[key] = plan_from_dict(spec)

    sim = SimulationContext(SimulationCfg(
        device=args.device, dt=DT, physics_prim_path="/World/PhysicsScene",
        physics=PhysxCfg(), create_stage_in_memory=not args.gui,
    ))
    roots, origins_map, geometry, zeros, signs, names = build_scene(sim.stage, args.usd, cases)
    if args.validation:
        if not all(math.isclose(m[2], validation.WHEEL_RADIUS, abs_tol=1e-6) for m in geometry):
            raise ValueError("Recompute the 900 rpm cruise reference for this asset")
        args.model_layers = validation.check_model(sim.stage, args.usd, cases)
    if args.gui:
        from pxr import Gf, UsdGeom, UsdLux, Vt

        sky = UsdLux.DomeLight.Define(sim.stage, "/World/Sky")
        sky.CreateIntensityAttr(550.0)
        sun = UsdLux.DistantLight.Define(sim.stage, "/World/Sun")
        sun.CreateIntensityAttr(1500.0)
        sun.AddRotateXYZOp().Set(Gf.Vec3f(37.0, -25.0, -30.0))

        # Draw each environment's reference trajectory curve slightly above the floor.
        forward_rad = math.radians(RAMP_FORWARD_DEG)
        fwd_x, fwd_y = math.cos(forward_rad), math.sin(forward_rad)
        left_x, left_y = -fwd_y, fwd_x
        for idx, (root_path, case) in enumerate(zip(roots, cases)):
            ox, oy, _ = origins_map[root_path]
            traj = trajectories[(case["preset"], case["v_max_mps"])]
            n_pts = max(40, int(traj.duration_s / 0.1) + 1)
            pts = []
            for k in range(n_pts):
                sample = traj.sample(traj.duration_s * k / (n_pts - 1))
                wx = ox + sample.x_m * fwd_x + sample.y_m * left_x
                wy = oy + sample.x_m * fwd_y + sample.y_m * left_y
                pts.append(Gf.Vec3f(wx, wy, 0.015))
            curve = UsdGeom.BasisCurves.Define(sim.stage, f"/World/envs/env_{idx:05d}/RefPath")
            curve.CreateTypeAttr(UsdGeom.Tokens.linear)
            curve.CreateCurveVertexCountsAttr([len(pts)])
            curve.CreatePointsAttr(Vt.Vec3fArray(pts))
            curve.CreateWidthsAttr([0.04])
            color = Gf.Vec3f(0.15, 0.75, 1.0) if case["v_max_mps"] < 2.5 else Gf.Vec3f(1.0, 0.35, 0.15)
            curve.CreateDisplayColorAttr([color])

        xs = [origins_map[r][0] for r in roots]
        ys = [origins_map[r][1] for r in roots]
        cx, cy = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))
        span = max(max(xs) - min(xs), max(ys) - min(ys), 10.0)
        sim.set_camera_view(
            eye=[cx + 0.7 * span, cy - 0.85 * span, 0.75 * span],
            target=[cx, cy, 0.0],
        )
    sim.reset()
    sim.step(render=args.gui)

    stage_id = UsdUtils.StageCache.Get().GetId(sim.stage).ToLongInt()
    tensor = omni.physics.tensors.create_simulation_view("torch", stage_id=stage_id)
    pattern = roots[0].replace("/env_00000/", "/env_*/")
    view = tensor.create_articulation_view(pattern)
    paths = list(view.prim_paths)
    if set(paths) != set(roots) or len(paths) != len(roots):
        raise RuntimeError(f"Expected {len(roots)} articulations, got {len(paths)}")
    by_path = dict(zip(roots, cases))
    cases = [by_path[path] for path in paths]
    origins = np.asarray([origins_map[path] for path in paths], dtype=float)
    count = len(cases)

    steer = [view.shared_metatype.dof_names.index(pair[0]) for pair in names]
    wheel = [view.shared_metatype.dof_names.index(pair[1]) for pair in names]
    steer_index = torch.tensor(steer, device=args.device)
    wheel_index = torch.tensor(wheel, device=args.device)
    ids = torch.arange(count, dtype=torch.int32, device=args.device)
    signs_arr = np.asarray(signs, dtype=float)
    torque_scale = np.asarray([case["torque_scale"] for case in cases], dtype=float)[:, None]
    steer_torque_per_raw = torque_scale * (TORQUE_PER_RAW * GEAR_EFFICIENCY / STEER_RATIO)
    wheel_torque_per_raw = torque_scale * (TORQUE_PER_RAW * GEAR_EFFICIENCY / DRIVE_RATIO)

    # Settle once and snapshot clean initial physics state for fast per-trial resets.
    for _ in range(round(SETTLE_SECONDS / DT)):
        sim.step(render=False)
    init_root_transforms = view.get_root_transforms().clone()
    init_root_velocities = torch.zeros_like(view.get_root_velocities())
    init_dof_positions = view.get_dof_positions().clone()
    init_dof_velocities = torch.zeros_like(view.get_dof_velocities())
    efforts = torch.zeros_like(init_dof_positions)

    def evaluate_candidate(params, *, recording=None) -> list[dict]:
        view.set_root_transforms(init_root_transforms, ids)
        view.set_root_velocities(init_root_velocities, ids)
        view.set_dof_positions(init_dof_positions, ids)
        view.set_dof_velocities(init_dof_velocities, ids)
        efforts.zero_()
        view.set_dof_actuation_forces(efforts, ids)
        sim.step(render=False)

        feedback = np.empty((count, 3, 3), dtype=np.float32)
        heading = np.zeros((count, 2), dtype=np.float32)
        continuous_yaw = np.zeros(count, dtype=float)
        zero_cmd = np.zeros((count, 3), dtype=np.float32)
        target = np.zeros((count, 3), dtype=np.float32)
        failed = np.zeros(count, dtype=bool)
        fail_reason = [""] * count
        peak_wheel = np.zeros(count, dtype=float)
        tick = 0
        rest_ticks = round((validation.REST_S if args.validation else 0.15) / DT)

        if args.validation:
            followers = [validation.make_follower(c["preset"], trajectories[c["preset"]], params) for c in cases]
            peak_tick = np.zeros(count, dtype=int)
            peak_axis = np.zeros(count, dtype=int)
        else:
            cfg = follower_config_from_params(params)
            followers = [
                TrajectoryFollower(trajectories[(c["preset"], c["v_max_mps"])], cfg)
                for c in cases
            ]
        durations = [f.trajectory.duration_s for f in followers]
        max_duration = max(durations) + SETTLE_EXTRA_S
        substeps = round(CONTROL_DT_S / DT)
        total_steps = math.ceil(max_duration / CONTROL_DT_S)

        with ExitStack() as stack:
            control = BatchControl(args.library, geometry, count, stack)
            if args.validation:
                control.set_wheel_caps([f.trajectory.constraints.wheel_max_rpm for f in followers])
            else:
                control.set_wheel_cap_rpm(WHEEL_MAX_RPM)
            limits = view.get_dof_max_velocities().clone()
            limits[:, steer], limits[:, wheel] = control.velocity_limits
            odometry = TranslationOdometry(args.f405_library, view, list(range(count)), stack)
            odom_dofs = torch.as_tensor(odometry.dofs, device=limits.device)
            limits[:, odom_dofs] = 7500.0 * math.tau / 60.0
            view.set_dof_max_velocities(limits, ids.to(limits.device))

            def step_physics(cmd_batch):
                nonlocal tick, continuous_yaw
                if not args.validation and tick % 5 == 0:
                    x, y, z, w = view.get_root_transforms().cpu().numpy()[:, 3:].astype(float).T
                    wrapped = np.rad2deg(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
                    continuous_yaw += (wrapped - continuous_yaw + 180.0) % 360.0 - 180.0
                    heading[:, 0] = continuous_yaw
                    heading[:, 1] = np.rad2deg(view.get_root_velocities().cpu().numpy()[:, 5])
                pos = view.get_dof_positions().cpu().numpy()
                vel = view.get_dof_velocities().cpu().numpy()
                if args.validation:
                    if tick % 20 == 0:
                        gyro = view.get_root_velocities().cpu().numpy()[:, 5].copy()
                    else:
                        gyro = odometry.yaw_rate
                    odometry.update(pos, gyro)
                    heading[:, 0] = np.rad2deg(odometry.pose[:, 2])
                    heading[:, 1] = np.rad2deg(odometry.yaw_rate)
                else:
                    odometry.update(pos, np.deg2rad(heading[:, 1]))
                for idx in np.flatnonzero(odometry.fault & ~failed):
                    fail_reason[idx] = f"odom_fault@t={tick*DT:.2f}s"
                failed[:] |= odometry.fault
                feedback[:, :, 0] = zeros + signs_arr * np.rad2deg(pos[:, steer])
                feedback[:, :, 1] = signs_arr * vel[:, steer] * RPM_PER_RAD_S
                feedback[:, :, 2] = vel[:, wheel] * RPM_PER_RAD_S
                wheel_speed = np.abs(feedback[:, :, 2])
                maximum = np.max(wheel_speed, axis=1)
                if args.validation:
                    changed = maximum > peak_wheel
                    peak_tick[changed] = tick - rest_ticks
                    peak_axis[changed] = np.argmax(wheel_speed, axis=1)[changed]
                np.maximum(peak_wheel, maximum, out=peak_wheel)
                raw = control.currents(cmd_batch, feedback, heading).astype(np.int32)
                for idx in np.flatnonzero((control.valid == 0) & ~failed):
                    fail_reason[idx] = f"ctrl_invalid@t={tick*DT:.2f}s"
                failed[:] |= control.valid == 0
                motor1, motor2 = raw[:, :, 0], raw[:, :, 1]
                steer_effort = signs_arr * (motor1 + motor2) * steer_torque_per_raw
                wheel_effort = (motor1 - motor2) * wheel_torque_per_raw
                efforts[:, steer_index] = torch.as_tensor(steer_effort, dtype=efforts.dtype, device=args.device)
                efforts[:, wheel_index] = torch.as_tensor(wheel_effort, dtype=efforts.dtype, device=args.device)
                view.set_dof_actuation_forces(efforts, ids)
                sim.step(render=args.gui and (tick % 20 == 0))
                tick += 1

            # The measured figure-eight profile starts with a neutral rest.
            for _ in range(rest_ticks):
                step_physics(zero_cmd)
                if args.validation and tick % substeps == 0:
                    validation.check_profiles(cases, odometry, failed, fail_reason)

            start_pose = view.get_root_transforms().cpu().numpy().astype(float)
            start_xyz = start_pose[:, :3] - origins
            if args.validation:
                x, y, z, w = start_pose[:, 3:].T
                start_yaw = np.rad2deg(np.arctan2(2*(w*z+x*y), 1-2*(y*y+z*z)))
            else:
                start_yaw = continuous_yaw.copy()
            world_angle = np.deg2rad(start_yaw + RAMP_FORWARD_DEG)
            world_forward = np.column_stack((np.cos(world_angle), np.sin(world_angle)))
            world_left = np.column_stack((-world_forward[:, 1], world_forward[:, 0]))
            peak_wheel.fill(0.0)
            if args.validation:
                return validation.measure(cases, followers, odometry, step_physics, view, origins,
                                          start_xyz, world_forward, world_left, start_yaw, failed,
                                          fail_reason, peak_wheel, peak_tick, peak_axis, substeps, feedback, recording)

            for i, follower in enumerate(followers):
                init_pose = SimpleNamespace(x_mm=0.0, y_mm=0.0, yaw_deg=0.0, validity=0x03)
                follower.start(init_pose)

            xy_sq_sum = np.zeros(count, dtype=float)
            yaw_sq_sum = np.zeros(count, dtype=float)
            xy_peak = np.zeros(count, dtype=float)
            yaw_peak = np.zeros(count, dtype=float)
            samples = np.zeros(count, dtype=int)
            end_xy = np.full(count, np.nan, dtype=float)
            end_yaw = np.full(count, np.nan, dtype=float)
            true_x = np.zeros(count, dtype=float)
            true_y = np.zeros(count, dtype=float)
            true_yaw_deg = np.zeros(count, dtype=float)

            for step_idx in range(total_steps):
                elapsed_s = step_idx * CONTROL_DT_S
                target.fill(0.0)
                for i, follower in enumerate(followers):
                    if failed[i] or follower.done:
                        continue
                    fb_pose = SimpleNamespace(
                        x_mm=float(true_x[i] * 1000.0),
                        y_mm=float(true_y[i] * 1000.0),
                        yaw_deg=float(true_yaw_deg[i]),
                        validity=0x03,
                    )
                    try:
                        vx_body, vy_body, omega = follower.update(elapsed_s, fb_pose)
                    except TrajectoryStop as exc:
                        if not failed[i]:
                            fail_reason[i] = f"traj_stop({exc})@t={elapsed_s:.2f}s"
                        failed[i] = True
                        continue
                    # Map robot forward/left/CCW into grounded CAD body frame (RAMP_FORWARD_DEG = -90 deg).
                    target[i, 0] = vy_body
                    target[i, 1] = -vx_body
                    target[i, 2] = omega

                for _ in range(substeps):
                    step_physics(target)

                pose_now = view.get_root_transforms().cpu().numpy().astype(float)
                local_xyz = pose_now[:, :3] - origins
                pose_bad = (
                    ~np.isfinite(pose_now).all(axis=1)
                    | (local_xyz[:, 2] <= 0.0)
                    | (local_xyz[:, 2] >= 0.30)
                    | (np.sum(pose_now[:, 3:5] ** 2, axis=1) > 0.1)
                )
                for idx in np.flatnonzero(pose_bad & ~failed):
                    fail_reason[idx] = f"pose_bad(z={local_xyz[idx,2]:.3f},tilt={np.sum(pose_now[idx,3:5]**2):.3f})@t={elapsed_s:.2f}s"
                failed[:] |= pose_bad
                disp = local_xyz[:, :2] - start_xyz[:, :2]
                true_x = np.sum(disp * world_forward, axis=1)
                true_y = np.sum(disp * world_left, axis=1)
                true_yaw_deg = continuous_yaw - start_yaw

                t_meas = elapsed_s + CONTROL_DT_S
                if args.smoke and (step_idx % 50 == 0 or (step_idx <= 60 and step_idx % 10 == 0)):
                    r0 = followers[0].trajectory.sample(min(t_meas, durations[0]))
                    print(
                        f"  t={t_meas:4.2f}s ref=({r0.x_m:+.3f},{r0.y_m:+.3f}) "
                        f"true=({true_x[0]:+.3f},{true_y[0]:+.3f},z={local_xyz[0,2]:.3f}) "
                        f"steer=({feedback[0,0,0]:+.0f},{feedback[0,1,0]:+.0f},{feedback[0,2,0]:+.0f}) "
                        f"rpm=({feedback[0,0,2]:+.0f},{feedback[0,1,2]:+.0f},{feedback[0,2,2]:+.0f}) "
                        f"cmd=({target[0,0]:+.2f},{target[0,1]:+.2f},{target[0,2]:+.2f})",
                        flush=True,
                    )
                for i, follower in enumerate(followers):
                    if failed[i]:
                        continue
                    ref = follower.trajectory.sample(min(t_meas, durations[i]))
                    err_xy = math.hypot(ref.x_m - true_x[i], ref.y_m - true_y[i])
                    err_yaw = abs(math.remainder(ref.yaw_deg - true_yaw_deg[i], 360.0))
                    if t_meas <= durations[i] + 1e-6:
                        xy_sq_sum[i] += err_xy * err_xy
                        yaw_sq_sum[i] += err_yaw * err_yaw
                        xy_peak[i] = max(xy_peak[i], err_xy)
                        yaw_peak[i] = max(yaw_peak[i], err_yaw)
                        samples[i] += 1
                    if follower.done and np.isnan(end_xy[i]):
                        end_ref = follower.trajectory.sample(durations[i])
                        end_xy[i] = math.hypot(end_ref.x_m - true_x[i], end_ref.y_m - true_y[i])
                        end_yaw[i] = abs(math.remainder(end_ref.yaw_deg - true_yaw_deg[i], 360.0))
                if all(failed[i] or followers[i].done for i in range(count)):
                    break

            # Fill terminal errors for any non-failed runs that reached end of horizon
            pose_final = view.get_root_transforms().cpu().numpy().astype(float)
            disp_final = (pose_final[:, :3] - origins)[:, :2] - start_xyz[:, :2]
            true_x_final = np.sum(disp_final * world_forward, axis=1)
            true_y_final = np.sum(disp_final * world_left, axis=1)
            true_yaw_final = continuous_yaw - start_yaw
            for i, follower in enumerate(followers):
                if not failed[i] and np.isnan(end_xy[i]):
                    end_ref = follower.trajectory.sample(durations[i])
                    end_xy[i] = math.hypot(end_ref.x_m - true_x_final[i], end_ref.y_m - true_y_final[i])
                    end_yaw[i] = abs(math.remainder(end_ref.yaw_deg - true_yaw_final[i], 360.0))

        rows = []
        for i, case in enumerate(cases):
            ok = not bool(failed[i]) and samples[i] > 0
            rows.append({
                "preset": case["preset"],
                "v_max_mps": case["v_max_mps"],
                "friction": case["friction"],
                "failed": not ok,
                "xy_rms_m": math.sqrt(xy_sq_sum[i] / samples[i]) if ok else None,
                "xy_peak_m": float(xy_peak[i]) if ok else None,
                "yaw_rms_deg": math.sqrt(yaw_sq_sum[i] / samples[i]) if ok else None,
                "yaw_peak_deg": float(yaw_peak[i]) if ok else None,
                "end_xy_m": float(end_xy[i]) if ok else None,
                "end_yaw_deg": float(end_yaw[i]) if ok else None,
                "peak_wheel_rpm": float(peak_wheel[i]) if ok else None,
            })
        if args.smoke and any(fail_reason):
            for i, case in enumerate(cases):
                if fail_reason[i]:
                    print(f"  FAIL env={i} {case['preset']} v={case['v_max_mps']}: {fail_reason[i]} peak_rpm={peak_wheel[i]:.1f}", flush=True)
        return rows

    if args.validation:
        return validation.run(args, cases, evaluate_candidate)

    study = optuna.create_study(
        storage=f"sqlite:///{(output / 'optuna.db').resolve()}",
        study_name="curve_tracking",
        direction="minimize",
        sampler=optuna.samplers.TPESampler(seed=args.seed, n_startup_trials=6, multivariate=True),
        load_if_exists=True,
    )
    if not study.get_trials(deepcopy=False):
        study.enqueue_trial(BASELINE_PARAMS)

    started_at = time.time()
    history_path = output / "trials.jsonl"
    history: list[dict] = []
    if history_path.exists():
        history = [json.loads(line) for line in history_path.read_text().splitlines() if line]
    baseline_record = next((row for row in history if row.get("is_baseline")), None)
    best_record = min(history, key=lambda row: row["metrics"]["objective"]) if history else None

    trials_done_now = 0
    status = "running"
    while args.max_trials is None or trials_done_now < args.max_trials:
        if args.until is not None and time.time() >= args.until.timestamp():
            status = "deadline_reached"
            break
        if shutil.disk_usage(output).free < 2 * 1024**3:
            raise RuntimeError("Less than 2 GiB free disk space")
        trial = study.ask()
        params = suggest_params(trial)
        t0 = time.perf_counter()
        case_rows = evaluate_candidate(params)
        elapsed_trial = round(time.perf_counter() - t0, 2)
        metrics = aggregate_trial(case_rows)
        study.tell(trial, metrics["objective"])
        is_baseline = trial.number == 0 and params == BASELINE_PARAMS
        record = {
            "trial": trial.number,
            "is_baseline": is_baseline,
            "params": params,
            "metrics": metrics,
            "elapsed_s": elapsed_trial,
            "at": datetime.now().astimezone().isoformat(),
        }
        with history_path.open("a") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        history.append(record)
        if is_baseline or baseline_record is None:
            baseline_record = record
        if best_record is None or metrics["objective"] < best_record["metrics"]["objective"]:
            best_record = record
        trials_done_now += 1
        publish_summary(output, "running", started_at, count, baseline_record, best_record, history)
        print(
            f"trial={trial.number} obj={metrics['objective']:.4f} "
            f"xy_rms={metrics['mean_xy_rms_mm']}mm fail={metrics['failures']}/{metrics['runs']} "
            f"elapsed={elapsed_trial}s",
            flush=True,
        )
    else:
        status = "completed"

    publish_summary(output, status, started_at, count, baseline_record, best_record, history)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--until", type=datetime.fromisoformat)
    parser.add_argument("--max-trials", type=int)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--f405-library", type=Path, default=DEFAULT_F405_LIBRARY)
    parser.add_argument("--validation", action="store_true", help="Run paired F405 holdout instead of optimization")
    parser.add_argument("--record-links", action="store_true", help="Save synchronized PhysX link poses for replay")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--gui", action="store_true", help="Open Isaac Lab 3D viewport to watch parallel environments live")
    args = parser.parse_args()

    if args.record_links and not args.validation:
        parser.error("--record-links requires --validation")
    if args.validation and (args.gui or args.smoke):
        parser.error("--validation requires headless full cases")

    from isaaclab.app import AppLauncher

    app_launcher = AppLauncher(headless=not args.gui, device=args.device)
    simulation_app = app_launcher.app
    try:
        run_optimizer(args)
    except Exception:
        # Kit's fast shutdown may exit with code zero even when Python raised.
        import traceback
        traceback.print_exc()
        sys.stderr.flush()
        import os
        os._exit(1)
    else:
        simulation_app.close()


if __name__ == "__main__":
    main()
