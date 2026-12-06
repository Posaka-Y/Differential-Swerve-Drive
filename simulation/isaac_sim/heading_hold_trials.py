"""Compare native RC heading-hold settings on repeatable grounded keyboard trials."""

import argparse
from contextlib import ExitStack, closing
import ctypes
import json
import math
from pathlib import Path
import traceback
import sys

from drive import DEFAULT_ASSET, DEFAULT_LIBRARY, REPO, chassis_heading, open_bench, start_app
from keyboard_drive import FLOOR_SIZE_M, KEYBOARD_BENCH_SETTINGS, LIDAR_FORWARD_DEG, ParallelSteering

sys.path.insert(0, str(REPO))
from tools.odom.motion_components import summarize

# kp, ki, output filter tau (s), yaw-rate feedback gain.
SETTINGS = {
    "no_hold": None,
    "current": None,
    "rate_feedback": (3.0, 1.0, 0.0, .30),
    "filtered_rate_feedback": (3.0, .6, .06, .30),
    "higher_angle_gain": (4.0, .7, .04, .25),
}
TRAIN = [
    (rpm, direction, friction)
    for rpm in (600, 1200) for direction in (1, -1) for friction in (.35, .65)
]
CHECK = [(600, 1, .45), (1200, 1, .80), (1200, -1, .45)]


def configure(driver, name):
    if name == "no_hold":
        driver.heading_hold.correction = lambda *_: 0.
        return
    gains = SETTINGS[name]
    if gains is None:
        return
    kp, ki, tau, kr = gains
    hold = driver.heading_hold
    ptr, f32 = ctypes.c_void_p, ctypes.c_float
    hold.lib.rc_yaw_set_hold.argtypes = [ptr, f32, f32, f32, f32]
    hold.lib.rc_yaw_set_hold.restype = ctypes.c_int
    hold.lib.rc_yaw_set_hold_ext.argtypes = [ptr, f32, f32, f32]
    hold.lib.rc_yaw_set_hold_ext.restype = ctypes.c_int
    if not hold.lib.rc_yaw_set_hold(hold.handle, kp, ki, .20, tau):
        raise ValueError(f"Rejected yaw gains for {name}")
    if not hold.lib.rc_yaw_set_hold_ext(hold.handle, kr, 0., 0.):
        raise ValueError(f"Rejected yaw-rate gain for {name}")


