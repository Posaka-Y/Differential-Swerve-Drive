"""Exercise paired steer/wheel velocities throughout the motor RPM envelope in PhysX."""

import argparse
from contextlib import ExitStack
import ctypes
from itertools import product
import json
from pathlib import Path

import numpy as np

from drive import DEFAULT_ASSET, DRIVE_RATIO, DT, GEAR_EFFICIENCY, RPM_PER_RAD_S, STEER_RATIO, TORQUE_PER_RAW
from lab_batch import build_scene
from steer_tune import LIBRARY, SteeringControl, read_gains

MOTOR_RPM = 469.0
RAMP_S, CRUISE_S, HOLD_S = 1.2, .50, 1.0
SOLVER_VELOCITY_HEADROOM = 1.25


def mount_robot(stage, root_path, use_imported_body_limit):
    from pxr import Gf, PhysxSchema, Usd, UsdGeom, UsdPhysics

    root = stage.GetPrimAtPath(root_path)
    robot_path = root.GetParent().GetParent().GetPath()
    # Keep the module above the ground plane while both axes run at speed.
    robot = UsdGeom.Xformable(stage.GetPrimAtPath(robot_path))
    # The fixture loads the axes with explicit drag torques.
    for prim in Usd.PrimRange(robot.GetPrim()):
        if prim.HasAPI(UsdPhysics.CollisionAPI):
            UsdPhysics.CollisionAPI(prim).CreateCollisionEnabledAttr(False)
        if (not use_imported_body_limit and prim.IsA(UsdPhysics.RevoluteJoint)
                and prim.GetName() in ("wheel_link_1", "wheel_link_2", "wheel_link_3")):
            wheel, = UsdPhysics.RevoluteJoint(prim).GetBody1Rel().GetTargets()
            # The child rotates about the wheel axis while the parent steers.
            # Keep the solver's rigid-body ceiling above either joint bound.
            deg_s = 6 * SOLVER_VELOCITY_HEADROOM * MOTOR_RPM * np.hypot(DRIVE_RATIO, STEER_RATIO)
            body = PhysxSchema.PhysxRigidBodyAPI.Apply(stage.GetPrimAtPath(wheel))
            body.CreateMaxAngularVelocityAttr(float(deg_s))
    translate, = [op for op in robot.GetOrderedXformOps() if op.GetOpType() == UsdGeom.XformOp.TypeTranslate]
    translate.Set(translate.Get() + Gf.Vec3d(0, 0, .25))
    transform = UsdGeom.XformCache().GetLocalToWorldTransform(root)
    mount = UsdPhysics.FixedJoint.Define(stage, robot_path.AppendChild("BaseMount"))
    mount.CreateBody0Rel().SetTargets([root.GetPath()])
    mount.CreateLocalPos1Attr(Gf.Vec3f(transform.ExtractTranslation()))
    mount.CreateLocalRot1Attr(Gf.Quatf(transform.ExtractRotationQuat()))
    root.RemoveAPI(UsdPhysics.ArticulationRootAPI)
    prim = mount.GetPrim()
    UsdPhysics.ArticulationRootAPI.Apply(prim)
    settings = PhysxSchema.PhysxArticulationAPI.Apply(prim)
    settings.CreateSolverPositionIterationCountAttr(32)
    settings.CreateSolverVelocityIterationCountAttr(4)
    settings.CreateSleepThresholdAttr(0)
    settings.CreateEnabledSelfCollisionsAttr(False)
    return str(prim.GetPath())


def ramp(time, ramp_s, cruise_s):
    if time < ramp_s:
        phase = np.pi * time / ramp_s
        return (.5 * (1 - np.cos(phase)), .5 * np.pi / ramp_s * np.sin(phase),
                .5 * (time - ramp_s / np.pi * np.sin(phase)))
    if time < ramp_s + cruise_s:
        return 1.0, 0.0, time - .5 * ramp_s
    if time < 2 * ramp_s + cruise_s:
        u = time - ramp_s - cruise_s
        phase = np.pi * u / ramp_s
        return (.5 * (1 + np.cos(phase)), -.5 * np.pi / ramp_s * np.sin(phase),
                .5 * ramp_s + cruise_s + .5 * (u + ramp_s / np.pi * np.sin(phase)))
    return 0.0, 0.0, ramp_s + cruise_s


