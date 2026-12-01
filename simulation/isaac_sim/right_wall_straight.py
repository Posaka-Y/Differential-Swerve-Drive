"""Rehearse the mini PC right-wall straight trial against the grounded PhysX robot."""

import argparse
from collections import deque
import ctypes
from dataclasses import dataclass
import json
import math
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import traceback

import numpy as np

if __package__:
    from .course_map import CourseMap
    from .drive import DEFAULT_ASSET, DEFAULT_LIBRARY, DT, REPO, open_bench, start_app
else:
    from course_map import CourseMap
    from drive import DEFAULT_ASSET, DEFAULT_LIBRARY, DT, REPO, open_bench, start_app

RUNNER_REVISION = "ad76bab70f3cf148cd2a025c12d7f620d64d8e29"
RUNNER_FILES = (
    "central_firmware",
    "firmware/src/protocol/drive_can.c",
    "firmware/tests/drive_can_test.c",
    "tools/odom/sensor_v2.py",
    "tools/linux/auto_straight.py",
    "tools/linux/course_map_io.py",
    "tools/linux/lidar_wall_capture.py",
    "tools/linux/lidar_walls.py",
    "tools/linux/odom_feedback.py",
)
RUNNER_DT = .01
RUNNER_PERIOD_MS = round(RUNNER_DT * 1000)
SCAN_PERIOD_MS = 25
WALL_DISTANCE_M = 1.3034
FRONT_STOP_M = .35
OBSERVATION_SECONDS = 1.0

# Distance, expected stop (or completion), required hold/recovery event count.
CASES = {
    "roundtrip_35cm": (.35, None, (0, 0)),
    "one_scan_45cm": (.45, None, (1, 1)),
    "two_scans_at_turn": (.45, "right wall unavailable in two consecutive course scans", (2, 1)),
    "obstacle_ahead": (.35, "obstacle ahead", (0, 0)),
}


@dataclass(frozen=True)
class Operator:
    options: bool = False
    deadman: bool = False
    neutral: bool = True
    right_y: float = 0.0


class ParallelBridge:
    """Host-only entry to the real runner's steering trajectory and yaw mixing."""

    def __init__(self, lib, bench, forward_deg=0.):
        float_ptr = ctypes.POINTER(ctypes.c_float)
        lib.rc_create.argtypes = [ctypes.c_uint64]
        lib.rc_create.restype = ctypes.c_void_p
        lib.rc_destroy.argtypes = [ctypes.c_void_p]
        lib.rc_destroy.restype = None
        lib.rc_seed.argtypes = [ctypes.c_void_p, float_ptr]
        lib.rc_seed.restype = None
        lib.rc_parallel_yaw_targets.argtypes = [
            ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, float_ptr,
            ctypes.c_uint32, ctypes.c_uint32, float_ptr, ctypes.c_float, float_ptr,
        ]
        lib.rc_parallel_yaw_targets.restype = ctypes.c_int
        self.lib = lib
        self.context = lib.rc_create(1)
        if not self.context:
            raise RuntimeError("Could not create the mini PC steering bridge")
        self.forward_deg = forward_deg
        self.tangents = (ctypes.c_float * 3)(
            *(math.degrees(math.atan2(x, -y)) - forward_deg for x, y, _ in bench.geometry)
        )
        self.targets = (ctypes.c_float * 12)()
        lib.rc_seed(self.context, (ctypes.c_float * 3)(*(a-forward_deg for a in bench.plant.read_joints()[::3])))

    def update(self, command, tracking, steer, wheel):
        measured = (ctypes.c_float * 6)(*steer, *wheel)
        if not self.lib.rc_parallel_yaw_targets(
            self.context, *command, self.tangents, int(tracking), 7, measured, RUNNER_DT, self.targets
        ):
            raise RuntimeError("The mini PC bridge rejected the parallel steering request")
        for i in range(0, 12, 4):
            self.targets[i] += self.forward_deg

    def close(self):
        self.lib.rc_destroy(self.context)