def trial(args, name, case, trace, setup=None, *, initial_steer_deg=None, before_drive=None):
    rpm, direction, friction = case
    settings = KEYBOARD_BENCH_SETTINGS
    if initial_steer_deg is not None:
        settings = dict(settings, initial_steer_deg=initial_steer_deg)
    with (open_bench(args.usd, args.library, floor_size=FLOOR_SIZE_M, friction=friction,
                     **settings) as bench, closing(ParallelSteering(bench, rpm)) as driver,
          ExitStack() as resources):
        configure(driver, name)
        sample = setup(driver, resources) if setup is not None else None
        art = bench.articulation
        time_step = bench.dt
        for _ in range(round(1.2 / time_step)):
            if sample:
                sample()
            driver.step((0., 0., 0.))
        if before_drive:
            before_drive(bench.plant)
        x0, y0 = art.get_root_transforms()[0, :2].tolist()
        yaw0, _ = chassis_heading(art, 0.)
        angle = math.radians(yaw0 + LIDAR_FORWARD_DEG)
        c, s = math.cos(angle), math.sin(angle)
        trace_rows = []
        if sample:
            sample()
        for index in range(round(3.6 / time_step)):
            t = index * time_step
            command = (direction * rpm / driver.rpm_per_mps, 0., 0.) if t < 3. else (0., 0., 0.)
            driver.step(command)
            if sample:
                sample()
            x, y = art.get_root_transforms()[0, :2].tolist()
            yaw, yaw_rate = chassis_heading(art, yaw0)
            angles = driver.bench.plant.read_joints()
            row = dict(
                t_s=t, forward_m=direction * (c*(x-x0) + s*(y-y0)),
                left_m=-s*(x-x0) + c*(y-y0), yaw_deg=yaw-yaw0, yaw_rate_deg_s=yaw_rate,
                steer_deg=list(map(float, angles[::3])), measured_rpm=list(map(float, angles[2::3])),
                targets_rpm=list(driver.targets)[3::4], yaw_correction_rpm=driver.yaw_correction_rpm,
            )
            if setup is not None and t < 3. and driver.heading_hold.target is not None:
                estimate, _ = driver.heading_hold.observe(art, yaw)
                row["yaw_estimate_error_deg"] = estimate - yaw
            trace_rows.append(row)
        trace.write_text(json.dumps(trace_rows, allow_nan=False) + "\n")
        moving = [r for r in trace_rows if r["t_s"] < 3.]
        start = [r for r in moving if r["t_s"] < 1.5]
        result = dict(
            rpm=rpm, direction=direction, friction=friction,
            peak_yaw_deg=max(abs(r["yaw_deg"]) for r in moving),
            final_yaw_deg=moving[-1]["yaw_deg"],
            peak_left_m=max(abs(r["left_m"]) for r in moving),
            final_left_m=moving[-1]["left_m"], distance_m=moving[-1]["forward_m"],
            peak_start_wheel_spread_rpm=max(max(r["measured_rpm"]) - min(r["measured_rpm"]) for r in start),
            peak_target_rpm=max(abs(v) for r in trace_rows for v in r["targets_rpm"]),
            peak_measured_rpm=max(abs(v) for r in trace_rows for v in r["measured_rpm"]),
        )
        # Trace axes use initial forward/left. Recover signed forward for reverse trials.
        poses = [(0., 0., 0.)] + [(direction*r["forward_m"], r["left_m"], math.radians(r["yaw_deg"]))
                                    for r in moving]
        result["physx_motion_in_initial_frame"] = summarize(poses)
        errors = [abs(r["yaw_estimate_error_deg"]) for r in moving if "yaw_estimate_error_deg" in r]
        if errors:
            result["peak_estimate_error_deg"] = max(errors)
        return result


def compare(args):
    report = dict(settings=SETTINGS, training={}, check={})
    summary = args.output / "summary.json"

    def run_group(group, names, cases):
        for name in names:
            metrics = []
            report[group][name] = metrics
            for num, case in enumerate(cases):
                trace = args.output / f"{group}-{name}-{num + 1:02d}.json"
                result = trial(args, name, case, trace)
                metrics.append(result)
                print(group, name, json.dumps(result), flush=True)
                summary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")

    names = tuple(SETTINGS)
    run_group("training", names, TRAIN[:1] if args.smoke else TRAIN)
    current = report["training"]["current"]
    max_current_lateral = max(row["peak_left_m"] for row in current)
    eligible = [
        name for name in names if name != "no_hold" and all(
            entry["distance_m"] >= .90 * baseline["distance_m"]
            and entry["peak_target_rpm"] <= entry["rpm"] + .001
            for entry, baseline in zip(report["training"][name], current, strict=True)
        )
        and max(row["peak_left_m"] for row in report["training"][name]) <= max_current_lateral
    ]

    def score(name):
        rows = report["training"][name]
        return max(r["peak_yaw_deg"] for r in rows), max(r["peak_left_m"] for r in rows)

    selected = min(eligible, key=score)
    report["selected"] = selected
    if not args.smoke:
        run_group("check", list(dict.fromkeys(("current", selected))), CHECK)
        base, candidate = (report["check"][name] for name in ("current", selected))
        report["check_improved"] = (
            max(row["peak_yaw_deg"] for row in candidate) < max(row["peak_yaw_deg"] for row in base)
            and max(row["peak_left_m"] for row in candidate) <= max(row["peak_left_m"] for row in base)
            and all(row["distance_m"] >= .90 * ref["distance_m"]
                    and row["peak_target_rpm"] <= row["rpm"] + .001
                    for row, ref in zip(candidate, base, strict=True))
        )
    summary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"SELECTED {selected}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    args.usd = args.usd.resolve(strict=True)
    args.library = args.library.resolve(strict=True)
    args.output.mkdir(parents=True, exist_ok=False)
    app = start_app()
    status = 1
    try:
        compare(args)
        status = 0
    except Exception:
        traceback.print_exc()
    finally:
        app.close(exit_code=status)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
