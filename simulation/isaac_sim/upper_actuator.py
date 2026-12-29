"""Exercise the CAD upper body with motor-limited efforts on a fixed PhysX base."""

import argparse
from contextlib import contextmanager
import json
import math
from pathlib import Path
import traceback

import numpy as np

from drive import LOWERED_LIDAR_ASSET as DEFAULT_ASSET, DEFAULT_URDF, DT, RPM_PER_RAD_S, prepare_robot, start_app
from upper_motion import (
    AXES, JOINT_NAMES, UpperBody, apply_joint_limits, export_preview, load_limit_profile, mapping, read_pose,
)

HERE = Path(__file__).resolve().parent
CONTROL_TICKS = 4  # Hold controller output for 4 ms (250 Hz MCU), integrate the physics at 1 ms.
OBSERVATION_TICKS = 20
POSITION_TOLERANCE = np.array([math.radians(0.5), 0.001, 0.001])
VELOCITY_TOLERANCE = np.array([0.05, 0.006, 0.006])


class Actuators:
    def __init__(self, specs, speed_fraction):
        self.specs = specs
        data = [specs[axis] for axis in AXES]
        self.travel = np.array([self.travel_per_output_rad(spec["transmission"]) for spec in data])
        self.efficiency = np.array([spec["external_efficiency"] for spec in data])
        self.rated = np.array([spec["rated_output_rpm"] for spec in data])
        self.noload = np.array([spec["no_load_output_rpm"] for spec in data])
        self.torque = np.array([spec["continuous_output_nm"] for spec in data])
        self.kp = np.array([spec["position_gain"] for spec in data])
        self.kv = np.array([spec["velocity_gain"] for spec in data])
        self.drag = np.array([spec["viscous_drag"] for spec in data], dtype=float)
        self.has_directional_drag = any("viscous_drag_extend" in s or "viscous_drag_retract" in s for s in data)
        self.drag_extend = np.array([s.get("viscous_drag_extend", s["viscous_drag"]) for s in data], dtype=float)
        self.drag_retract = np.array([s.get("viscous_drag_retract", s["viscous_drag"]) for s in data], dtype=float)
        # Only R reverses sign between the controller and the URDF. The
        # optional knee speeds and transition width are joint speeds (m/s).
        r = specs["r"]
        self.r_bias = float(r.get("bias_n", 0.))
        self.r_friction_width = float(r.get("friction_width_m_s", .002))
        self.r_knees = tuple(float(r.get("drag_knee_" + direction + "_m_s", 0.))
                             for direction in ("extend", "retract"))
        if (not np.isfinite([self.r_bias, self.r_friction_width, *self.r_knees]).all()
                or self.r_friction_width <= 0 or min(self.r_knees) < 0):
            raise ValueError("Invalid R resistance parameters")
        self.armature = np.array([float(spec.get("armature", 0.0)) for spec in data], dtype=float)
        self.coulomb_friction = np.array([float(spec.get("coulomb_friction_n", 0.0)) for spec in data])
        self.static_friction = np.array([
            float(spec.get("static_friction_n", spec.get("coulomb_friction_n", 0.0))) for spec in data
        ])
        self.stiction_velocity = np.array([float(spec.get("stiction_velocity_m_s", 0.005)) for spec in data])
        self.upper_end_drag = [spec.get("upper_end_drag") for spec in data]
        if (not np.isfinite([self.travel, self.efficiency, self.rated, self.noload,
                             self.torque, self.kp, self.kv, self.drag, self.armature,
                             self.drag_extend, self.drag_retract,
                             self.coulomb_friction, self.static_friction, self.stiction_velocity]).all()
                or np.any(self.travel <= 0) or np.any(self.efficiency <= 0) or np.any(self.efficiency > 1)
                or np.any(self.rated <= 0) or np.any(self.noload <= self.rated)
                or np.any(self.torque <= 0) or np.any(self.kp <= 0) or np.any(self.kv <= 0)
                or np.any(self.drag < 0) or np.any(self.armature < 0) or np.any(self.coulomb_friction < 0)
                or np.any(self.drag_extend < 0) or np.any(self.drag_retract < 0)
                or np.any(self.static_friction < self.coulomb_friction)
                or np.any(self.stiction_velocity <= 0)):
            raise ValueError("Invalid motor or transmission parameters")
        for cfg in self.upper_end_drag:
            if cfg is None:
                continue
            vals = [cfg["lower_limit_m"], cfg["start_from_lower_m"], cfg["ramp_m"],
                    cfg["extra_coulomb_n"], cfg["up_start_from_lower_m"], cfg["up_ramp_m"], cfg["extra_up_n"]]
            if (not np.isfinite(vals).all() or cfg["ramp_m"] <= 0 or cfg["up_ramp_m"] <= 0
                    or cfg["extra_coulomb_n"] < 0 or cfg["extra_up_n"] < 0):
                raise ValueError("Invalid upper_end_drag parameters")
        self.speed_limit = self.rated / RPM_PER_RAD_S * self.travel * speed_fraction

    @staticmethod
    def travel_per_output_rad(transmission):
        kind = transmission["type"]
        teeth = transmission["drive_teeth"]
        if kind == "rotation":
            return teeth / transmission["driven_teeth"]
        if kind == "linear":
            return teeth * transmission["pitch_m"] / math.tau
        raise ValueError(f"Unknown transmission {kind}")

    def resistance(self, q, velocity):
        extra_coulomb = np.zeros(len(AXES), dtype=float)
        extra_up = np.zeros(len(AXES), dtype=float)
        for i, cfg in enumerate(self.upper_end_drag):
            if cfg is None:
                continue
            z_rel = float(q[i]) - cfg["lower_limit_m"]
            extra_coulomb[i] = cfg["extra_coulomb_n"] * np.clip(
                (z_rel - cfg["start_from_lower_m"]) / cfg["ramp_m"], 0.0, 1.0
            )
            extra_up[i] = cfg["extra_up_n"] * np.clip(
                (z_rel - cfg["up_start_from_lower_m"]) / cfg["up_ramp_m"], 0.0, 1.0
            )
        f_c = self.coulomb_friction + extra_coulomb
        f_s = self.static_friction + extra_coulomb
        stribeck = f_c + (f_s - f_c) * np.exp(-np.square(velocity / self.stiction_velocity))
        slip = velocity / .002
        slip[2] = velocity[2] / self.r_friction_width
        friction = stribeck * np.tanh(slip)
        # Legacy benches can rescale self.drag between runs.
        drag = self.drag
        if self.has_directional_drag:
            extending = velocity >= 0
            extending[2] = velocity[2] <= 0
            drag = np.where(extending, self.drag_extend, self.drag_retract)
        knee = self.r_knees[0 if velocity[2] <= 0 else 1]
        if knee:
            drag = drag.copy()
            drag[2] /= math.hypot(1., velocity[2] / knee)
        # bias_n is positive in the SysID extension coordinate.
        extra_up[2] -= self.r_bias
        return drag * velocity + friction + extra_up

    def effort(self, q, velocity, target, gravity):
        requested_velocity = np.clip(self.kp * (target - q), -self.speed_limit, self.speed_limit)
        requested_effort = self.kv * (requested_velocity - velocity) + gravity
        motor_torque = requested_effort * self.travel / self.efficiency
        output_rpm = velocity * RPM_PER_RAD_S / self.travel
        motoring = np.clip((self.noload - np.abs(output_rpm)) / (self.noload - self.rated), 0, 1)
        limits = self.torque * np.where(output_rpm * motor_torque > 0, motoring, 1)
        shaft_torque = np.clip(motor_torque, -limits, limits)
        return shaft_torque * self.efficiency / self.travel - self.resistance(q, velocity), output_rpm, shaft_torque

    def envelope(self):
        return {
            axis: {
                "motor": self.specs[axis]["motor"], "source": self.specs[axis]["source"],
                "joint_unit": "rad" if axis == "theta" else "m",
                "joint_units_per_output_rad": float(self.travel[i]),
                "rated_joint_speed_per_s": float(self.rated[i] / RPM_PER_RAD_S * self.travel[i]),
                "no_load_joint_speed_per_s": float(self.noload[i] / RPM_PER_RAD_S * self.travel[i]),
                "command_speed_limit_per_s": float(self.speed_limit[i]),
                "continuous_joint_effort_nm_or_n": float(self.torque[i] * self.efficiency[i] / self.travel[i]),
            } for i, axis in enumerate(AXES)
        }


