"""Retiming sensitivity using direction-specific speeds from 12/17 CSV captures.

Only aggregate results are retained. No hardware IO, actuator tuning or replay
into the firmware. Measured velocity plateaus are not joint specifications.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
from pathlib import Path
from statistics import mean, median

from .geometry import OPENING
from .speed import intervals

RUNS = {
    "z_basic_5": (6, 7),
    "r_basic": (11, 12),
    "posture_z_2": (5,),
    "posture_z_rem": (1, 9),
    "basket_4": (5, 13),
}


def statistics(samples, sign):
    dt = float(samples[-1]["mcu_t_s"]) - float(samples[0]["mcu_t_s"])
    if dt < 0.15 or any(int(r["fb_fresh"]) != 1 for r in samples):
        raise ValueError("Interval too short or feedback stale")
    speeds = [sign * float(row["vel_mm_s"]) for row in samples]
    delta = sign * (float(samples[-1]["pos_mm"]) - float(samples[0]["pos_mm"]))
    return {
        "samples": len(samples),
        "seconds": round(dt, 4),
        "median_mm_s": round(median(speeds), 3),
        "displacement_mm_s": round(delta / dt, 3),
        "saturated": round(mean(int(r["sat"]) for r in samples), 4),
    }


def plateaus(root):
    result = {}
    for dataset, indices in RUNS.items():
        directory = root / dataset
        meta = json.loads((directory / "run_manifest.json").read_text())
        if meta["firmware_tag"] != "0x6e8ee084":
            raise ValueError("Unexpected capture firmware")
        output = {}
        result[dataset] = {
            "firmware": meta["firmware_tag"],
            "suite_status": meta["status"],
            "z_cap": meta["max_z_speed_mm_s"],
            "r_cap": meta["max_r_speed_mm_s"],
            "captures": output,
        }
        for index in indices:
            cap = meta["segments"][index]
            if cap["capture_index"] != index:
                raise ValueError("Index mismatch")
            (selected,) = [s for s in cap["sub_segments"] if s["kind"] == "const_vel"]
            with (directory / cap["trace_file"]).open() as stream:
                rows = list(csv.DictReader(stream))
            rows = rows[: next((i for i, r in enumerate(rows) if int(r["lim"])), len(rows))]
            rows = [r for r in rows if int(r["seg_id"]) == selected["seg_id"]]
            speed = float(cap["name"].rsplit("_", 1)[1])
            dirs = ("up", "down") if cap["axis"] == "z" else ("extend",)
            metrics = {}
            for label, sign in zip(dirs, (1, -1)):
                window = [r for r in rows if sign * float(r["v_ref_mm_s"]) >= speed - 0.1]
                keep = [r for r in window if float(r["mcu_t_s"]) - float(window[0]["mcu_t_s"]) >= 0.3 - 1e-6]
                if not keep or any(
                    int(b["sample_idx"]) != 1 + int(a["sample_idx"])
                    or not 0 < float(b["mcu_t_s"]) - float(a["mcu_t_s"]) < 2 / cap["sample_rate_hz"]
                    for a, b in itertools.pairwise(window)
                ):
                    raise ValueError("Missing plateau or gap in " + cap["name"])
                metrics[label] = statistics(keep, sign)
            output[str(index)] = {"name": cap["name"], "target_mm_s": speed, **metrics}
    return result


def retime(groups, up, down, loaded_up, loaded_down, r=350.0, theta=3.0):
    # z_mm = 1000 * (q_z - q_min). R uses the opposite convention, but
    # withdrawal speed has insufficient pre-limit evidence. R stays symmetric.
    costs = {}
    seconds = opening = original = 0.0
    for name, samples in groups.items():
        base = sum(row[0] for row in samples)
        a, b = (loaded_up, loaded_down) if name in ("raise", "lower") else (up, down)
        changed = sum(
            max(dt, 1000 * z / a, -1000 * z / b, 1000 * abs(dr) / r, abs(da) / theta)
            for dt, z, dr, da in samples
        )
        if name.startswith(("push_", "fetch", "deposit", "fall")):
            opening += changed
            original += base
        seconds += changed
        costs[name] = round(changed / base, 7)
    if not math.isclose(original, OPENING["seconds"], abs_tol=1e-6):
        raise ValueError("Opening duration mismatch")
    return {
        "up_mm_s": up,
        "down_mm_s": down,
        "loaded_up_mm_s": loaded_up,
        "loaded_down_mm_s": loaded_down,
        "r_mm_s": r,
        "theta_rad_s": theta,
        "opening_s": round(opening, 3),
        "total_s": round(seconds, 3),
        "factors": costs,
    }


def compute(root, trace):
    data = plateaus(root)
    groups, _ = intervals(trace)

    def pair(dataset, k):
        sample = data[dataset]["captures"][str(k)]
        return (sample["up"]["median_mm_s"], sample["down"]["median_mm_s"])

    free = pair("z_basic_5", 7)
    loaded = tuple(map(min, zip(pair("basket_4", 5), pair("basket_4", 13))))
    posture = tuple(
        map(
            min,
            zip(*(pair(n, k) for n, k in (("posture_z_2", 5), ("posture_z_rem", 1), ("posture_z_rem", 9)))),
        )
    )
    cases = {
        "recorded": retime(groups, *free, *loaded),
        "other_postures": retime(groups, *posture, *loaded),
        "slower_r": retime(groups, *free, *loaded, 200),
        "slower_theta": retime(groups, *free, *loaded, 350, 1.5),
        "both_slower": retime(groups, *posture, *loaded, 200, 1.5),
    }
    return {"source": "upper-sysid, 2026-12-17", "cut_in_s": 0.3, "datasets": data, "cases": cases}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--trace", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    result = compute(args.data, args.trace)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print({k: (v["opening_s"], v["total_s"]) for k, v in result["cases"].items()})
