"""Repeat one measured straight plan against its surveyed local right-wall planes."""
import argparse
import ctypes
import hashlib
import json
import math
from pathlib import Path
import tempfile

import numpy as np
from drive import DEFAULT_ASSET, LOWERED_LIDAR_ASSET, DEFAULT_LIBRARY, open_bench, start_app
from lowered_lidar import CAD_X_M, CAD_Y_M, CAD_YAW, SCAN_HEIGHT_M
from right_wall_straight import RUNNER_REVISION, SCAN_PERIOD_MS, map_laser, map_plan, prepare_runner, run_case
from steer_tune import GAIN_NAMES, read_gains


class SurveyWalls:
    """At each survey station, distances and normals are relative to the laser."""

    def __init__(self, trial, front_m, lowered=False):
        self.lowered = lowered
        self.mount = (-CAD_Y_M, CAD_X_M, 0.) if lowered else (0., 0., 0.)
        self.distance = np.array(trial["right_wall_profile_m"]).T
        self.normal = np.array(trial["right_wall_normal_profile_deg"]).T
        self.front_m = front_m

    def scan(self, pose, bearings):
        x, y, yaw = pose
        rotation = math.radians(yaw)
        # Station zero is the surveyed sensor origin at the start heading.
        x += self.mount[0] * (math.cos(rotation) - 1)
        y += self.mount[0] * math.sin(rotation)
        angle = bearings + rotation
        normal = math.radians(np.interp(x, *self.normal))
        distance = np.interp(x, *self.distance) - y * math.sin(normal)
        projection = np.cos(angle - normal)
        forward = np.cos(angle)
        with np.errstate(divide="ignore", invalid="ignore"):
            right = np.where(projection > 0, distance / projection, np.inf)
            front = np.where(forward > 0, (self.front_m - x) / forward, np.inf)
        ranges = np.minimum(right, front)
        if self.lowered:
            ranges = np.where(abs(bearings) <= math.pi / 2 + 1e-7, ranges, np.inf)
        return ranges


def apply_profile(control, profile):
    values = (ctypes.c_float * len(GAIN_NAMES))()
    read = control.library.dsd_sim_get_steer_tuning
    write = control.library.dsd_sim_set_steer_tuning
    read.argtypes = write.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)]
    read.restype, write.restype = None, ctypes.c_bool
    read(control.handle, values)
    for i, key in enumerate(GAIN_NAMES):
        if key in profile:
            values[i] = profile[key]
    if not write(control.handle, values):
        raise ValueError("Controller rejected steering profile")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--lidar-log", type=Path, required=True)
    parser.add_argument("--drive-log", type=Path, required=True)
    parser.add_argument("--profile", type=Path, help="Omit to run the stock RC configuration")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--usd", type=Path)
    parser.add_argument("--lowered-lidar", action="store_true", help="Use the inverted CAD mount and chassis")
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    args = parser.parse_args()
    with args.lidar_log.open() as f:
        meta = json.loads(f.readline())
    if meta.get("event") != "lidar_start" or meta.get("mount_yaw_deg") != 0:
        parser.error("Expected a forward-mounted scanner and lidar_start metadata")
    geometry = (math.degrees(meta["angle_min"]), math.degrees(meta["angle_increment"]), meta["n_ranges"])
    with args.drive_log.open() as stream:
        events = [r for line in stream if (r := json.loads(line)).get("event") in
                  ("auto_plan", "auto_trial_start", "auto_forward_steering_ready")]
    auto_plan, = [r for r in events if r["event"] == "auto_plan"]
    start, = [r for r in events if r["event"] == "auto_trial_start"]
    ready, = [r for r in events if r["event"] == "auto_forward_steering_ready"]
    if (auto_plan["plan"] != json.loads(args.plan.read_text()) or auto_plan["outbound_only"]
            or auto_plan["alignment_only"] or max(map(abs, ready["steer_deg"])) > 1):
        parser.error("Expected a matching round-trip plan with steering aligned to within one degree")
    front_m = start["forward_clear_m"]
    if not math.isfinite(front_m) or front_m <= 0:
        parser.error("Invalid forward clearance")
    forward_deg = math.degrees(CAD_YAW) if args.lowered_lidar else 0.
    if args.lowered_lidar:
        # Sensor-native positive angles point right after a 180 degree roll.
        geometry = (-geometry[0], -geometry[1], geometry[2])
    usd = args.usd or (LOWERED_LIDAR_ASSET if args.lowered_lidar else DEFAULT_ASSET)
    profile = read_gains(json.loads(args.profile.read_text())) if args.profile else None
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        lib_path = prepare_runner(None, Path(tmp))
        from odom_feedback import load_lib
        from auto_straight import Limits, wall_profile_value
        plan = map_plan(args.plan)
        trial = plan["trials"][0]
        limits = Limits(front_stop_m=auto_plan["front_stop_m"], max_rpm=auto_plan["wheel_cap_rpm"],
                        wall_approach_m=auto_plan["wall_approach_m"],
                        leg_timeout_margin_s=auto_plan["leg_timeout_margin_s"])
        course = SurveyWalls(trial, front_m, args.lowered_lidar)
        laser = map_laser(course, trial, geometry)
        stations = np.unique([0, trial["leg_m"], *[x for x in course.distance[0] if x <= trial["leg_m"]]])
        checks = []
        for x in stations:
            scan = laser.update(0, (x, 0., 0.), "", "")
            d, n = scan["wall0_d_m"], scan["right_wall_normal_deg"]
            if d is None or n is None:
                raise ValueError("Survey wall missing from static scan")
            checks.append(dict(x_m=x, distance_error_mm=1000*(d-wall_profile_value(trial["right_wall_profile_m"], x)),
                               normal_error_deg=math.remainder(n-wall_profile_value(trial["right_wall_normal_profile_deg"], x), 360)))
        if any(abs(c["distance_error_mm"]) > 2 or abs(c["normal_error_deg"]) > .1 for c in checks):
            raise ValueError(f"Static scan disagrees with survey: {checks}")
        case = "surveyed_candidate" if profile else "surveyed_stock"
        if args.lowered_lidar:
            case += "_lowered"
        out = args.output / case
        out.mkdir()
        yaw_lib = load_lib(lib_path)
        app = start_app()
        status = 1
        try:
            with open_bench(usd.resolve(), args.library.resolve(), initial_steer_deg=forward_deg) as bench:
                if profile:
                    apply_profile(bench.plant.firmware, profile)
                result = run_case(case, bench, yaw_lib, out, course=course, plan=plan, scan_geometry=geometry,
                                  start_at_settled_pose=True, limits=limits, forward_deg=forward_deg)
            summary = dict(source=RUNNER_REVISION, wall_model="surveyed local plane", static_checks=checks,
                           plan_sha256=hashlib.sha256(args.plan.read_bytes()).hexdigest(),
                           steer_gains=profile, lidar=dict(geometry=geometry, period_ms=SCAN_PERIOD_MS),
                           sensor_mount_body_m=course.mount[:2], cad_forward_deg=forward_deg,
                           scan_height_m=SCAN_HEIGHT_M if args.lowered_lidar else None,
                           inverted=args.lowered_lidar, usd=usd.name,
                           front_m=front_m, real_drive_tag=auto_plan["drive_tag"], initial_steer_deg=0,
                           real_ready_steer_deg=ready["steer_deg"], limits=vars(limits), cases=[result])
            (args.output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
            status = 0 if result["passed"] else 1
        finally:
            app.close(exit_code=status)
        return status


if __name__ == "__main__":
    raise SystemExit(main())
