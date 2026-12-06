"""Run the repository's production drivetrain cores against a PhysX articulation."""

import argparse
import ctypes
import json
import math
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEFAULT_ASSET = REPO / "output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda"
LOWERED_LIDAR_ASSET = REPO / "output/isaac-sim-2026-11-29-lidar/differential_swerve_grounded_physx.usda"
DEFAULT_LIBRARY = REPO / "tmp/isaac-sim-control-build/libdsd_sim_control.so"
DEFAULT_URDF = REPO / "exports/urdf/URDF_description/urdf/URDF.urdf"
DT = 0.001  # The STM32 controller runs every millisecond.
SETTLE_SECONDS = 0.75
RPM_PER_RAD_S = 60 / math.tau
STEER_RATIO = 40 / 55
DRIVE_RATIO = STEER_RATIO * 4
# C620 full scale and the M3508 output-shaft torque model, from the earlier trial.
TORQUE_PER_RAW = 20 / 16384 * 0.3
GEAR_EFFICIENCY = 0.8
# Equivalent reflected motor inertia in this simplified plant. Not measured.
STEER_ARMATURE = 0.003  # kg m², steering axis
WHEEL_ARMATURE = 0.001  # kg m², wheel axis


class FirmwareControl:
    def __init__(self, library, geometry):
        self.library = ctypes.CDLL(str(library))
        self.buffer = ctypes.c_float * 3
        self.feedback = (ctypes.c_float * 9)()
        self.current = (ctypes.c_int16 * 6)()
        self.heading = (ctypes.c_float * 2)()
        self.library.dsd_sim_create.argtypes = [ctypes.POINTER(ctypes.c_float)]
        self.library.dsd_sim_create.restype = ctypes.c_void_p
        self.library.dsd_sim_destroy.argtypes = [ctypes.c_void_p]
        self.library.dsd_sim_destroy.restype = None
        self.library.dsd_sim_axis_limits.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)]
        self.library.dsd_sim_axis_limits.restype = None
        self.library.dsd_sim_step.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_int16),
        ]
        self.library.dsd_sim_step.restype = ctypes.c_bool
        self.geometry = (ctypes.c_float * 9)(*(value for module in geometry for value in module))
        self.handle = None
        self.reset()

    def reset(self):
        handle = self.library.dsd_sim_create(self.geometry)
        if not handle:
            raise ValueError("The firmware rejected the USD module geometry")
        self.close()
        self.handle = handle

    def close(self):
        if self.handle:
            self.library.dsd_sim_destroy(self.handle)
            self.handle = None

    def axis_limits_rad_s(self):
        limits = (ctypes.c_float * 2)()
        self.library.dsd_sim_axis_limits(self.handle, limits)
        return tuple(rpm / RPM_PER_RAD_S for rpm in limits)

    def currents(self, twist, feedback, heading):
        self.feedback[:] = feedback
        self.heading[:] = heading
        if not self.library.dsd_sim_step(
            self.handle, self.buffer(*twist), self.feedback, self.heading, self.current
        ):
            raise RuntimeError("The firmware rejected the command or joint feedback")
        return self.current

    def module_currents(self, targets, feedback):
        step = self.library.dsd_sim_step_module_targets
        if step.argtypes is None:
            step.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float),
                             ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_int16)]
            step.restype = ctypes.c_bool
        self.feedback[:] = feedback
        if not step(self.handle, targets, self.feedback, self.current):
            raise RuntimeError("The firmware rejected the module target or joint feedback")
        return self.current


