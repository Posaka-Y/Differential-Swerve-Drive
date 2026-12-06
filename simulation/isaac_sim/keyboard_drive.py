"""Drive the grounded swerve robot from the Isaac Sim window."""

import argparse
from contextlib import closing, nullcontext
import ctypes
import math
import os
from pathlib import Path
import sys
import time
import traceback

from drive import LOWERED_LIDAR_ASSET as DEFAULT_ASSET, DEFAULT_LIBRARY, DEFAULT_URDF, DT, chassis_heading, open_bench, start_app

# The UTM-30LX optical opening in the November 28 CAD mesh faces CAD -Y.
LIDAR_FORWARD_DEG = -90.
STEER_PERIOD_STEPS = 5
DEFAULT_WHEEL_RPM = 200
MAX_WHEEL_RPM = 1200
FLOOR_SIZE_M = 160
COMPETITION_FIELD = Path(__file__).resolve().parent / "fields/kantou_haru_robocon_2027.usda"
# Start-zone centers and CAD yaw in field coordinates. LiDAR forward is CAD -Y.
FIELD_STARTS = {"red": (.388, 3.462, 90.), "blue": (6.612, 3.462, -90.)}
KEYBOARD_BENCH_SETTINGS = dict(
    round_treads=True, initial_steer_deg=LIDAR_FORWARD_DEG, physics_dt=.010,
    solver_iterations=(12, 2),
)


class HeadingHold:
    """Adapt PhysX yaw to the same native hold used by the RC runner."""

    def __init__(self, library, rpm_per_rad_s):
        self.lib = library
        f32, u32, ptr = ctypes.c_float, ctypes.c_uint32, ctypes.c_void_p
        library.rc_yaw_create.argtypes = [ctypes.c_int]
        library.rc_yaw_create.restype = ptr
        library.rc_yaw_destroy.argtypes = [ptr]
        library.rc_yaw_destroy.restype = None
        library.rc_yaw_hold_release.argtypes = [ptr]
        library.rc_yaw_hold_release.restype = None
        library.rc_yaw_rpm_per_rad_s.argtypes = [ptr]
        library.rc_yaw_rpm_per_rad_s.restype = f32
        library.rc_yaw_hold_target.argtypes = [
            ptr, u32, f32, f32, u32, f32, f32, ctypes.c_uint64, u32, u32,
            ctypes.POINTER(f32), f32,
        ]
        library.rc_yaw_hold_target.restype = f32
        self.rpm_per_rad_s = rpm_per_rad_s
        self.observe = chassis_heading
        self.handle = None
        self.diag = (f32 * 4)()

    def reset(self):
        self.close()
        self.handle = self.lib.rc_yaw_create(1)
        if not self.handle:
            raise RuntimeError("Could not create the native heading controller")
        self.scale = self.rpm_per_rad_s / self.lib.rc_yaw_rpm_per_rad_s(self.handle)
        self.target = None
        self.diag[0] = 0.

    def close(self):
        if self.handle:
            self.lib.rc_yaw_destroy(self.handle)
            self.handle = None

    def release(self):
        if self.target is not None:
            self.lib.rc_yaw_hold_release(self.handle)
            self.target = None
            self.diag[0] = 0.

    def correction(self, articulation, now_ms, dt, travel_rpm):
        yaw, rate = self.observe(articulation, self.target or 0.)
        valid = math.isfinite(yaw) and math.isfinite(rate)
        if self.target is None:
            if not valid:
                return 0.
            self.target = yaw
        return self.scale * self.lib.rc_yaw_hold_target(
            self.handle, now_ms, dt, travel_rpm, int(valid), yaw, rate,
            1, 0, 0, self.diag, self.target,
        )


