"""Offline F405-only scoring at surveyed stops. Does not load a scan or a plan."""

import argparse
import json
import math
from pathlib import Path

import numpy as np

from tools.localization.f405_field_drift import read_trial, wrap


def windows(events):
    """Host monotonic intervals for independent marks. No nominal goal as a reference."""
    steps = [e for e in events if e["event"] == "float_step"]
    if steps:
        if (
            steps[0]["kind"] != "rest"
            or [s["index"] for s in steps] != list(range(len(steps)))
            or not any(e["event"] == "float_profile_done" for e in events)
        ):
            raise ValueError("incomplete profile")
        rests = {
            str(s["index"]): (s["t"] + 0.65, s["t"] + min(2.55, s["seconds"] - 0.15))
            for s in steps
            if s["kind"] == "rest"
        }
        return rests.pop("0"), rests
    orig = [s["t"] for s in events if s["event"] == "auto_origin"]
    end = [s for s in events if s["event"] == "auto_leg_end"]
    if (
        len(orig) != 1
        or [s["leg"] for s in end] not in (["out"], ["out", "back"])
        or not any(s["event"] == "auto_done" for s in events)
    ):
        raise ValueError("incomplete round trip or outbound profile")
    return (orig[0] - 2.3, orig[0] - 0.45), {s["leg"]: (s["t"] + 0.65, s["t"] + 2.55) for s in end}


def compare(trial, reference):
    if reference.get("frame") != "start_body_mm":
        raise ValueError("Use start_body_mm, X forward, Y left, yaw CCW in degrees")
    marks = reference.get("stops")
    start, bounds = windows(trial.events)
    if not isinstance(marks, dict) or not marks or not marks.keys() <= bounds.keys():
        raise ValueError("No measurements or unrecognized stop; available: " + ", ".join(bounds))
    origin = trial.rest(*start, require_lidar=False)
    results = {}
    last_name, last_error = "start", np.zeros(2)
    for name, interval in bounds.items():
        if name not in marks:
            continue
        mark = marks[name]
        xy = mark.get("xy_mm")
        yaw = mark.get("yaw_deg")
        if (
            not isinstance(xy, list)
            or len(xy) != 2
            or not all(type(x) in (float, int) and math.isfinite(x) for x in xy)
            or (yaw is not None and (type(yaw) not in (float, int) or not math.isfinite(yaw)))
        ):
            raise ValueError("Expected measured xy_mm and optional yaw_deg at " + name)
        stop = trial.rest(*interval, require_lidar=False)
        data, delta, _ = trial.travel(origin, stop)
        error = delta[:2] - xy
        results[name] = {
            **data,
            "measured_xy_mm": xy,
            "measured_yaw_deg": yaw,
            "error_xy_mm": error.tolist(),
            "error_norm_mm": float(np.linalg.norm(error)),
            "error_yaw_deg": None if yaw is None else math.degrees(wrap(delta[2] - math.radians(yaw))),
            "previous_reference": last_name,
            "interval_error_xy_mm": (error - last_error).tolist(),
        }
        last_name, last_error = name, error
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("log", type=Path, help="recorded manual.jsonl or roundtrip.jsonl")
    ap.add_argument("reference", type=Path, help="independent surveyed stops JSON")
    args = ap.parse_args()
    trial = read_trial(args.log, odometry_only=True)
    print(json.dumps(compare(trial, json.loads(args.reference.read_text())), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
