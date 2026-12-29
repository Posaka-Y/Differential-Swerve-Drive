"""Offline AB/BA comparison of recorded closed figure eights. Never starts a drive."""

import argparse
import hashlib
import json
import statistics
from pathlib import Path

import numpy as np

from tools.linux.path_planner import LineSegment, plan_from_dict
from tools.localization.outer_trial_score import field_score

SOURCE = Path(__file__).resolve().parents[2] / "output/sim-review/outer-frame-20261213"
ORDER = ("A1", "B1", "B2", "A2", "A3", "B3")


def plan(speed, arm):
    if speed not in (1.7, 2.0) or arm not in ("A", "B"):
        raise ValueError("expected the 1.7 or 2.0 m/s A/B experiment")
    spec = json.loads((SOURCE / f"plans/cross{round(10 * speed)}.json").read_text())
    if spec["trajectory"]["follower"]["kp_xy"] != 2.0:
        raise ValueError("unexpected reference")
    if arm == "B":
        spec["trajectory"]["follower"]["kp_xy"] = 3.0
    return spec


def first_exit(spec, events):
    """Match the simulation's scheduled tangent projection on the final 350 mm of straight 1."""
    trajectory = plan_from_dict(spec["trajectory"])
    segment = next(s for s in trajectory.path.segments if isinstance(s, LineSegment) and s.s1 - s.s0 > 0.5)
    values = []
    ended = False
    for event in events:
        if event.get("event") != "trajectory_fb":
            continue
        r = trajectory.sample(event["phase_s"])
        if r.s_m >= segment.s1:
            ended = True
        if segment.s1 - 0.35 <= r.s_m <= segment.s1:
            values.append(1000 * ((event["local_x_m"] - r.x_m) * r.tx + (event["local_y_m"] - r.y_m) * r.ty))
    return max(values) if ended and len(values) >= 2 else None


def record(folder, speed, arm):
    actual = json.loads((folder / "plan.json").read_text())
    if actual != plan(speed, arm):
        raise ValueError(f"unexpected plan for {arm}, cannot compare different settings or paths")
    with (folder / "manual.jsonl").open() as stream:
        events = [json.loads(row) for row in stream if '"event"' in row]
    if sum(e["event"] == "manual_power_requested" for e in events) != 1:
        raise ValueError("expected one operator start per run")
    profile = sum(e["event"] == "float_profile_done" for e in events)
    reason = [e["reason"] for e in events if e["event"] == "manual_end"]
    result = {"profile_done": False, "exit_lead_mm": first_exit(actual, events)}
    if profile != 1 or reason != ["float profile completed"]:
        result.update(status="interrupted", meets_all=False)
        return result
    try:
        data = field_score(folder, SOURCE / "map.json")
    except (ValueError, OSError, KeyError, StopIteration):
        # Do not discard a failed or unobservable run to improve the median.
        return result | {"status": "unscored", "meets_all": False}
    if not data["completed"] or len(data.get("crossings", [])) != 2:
        return result | {"status": "unscored", "meets_all": False}
    peaks = [r["window_100ms"]["peak_mps"] for r in data["crossings"]]
    closure = data["closure"]
    result.update(
        profile_done=True,
        status=data["terminal"],
        f405_peaks_mps=peaks,
        f405_max_error_mm=data["pos_peak_mm"],
        lidar_end_mm=closure["norm_mm"],
        lidar_end_deg=closure["map_mm_deg"][2],
        within_return=closure["within_30mm_2deg"],
        meets_all=bool(data["terminal"] == "settled" and min(peaks) >= speed and closure["within_30mm_2deg"]),
    )
    return result


def compare(records):
    """Keep outcomes separate; this retrospective never authorizes deployment."""
    if set(records) != set(ORDER):
        raise ValueError("expected three paired repeats")
    result = {"runs": records, "decision": "incomplete", "pairs": []}
    for i in range(1, 4):
        a, b = records[f"A{i}"], records[f"B{i}"]
        delta = {}
        for field in ("exit_lead_mm", "f405_max_error_mm", "lidar_end_mm"):
            if all(x.get(field) is not None for x in (a, b)):
                delta[field] = b[field] - a[field]
        result["pairs"].append(delta)
    if not all(
        r.get("profile_done") and r.get("exit_lead_mm") is not None and r["status"] in ("settled", "timeout")
        for r in records.values()
    ):
        return result
    medians = {k: statistics.median(pair[k] for pair in result["pairs"]) for k in result["pairs"][0]}
    result["median_B_minus_A"] = medians
    # The simulator predicted less advance and more settled finishes. Record both
    # hypotheses even if independently measured closure prevents acceptance.
    settled = {k: sum(records[f"{k}{i}"]["status"] == "settled" for i in range(1, 4)) for k in ("A", "B")}
    result["prediction_check"] = {
        "three_pairs": True,
        "less_advance": medians["exit_lead_mm"] < 0,
        "lower_peak_error": medians["f405_max_error_mm"] < 0,
        "settled_per_arm": settled,
        "more_settled": settled["B"] > settled["A"],
        "lidar_closure_no_worse": medians["lidar_end_mm"] <= 0,
    }
    result["decision"] = "review_only"
    if (
        all(records[f"B{i}"]["meets_all"] for i in range(1, 4))
        and medians["exit_lead_mm"] < 0
        and medians["f405_max_error_mm"] < 0
        and medians["lidar_end_mm"] <= 0
    ):
        result["decision"] = "consistent_in_this_set"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("speed", type=float, choices=[1.7, 2.0])
    parser.add_argument("folders", nargs=len(ORDER), type=Path, help="directories in A1 B1 B2 A2 A3 B3 order")
    args = parser.parse_args()
    ids = set()
    for p in args.folders:
        with (p / "manual.jsonl").open("rb") as stream:
            ids.add(hashlib.file_digest(stream, "sha256").digest())
    if len(ids) != len(ORDER):
        parser.error("one recording cannot be counted as two runs")
    records = {tag: record(path, args.speed, tag[0]) for tag, path in zip(ORDER, args.folders, strict=True)}
    print(
        json.dumps(
            compare(records),
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
            default=lambda v: v.item() if isinstance(v, np.generic) else v.tolist(),
        )
    )


if __name__ == "__main__":
    main()