def prepare_runner(source, scratch, *, build_bridge=True):
    if source is None:
        source = scratch / "source"
        source.mkdir()
        archive = scratch / "runner.tar"
        subprocess.run(
            ["git", "-C", str(REPO), "archive", "-o", str(archive), RUNNER_REVISION, *RUNNER_FILES],
            check=True,
        )
        with tarfile.open(archive) as packaged:
            packaged.extractall(source, filter="data")
    sys.path.insert(0, str(source / "tools/linux"))
    if not build_bridge:
        return None
    build = scratch / "central"
    subprocess.run(["cmake", "-S", str(source / "central_firmware"), "-B", str(build),
                    "-DCMAKE_BUILD_TYPE=Release"], check=True)
    subprocess.run(["cmake", "--build", str(build), "--target", "canable_rc_bridge", "-j", "2"],
                   check=True)
    return build / "libcanable_rc_bridge.so"


class Laser:
    """Planar scan of an ideal right wall and end faces at the LiDAR height."""

    angle_min = math.radians(-100)
    angle_step = math.radians(.25)
    bearings = angle_min + angle_step * np.arange(801)

    def __init__(self, course=None, *, distance=WALL_DISTANCE_M, normal=-90.,
                 scan_geometry=None):
        from lidar_walls import WallTracker

        self.course = course
        self.mount_yaw = course.mount[2] if course is not None else 0.
        if scan_geometry is not None:
            start, step, count = scan_geometry
            self.angle_min, self.angle_step = math.radians(start), math.radians(step)
            self.bearings = self.angle_min + self.angle_step * np.arange(int(count))
        self.tracker = WallTracker()
        self.tracker.tracks.append(dict(name="wall0", normal_deg=normal-self.mount_yaw, d_m=distance))
        self.out_dropout = False
        self.turn_dropouts = 0

    def fixture_ranges(self, pose, phase, case):
        x, y, yaw = pose
        directions = self.bearings + math.radians(yaw)
        dx, dy = np.cos(directions), np.sin(directions)
        drop = False
        if case in ("one_scan_45cm", "two_scans_at_turn"):
            if phase == "out" and x >= .40 and not self.out_dropout:
                self.out_dropout = drop = True
            elif case == "two_scans_at_turn" and phase == "dwell_out" and self.turn_dropouts < 2:
                self.turn_dropouts += 1
                drop = True
        front_x = .42 if case == "obstacle_ahead" and phase == "out" and x > .15 else 1.5
        with np.errstate(divide="ignore"):
            front = np.where(dx > 0, (front_x - x) / dx, np.inf)
            right = np.where((dy < 0) & (not drop), (-WALL_DISTANCE_M - y) / dy, np.inf)
            left = np.where(dy > 0, (1.3 - y) / dy, np.inf)
        return np.minimum(np.minimum(front, right), left), drop

    def update(self, time_ms, pose, phase, case):
        from lidar_wall_capture import CORRIDOR_EDGE_BAND_M, encode_ranges, path_clearance, visible_ranges
        from lidar_walls import points

        if self.course is None:
            ranges, drop = self.fixture_ranges(pose, phase, case)
        else:
            ranges, drop = self.course.scan(pose, self.bearings), False
            ranges = visible_ranges(self.angle_min, self.angle_step, ranges, self.mount_yaw, .1, 6.)
        ranges = np.where((ranges >= .1) & (ranges <= 6), np.round(ranges, 3), np.inf)
        pts, _ = points(self.angle_min, self.angle_step, ranges)
        fit = self.tracker.refit(pts)["wall0"]

        def clearance(width=.35, rotate=0):
            return path_clearance(self.angle_min, self.angle_step, ranges, width, self.mount_yaw + rotate)[0]

        return dict(
            t=time_ms / 1000, forward_clear_m=clearance(),
            forward_inner_clear_m=clearance(.35 - CORRIDOR_EDGE_BAND_M),
            right_clear_m=clearance(rotate=90), left_clear_m=clearance(rotate=-90),
            wall0_d_m=None if fit is None else fit["d_m"],
            right_wall_normal_deg=None if fit is None else math.remainder(fit["normal_deg"] + self.mount_yaw, 360.),
            ranges_mm=encode_ranges(ranges), dropped_right_wall=drop,
        )