@contextmanager
def mounted_view(usd, body, armature=None, cpu=False):
    import omni.physics.tensors
    from omni.physx import get_physx_simulation_interface
    from pxr import Gf, PhysxSchema, Sdf, Usd, UsdGeom, UsdPhysics, UsdUtils

    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    scene = UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    scene.CreateGravityMagnitudeAttr(9.81)
    scene_api = PhysxSchema.PhysxSceneAPI.Apply(scene.GetPrim())
    scene_api.CreateTimeStepsPerSecondAttr(round(1 / DT))
    if cpu:
        # One small articulation per step: CPU dynamics avoids the GPU round trip on every 1 ms step.
        scene_api.CreateEnableGPUDynamicsAttr(False)
        scene_api.CreateBroadphaseTypeAttr("MBP")
    robot = UsdGeom.Xform.Define(stage, "/World/Robot")
    robot.GetPrim().GetReferences().AddReference(str(usd))
    root, *_ = prepare_robot(stage, robot.GetPrim())
    joints = {p.GetName(): p for p in Usd.PrimRange(robot.GetPrim()) if p.IsA(UsdPhysics.Joint)}
    for idx, name in enumerate(JOINT_NAMES):
        drive = UsdPhysics.DriveAPI.Get(joints[name], "angular" if name == "link" else "linear")
        drive.CreateStiffnessAttr(0)
        drive.CreateDampingAttr(0)
        drive.CreateMaxForceAttr(0)
        if armature is not None and float(armature[idx]) > 0.0:
            PhysxSchema.PhysxJointAPI.Apply(joints[name]).CreateArmatureAttr(float(armature[idx]))
    apply_joint_limits(joints, body)
    mount = UsdPhysics.FixedJoint.Define(stage, "/World/Robot/BaseMount")
    mount.CreateBody0Rel().SetTargets([root.GetPath()])
    root.RemoveAPI(UsdPhysics.ArticulationRootAPI)
    UsdPhysics.ArticulationRootAPI.Apply(mount.GetPrim())
    settings = PhysxSchema.PhysxArticulationAPI.Apply(mount.GetPrim())
    settings.CreateSolverPositionIterationCountAttr(32)
    settings.CreateSolverVelocityIterationCountAttr(4)
    settings.CreateSleepThresholdAttr(0)
    # Keep the source's self-contact policy for overlapping CAD proxy boxes.
    settings.CreateEnabledSelfCollisionsAttr(False)
    mount.GetPrim().CreateAttribute("newton:selfCollisionEnabled", Sdf.ValueTypeNames.Bool).Set(False)
    cache = UsdUtils.StageCache.Get()
    cache_id = cache.Insert(stage)
    engine = get_physx_simulation_interface()
    attached = engine.attach_stage(cache_id.ToLongInt())
    try:
        if not attached:
            raise RuntimeError("PhysX failed to attach the test fixture")
        engine.simulate(DT, 0)
        engine.fetch_results()
        tensors = omni.physics.tensors.create_simulation_view("numpy", stage_id=cache_id.ToLongInt())
        view = tensors.create_articulation_view(str(mount.GetPath()))
        if view.count != 1 or not view.shared_metatype.fixed_base:
            raise RuntimeError("Expected one fixed-base articulation")
        yield view, engine
    finally:
        if attached:
            engine.detach_stage()
        cache.Erase(cache_id)