def prepare_robot(stage, robot, *, round_treads=False, solver_iterations=(32, 4)):
    """Read the model's joint axes and configure the simulated motors before starting PhysX."""
    from pxr import Gf, PhysxSchema, Usd, UsdGeom, UsdPhysics

    prims = list(Usd.PrimRange(robot))
    articulation, = [p for p in prims if p.HasAPI(UsdPhysics.ArticulationRootAPI)]
    joints = {p.GetName(): p for p in prims if p.IsA(UsdPhysics.Joint)}
    settings = PhysxSchema.PhysxArticulationAPI.Apply(articulation)
    position_iterations, velocity_iterations = solver_iterations
    settings.CreateSolverPositionIterationCountAttr(position_iterations)
    settings.CreateSolverVelocityIterationCountAttr(velocity_iterations)
    up = Gf.Vec3d(0, 0, 1)
    axes = {"X": Gf.Vec3d(1, 0, 0), "Y": Gf.Vec3d(0, 1, 0), "Z": up}
    cache = UsdGeom.XformCache()
    world_to_body = cache.GetLocalToWorldTransform(articulation).GetInverse()

    def joint_frame(joint):
        parent, = joint.GetBody0Rel().GetTargets()
        parent_to_body = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(parent)) * world_to_body
        local_axis = Gf.Quatd(joint.GetLocalRot0Attr().Get()).Transform(axes[joint.GetAxisAttr().Get()])
        return (parent_to_body.Transform(Gf.Vec3d(joint.GetLocalPos0Attr().Get())),
                parent_to_body.TransformDir(local_axis).GetNormalized())

    pivots, radii, zeros, signs, names, floors, treads = [], [], [], [], [], [], []
    for index in (1, 2, 3):
        steer_name = f"steering_link_{index}"
        wheel_name = f"wheel_link_{index}"
        steer = UsdPhysics.RevoluteJoint(joints[steer_name])
        wheel = UsdPhysics.RevoluteJoint(joints[wheel_name])
        pivot, steer_axis = joint_frame(steer)
        _, wheel_axis = joint_frame(wheel)
        if abs(steer_axis[2]) < 0.999 or abs(wheel_axis[2]) > 0.001:
            raise ValueError(f"Unexpected joint axes on USD module {index}")
        # Positive wheel motion moves the chassis along axle cross up.
        rolling = Gf.Cross(wheel_axis, up)
        zero_deg = math.degrees(math.atan2(rolling[1], rolling[0]))
        wheel_body, = wheel.GetBody1Rel().GetTargets()
        tread = UsdGeom.Cylinder.Get(stage, wheel_body.AppendChild("tread_collision"))
        if not tread:
            raise ValueError(f"Missing cylindrical tread on {wheel_body}")
        treads.append(tread.GetPrim())
        radius = tread.GetRadiusAttr().Get()
        center = cache.GetLocalToWorldTransform(tread.GetPrim()).ExtractTranslation()
        if round_treads:
            tread.GetPrim().SetActive(False)
            contact = UsdGeom.Sphere.Define(stage, wheel_body.AppendChild("round_tread_collision"))
            contact.CreateRadiusAttr(radius)
            contact.CreateVisibilityAttr(UsdGeom.Tokens.invisible)
            # Preserve the original tread centre in the wheel body's frame.
            body_xform = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(wheel_body))
            contact.AddTranslateOp().Set(body_xform.GetInverse().Transform(center))
            UsdPhysics.CollisionAPI.Apply(contact.GetPrim())
            treads[-1] = contact.GetPrim()
        floor = center[2] - radius
        pivots.append(pivot)
        floors.append(floor)
        radii.append(radius)
        zeros.append(zero_deg)
        signs.append(1 if steer_axis[2] > 0 else -1)
        names.append((steer_name, wheel_name))
        for joint, armature in ((steer, STEER_ARMATURE), (wheel, WHEEL_ARMATURE)):
            # Power comes from firmware current commands through actuation efforts.
            drive = UsdPhysics.DriveAPI.Get(joint.GetPrim(), "angular")
            drive.CreateStiffnessAttr(0)
            drive.CreateDampingAttr(0)
            drive.CreateMaxForceAttr(0)
            PhysxSchema.PhysxJointAPI.Apply(joint.GetPrim()).CreateArmatureAttr(armature)

    # Put the undriven arm in an in-range pose and hold it for the drivetrain bench.
    # In the export, the R joint's zero is 125 mm outside its allowed travel.
    for name in ("z_link", "r_link", "gripper_link"):
        joint = UsdPhysics.PrismaticJoint(joints[name])
        target = max(joint.GetLowerLimitAttr().Get(), min(0.0, joint.GetUpperLimitAttr().Get()))
        body, = joint.GetBody1Rel().GetTargets()
        child = stage.GetPrimAtPath(body)
        parent, = joint.GetBody0Rel().GetTargets()
        if child.GetParent().GetPath() != parent:
            raise ValueError(f"Unexpected nesting for arm joint {name}")
        axis = Gf.Quatd(joint.GetLocalRot0Attr().Get()).Transform(axes[joint.GetAxisAttr().Get()])
        translate, = [op for op in UsdGeom.Xformable(child).GetOrderedXformOps()
                      if op.GetOpType() == UsdGeom.XformOp.TypeTranslate]
        translate.Set(translate.Get() + target * axis)
        drive = UsdPhysics.DriveAPI.Apply(joint.GetPrim(), "linear")
        drive.CreateStiffnessAttr(2000)
        drive.CreateDampingAttr(100)
        drive.CreateMaxForceAttr(100)
        drive.CreateTargetPositionAttr(target)
    yaw_hold = UsdPhysics.DriveAPI.Apply(joints["link"], "angular")
    yaw_hold.CreateStiffnessAttr(2)
    yaw_hold.CreateDampingAttr(0.2)
    yaw_hold.CreateMaxForceAttr(10)
    yaw_hold.CreateTargetPositionAttr(0)

    center = sum(pivots, Gf.Vec3d(0)) / len(pivots)
    geometry = [(pivot[0] - center[0], pivot[1] - center[1], radius)
                for pivot, radius in zip(pivots, radii)]
    return articulation, geometry, zeros, signs, names, -min(floors) + 0.005, treads