def cases_for(args):
    if args.wheel_sweep is not None:
        return [{"steer_rpm": 0.0, "wheel_rpm": speed} for speed in args.wheel_sweep]
    grid = np.linspace(-1, 1, args.grid)
    budget = args.motor_budget
    if args.steer_cap == "full":
        points = [((a + b) * .5 * budget * STEER_RATIO, (a - b) * .5 * budget * DRIVE_RATIO)
                  for a, b in product(grid, repeat=2)
                  if not args.boundary or max(abs(a), abs(b)) == 1]
    else:
        points = [(a * 90, b * (budget - abs(a * 90) / STEER_RATIO) * DRIVE_RATIO)
                  for a, b in product(grid, repeat=2)
                  if not args.boundary or max(abs(a), abs(b)) == 1]
    return [{"steer_rpm": float(s), "wheel_rpm": float(w)} for s, w in points]


def measure(args):
    import omni.physics.tensors
    import torch
    from isaaclab.sim import SimulationCfg, SimulationContext
    from isaaclab_physx.physics.physx_manager_cfg import PhysxCfg
    from pxr import UsdUtils

    cases = cases_for(args)
    sim = SimulationContext(SimulationCfg(
        device=args.device, dt=DT, physics_prim_path="/World/PhysicsScene",
        physics=PhysxCfg(), create_stage_in_memory=True,
    ))
    roots, _, geometry, zeros, signs, names = build_scene(sim.stage, args.usd,
                                                         [{"friction": .6} for _ in cases])
    mounts = [mount_robot(sim.stage, root, args.use_imported_body_limit) for root in roots]
    sim.reset()
    sim.step(render=False)
    stage_id = UsdUtils.StageCache.Get().GetId(sim.stage).ToLongInt()
    tensor = omni.physics.tensors.create_simulation_view("torch", stage_id=stage_id)
    view = tensor.create_articulation_view(mounts[0].replace("/env_00000/", "/env_*/"))
    if set(view.prim_paths) != set(mounts) or not view.shared_metatype.fixed_base:
        raise RuntimeError("Could not mount every articulation")
    by_path = dict(zip(mounts, enumerate(cases), strict=True))
    order, cases = zip(*(by_path[path] for path in view.prim_paths), strict=True)
    count = len(cases)
    steer = [view.shared_metatype.dof_names.index(pair[0]) for pair in names]
    wheel = [view.shared_metatype.dof_names.index(pair[1]) for pair in names]
    zero = np.asarray(zeros)
    signs = np.asarray(signs)
    ids = torch.arange(count, dtype=torch.int32, device=args.device)
    efforts = torch.zeros_like(view.get_dof_positions())
    torque = TORQUE_PER_RAW * GEAR_EFFICIENCY
    limits = view.get_dof_max_velocities().clone()
    limits[:, steer] = SOLVER_VELOCITY_HEADROOM * MOTOR_RPM * STEER_RATIO / RPM_PER_RAD_S
    limits[:, wheel] = SOLVER_VELOCITY_HEADROOM * MOTOR_RPM * DRIVE_RATIO / RPM_PER_RAD_S
    view.set_dof_max_velocities(limits, ids.to(limits.device))
    steer_rpm = np.array([case["steer_rpm"] for case in cases])[:, None]
    wheel_rpm = np.array([case["wheel_rpm"] for case in cases])[:, None]
    targets = np.zeros((count, 3, 4), dtype=np.float32)
    feedback = np.empty((count, 3, 3), dtype=np.float32)
    history = np.zeros((args.delay_ms + 1, count, 3, 3), dtype=np.float32)
    trace = []
    start = round(.5 / DT)
    end = start + round((2 * args.ramp_seconds + args.cruise_seconds + HOLD_S) / DT)
    absolute_angle = np.zeros((count, 3))
    previous_angle = np.zeros_like(absolute_angle)

    with ExitStack() as stack:
        controller = SteeringControl(args.library, geometry, count, stack)
        controller.configure([args.profile] * count)
        configure_wheel = controller.library_api.dsd_sim_configure_wheel_bench
        configure_wheel.argtypes = [ctypes.c_void_p, *([ctypes.c_float] * 4)]
        configure_wheel.restype = ctypes.c_bool
        for handle in controller.handles:
            if not configure_wheel(handle, *args.wheel_tuning):
                raise ValueError("Wheel tuning is outside the bench parameter range")
        if args.steer_cap == "full":
            enable = controller.library_api.dsd_sim_enable_full_envelope
            enable.argtypes = [ctypes.c_void_p]
            enable.restype = None
            for handle in controller.handles:
                enable(handle)
        for tick in range(end):
            time = (tick - start) * DT
            rate, accel, integral = ramp(max(time, 0), args.ramp_seconds, args.cruise_seconds)
            targets[:, :, 0] = zero + steer_rpm * (integral * 6)
            targets[:, :, 1] = steer_rpm * (rate * 6)
            targets[:, :, 2] = steer_rpm * (accel * 6)
            targets[:, :, 3] = wheel_rpm * rate
            positions = view.get_dof_positions().cpu().numpy()
            velocities = view.get_dof_velocities().cpu().numpy()
            steer_actual = velocities[:, steer] * signs * RPM_PER_RAD_S
            wheel_actual = velocities[:, wheel] * RPM_PER_RAD_S
            angles = np.rad2deg(positions[:, steer]) * signs
            absolute_angle += (angles - previous_angle + 180) % 360 - 180
            previous_angle[:] = angles
            feedback[:, :, 0] = np.rint((angles + zero) * 4096 / 360) * 360 / 4096
            common, diff = steer_actual / STEER_RATIO, wheel_actual / DRIVE_RATIO
            motor_a, motor_b = common + diff, common - diff
            c620_a, c620_b = np.rint(motor_a * 19), np.rint(motor_b * 19)
            feedback[:, :, 1] = (c620_a + c620_b) * (STEER_RATIO / 38)
            feedback[:, :, 2] = (c620_a - c620_b) * (DRIVE_RATIO / 38)
            if tick == 0:
                history[:] = feedback
            history[tick % len(history)] = feedback
            delayed = history[(tick - args.delay_ms) % len(history)]
            currents = controller.joint_currents(targets, delayed).astype(np.int32)
            steer_effort = (currents[:, :, 0] + currents[:, :, 1]) * torque * signs / STEER_RATIO
            wheel_effort = (currents[:, :, 0] - currents[:, :, 1]) * torque / DRIVE_RATIO
            steer_effort -= args.steer_load * np.tanh(velocities[:, steer] / .2)
            wheel_effort -= args.wheel_load * np.tanh(velocities[:, wheel] / .2)
            efforts[:, steer] = torch.as_tensor(steer_effort, dtype=efforts.dtype, device=args.device)
            efforts[:, wheel] = torch.as_tensor(wheel_effort, dtype=efforts.dtype, device=args.device)
            view.set_dof_actuation_forces(efforts, ids)
            if tick >= start:
                trace.append(np.stack((steer_actual, wheel_actual, motor_a, motor_b,
                                       absolute_angle, np.max(np.abs(currents), axis=-1),
                                       .5 * np.abs(currents[:, :, 0] - currents[:, :, 1])), axis=-1))
            sim.step(render=False)

    trace = np.asarray(trace)
    plateau = trace[round(args.ramp_seconds / DT):round((args.ramp_seconds + args.cruise_seconds) / DT)]
    hold = trace[-round(.2 / DT):]
    results = []
    for i, case in enumerate(cases):
        requested = np.array([case["steer_rpm"], case["wheel_rpm"]])
        rms = np.sqrt(np.mean((plateau[:, i, :, :2] - requested)**2, axis=0))
        rate_peak = np.max(np.abs(trace[:, i, :, 2:4]))
        final_angle = case["steer_rpm"] * (args.ramp_seconds + args.cruise_seconds) * 6
        angle_error = float(np.max(np.abs(hold[:, i, :, 4] - final_angle)))
        hold_rpm = np.max(np.abs(hold[:, i, :, :2]), axis=(0, 1))
        peak_raw = int(np.max(trace[:, i, :, 5]))
        worst_rms = rms.max(axis=0)
        results.append({
            **case, "point": order[i] + 1, "cruise_mean_rpm": plateau[:, i, :, :2].mean(axis=(0, 1)).tolist(),
            "cruise_rms_error_rpm": worst_rms.tolist(), "peak_motor_rpm": float(rate_peak),
            "last_200ms_max_speed_rpm": hold_rpm.tolist(),
            "last_200ms_max_angle_error_deg": angle_error, "peak_current_raw": peak_raw,
            "cruise_current_limit_fraction": float(np.max(np.mean(plateau[:, i, :, 5] >= 4000, axis=0))),
            "cruise_mean_drive_current_raw": float(np.mean(plateau[:, i, :, 6])),
            "current_limit_time_s": float(np.max(np.sum(trace[:, i, :, 5] >= 4000, axis=0)) * DT),
            "speed_tracking_ok": bool(np.all(worst_rms <= np.maximum(np.abs(requested) * .05, [3, 10]))),
            "settled_ok": bool(angle_error <= .5 and np.all(hold_rpm <= [2, 5])),
            "motor_limit_ok": bool(rate_peak <= MOTOR_RPM + .5),
        })
    return sorted(results, key=lambda case: case["point"])