class ParallelSteering:
    """Use the shared parallel and spin trajectories for keyboard commands."""

    def __init__(self, bench, wheel_rpm_limit=DEFAULT_WHEEL_RPM):
        self.bench = bench
        self.wheel_rpm_limit = wheel_rpm_limit
        lib = bench.plant.firmware.library
        f32 = ctypes.c_float
        pointer = ctypes.POINTER(f32)
        lib.rc_create.argtypes = [ctypes.c_uint64]
        lib.rc_create.restype = ctypes.c_void_p
        lib.rc_destroy.argtypes = [ctypes.c_void_p]
        lib.rc_destroy.restype = None
        lib.rc_seed.argtypes = [ctypes.c_void_p, pointer]
        lib.rc_seed.restype = None
        lib.rc_parallel_targets.argtypes = [ctypes.c_void_p, f32, f32, ctypes.c_uint32,
                                            ctypes.c_uint32, pointer, f32, pointer]
        lib.rc_parallel_targets.restype = ctypes.c_int
        lib.rc_parallel_yaw_targets.argtypes = [
            ctypes.c_void_p, f32, f32, f32, pointer, ctypes.c_uint32,
            ctypes.c_uint32, pointer, f32, pointer,
        ]
        lib.rc_parallel_yaw_targets.restype = ctypes.c_int
        lib.rc_spin_targets.argtypes = [ctypes.c_void_p, f32, pointer, ctypes.c_uint32,
                                        ctypes.c_uint32, pointer, f32, pointer]
        lib.rc_spin_targets.restype = ctypes.c_int
        self.lib = lib
        self.handle = lib.rc_create(1)
        self.targets = (f32 * 12)()
        self.feedback = (f32 * 6)()
        self.spin_angles = (f32 * 3)(
            *(math.degrees(math.atan2(x, -y)) - LIDAR_FORWARD_DEG for x, y, _ in bench.geometry)
        )
        radius = sum(radius for _, _, radius in bench.geometry) / len(bench.geometry)
        self.rpm_per_mps = 60 / (math.tau * radius)
        self.rpm_per_rad_s = self.rpm_per_mps * sum(
            math.hypot(x, y) for x, y, _ in bench.geometry
        ) / len(bench.geometry)
        self.heading_hold = HeadingHold(lib, self.rpm_per_rad_s)
        self.yaw_correction_rpm = 0.
        self.control_ticks = round(bench.dt / DT)
        self.reset()

    def reset(self):
        self.lib.rc_seed(self.handle, (ctypes.c_float * 3)(
            *(angle - LIDAR_FORWARD_DEG for angle in self.bench.plant.read_joints()[::3])
        ))
        self.steps = 0
        self.aligned = False
        self.direction = None
        self.center_on_start = True
        self.heading_hold.reset()
        self.yaw_correction_rpm = 0.

    def close(self):
        self.heading_hold.close()
        self.lib.rc_destroy(self.handle)

    def update(self, command):
        vx, vy, omega = command
        joints = self.bench.plant.read_joints()
        measured = [angle - LIDAR_FORWARD_DEG for angle in joints[::3]]
        self.feedback[:] = (*measured, *joints[2::3])
        dt = max(STEER_PERIOD_STEPS * DT, self.bench.dt)
        if omega or not (vx or vy):
            self.heading_hold.release()
        self.yaw_correction_rpm = 0.
        if not vx and not vy and omega:
            self.center_on_start = False
            self.aligned = False
            self.direction = None
            accepted = self.lib.rc_spin_targets(self.handle, omega * self.rpm_per_rad_s,
                                                self.spin_angles, 1, 7, self.feedback, dt, self.targets)
        else:
            accepted = self.parallel_targets(vx, vy, omega, measured, dt)
        # The trajectory works in the LiDAR-aligned frame. The unit core
        # compares targets to the measured CAD steering angles.
        for index in range(0, len(self.targets), 4):
            self.targets[index] += LIDAR_FORWARD_DEG
        peak = max(abs(self.targets[index]) for index in (3, 7, 11))
        if peak > self.wheel_rpm_limit:
            scale = self.wheel_rpm_limit / peak
            for index in (3, 7, 11):
                self.targets[index] *= scale
        return accepted

    def parallel_targets(self, vx, vy, omega, measured, dt):
        angle = math.degrees(math.atan2(vy, vx))
        wheel = math.hypot(vx, vy) * self.rpm_per_mps
        if abs(angle) > 90:
            angle = math.remainder(angle + 180., 360.)
            wheel = -wheel
        if wheel and omega:
            self.aligned = True
            self.direction = None
            self.center_on_start = False
            # Keep the wheel-speed ratio from the common RC mixer. The output
            # cap applies after the differential wheel speeds are computed.
            return self.lib.rc_parallel_yaw_targets(
                self.handle, wheel, angle, omega * self.rpm_per_rad_s,
                self.spin_angles, 1, 7, self.feedback, dt, self.targets,
            )
        tracking = bool(vx or vy) or self.center_on_start
        if not tracking or angle != self.direction:
            self.aligned = False
        self.direction = angle if tracking else None
        if tracking and not self.aligned:
            self.aligned = all(abs(math.remainder(actual - angle, 360.)) <= 5.
                               for actual in measured)
        if wheel or self.aligned:
            self.center_on_start = False
        if wheel:
            # Latch the yaw on the first straight input, including its steering
            # preparation. Start the wheel drive after alignment.
            now_ms = round(self.steps * DT * 1000) & 0xffffffff
            travel = wheel if self.aligned else 0.
            self.yaw_correction_rpm = self.heading_hold.correction(
                self.bench.articulation, now_ms, dt, travel
            )
            if self.yaw_correction_rpm:
                return self.lib.rc_parallel_yaw_targets(
                    self.handle, travel, angle, self.yaw_correction_rpm,
                    self.spin_angles, 1, 7, self.feedback, dt, self.targets,
                )
        return self.lib.rc_parallel_targets(
            self.handle, wheel if self.aligned else 0., angle, int(tracking), 7,
            self.feedback, dt, self.targets
        )

    def step(self, command):
        if self.steps % STEER_PERIOD_STEPS == 0 and not self.update(command):
            raise RuntimeError("The parallel-steer controller rejected its input")
        self.steps += self.control_ticks
        self.bench.plant.step_module_targets(self.targets, control_ticks=self.control_ticks)
        self.bench.advance()


