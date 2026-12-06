"""Compare passive encoder wheel angles and native F405 fusion to chassis motion."""
import argparse
from contextlib import closing, nullcontext
import ctypes
import json
import math
from pathlib import Path
import traceback

import numpy as np

from competition_localization import FIELD, FIELD_ROBOT, MOUNT, SCAN_HEIGHT_M, Pose, field_hits
from drive import DEFAULT_LIBRARY, chassis_heading, open_bench, start_app
from keyboard_drive import KEYBOARD_BENCH_SETTINGS, LIDAR_FORWARD_DEG, ParallelSteering
from tools.odom.motion_components import summarize
from odom_roller_contact import JOINTS


def simulated_imu(samples, dt, warmup_steps):
    """50 Hz interval means at the root velocity reference, in forward/left/up axes."""
    from scipy.spatial.transform import Rotation
    motion = np.asarray(samples)
    body = Rotation.from_quat(motion[1:, :4]) * Rotation.from_euler("z", LIDAR_FORWARD_DEG, degrees=True)
    specific = np.diff(motion[:, 4:7], axis=0) / dt + [0., 0., 9.81]
    values = np.column_stack((body.inv().apply(specific), body.inv().apply(motion[1:, 7:10])))
    width = round(.020 / dt)
    count = len(values) // width
    means = values[:count*width].reshape(count, width, 6).mean(axis=1)
    stamps = ((np.arange(count) + 1) * width - warmup_steps) * dt * 1000.
    return dict(time_ms=stamps.tolist(), specific_force_mps2=means[:, :3].tolist(),
                gyro_rad_s=means[:, 3:].tolist(), axes="forward_left_up", period_ms=20)


def trial(*args, **kwargs):
    runner = trial_steps(*args, **kwargs)
    try:
        next(runner)
    except StopIteration as done:
        return done.value
    raise RuntimeError("Shared physics steps require the Lab batch scheduler")