def main():
    from isaaclab.app import AppLauncher

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--library", type=Path, default=LIBRARY)
    parser.add_argument("--gain-profile", type=Path, required=True)
    parser.add_argument("--steer-cap", choices=("90", "full"), default="90")
    parser.add_argument("--motor-budget", type=float, choices=(422.1, 469.0), default=469.0)
    parser.add_argument("--grid", type=int, choices=(3, 5, 7), default=5)
    parser.add_argument("--boundary", action="store_true")
    parser.add_argument("--wheel-sweep", type=float, nargs="+", metavar="RPM",
                        help="test only the given pure-wheel speeds for log comparison")
    parser.add_argument("--use-imported-body-limit", action="store_true",
                        help="retain the original USD wheel-body speed ceiling for A/B diagnostics")
    parser.add_argument("--delay-ms", type=int, choices=range(6), default=0)
    parser.add_argument("--steer-load", type=float, default=0)
    parser.add_argument("--wheel-load", type=float, default=0)
    parser.add_argument("--wheel-tuning", type=float, nargs=4, default=(1, 1, 1, 0),
                        metavar=("KP_SCALE", "KI_SCALE", "STEADY_FF_SCALE", "BACKCALC"))
    parser.add_argument("--ramp-seconds", type=float, default=RAMP_S)
    parser.add_argument("--cruise-seconds", type=float, default=CRUISE_S)
    parser.add_argument("--output", type=Path, required=True)
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    inputs = (args.gain_profile, args.usd, args.library)
    if args.output.suffix != ".json" or any(args.output.resolve() == path.resolve() for path in inputs):
        parser.error("choose a separate result JSON")
    if not all(np.isfinite(v) and 0 <= v <= 2 for v in (args.steer_load, args.wheel_load)):
        parser.error("load torque must be between 0 and 2 N m")
    if not 1.2 <= args.ramp_seconds <= 4 or not .3 <= args.cruise_seconds <= 2:
        parser.error("ramp must be 1.2–4 s and cruise .3–2 s")
    if args.wheel_sweep is not None and (args.boundary or len(set(args.wheel_sweep)) != len(args.wheel_sweep)
            or not all(np.isfinite(speed) and 0 < abs(speed) <= args.motor_budget * DRIVE_RATIO
                       for speed in args.wheel_sweep)):
        parser.error("wheel sweep needs distinct speeds inside the motor budget")
    args.profile = read_gains(json.loads(args.gain_profile.read_text()))
    args.usd = args.usd.resolve(strict=True)
    args.library = args.library.resolve(strict=True)
    args.steer_cap = int(args.steer_cap) if args.steer_cap == "90" else args.steer_cap
    app = AppLauncher(args).app
    try:
        rows = measure(args)
        result = {"steer_cap": args.steer_cap, "motor_rpm": MOTOR_RPM, "command_budget_rpm": args.motor_budget,
                  "grid": args.grid,
                  "use_imported_body_limit": args.use_imported_body_limit,
                  "delay_ms": args.delay_ms, "steer_load_nm": args.steer_load, "wheel_load_nm": args.wheel_load,
                  "ramp_s": args.ramp_seconds, "cruise_s": args.cruise_seconds, "hold_s": HOLD_S,
                  "gains": args.profile, "wheel_tuning": args.wheel_tuning, "cases": rows}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    finally:
        app.close()


if __name__ == "__main__":
    main()