class SwervePlant:
    def __init__(self, articulation, firmware, zero_deg, signs, names):
        import numpy as np

        self.articulation = articulation
        self.firmware = firmware
        self.zero_deg = zero_deg
        self.signs = signs
        dof_names = articulation.shared_metatype.dof_names
        self.dofs = [(dof_names.index(steer), dof_names.index(wheel)) for steer, wheel in names]
        self.indices = np.array([0], dtype=np.int32)
        self.efforts = np.zeros_like(articulation.get_dof_positions())
        # The URDF exports a 1 rad/s placeholder for these DOFs.
        limits = articulation.get_dof_max_velocities().copy()
        steer_limit, wheel_limit = firmware.axis_limits_rad_s()
        for steer, wheel in self.dofs:
            limits[0, steer] = steer_limit
            limits[0, wheel] = wheel_limit
        articulation.set_dof_max_velocities(limits, self.indices)

    def read_joints(self):
        position = self.articulation.get_dof_positions()[0]
        velocity = self.articulation.get_dof_velocities()[0]
        feedback = []
        for (steer, wheel), zero, sign in zip(self.dofs, self.zero_deg, self.signs):
            feedback.extend((zero + sign * math.degrees(position[steer]),
                             sign * velocity[steer] * RPM_PER_RAD_S,
                             velocity[wheel] * RPM_PER_RAD_S))
        return feedback

    def step(self, twist, heading):
        return self.apply_currents(self.firmware.currents(twist, self.read_joints(), heading))

    def step_module_targets(self, targets, *, control_ticks=1):
        feedback = self.read_joints()
        if control_ticks == 1:
            return self.apply_currents(self.firmware.module_currents(targets, feedback))
        currents = [0] * 6
        for _ in range(control_ticks):
            for index, current in enumerate(self.firmware.module_currents(targets, feedback)):
                currents[index] += current
        return self.apply_currents([current / control_ticks for current in currents])

    def apply_currents(self, currents):
        for index, ((steer, wheel), sign) in enumerate(zip(self.dofs, self.signs)):
            torque1 = currents[2 * index] * TORQUE_PER_RAW * GEAR_EFFICIENCY
            torque2 = currents[2 * index + 1] * TORQUE_PER_RAW * GEAR_EFFICIENCY
            # Virtual work under the inverse motor-speed mapping.
            self.efforts[0, steer] = sign * (torque1 + torque2) / STEER_RATIO
            self.efforts[0, wheel] = (torque1 - torque2) / DRIVE_RATIO
        self.articulation.set_dof_actuation_forces(self.efforts, self.indices)
        return max(abs(value) for value in currents)