def map_plan(path):
    from auto_straight import Limits, load_plan

    plan = load_plan(path, Limits(front_stop_m=FRONT_STOP_M, max_rpm=60))
    if len(plan["trials"]) != 1 or "right_wall_normal_profile_deg" not in plan["trials"][0]:
        raise ValueError("Map runs require one trial with surveyed right-wall distance and normal profiles")
    return plan


def map_laser(course, trial, scan_geometry):
    return Laser(course, distance=trial["right_wall_profile_m"][0][1],
                 normal=trial["right_wall_normal_profile_deg"][0][1], scan_geometry=scan_geometry)


def check_map(course, trial, laser, output):
    from auto_straight import wall_profile_value

    leg_m = trial["leg_m"]
    checks = []
    for x in np.linspace(0, leg_m, math.ceil(leg_m / .25) + 1).tolist():
        pose = (x, 0., 0.)
        scan = laser.update(0, pose, "", "")
        center = course.cell(*course.map_pose(pose)[:2])
        front = scan["forward_clear_m"]
        distance, normal = scan["wall0_d_m"], scan["right_wall_normal_deg"]
        checks.append(dict(
            along_m=pose[0], center_known_free=bool(center is not None and course.known_free[center]),
            right_wall_m=distance, right_normal_deg=normal, forward_clear_m=front,
            right_distance_error_m=None if distance is None else
            distance - wall_profile_value(trial["right_wall_profile_m"], x),
            right_normal_error_deg=None if normal is None else math.remainder(
                normal - wall_profile_value(trial["right_wall_normal_profile_deg"], x), 360.),
            short_clearance=front is not None and front < leg_m - x + FRONT_STOP_M - .001,
        ))
    (output / "map-check.json").write_text(json.dumps(checks, indent=2, allow_nan=False) + "\n")
    return checks


