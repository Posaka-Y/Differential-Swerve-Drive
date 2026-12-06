"""Convert command-synchronized chassis motion CSVs into campaign measurements."""

import argparse
from bisect import bisect_left
from collections import defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

from lab_batch import COMMANDS
from rl_optuna import write_json

MEASUREMENT_COLUMNS = ("t_s", "x_m", "y_m", "vx_mps", "vy_mps", "yaw_rate_rad_s")
METRICS = ("tracking_rms", "stop_rms", "post_release_distance_m")
TIME_TOLERANCE_S = 1e-9


def load_runs(path, case_ids):
    runs = defaultdict(list)
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = csv.DictReader(stream)
        required = {"case_id", *MEASUREMENT_COLUMNS}
        if rows.fieldnames is None or not required.issubset(rows.fieldnames):
            raise ValueError("CSV requires case_id, " + ", ".join(MEASUREMENT_COLUMNS))
        for line, row in enumerate(rows, 2):
            case_id = row["case_id"]
            repeat = row.get("repeat", "1")
            if case_id not in case_ids or not repeat:
                raise ValueError(f"Line {line}: unknown case_id or empty repeat")
            try:
                sample = tuple(float(row[column]) for column in MEASUREMENT_COLUMNS)
            except (ValueError, TypeError) as error:
                raise ValueError(f"Line {line}: missing or invalid motion data") from error
            if not all(map(math.isfinite, sample)):
                raise ValueError(f"Line {line}: nonfinite motion data")
            run = runs[case_id, repeat]
            if run and sample[0] <= run[-1][0]:
                raise ValueError(f"Line {line}: timestamps must increase within each case and repeat")
            run.append(sample)
    return runs


def sample_motion(samples, times, time_s, max_gap):
    right = bisect_left(times, time_s)
    if right < len(times) and abs(times[right] - time_s) <= TIME_TOLERANCE_S:
        return samples[right][1:]
    if right and abs(times[right - 1] - time_s) <= TIME_TOLERANCE_S:
        return samples[right - 1][1:]
    if right == 0 or right == len(times):
        raise ValueError(f"motion trace does not cover {time_s:g} s")
    left_t, right_t = times[right - 1], times[right]
    if right_t - left_t > max_gap + TIME_TOLERANCE_S:
        raise ValueError(f"motion trace has a gap around {time_s:g} s")
    fraction = (time_s - left_t) / (right_t - left_t)
    return tuple(a + (b - a) * fraction for a, b in zip(samples[right - 1][1:], samples[right][1:]))


def summarize_run(samples, case, packet, max_gap):
    sample_s = packet["sampling_s"]
    active = round(packet["duration_s"] / sample_s)
    stop = round(packet["stop_s"] / sample_s)
    if min(active, stop) < 1:
        raise ValueError("day test packet has empty scoring windows")
    times = [sample[0] for sample in samples]
    end_s = (active + stop) * sample_s
    # Reject missing spans across the whole scored interval, including gaps whose
    # boundaries happen to line up with scoring samples.
    for left, right in zip(times, times[1:]):
        if min(right, end_s) - max(left, 0.0) > max_gap + TIME_TOLERANCE_S:
            raise ValueError(f"motion trace has a gap between {left:g} and {right:g} s")
    poses = [sample_motion(samples, times, tick * sample_s, max_gap) for tick in range(active + stop + 1)]
    axis = COMMANDS.index(case["axis"])
    norm = [0.15, 0.15, 0.45]
    target = [0.0, 0.0, 0.0]
    target[axis] = case["setpoint"]
    norm[axis] = abs(target[axis])
    tracking = [sum(((m - t) / n) ** 2 for m, t, n in zip(pose[2:], target, norm))
                for pose in poses[1:active + 1]]
    stopping = [sum((m / n) ** 2 for m, n in zip(pose[2:], norm)) for pose in poses[active + 1:]]
    return {
        "tracking_rms": math.sqrt(statistics.mean(tracking)),
        "stop_rms": math.sqrt(statistics.mean(stopping)),
        "post_release_distance_m": math.dist(poses[active][:2], poses[-1][:2]),
    }


def summarize(packet, motion_path, floor, hardware_config, max_gap):
    cases = {case["case_id"]: case for case in packet["test_cases"]}
    runs = load_runs(motion_path, cases)
    measurements = defaultdict(list)
    for (case_id, repeat), samples in runs.items():
        try:
            result = summarize_run(samples, cases[case_id], packet, max_gap)
        except ValueError as error:
            raise ValueError(f"{case_id}, repeat {repeat}: {error}") from error
        measurements[case_id].append(result)
    missing = [case_id for case_id, case in cases.items()
               if case["role"] in ("fit", "check") and case_id not in measurements]
    if missing:
        raise ValueError("Missing baseline measurements: " + ", ".join(missing))
    return {
        "campaign_id": packet["campaign_id"], "trial": packet["trial"],
        "floor": floor, "hardware_config": hardware_config,
        "motion_sha256": hashlib.sha256(motion_path.read_bytes()).hexdigest(),
        "cases": [
            {"case_id": case_id, "repeat_count": len(repeats),
             **{key: statistics.mean(run[key] for run in repeats) for key in METRICS},
             "repeat_stddev": {key: statistics.stdev(run[key] for run in repeats) for key in METRICS}
             if len(repeats) > 1 else None}
            for case_id, repeats in measurements.items()
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="campaign directory containing day-tests.json")
    parser.add_argument("--motion", type=Path, required=True)
    parser.add_argument("--floor", required=True)
    parser.add_argument("--hardware-config", required=True)
    parser.add_argument("--max-gap", type=float, default=0.075, help="maximum gap in motion measurements (s)")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if (not args.floor.strip() or not args.hardware_config.strip()
            or not math.isfinite(args.max_gap) or args.max_gap <= 0):
        parser.error("provide the floor and hardware identifiers, and a finite positive max gap")
    if args.output.resolve() in (args.motion.resolve(), (args.directory / "day-tests.json").resolve()):
        parser.error("choose an output separate from the input data")
    try:
        packet = json.loads((args.directory / "day-tests.json").read_text())
        result = summarize(packet, args.motion, args.floor, args.hardware_config, args.max_gap)
        write_json(args.output, result)
    except (KeyError, OSError, ValueError, TypeError) as error:
        parser.exit(1, f"{error}\n")
    print(args.output)


if __name__ == "__main__":
    main()