def run(usd, body, model, start, targets, clearance):
    from upper_motion import guarded_motion

    _, decisions = guarded_motion(body, start, targets, clearance)
    frames, samples = [], []
    with mounted_view(usd, body, model.armature) as (view, engine):
        indices = [view.shared_metatype.dof_names.index(name) for name in (*JOINT_NAMES, "gripper_link")]
        driven = indices[:3]
        ids = np.array([0], dtype=np.int32)
        limits = view.get_dof_max_velocities().copy()
        limits[0, driven] = model.noload / RPM_PER_RAD_S * model.travel
        limits[0, indices[3]] = 0.15
        view.set_dof_max_velocities(limits, ids)
        position = view.get_dof_positions().copy()
        position[0, indices] = start
        view.set_dof_positions(position, ids)
        view.set_dof_velocities(np.zeros_like(position), ids)
        effort_buffer = np.zeros_like(position)
        grip_target = position.copy()
        tick = 0
        previous = start

        def read_position():
            q = view.get_dof_positions()[0, indices].astype(float)
            clamped = np.clip(q[3], *body.gripper_limits)
            if abs(q[3] - clamped) <= 0.0002:
                q[3] = clamped
            return q

        def advance(target, steps, sequence):
            nonlocal tick, previous
            grip_target[0, indices[3]] = target[3]
            view.set_dof_position_targets(grip_target, ids)
            for i in range(steps):
                if i % CONTROL_TICKS == 0:
                    q = read_position()
                    speed = view.get_dof_velocities()[0, indices].astype(float)
                    projected = q + 0.025 * speed
                    projected[3] = np.clip(projected[3], *body.gripper_limits)
                    if (not np.isfinite(speed).all() or not body.check_limits(q)
                            or body.segment(previous, q, clearance)
                            or not body.check_limits(projected)
                            or body.segment(q, projected, clearance)):
                        raise RuntimeError(f"Guard stopped test at t={tick * DT:.3f}s, q={mapping(q)}")
                    gravity = view.get_gravity_compensation_forces()[0, driven]
                    effort, rpm, torque = model.effort(q[:3], speed[:3], target[:3], gravity)
                    effort_buffer[0, driven] = effort
                    previous = q
                    if tick % OBSERVATION_TICKS == 0:
                        frames.append(q)
                        samples.append({
                            "t_s": tick * DT, "sequence": sequence,
                            "position": mapping(q), "joint_speed_si": speed.tolist(),
                            "output_rpm": rpm.tolist(), "output_torque_nm": torque.tolist(),
                            "joint_effort_si": effort.tolist(),
                        })
                view.set_dof_actuation_forces(effort_buffer, ids)
                tick += 1
                engine.simulate(DT, tick * DT)
                engine.fetch_results()
            return read_position(), view.get_dof_velocities()[0, indices]

        advance(start, 400, -1)
        for i, (target, decision) in enumerate(zip(targets, decisions)):
            # Recheck each path from the measured endpoint rather than assuming prior tracking was exact.
            actual = read_position()
            if decision["accepted"] and body.segment(actual, target, clearance):
                decision.update(accepted=False, blocked={"reason": "measured_path_clearance"})
            if not decision["accepted"]:
                advance(actual, 200, i)
                continue
            phase_start = tick
            reached = False
            for _ in range(50):
                final_pos, final_vel = advance(target, 100, i)
                if (np.all(np.abs(final_pos[:3] - target[:3]) <= POSITION_TOLERANCE)
                        and np.all(np.abs(final_vel[:3]) <= VELOCITY_TOLERANCE)
                        and abs(final_pos[3] - target[3]) <= 0.001 and abs(final_vel[3]) <= 0.006):
                    reached = True
                    break
            decision["settled"] = reached
            decision["elapsed_s"] = (tick - phase_start) * DT
            decision["actual"] = mapping(final_pos)
            if not reached:
                raise RuntimeError(f"Way point {i} did not settle: {samples[-1]}")
            print(f"Waypoint {i} settled after {decision['elapsed_s']:.2f}s", flush=True)
    return frames, decisions, samples