def run_case(case, bench, yaw_lib, output, *, course=None, plan=None, scan_geometry=None,
             start_at_settled_pose=False, limits=None, forward_deg=0.):
    from auto_straight import AutoStraight, GuardStop, Limits, load_plan
    from drive import chassis_heading
    from odom_feedback import PoseSample, YawFeedback

    if course is None:
        leg_m, expected_stop, expected_events = CASES[case]
        max_rpm, duration_s = 20, 40
        plan = dict(
            dwell_s=2.0, course_fusion_time_aligned=True, return_realign=True,
            trials=[dict(
                name=case, wheel_rpm=20, leg_m=leg_m, lateral_kp_deg_per_m=120,
                right_wall_profile_m=[[0, WALL_DISTANCE_M], [leg_m, WALL_DISTANCE_M]],
                right_wall_normal_profile_deg=[[0, -90], [leg_m, -90]],
                hold=dict(kp=1.0, ki=.5, max_ratio=.2, tau_s=.25),
            )],
        )
        laser = Laser()
    else:
        trial = plan["trials"][0]
        expected_stop, expected_events = None, (0, 0)
        max_rpm = 60
        speed = min(trial["wheel_rpm"], trial.get("return_wheel_rpm", math.inf)) * math.tau * .0325 / 66
        duration_s = 30 + 4 * trial["leg_m"] / speed
        laser = map_laser(course, trial, scan_geometry)
    plan_path = output / "plan.json"
    plan_path.write_text(json.dumps(plan, indent=2) + "\n")
    if limits is None:
        limits = Limits(front_stop_m=FRONT_STOP_M, max_rpm=max_rpm)
    events, samples = [], []
    yaw_control = YawFeedback(verified_sign=1, lib=yaw_lib)

    def event(name, **info):
        events.append(dict(event=name, t=time_ms / 1000, **info))

    auto = AutoStraight(load_plan(plan_path, limits), limits, yaw_control.set_hold, event,
                        prepare_forward=True, set_hold_ext=yaw_control.set_hold_ext)
    plant = bench.plant
    art = bench.articulation
    bridge = ParallelBridge(yaw_lib, bench, forward_deg)
    stop = None
    terminal_ms = None
    command = (0., 0., 0.)
    peak_current = 0
    local_origin = course is None or start_at_settled_pose
    x0, y0 = art.get_root_transforms()[0, :2] if local_origin else (0., 0.)
    yaw, _ = chassis_heading(art, 0.)
    yaw0 = yaw if local_origin else 0.
    c, s = math.cos(math.radians(yaw0 + forward_deg)), math.sin(math.radians(yaw0 + forward_deg))
    recent = deque(maxlen=6)
    try:
        with (output / "lidar.jsonl").open("w") as scan_log, \
                (output / "timeline.jsonl").open("w") as trace:
            for step in range(round(duration_s / DT)):
                time_ms = round(step * DT * 1000)
                tick = time_ms / 1000
                if time_ms % SCAN_PERIOD_MS == 0 or time_ms % RUNNER_PERIOD_MS == 0:
                    dx, dy = map(float, art.get_root_transforms()[0, :2] - (x0, y0))
                    x, y = c * dx + s * dy, -s * dx + c * dy
                    yaw, _ = chassis_heading(art, yaw)
                    course_yaw = yaw - yaw0
                if time_ms % SCAN_PERIOD_MS == 0:
                    scan = laser.update(time_ms, (x, y, course_yaw), auto.phase, case)
                    scan_log.write(json.dumps(scan, allow_nan=False) + "\n")
                sample = None
                if time_ms % RUNNER_PERIOD_MS == 0:
                    joints = plant.read_joints()
                    steer = [float(angle) - forward_deg for angle in joints[::3]]
                    wheel = list(map(float, joints[2::3]))
                    recent.append((tick, x, y, course_yaw, wheel))
                    old_t, old_x, old_y, old_yaw, _ = recent[0]
                    dt = tick - old_t or RUNNER_DT
                    vx, vy = (x - old_x) / dt, (y - old_y) / dt
                    yaw_rate = (course_yaw - old_yaw) / dt
                    pose = PoseSample(round(course_yaw, 2), round(yaw_rate, 2), vx, vy, (1, 1, 1),
                                      tick, 2, 0x27, round(x * 1000), round(y * 1000))
                    # Contact impulses jitter the instantaneous tensor velocities.
                    mean_wheel = [sum(values) / len(recent) for values in zip(*(row[4] for row in recent))]
                    stationary = (math.hypot(vx, vy) < .005 and abs(yaw_rate) < 2
                                  and all(abs(rpm) < 1 for rpm in mean_wheel))
                    command = (0., 0., 0.)
                    tracking = False
                    if terminal_ms is None and time_ms >= 500:
                        try:
                            request = auto.update(tick, Operator(options=time_ms == 500), pose, scan,
                                                  armed=time_ms >= 500, stationary=stationary, steer_deg=steer)
                            if request == "done":
                                terminal_ms = time_ms
                            else:
                                snap, rpm = request
                                travel = -snap.right_y * rpm / 1.1
                                tracking = bool(travel) or (snap.deadman and auto.wall_motion == "forward_setup")
                                if auto.wall_motion in ("left", "right"):
                                    angle = -90 if auto.wall_motion == "right" else 90
                                    period = 360 if angle < 0 else 180
                                    if any(abs(math.remainder(value - angle, period)) > 5 for value in steer):
                                        travel = 0.
                                    yaw_control.hold_release()
                                    yaw_rpm = 0.
                                else:
                                    direction = 1 if travel > 0 else -1
                                    angle = auto.lateral_steer_deg(pose, direction, scan) if travel else 0.
                                    hold_pose, target = pose, None
                                    if auto.course.origin is not None:
                                        hold_pose, target = auto.course.heading_feedback(pose)
                                    yaw_rpm = yaw_control.hold(tick, RUNNER_DT, travel, hold_pose, target_deg=target)
                                    if yaw_control.status()["hold_disabled"]:
                                        raise GuardStop("Straight heading diverged by 10 degrees")
                                command = (travel, angle, yaw_rpm)
                        except GuardStop as error:
                            stop = str(error)
                            tracking = False
                            event("guard_stop", reason=stop, phase=auto.phase)
                            terminal_ms = time_ms
                    bridge.update(command, tracking, steer, wheel)
                    sample = dict(
                        t=tick, phase=auto.phase, command=list(command), x_m=x, y_m=y, yaw_deg=course_yaw,
                        speed_mps=math.hypot(vx, vy), wall_scan_t=scan["t"], wall_m=scan["wall0_d_m"],
                        forward_clear_m=scan["forward_clear_m"], odom_x_mm=pose.x_mm, odom_y_mm=pose.y_mm,
                        course_lateral_m=auto.course.offset(pose)[1] if auto.course.origin else None,
                        yaw_degps=pose.yaw_rate_degps, hold=yaw_control.hold_last, steer_deg=steer,
                        wheel_rpm=wheel, mean_wheel_rpm=mean_wheel, stationary=stationary,
                        module_targets=list(bridge.targets),
                        right_wall_normal_deg=scan["right_wall_normal_deg"],
                    )
                peak_current = max(peak_current, plant.step_module_targets(bridge.targets))
                if sample is not None:
                    sample["drive_mode_current_raw"] = plant.firmware.drive_mode_currents()
                    samples.append(sample)
                    trace.write(json.dumps(sample, allow_nan=False) + "\n")
                bench.advance()
                if terminal_ms is not None and time_ms >= terminal_ms + round(OBSERVATION_SECONDS * 1000):
                    break
    finally:
        bridge.close()
        yaw_control.close()

    (output / "events.json").write_text(json.dumps(events, indent=2, allow_nan=False) + "\n")
    names = [e["event"] for e in events]
    observed_events = (names.count("auto_course_wall_hold"), names.count("auto_course_wall_recovered"))
    stop_matched = ("auto_done" in names if expected_stop is None else
                    stop is not None and expected_stop in stop and "auto_done" not in names)
    if case == "two_scans_at_turn":
        stop_matched &= auto.phase == "dwell_out" and laser.turn_dropouts == 2
    terminal_s = terminal_ms / 1000 if terminal_ms is not None else None
    neutral = terminal_s is not None and all(not any(s["command"]) for s in samples if s["t"] >= terminal_s)
    end = samples[-1]
    at_rest = end["speed_mps"] < .005 and abs(end["yaw_degps"]) < 2
    moved_out = any(s["phase"] == "out" and s["command"][0] > 0 for s in samples)
    moved_back = any(s["phase"] == "back" and s["command"][0] < 0 for s in samples)
    reached_turn = any(e["event"] == "auto_leg_end" and e["leg"] == "out" for e in events)
    held_while_moving = any(
        e["event"] == "auto_course_wall_hold"
        and any(s["t"] == e["t"] and s["phase"] == "out" and s["command"][0] > 0 for s in samples)
        for e in events
    )
    expected_motion = moved_out and moved_back == (expected_stop is None)
    expected_motion &= reached_turn == (case != "obstacle_ahead")
    if case in ("one_scan_45cm", "two_scans_at_turn"):
        expected_motion &= held_while_moving
    if course is not None:
        expected_motion &= any(
            e["event"] == "auto_trial_start" and abs(e["leg_m"] - e["planned_leg_m"]) <= .001
            for e in events
        )
    return dict(
        case=case, passed=bool(stop_matched and observed_events == expected_events
                               and neutral and at_rest and expected_motion),
        reason=stop, terminal_s=terminal_s, terminal_phase=auto.phase, neutral_after_terminal=neutral,
        held_scans=observed_events[0], recovered_scans=observed_events[1],
        held_while_moving=held_while_moving, out_reached_turn=reached_turn,
        reverse_commanded=moved_back, at_rest=at_rest,
        furthest_m=max(s["x_m"] for s in samples), final_x_m=end["x_m"],
        final_y_m=end["y_m"], final_yaw_deg=end["yaw_deg"],
        peak_current_raw=peak_current,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", type=Path, help="Use an exact mini PC source checkout")
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--case", action="append", choices=CASES)
    parser.add_argument("--map", type=Path, help="ROS course-map.yaml referencing the trinary PGM")
    parser.add_argument("--start", type=float, nargs=3, metavar=("X_M", "Y_M", "YAW_DEG"),
                        help="Starting base_link pose in map coordinates")
    parser.add_argument("--laser-pose", type=float, nargs=3, metavar=("X_M", "Y_M", "YAW_DEG"),
                        help="LiDAR pose relative to base_link")
    parser.add_argument("--plan", type=Path, help="One real-runner trial with surveyed right-wall profiles")
    parser.add_argument("--scan-geometry", type=float, nargs=3, metavar=("MIN_DEG", "STEP_DEG", "BEAMS"))
    parser.add_argument("--map-check-only", action="store_true", help="Export the course and check static scans")
    parser.add_argument("--map-export-only", action="store_true", help="Export the course USD using the map alone")
    args = parser.parse_args()
    if args.map:
        if args.case or (args.map_check_only and args.map_export_only):
            parser.error("Map and built-in fixture cases are separate")
        if not args.map_export_only and not all((args.plan, args.start, args.laser_pose)):
            parser.error("Map checks and runs require --plan, --start and --laser-pose")
    elif any((args.plan, args.start, args.laser_pose, args.scan_geometry,
              args.map_check_only, args.map_export_only)):
        parser.error("Map options require --map")
    if args.scan_geometry:
        first, step, count = args.scan_geometry
        if not (all(map(math.isfinite, (first, step, count))) and step > 0 and
                2 <= count <= 8192 and count == int(count)):
            parser.error("Scan geometry requires a finite first angle, positive increment and 2–8192 beams")
    args.output.mkdir(parents=True, exist_ok=False)
    source = args.source.resolve() if args.source else None
    cases = ["map_straight"] if args.map else list(dict.fromkeys(args.case or CASES))
    report = dict(
        source=str(source or RUNNER_REVISION), requested_cases=cases,
        lidar=dict(angle_min=Laser.angle_min, angle_increment=Laser.angle_step,
                   n_ranges=len(Laser.bearings), mount_yaw_deg=0, period_ms=SCAN_PERIOD_MS),
        cases=[],
    )
    app = None
    status = 1
    try:
        with tempfile.TemporaryDirectory() as tmp:
            yaw_lib_path = prepare_runner(
                source, Path(tmp), build_bridge=not (args.map_check_only or args.map_export_only)
            )
            from odom_feedback import load_lib

            course, course_usd, plan = None, None, None
            if args.map:
                course = CourseMap.load(args.map, args.start or (0., 0., 0.),
                                        args.laser_pose or (0., 0., 0.))
                course_usd = (args.output / "course.usda").resolve()
                if args.map_export_only:
                    course.export_usd(course_usd)
                    return 0
                plan = map_plan(args.plan)
                trial = plan["trials"][0]
                probe = map_laser(course, trial, args.scan_geometry)
                checks = check_map(course, trial, probe, args.output)
                report.update(
                    map=dict(path=str(args.map.resolve()), resolution_m=course.resolution,
                             origin_m=course.origin, start=course.start, laser_pose=course.mount),
                    lidar=dict(angle_min=probe.angle_min, angle_increment=probe.angle_step,
                               n_ranges=len(probe.bearings), mount_yaw_deg=probe.mount_yaw,
                               period_ms=SCAN_PERIOD_MS),
                )
                static_ok = all(
                    row["center_known_free"] and not row["short_clearance"]
                    and row["right_wall_m"] is not None
                    and abs(row["right_distance_error_m"]) <= (.03 if index == 0 else .08)
                    and abs(row["right_normal_error_deg"]) <= (.6 if index == 0 else 3.)
                    for index, row in enumerate(checks)
                )
                report["map_static_checks_passed"] = static_ok
                (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
                if args.map_check_only:
                    course.export_usd(course_usd)
                    return 0 if static_ok else 1
                if not checks[0]["center_known_free"]:
                    raise ValueError("Map starting base_link cell is not known free")

            yaw_lib = load_lib(yaw_lib_path)
            app = start_app()
            if course is not None:
                course.export_usd(course_usd)
            for case in cases:
                output = args.output / case
                output.mkdir()
                with open_bench(args.usd.resolve(), args.library.resolve(), course_usd=course_usd,
                                map_start=course.start if course else None) as bench:
                    result = run_case(case, bench, yaw_lib, output, course=course, plan=plan,
                                      scan_geometry=args.scan_geometry)
                report["cases"].append(result)
                (args.output / "summary.json").write_text(
                    json.dumps(report, indent=2, allow_nan=False) + "\n"
                )
                print(json.dumps(result, allow_nan=False), flush=True)
            status = 0 if all(row["passed"] for row in report["cases"]) else 1
    except Exception:
        traceback.print_exc()
    finally:
        if app is not None:
            app.close(exit_code=status)
    return status


if __name__ == "__main__":
    sys.exit(main())