class X11Keys:
    """Read physical key state before the desktop input method handles text."""

    def __init__(self):
        self.x11 = ctypes.CDLL("libX11.so.6")
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
        self.x11.XStringToKeysym.restype = ctypes.c_ulong
        self.x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x11.XKeysymToKeycode.restype = ctypes.c_ubyte
        self.x11.XQueryKeymap.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.display = self.x11.XOpenDisplay(None)
        if not self.display:
            raise OSError("X11 keyboard display is not available")
        self.codes = {
            key: self.x11.XKeysymToKeycode(self.display, self.x11.XStringToKeysym(key.encode()))
            for key in ("space", "w", "a", "s", "d", "q", "e", "r", "u", "j", "i", "k", "o", "l", "g")
        }
        self.state = (ctypes.c_ubyte * 32)()

    def poll(self):
        self.x11.XQueryKeymap(self.display, self.state)

    def pressed(self, key):
        code = self.codes[key]
        return bool(code and self.state[code // 8] & (1 << (code % 8)))

    def close(self):
        self.x11.XCloseDisplay(self.display)


class KeyboardDrive:
    def __init__(self, window):
        import carb.input

        self.window = window
        self.keyboard = window.get_keyboard()
        self.input = carb.input.acquire_input_interface()
        self.key = carb.input.KeyboardInput
        self.space_released = False
        self.reset_held = False
        self.gripper_held = False
        self.raw = None
        if os.environ.get("DISPLAY"):
            try:
                self.raw = X11Keys()
            except OSError:
                pass

    def close(self):
        if self.raw is not None:
            self.raw.close()

    def pressed(self, key):
        if self.raw is not None:
            return self.raw.pressed(key)
        return self.input.get_keyboard_value(self.keyboard, getattr(self.key, key.upper())) > .5

    def command(self, max_linear_speed):
        if not self.window.is_focused():
            self.space_released = False
            return (0., 0., 0.)
        if self.raw is not None:
            self.raw.poll()
        if not self.pressed("space"):
            self.space_released = True
            return (0., 0., 0.)
        if not self.space_released:
            return (0., 0., 0.)
        forward = int(self.pressed("w")) - int(self.pressed("s"))
        left = int(self.pressed("a")) - int(self.pressed("d"))
        spin = int(self.pressed("q")) - int(self.pressed("e"))
        scale = max_linear_speed / max(1., math.hypot(forward, left))
        return (scale * forward, scale * left, 1.45 * spin)

    def reset_requested(self):
        held = self.window.is_focused() and self.pressed("r")
        pressed = held and not self.reset_held
        self.reset_held = held
        if pressed:
            self.space_released = False
        return pressed

    def arm_command(self):
        if not (self.window.is_focused() and self.space_released and self.pressed("space")):
            self.gripper_held = False
            return (0, 0, 0), False
        grip = self.pressed("g")
        toggle_gripper = grip and not self.gripper_held
        self.gripper_held = grip
        return (
            int(self.pressed("o")) - int(self.pressed("l")),
            int(self.pressed("u")) - int(self.pressed("j")),
            int(self.pressed("k")) - int(self.pressed("i")),
        ), toggle_gripper


def add_floor_grid(stage):
    from pxr import Gf, UsdGeom

    grid = UsdGeom.BasisCurves.Define(stage, "/World/MetreGrid")
    points = []
    edge = FLOOR_SIZE_M // 2
    for line in range(-edge, edge + 1):
        points.extend((Gf.Vec3f(line, -edge, .002), Gf.Vec3f(line, edge, .002),
                       Gf.Vec3f(-edge, line, .002), Gf.Vec3f(edge, line, .002)))
    grid.CreateTypeAttr(UsdGeom.Tokens.linear)
    grid.CreateCurveVertexCountsAttr([2] * (len(points) // 2))
    grid.CreatePointsAttr(points)
    grid.CreateWidthsAttr([.015])
    grid.SetWidthsInterpolation(UsdGeom.Tokens.constant)
    grid.CreateDisplayColorAttr([Gf.Vec3f(.22, .29, .34)])


def add_front_marker(stage, robot_path):
    from pxr import Gf, UsdGeom

    marker = UsdGeom.BasisCurves.Define(
        stage, robot_path.AppendPath("Geometry/base_link/LiDARForward")
    )
    marker.CreateTypeAttr(UsdGeom.Tokens.linear)
    marker.CreateCurveVertexCountsAttr([2, 3])
    marker.CreatePointsAttr([
        Gf.Vec3f(0, -.36, .04), Gf.Vec3f(0, -.69, .04),
        Gf.Vec3f(-.08, -.57, .04), Gf.Vec3f(0, -.69, .04), Gf.Vec3f(.08, -.57, .04),
    ])
    marker.CreateWidthsAttr([.025])
    marker.SetWidthsInterpolation(UsdGeom.Tokens.constant)
    marker.CreateDisplayColorAttr([Gf.Vec3f(.09, .95, .3)])


def run(app, args):
    import omni.appwindow
    import omni.ui as ui
    import omni.usd
    from omni.kit.viewport.utility import create_viewport_window, get_active_viewport
    from pxr import Gf, UsdGeom, UsdLux

    arm = None
    if not args.drive_only:
        from keyboard_arm import KeyboardArm

        arm = KeyboardArm(args.urdf, args.usd)
    context = omni.usd.get_context()
    stage = context.get_stage()
    sky = UsdLux.DomeLight.Define(stage, "/World/Sky")
    sky.CreateIntensityAttr(550)
    sun = UsdLux.DistantLight.Define(stage, "/World/Sun")
    sun.CreateIntensityAttr(1500)
    sun.AddRotateXYZOp().Set(Gf.Vec3f(37, -25, -30))
    camera = UsdGeom.Camera.Define(stage, "/World/FollowCamera")
    camera.CreateFocalLengthAttr(31)
    camera.CreateClippingRangeAttr(Gf.Vec2f(.03, 100.))
    view = camera.AddTransformOp()
    viewport_window = None
    viewport = get_active_viewport()
    if viewport is None:
        viewport_window = create_viewport_window("Drive view", width=1000, height=680)
        viewport = viewport_window.viewport_api
    viewport.camera_path = camera.GetPath()
    if args.field is None:
        add_floor_grid(stage)
    panel_title = "Keyboard drive" if args.field is None else f"Keyboard drive | {args.field.title()} start"
    panel_height = (205 if arm else 155) + (50 if args.localization else 0)
    panel = ui.Window(panel_title, width=455, height=panel_height)
    panel.position_x = 24
    panel.position_y = 105
    with panel.frame:
        with ui.VStack(spacing=5):
            ui.Label("Hold SPACE to drive")
            ui.Label("WASD   Move     Q / E   Turn or spin     R   Reset")
            with ui.HStack(spacing=8, height=22):
                ui.Label("Wheel RPM limit", width=110)
                rpm_limit = ui.IntSlider(min=0, max=MAX_WHEEL_RPM,
                                         model=ui.SimpleIntModel(args.wheel_rpm)).model
            state = ui.Label("Starting physics…")
            if arm is not None:
                ui.Label("U/J   Lift     I/K   Extend / retract")
                ui.Label("O/L   Arm turn     G   Gripper")
                arm_state = ui.Label("")
            else:
                arm_state = None
            localization_labels = (ui.Label("Starting localization…"), ui.Label("")) if args.localization else ()

    app.update()
    keyboard = KeyboardDrive(omni.appwindow.get_default_app_window())
    try:
        drive_loop(app, args, context, stage, keyboard, view, state, rpm_limit, arm, arm_state, localization_labels)
    finally:
        keyboard.close()


def drive_loop(app, args, context, stage, keyboard, view, state, rpm_limit, arm, arm_state, localization_labels):
    from omni.physx import get_physx_interface
    from pxr import Gf, UsdGeom

    physics = get_physx_interface()
    course = {}
    if args.field is not None:
        course = dict(course_usd=COMPETITION_FIELD, map_start=FIELD_STARTS[args.field])
    if args.localization:
        from keyboard_localization import KeyboardLocalization

    with (open_bench(args.usd, args.library, stage=stage, floor_size=FLOOR_SIZE_M, arm=arm,
                     ball_contact_frame=args.usd.resolve() == DEFAULT_ASSET.resolve(),
                     **KEYBOARD_BENCH_SETTINGS, **course) as bench,
          closing(ParallelSteering(bench, args.wheel_rpm)) as steering,
          (closing(KeyboardLocalization(bench, course["map_start"])) if args.localization else nullcontext()) as localization):
        if localization is not None:
            localization.reset()
        if args.field is None:
            UsdGeom.Cube.Get(stage, "/World/Floor").CreateDisplayColorAttr([Gf.Vec3f(.32, .37, .42)])
        add_front_marker(stage, bench.robot.GetPath())
        print(f"KEYBOARD READY: {'X11' if keyboard.raw is not None else 'Kit'}, "
              "hold SPACE, WASD move, Q/E rotate", flush=True)
        heading, _ = chassis_heading(bench.articulation, 0.)
        art = bench.articulation
        spawn_pose = art.get_root_transforms().copy()
        spawn_joints = art.get_dof_positions().copy()
        forward = math.radians(heading + LIDAR_FORWARD_DEG)
        view_offset = Gf.Vec3d(-3. * math.cos(forward), -3. * math.sin(forward), 2.55)
        previous = time.monotonic()
        started = previous
        next_rate = started + 2.
        rate_count = bench.tick
        rate_time = started
        rate = 0.
        accumulator = 0.
        last_message = None
        gripper_pending = False
        while app.is_running() and context.get_stage() == stage:
            now = time.monotonic()
            steering.wheel_rpm_limit = rpm_limit.get_value_as_int()
            command = keyboard.command(steering.wheel_rpm_limit / steering.rpm_per_mps)
            if keyboard.reset_requested():
                art.set_root_transforms(spawn_pose, bench.plant.indices)
                art.set_root_velocities(art.get_root_velocities() * 0., bench.plant.indices)
                art.set_dof_positions(spawn_joints, bench.plant.indices)
                art.set_dof_velocities(art.get_dof_velocities() * 0., bench.plant.indices)
                bench.plant.firmware.reset()
                steering.reset()
                if arm is not None:
                    arm.reset()
                if localization is not None:
                    localization.reset()
                gripper_pending = False
                command = (0., 0., 0.)
                print("RESET: returned to spawn", flush=True)
            if arm is not None:
                arm_command, toggle_gripper = keyboard.arm_command()
                gripper_pending = gripper_pending or toggle_gripper
            # Use elapsed wall time and discard excess backlog after a GUI stall.
            accumulator = min(.08, accumulator + now - previous)
            previous = now
            deadline = now + .033
            while accumulator >= bench.dt:
                if arm is not None:
                    arm.jog(arm_command, gripper_pending, bench.dt)
                    gripper_pending = False
                steering.step(command)
                if localization is not None:
                    localization.step()
                accumulator -= bench.dt
                if time.monotonic() >= deadline:
                    break
            physics.update_transformations(False, True, False, False)
            x, y, z = bench.articulation.get_root_transforms()[0, :3].tolist()
            target = Gf.Vec3d(x, y, z + .20)
            eye = target + view_offset
            view.Set(Gf.Matrix4d().SetLookAt(eye, target, Gf.Vec3d(0, 0, 1)).GetInverse())
            if steering.center_on_start or (any(command[:2]) and not steering.aligned):
                message = "Aligning wheels"
            else:
                message = "Driving" if any(command) else "Stopped"
                if steering.heading_hold.diag[0]:
                    message = "Holding heading"
            if now >= next_rate:
                rate = (bench.tick - rate_count) * bench.dt / (now - rate_time)
                print(f"SIM RATE {rate:.2f}x", flush=True)
                rate_time, rate_count, next_rate = now, bench.tick, now + 2.
            state.text = f"{message}  |  X {x:+.2f} m  Y {y:+.2f} m  |  {rate:.2f}x"
            if localization is not None:
                for label, line in zip(localization_labels, localization.status):
                    label.text = line
            if arm is not None:
                theta, z_arm, radius, grip = arm.position()
                arm_state.text = (
                    f"Arm  {math.degrees(theta):+.0f}°   Z {z_arm*1000:+.0f}   R {radius*1000:+.0f}"
                    f"   G {grip*1000:+.0f} mm" + ("   Clearance" if arm.blocked else "")
                )
            if message != last_message:
                print(f"{message}: x={x:+.3f} y={y:+.3f}", flush=True)
                last_message = message
            app.update()
            if args.seconds is not None and now - started >= args.seconds:
                break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--urdf", type=Path, default=DEFAULT_URDF, help="Matching arm URDF")
    parser.add_argument("--drive-only", action="store_true", help="Skip the arm on a different robot asset")
    parser.add_argument("--field", choices=FIELD_STARTS, help="Start on the competition field")
    parser.add_argument("--localization", action="store_true", help="Display live F405 and LiDAR localization on the field")
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--seconds", type=float, help="Close after this many seconds for a launch check")
    parser.add_argument("--wheel-rpm", type=int, default=DEFAULT_WHEEL_RPM,
                        help="Initial wheel command limit, adjustable in the window")
    args = parser.parse_args()
    if not 0 <= args.wheel_rpm <= MAX_WHEEL_RPM:
        parser.error(f"--wheel-rpm must be in [0, {MAX_WHEEL_RPM}]")
    if args.localization and args.field is None:
        parser.error("--localization requires --field red or --field blue")
    args.usd = args.usd.resolve(strict=True)
    args.library = args.library.resolve(strict=True)

    if os.environ.get("DISPLAY"):
        os.environ["XMODIFIERS"] = "@im=none"
    app = start_app(gui=True)
    status = 0
    try:
        run(app, args)
    except Exception:
        traceback.print_exc()
        status = 1
    finally:
        app.close(exit_code=status)
    return status


if __name__ == "__main__":
    sys.exit(main())
