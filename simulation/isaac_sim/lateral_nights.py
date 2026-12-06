"""Measure F405 lateral accuracy, then compare paired lateral-feedback runs."""
import argparse
import ctypes
import gzip
import json
import math
import traceback
from pathlib import Path

import numpy as np
from drive import DEFAULT_LIBRARY, start_app
from f405_ground_motion import trial
from straight_f405_drive_trials import write_json

# Both travel directions, two speeds, and two initial course-heading errors.
CASES = [(speed, angle) for speed in (.20, -.20, .70, -.70) for angle in (-2., 2.)]


def metrics(data, angle):
    phi = math.radians(angle)
    def lateral(key):
        path = np.asarray(data[key])
        return path[:, 0]*math.sin(phi) + path[:, 1]*math.cos(phi)
    actual, estimated = lateral("truth"), lateral("f405")
    error = estimated - actual
    end = data["drive_end"]
    # Ignore sub-millimeter changes when counting crossings of the reference line.
    signs = np.sign(actual[np.abs(actual) > .001])
    longitudinal = np.asarray(data["truth"])[end, :2] @ [math.cos(phi), -math.sin(phi)]
    return dict(drive_end_longitudinal_m=float(longitudinal), peak_lateral_m=float(max(abs(actual))), end_lateral_m=float(actual[-1]),
                drive_end_lateral_m=float(actual[end]), estimated_drive_end_m=float(estimated[end]),
                peak_estimation_error_m=float(max(abs(error))),
                rms_estimation_error_m=float(np.sqrt(np.mean(error**2))),
                crossings=int(np.count_nonzero(np.diff(signs))),
                path_lateral_m=float(np.abs(np.diff(actual)).sum()))


def load_api():
    api = ctypes.CDLL(str(DEFAULT_LIBRARY.with_name("libdsd_sim_f405.so")))
    api.dsd_f405_create.restype = ctypes.c_void_p
    api.dsd_f405_destroy.argtypes = [ctypes.c_void_p]
    api.dsd_trial_pose.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_int32),
                                   ctypes.c_uint, ctypes.c_float, ctypes.c_uint, ctypes.POINTER(ctypes.c_float)]
    if api.odom_selftest() or api.odom_gyro_selftest():
        raise RuntimeError("F405 self-test failed")
    return api


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("observe", "feedback"))
    p.add_argument("output", type=Path)
    p.add_argument("--observation", type=Path)
    p.add_argument("--probe", nargs=2, type=int, metavar=("CASE_INDEX", "GAIN_PERCENT"))
    p.add_argument("--capacity-until", type=float)
    p.add_argument("--sweep", action="store_true")
    p.add_argument("--lab", action="store_true")
    p.add_argument("--smoke", action="store_true")
    args = p.parse_args()
    if args.sweep and (not args.lab or args.stage != "feedback" or args.probe or args.smoke):
        p.error("--sweep requires a full Lab feedback campaign")
    directory = args.output
    directory.mkdir(parents=True, exist_ok=True)
    cases = CASES[:1] if args.smoke else CASES
    approved = set()
    if args.stage == "feedback":
        if args.observation is None:
            p.error("feedback requires the preceding observation summary")
        obs = json.loads(args.observation.read_text())
        if obs["status"] != "completed" or obs["stage"] != "observe" or obs["smoke"] != args.smoke:
            raise RuntimeError("Incomplete or incompatible observation")
        if [(r["speed_m_s"], r["angle_deg"]) for r in obs["cases"]] != cases:
            raise ValueError("Observation cases do not match the feedback plan")
        approved = {(r["speed_m_s"], r["angle_deg"]) for r in obs["cases"] if r["observed"]}
    probe_gain = .7
    if args.probe:
        index, percent = args.probe
        if (args.stage != "feedback" or args.smoke or not 0 <= index < len(cases)
                or cases[index] not in approved or percent not in (25, 50, 70)):
            p.error("Probe requires an observed case and an allowed feedback gain")
        cases = [cases[index]]
        probe_gain = percent / 100
    summary = dict(stage=args.stage, smoke=args.smoke, status="running", completed_runs=0, cases=[])
    if args.lab:
        summary.update(backend="Isaac Lab CUDA", device="cuda:0", physics_dt=.001,
                       max_lanes=sum(c in approved or args.stage == "observe" for c in cases))
    if args.observation:
        summary["observation"] = str(args.observation.resolve())
    if args.probe:
        summary.update(probe_case_index=index, lateral_gain=probe_gain)
    def publish():
        write_json(directory / "summary.json", summary)
    publish()
    api = load_api()
    if args.lab:
        from isaaclab.app import AppLauncher
        from lab_straight_compare import run_batch
        from types import SimpleNamespace
        app = AppLauncher(headless=True, device="cuda:0", visualizer="none").app
    else:
        app = start_app(cpu_threads=2)
    try:
        selected = []
        for index, (speed, angle) in enumerate(cases):
            row = dict(speed_m_s=speed, angle_deg=angle)
            summary["cases"].append(row)
            if args.stage == "feedback" and (speed, angle) not in approved:
                row["skipped"] = "observation outside tolerance"
            else:
                selected.append(index)

        def record(index, gain, data):
            angle = cases[index][1]
            row = summary["cases"][index]
            mode = "on" if gain else "off"
            with gzip.open(directory / f"{index:02d}-{mode}.json.gz", "wt") as out:
                json.dump(data, out, allow_nan=False)
            m = metrics(data, angle)
            row[mode] = m
            if args.stage == "observe":
                y, est = m["drive_end_lateral_m"], m["estimated_drive_end_m"]
                row["observed"] = bool(abs(y) >= .010 and y*est > 0 and
                                       m["peak_estimation_error_m"] <= .025)
            summary["completed_runs"] += 1
            publish()

        gains = (0.,) if args.stage == "observe" else (0., probe_gain)
        if args.lab and selected:
            conditions = [cases[i] for i in selected]
            # Both gains use the same lane, including a single-case follow-up.
            offsets = [(4.*(CASES.index(c)-3), 0., 0.) for c in conditions]
            for gain in gains:
                batch = run_batch(SimpleNamespace(device="cuda:0", poses=None), conditions,
                                  (0, 0, .45), lane_offsets=offsets, bulk=True,
                                  lateral_cases=[(*c, gain) for c in conditions], lateral_api=api)
                for index, data in zip(selected, batch, strict=True):
                    record(index, gain, data)
        else:
            for index in selected:
                speed, angle = cases[index]
                for gain in gains:
                    record(index, gain, trial(api, (speed,0.,0.), .001, False, False, speed_trial=True,
                                              drive_seconds=3., lateral_gain=gain, course_angle_deg=angle))
        if args.sweep:
            from lateral_sweep import run_sweep, run_randomized
            main_runs = summary["completed_runs"]
            for key, run in (("sweep", run_sweep), ("randomized", run_randomized)):
                def update(stats):
                    summary[key] = stats
                    summary["completed_runs"] = main_runs + sum(
                        summary[group]["completed_runs"] for group in ("sweep", "randomized") if group in summary)
                    publish()
                if key == "randomized" and args.capacity_until is not None:
                    from lab_night_capacity import run_capacity
                    run_capacity(directory/key, api, metrics, update, args.capacity_until)
                else:
                    run(directory/key, api, metrics, update)
        summary["status"] = "completed"
        publish()
    except Exception:
        traceback.print_exc()
        summary["status"] = "failed"
        publish()
        raise
    finally:
        app.close(exit_code=0 if summary["status"] == "completed" else 1)


if __name__ == "__main__":
    main()