def chassis_heading(articulation, last_heading):
    x, y, z, w = articulation.get_root_transforms()[0, 3:].tolist()
    wrapped_yaw = math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    unwrapped_yaw = last_heading + math.remainder(wrapped_yaw - last_heading, 360)
    yaw_rate = math.degrees(articulation.get_root_velocities()[0, 5])
    return unwrapped_yaw, yaw_rate


class SimulationBench:
    def __init__(self, robot, plant, articulation, geometry, read_pose, engine, dt=DT):
        self.robot = robot
        self.plant = plant
        self.articulation = articulation
        self.geometry = geometry
        self.read_pose = read_pose
        self.engine = engine
        self.dt = dt
        self.tick = 1
        self.heading = (0.0, 0.0)
        self.roller_contact = None

    def advance(self):
        if self.roller_contact is not None:
            self.roller_contact.apply(self.dt)
        self.engine.simulate(self.dt, self.tick * self.dt)
        self.engine.fetch_results()
        self.tick += 1

    def step(self, twist):
        if self.tick % 5 == 1:
            self.heading = chassis_heading(self.articulation, self.heading[0])
        current = self.plant.step(twist, self.heading)
        self.advance()
        return current


def run_ros2(args, bench):
    from robot_tf import RobotFrames
    from ros2_transport import Ros2Transport

    frames = RobotFrames(args.urdf, bench.robot, bench.articulation)
    ros = Ros2Transport(bench.read_pose(), frames)
    try:
        elapsed = 0
        limit = None if args.seconds is None else round(args.seconds / DT)
        while ros.ok() and (limit is None or elapsed < limit):
            if elapsed % 5 == 0:
                ros.poll()
                if not ros.ok():
                    break
            bench.step(ros.command())
            elapsed += 1
            if elapsed % 20 == 0:
                ros.publish(elapsed * DT, bench.read_pose(), bench.articulation.get_root_velocities()[0].tolist())
    finally:
        ros.close()