def trial_steps(api, command, physics_dt, exported_limit, legacy_contact, ball_side=None, corridor=False, speed_trial=False, turn_rate=0., solver_iterations=None, solver_type=None, drive_seconds=6., lateral_gain=None, course_angle_deg=0., record_drive_feedback=False, record_imu=False, shared_bench=None):
    course = {}
    scans = []
    if ball_side:
        from omni.physx import get_physx_scene_query_interface
        query = get_physx_scene_query_interface()
        red = ball_side == "red"
        map_start = (1.55 if red else 5.45, 3., -90. if red else 90.)
        if corridor:
            map_start = (1.4, 1.0, 180.) if red else (5.6, 5.9, 0.)
        course = dict(course_usd=FIELD.resolve(), map_start=map_start)
        bearings = np.radians(np.linspace(90, -90, 721))
        rng = np.random.default_rng(248 if red else 679)
    settings = KEYBOARD_BENCH_SETTINGS | {"physics_dt": physics_dt}
    if solver_iterations is not None:
        settings["solver_iterations"] = tuple(solver_iterations)
    context = nullcontext(shared_bench) if shared_bench is not None else open_bench(FIELD_ROBOT, DEFAULT_LIBRARY, floor_size=80. if speed_trial else 20., friction=.45, odom_rollers=not legacy_contact, **course,
                     solver_type=solver_type, **settings)
    with context as bench, closing(ParallelSteering(bench, 1200 if speed_trial else 600)) as driver:
        art = bench.articulation
        # J4=transverse / J5=right / J6=left. Joint-positive rolls left/forward/forward.
        ids = [art.shared_metatype.dof_names.index(n) for n in JOINTS]
        limits = art.get_dof_max_velocities().copy()
        # Keep the speed limit identical across the two contact models.
        limits[0, ids] = 1. if exported_limit else 7500 * math.tau / 60
        art.set_dof_max_velocities(limits, bench.plant.indices)
        def root_motion():
            return [*art.get_root_transforms()[0, 3:].tolist(), *art.get_root_velocities()[0].tolist()]

        warmup_steps = round(1.2 / bench.dt)
        motion = [root_motion()] if record_imu else []
        for _ in range(warmup_steps):
            driver.step((0., 0., 0.))
            if shared_bench is not None:
                yield
            if record_imu:
                motion.append(root_motion())

        def angles():
            return art.get_dof_positions()[0, ids].astype(float)

        previous = angles()
        rotation = np.zeros(3)
        counts = np.zeros(3, dtype=int)
        signs = np.array([-1, -1, 1])
        origin = art.get_root_transforms()[0, :2].copy()
        yaw0, rate = chassis_heading(art, 0.)
        initial_rate = math.radians(rate)
        orientation = math.radians(yaw0 + LIDAR_FORWARD_DEG)
        c, s = math.cos(orientation), math.sin(orientation)
        truth = [(0., 0., 0.)]
        odom = [(0., 0., 0.)]
        handle = api.dsd_f405_create()
        if not handle:
            raise MemoryError("F405 state allocation failed")
        pose = (ctypes.c_float * 3)()
        yaw = yaw0
        def attitude_sample():
            return [*art.get_root_transforms()[0, 3:].tolist(),
                    *art.get_root_velocities()[0, 3:].tolist()]

        attitude = [attitude_sample()] if speed_trial else []
        def sample_drive():
            # read_joints returns steering degrees, steering rate, and wheel rpm per unit.
            joints = np.asarray(bench.plant.read_joints()).reshape(3, 3)
            return joints[:, [0, 2]].tolist()

        feedback = {}
        if record_drive_feedback:
            feedback = dict(drive_feedback=[sample_drive()], layout=np.asarray(bench.geometry).tolist())
        sensor_ticks = []
        lateral_commands = []
        heading_rate = initial_rate
        course_angle = math.radians(course_angle_deg)
        if lateral_gain is not None:
            def observe_heading(_art, _reference):
                return math.degrees(pose[2]), math.degrees(heading_rate)
            driver.heading_hold.observe = observe_heading
        tick = 0
        moving_steps = round((6. if ball_side else 3.) / bench.dt)
        if speed_trial:
            moving_steps = round(drive_seconds / bench.dt)
        if corridor:
            moving_steps = round(28. / bench.dt)
        try:
            if api.dsd_trial_pose(handle, 0, (ctypes.c_int32*3)(), 1, math.radians(rate), 1, pose):
                raise RuntimeError("F405 initialization failed")
            for step in range(moving_steps + round((2. if speed_trial else .6) / bench.dt)):
                target = command
                if turn_rate and 2. <= step*bench.dt < 5.:
                    target = (command[0], command[1], turn_rate*math.sin(math.tau*(step*bench.dt-2.)/3.))
                if corridor:
                    t = step * bench.dt
                    if t < 12.:
                        target = (.24, 0., 0.)
                    elif t < 16.:
                        target = (0., 0., .40)
                    elif t < 20.:
                        target = (0., 0., -.40)
                    else:
                        target = (-.24, 0., 0.)
                elif ball_side and step >= moving_steps // 2:
                    target = (-.15, 0., 0.)
                if lateral_gain is not None:
                    # Course axes are rotated relative to the robot's initial axes.
                    course_y = (math.sin(course_angle)*pose[0] + math.cos(course_angle)*pose[1])/1000
                    correction = max(-.15, min(.15, -lateral_gain * course_y))
                    heading = course_angle + pose[2]
                    target = (target[0] + correction*math.sin(heading), correction*math.cos(heading), 0.)
                    lateral_commands.append(correction if step < moving_steps else 0.)
                driver.step(target if step < moving_steps else (0., 0., 0.))
                if shared_bench is not None:
                    yield
                if record_imu:
                    motion.append(root_motion())
                if record_drive_feedback:
                    feedback["drive_feedback"].append(sample_drive())
                current = angles()
                # Tensor joint angles can wrap at a revolution boundary.
                increment = (current - previous + math.pi) % math.tau - math.pi
                yaw, rate = chassis_heading(art, yaw)
                if speed_trial:
                    attitude.append(attitude_sample())
                ticks = round(bench.dt * 1000)
                for i in range(1, ticks+1):
                    tick += 1
                    angle = rotation + increment * i/ticks
                    total = np.rint(angle*signs*(8192/math.tau)).astype(int)
                    delta = (ctypes.c_int32 * 3)(*(total-counts))
                    counts = total
                    if speed_trial:
                        sensor_ticks.append([*delta, math.radians(rate)])
                    if tick % 20 == 0:
                        heading_rate = math.radians(rate)
                    fault = api.dsd_trial_pose(handle, tick*1000, delta, tick%20 == 0,
                                               math.radians(rate), 0, pose)
                    if fault:
                        raise RuntimeError(f"F405 fault {fault} at tick {tick}")
                rotation += increment
                if step + 1 == moving_steps:
                    drive_counts = counts.copy()
                previous = current
                dx, dy = art.get_root_transforms()[0, :2] - origin
                truth.append((float(c*dx+s*dy), float(-s*dx+c*dy), math.radians(yaw-yaw0)))
                odom.append((pose[0]/1000, pose[1]/1000, pose[2]))
                if ball_side and tick % 100 == 0:
                    x, y = art.get_root_transforms()[0, :2]
                    laser = Pose(float(x), float(y), math.radians(yaw)).compose(MOUNT)
                    ranges, paths = field_hits(query, laser, SCAN_HEIGHT_M, bearings=bearings)
                    ranges += rng.normal(0., .012, len(ranges))
                    scans.append(dict(tick=step+1, ranges=[float(r) if math.isfinite(r) else None for r in ranges],
                                      ball_beams=sum("/Supplies/" in p for p in paths)))

        finally:
            api.dsd_f405_destroy(handle)
    if record_imu:
        feedback["imu"] = simulated_imu(motion, bench.dt, warmup_steps)
    if ball_side:
        map_origin = Pose(map_start[0], map_start[1], math.radians(map_start[2]))
        initial = map_origin.compose(Pose(float(origin[0]), float(origin[1]), orientation))
        return dict(dt=bench.dt, initial=[initial.x, initial.y, initial.yaw], truth=truth, f405=odom, scans=scans)
    driving = {key: summarize(path[:moving_steps+1], 2.) for key, path in (("truth", truth), ("f405", odom))}
    # Compare with the geometry used in firmware/src/odometry.c, in millimeters.
    baseline = driving["truth"]
    yaw_change = math.radians(baseline["turn_deg"])
    forward = baseline["body_forward_m"] * 1000
    expected = [baseline["body_left_m"] * 1000 + 200*yaw_change,
                forward + 80*yaw_change, forward - 80*yaw_change]
    measured = drive_counts * np.array([-1, -1, 1]) * (58 * math.pi / 8192)
    return dict(**feedback, command=command, lateral_commands=lateral_commands, solver_type=solver_type, solver_iterations=settings["solver_iterations"], attitude_xyzw_world_omega=attitude, sensor_ticks=sensor_ticks, initial_rate_rad_s=initial_rate, turn_rate_rad_s=turn_rate, directional_contact=not legacy_contact, encoder_max_rad_s=limits[0, ids].tolist(),
                drive_counts_j4_j5_j6=drive_counts.tolist(), dt=bench.dt, drive_end=moving_steps,
                wheel_travel_mm=dict(order=["J4", "J5", "J6"], expected=expected, measured=measured.tolist()),
                truth=truth, f405=odom, driving=driving,
                coast={k: summarize(v[moving_steps:]) for k,v in (("truth", truth), ("f405", odom))})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--f405-library", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--physics-dt", type=float, choices=(.001, .010), default=.001)
    parser.add_argument("--exported-limit", action="store_true", help="Retain URDF 1 rad/s cap for comparison")
    parser.add_argument("--case", choices=("forward", "reverse", "left", "spin"),
                        help="Run a single motion instead of the complete comparison")
    parser.add_argument("--legacy-contact", action="store_true", help="Compare original isotropic convex treads")
    parser.add_argument("--ball-row", choices=("red", "blue"), help="Capture continuous side-step and retreat with field scans")
    parser.add_argument("--corridor", action="store_true", help="Longitudinal travel and two turns on the selected side")
    parser.add_argument("--straight-speed", type=float, metavar="MPS",
                        help="Six-second straight command in the large flat-floor simulation at the 1200 rpm limit")
    parser.add_argument("--travel-angle-deg", type=float, default=0.,
                        help="Body-frame direction of the speed command, positive from forward towards left")
    parser.add_argument("--drive-seconds", type=float, help="Duration of the nonzero command in a flat-floor speed trial")
    parser.add_argument("--turn-rate", type=float, default=0., help="Signed peak yaw rate (rad/s) for one sinusoidal turn during the speed trial")
    parser.add_argument("--solver-iterations", type=int, nargs=2, metavar=("POSITION", "VELOCITY"),
                        help="Override solver iterations for the flat-floor speed comparison")
    parser.add_argument("--solver-type", choices=("PGS", "TGS"), help="Compare flat-floor physics solvers")
    parser.add_argument("--record-drive-feedback", action="store_true",
                        help="Record measured steering (deg), wheel rpm, and unit geometry alongside speed-trial poses")
    parser.add_argument("--record-imu", action="store_true",
                        help="Record 50 Hz simulated 3-axis specific force and gyro including stationary warmup")
    args = parser.parse_args()
    if args.record_imu and args.straight_speed is None:
        parser.error("--record-imu requires --straight-speed")
    if args.record_drive_feedback and args.straight_speed is None:
        parser.error("--record-drive-feedback requires --straight-speed")
    if not math.isfinite(args.travel_angle_deg) or (args.travel_angle_deg and args.straight_speed is None):
        parser.error("--travel-angle-deg requires a finite angle in a speed trial")
    if args.drive_seconds is not None and (args.straight_speed is None or not math.isfinite(args.drive_seconds) or args.drive_seconds < args.physics_dt):
        parser.error("--drive-seconds requires a speed trial and at least one finite physics step")
    if args.solver_type and args.straight_speed is None:
        parser.error("--solver-type requires a speed trial")
    if args.solver_iterations and (args.straight_speed is None or not all(1 <= n <= 255 for n in args.solver_iterations)):
        parser.error("--solver-iterations requires a speed trial and iteration counts in 1..255")
    if not math.isfinite(args.turn_rate) or (args.turn_rate and args.straight_speed is None):
        parser.error("--turn-rate requires a finite rate and --straight-speed")
    if args.straight_speed is not None and (args.ball_row or args.case or not 0 < abs(args.straight_speed) <= 4.273):
        parser.error("--straight-speed requires a nonzero speed up to 4.273 m/s and a standalone flat-floor run")
    if args.corridor and not args.ball_row:
        parser.error("--corridor requires --ball-row")
    api = ctypes.CDLL(str(args.f405_library.resolve()))
    api.dsd_f405_create.restype = ctypes.c_void_p
    api.dsd_f405_destroy.argtypes = [ctypes.c_void_p]
    api.dsd_trial_pose.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_int32),
                                   ctypes.c_uint, ctypes.c_float, ctypes.c_uint, ctypes.POINTER(ctypes.c_float)]
    if api.odom_selftest() or api.odom_gyro_selftest():
        raise RuntimeError("F405 self-test failed")
    app = start_app()
    status = 1
    try:
        result = {}
        for name, cmd in (("forward", (.20,0.,0.)), ("reverse", (-.20,0.,0.)), ("left", (0.,.20,0.)),
                          ("spin", (0.,0.,.35))):
            if args.straight_speed is not None:
                angle = math.radians(args.travel_angle_deg)
                command = (args.straight_speed * math.cos(angle), args.straight_speed * math.sin(angle), 0.)
                result["straight"] = trial(api, command, args.physics_dt,
                                           args.exported_limit, args.legacy_contact, speed_trial=True, turn_rate=args.turn_rate,
                                           solver_iterations=args.solver_iterations, solver_type=args.solver_type, drive_seconds=args.drive_seconds or 6.,
                                           record_drive_feedback=args.record_drive_feedback, record_imu=args.record_imu)
                break
            if args.ball_row:
                result = trial(api, (0., .20 if args.ball_row == "red" else -.20, 0.), args.physics_dt,
                               args.exported_limit, args.legacy_contact, args.ball_row, args.corridor)
                break
            if args.case is None or args.case == name:
                result[name] = trial(api, cmd, args.physics_dt, args.exported_limit, args.legacy_contact)
        args.output.write_text(json.dumps(result, allow_nan=False))
        status = 0
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close(exit_code=status)