def read_command(body, command):
    if len(command) not in (3, 4):
        raise ValueError("A command needs theta, Z, R, and optionally a gripper state")
    state = command[3] if len(command) == 4 else 0
    if type(state) is not int or state not in (0, 1):
        raise ValueError("Gripper command must be integer 0 or 1")
    endpoints = sorted(body.gripper_limits, key=abs)
    return np.append(read_pose(command[:3]), endpoints[state])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--motors", type=Path, default=HERE / "upper_actuators.json")
    parser.add_argument("--urdf", type=Path, default=DEFAULT_URDF)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--speed-fraction", type=float, default=0.20)
    parser.add_argument("--output", required=True, type=Path, help="new JSON trajectory")
    args = parser.parse_args()
    if not 0 < args.speed_fraction <= 1:
        parser.error("speed fraction must be above zero and at most one")
    if (args.output.suffix != ".json" or args.output.resolve() in
            (args.config.resolve(), args.motors.resolve(), args.urdf.resolve())
            or args.output.with_suffix(".usda").resolve() == args.usd.resolve()):
        parser.error("choose a separate JSON output path")
    config = json.loads(args.config.read_text())
    urdf, usd = args.urdf.resolve(strict=True), args.usd.resolve(strict=True)
    if "cad_profile" in config:
        config["limit_profile"] = load_limit_profile(args.config.parent / config["cad_profile"], urdf, usd)
    body = UpperBody(urdf, config)
    start = read_command(body, config["start"])
    targets = [read_command(body, q) for q in config["targets"]]
    clearance = float(config.get("clearance_m", 0.005))
    if not math.isfinite(clearance) or clearance < 0 or not targets:
        parser.error("provide at least one target and a finite nonnegative clearance")
    model = Actuators(json.loads(args.motors.read_text()), args.speed_fraction)
    app = start_app()
    status = 0
    try:
        frames, decisions, samples = run(usd, body, model, start, targets, clearance)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        export_preview(usd, args.output.with_suffix(".usda"), body, frames, fps=round(1 / (DT * OBSERVATION_TICKS)))
        args.output.write_text(json.dumps({
            "model": model.envelope(), "gripper_shaft_spec": model.specs["gripper"],
            "sample_interval_s": DT * OBSERVATION_TICKS, "axis_order": [*AXES, "gripper"],
            "motor_output_order": list(AXES),
            "waypoints": decisions, "samples": samples,
        }, indent=2, allow_nan=False) + "\n")
        print(f"Saved {len(samples)} PhysX samples to {args.output}", flush=True)
    except Exception:
        traceback.print_exc()
        status = 1
    finally:
        app.close(exit_code=status)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