@contextmanager
def open_bench(usd, library, *, friction=None, course_usd=None, map_start=None, stage=None,
               floor_size=3., round_treads=False, ball_contact_frame=False, initial_steer_deg=None,
               physics_dt=DT, solver_iterations=(32, 4), arm=None, odom_rollers=None, solver_type=None):
    import omni.physics.tensors
    from omni.physx import get_physx_interface, get_physx_simulation_interface
    from pxr import Gf, PhysxSchema, Usd, UsdGeom, UsdPhysics, UsdShade, UsdUtils

    if stage is None:
        stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    scene = UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    scene.CreateGravityMagnitudeAttr(9.81)
    scene_api = PhysxSchema.PhysxSceneAPI.Apply(scene.GetPrim())
    scene_api.CreateTimeStepsPerSecondAttr(round(1 / physics_dt))
    if solver_type is not None:
        scene_api.CreateSolverTypeAttr(solver_type)
    if course_usd is None:
        floor = UsdGeom.Cube.Define(stage, "/World/Floor")
        floor.CreateSizeAttr(1.0)
        floor.AddTranslateOp().Set(Gf.Vec3d(0, 0, -0.05))
        floor.AddScaleOp().Set(Gf.Vec3d(floor_size, floor_size, 0.1))
        UsdPhysics.CollisionAPI.Apply(floor.GetPrim())
    else:
        from course_map import rotate

        x, y, yaw = map_start
        tx, ty = rotate(-x, -y, -yaw)
        course = UsdGeom.Xform.Define(stage, "/World/Course")
        course.GetPrim().GetReferences().AddReference(str(course_usd))
        course.AddTranslateOp().Set(Gf.Vec3d(tx, ty, 0))
        course.AddRotateZOp().Set(-yaw)
        floor = UsdGeom.Cube.Get(stage, "/World/Course/Floor")

    robot = UsdGeom.Xform.Define(stage, "/World/Robot")
    robot.GetPrim().GetReferences().AddReference(str(usd))
    if ball_contact_frame:
        from upper_motion import link_paths

        chassis = link_paths(robot.GetPath())["139"]
        old_shape = stage.GetPrimAtPath(chassis.AppendChild("tn__139_collision_"))
        if not old_shape:
            raise ValueError("Missing original chassis collider")
        old_shape.SetActive(False)
        frame = UsdGeom.Xform.Define(stage, chassis.AppendChild("ball_contact_frame"))
        frame.GetPrim().GetReferences().AddReference(str(HERE / "ball_contact_frame.usdc"))
        if not frame.GetPrim().GetChildren():
            raise ValueError("Missing CAD ball contact shapes")
    root, geometry, zeros, signs, names, spawn_z, treads = prepare_robot(
        stage, robot.GetPrim(), round_treads=round_treads, solver_iterations=solver_iterations
    )
    if odom_rollers is None:
        odom_rollers = Path(usd).resolve() == LOWERED_LIDAR_ASSET.resolve()
    if odom_rollers:
        from odom_roller_contact import RollerContact, prepare_contacts
        roller_specs = prepare_contacts(stage, robot)
    if arm is not None:
        arm.configure(robot.GetPrim())
    robot.AddTranslateOp().Set(Gf.Vec3d(0, 0, spawn_z))
    if friction is not None:
        material = UsdShade.Material.Define(stage, "/World/ContactMaterial")
        contact = UsdPhysics.MaterialAPI.Apply(material.GetPrim())
        contact.CreateStaticFrictionAttr(friction)
        contact.CreateDynamicFrictionAttr(friction)
        PhysxSchema.PhysxMaterialAPI.Apply(material.GetPrim()).CreateFrictionCombineModeAttr("average")
        for collider in (floor.GetPrim(), *treads):
            UsdShade.MaterialBindingAPI.Apply(collider).Bind(material, materialPurpose="physics")

    cache = UsdUtils.StageCache.Get()
    cache_id = cache.Insert(stage)
    stage_id = cache_id.ToLongInt()
    engine = get_physx_simulation_interface()
    firmware = FirmwareControl(library, geometry)
    attached = False
    try:
        attached = engine.attach_stage(stage_id)
        if not attached:
            raise RuntimeError("PhysX could not attach the stage")
        engine.simulate(physics_dt, 0)
        engine.fetch_results()
        tensor = omni.physics.tensors.create_simulation_view("numpy", stage_id=stage_id)
        articulation = tensor.create_articulation_view(str(root.GetPath()))
        plant = SwervePlant(articulation, firmware, zeros, signs, names)
        if initial_steer_deg is not None:
            positions = articulation.get_dof_positions().copy()
            for (steer, _), zero, sign in zip(plant.dofs, zeros, signs):
                positions[0, steer] = sign * math.radians(initial_steer_deg - zero)
            articulation.set_dof_positions(positions, plant.indices)
        if arm is not None:
            arm.bind(plant)
        physics = get_physx_interface()

        def read_pose():
            return physics.get_rigidbody_transformation(str(root.GetPath()))

        bench = SimulationBench(robot.GetPrim(), plant, articulation, geometry, read_pose, engine, physics_dt)
        if odom_rollers:
            bench.roller_contact = RollerContact(tensor, articulation, roller_specs, floor,
                                                .45 if friction is None else friction)
        # Let the suspension and arm holds settle before enabling motor effort.
        for _ in range(round(SETTLE_SECONDS / physics_dt)):
            bench.advance()
        if course_usd is not None:
            # Place the settled articulation at the course origin, retaining its
            # joint positions, ride height, roll and pitch.
            pose = articulation.get_root_transforms().copy()
            yaw, _ = chassis_heading(articulation, 0.)
            angle = math.radians(-yaw) / 2
            c, s = math.cos(angle), math.sin(angle)
            x, y, z, w = pose[0, 3:]
            pose[0, :2] = 0.
            pose[0, 3:] = c*x - s*y, c*y + s*x, c*z + s*w, c*w - s*z
            articulation.set_root_transforms(pose, plant.indices)
            velocities = articulation.get_root_velocities()
            velocities.fill(0.)
            articulation.set_root_velocities(velocities, plant.indices)
        yield bench
    finally:
        if attached:
            engine.detach_stage()
        firmware.close()
        cache.Erase(cache_id)


def run(args):
    with open_bench(args.usd, args.library) as bench:
        if args.ros2:
            run_ros2(args, bench)
            return
        commands = (
            (0.25, (0.0, 0.0, 0.0)),
            (args.seconds, tuple(args.twist)),
            (2.5, (0.0, 0.0, 0.0)),
        )
        phases = []
        for duration, twist in commands:
            before = bench.read_pose()
            max_raw = 0
            for _ in range(round(duration / DT)):
                max_raw = max(max_raw, bench.step(twist))
            after = bench.read_pose()
            if not (before["ret_val"] and after["ret_val"]):
                raise RuntimeError("PhysX did not report a valid chassis pose")
            displacement = [float(b - a) for a, b in zip(before["position"], after["position"])]
            phases.append({
                "command": twist,
                "duration_s": round(duration / DT) * DT,
                "delta_world_m": displacement,
                "peak_current_raw": max_raw,
                "final_world_velocity": bench.articulation.get_root_velocities()[0].tolist(),
                "start_rotation_xyzw": list(before["rotation"]),
                "end_rotation_xyzw": list(after["rotation"]),
            })
        print(json.dumps({"modules_x_y_radius_m": bench.geometry, "phases": phases}, indent=2), flush=True)


def start_app(*, gui=False, cpu_threads=None):
    from isaacsim import SimulationApp
    import isaacsim

    sdk = Path(isaacsim.__file__).resolve().parent
    extra_args = [
        "--ext-folder", str(sdk / "extscache"),
        "--ext-folder", str(sdk / "kit/exts"),
        "--ext-folder", str(sdk / "kit/extscore"),
        "--/app/extensions/registryEnabled=false",
    ]
    experience = HERE / ("keyboard.kit" if gui else "headless.kit")
    options = {"headless": not gui, "create_new_stage": gui, "extra_args": extra_args}
    if cpu_threads is not None:
        options["limit_cpu_threads"] = cpu_threads
    if gui:
        options.update(width=1024, height=768, window_width=1400, window_height=900,
                       sync_loads=False)
        extra_args.append("--/app/window/title=Differential Swerve | Keyboard")
    return SimulationApp(options, experience=str(experience))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--urdf", type=Path, default=DEFAULT_URDF,
                        help="matching URDF used for ROS 2 frame names and joint topology")
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--twist", type=float, nargs=3, metavar=("VX", "VY", "OMEGA"), default=[0.10, 0.0, 0.0],
                        help="body-frame m/s, m/s, rad/s, in USD +X/+Y/+Z axes")
    parser.add_argument("--seconds", type=float,
                        help="drive duration in the bench or total simulated time in ROS 2 mode")
    parser.add_argument("--ros2", action="store_true", help="receive /dsd_sim/cmd_vel instead of the scripted bench")
    args = parser.parse_args()
    args.usd = args.usd.resolve(strict=True)
    args.library = args.library.resolve(strict=True)
    if args.ros2:
        args.urdf = args.urdf.resolve(strict=True)
    if not args.ros2 and args.seconds is None:
        args.seconds = 3
    if not all(math.isfinite(v) for v in args.twist):
        parser.error("twist must be finite")
    if args.seconds is not None and (not math.isfinite(args.seconds) or args.seconds < DT):
        parser.error("duration must be finite and at least 1 ms")

    app = start_app()
    try:
        run(args)
    except KeyboardInterrupt:
        pass
    except Exception as error:
        # Kit may otherwise swallow the Python exception's exit status.
        parser.exit(1, f"{type(error).__name__}: {error}\n")
    finally:
        app.close()


if __name__ == "__main__":
    main()
