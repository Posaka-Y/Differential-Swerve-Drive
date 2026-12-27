"""Pair original and learned physics runs. Report aborted trials as well as successes."""

import argparse
import json
from pathlib import Path

import numpy as np
from rolling.approach import EXIT
from rolling.driveby import IDX
from rolling.running_report import inspect

from simulation.match_strategy.geometry import LOW
from tools.localization.core import rotate


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n")


def physical(path):
    summary = inspect(path)
    run = summary["continuation"]
    frames = read(path / "intercept.json")["frames"]
    q = np.array([row["pose"] for row in frames])
    t = np.array([row["t"] for row in frames])
    if not np.allclose(t, np.arange(len(t)) * 0.01, atol=1.0e-8, rtol=0.0):
        raise ValueError("non-contiguous physics samples")
    if not run["rgb"] or not run["same_stage"] or "wheel_model" not in run:
        raise ValueError("need the camera, the same free ball and the current-driven chassis")
    hull = np.array(LOW)
    rear = q[:, 0] + np.min(hull[:, 0] * np.cos(q[:, 2, None]) - hull[:, 1] * np.sin(q[:, 2, None]), axis=1)
    delta = (rear - 1.962) * 1000
    held = np.flatnonzero([row["held"] for row in frames])
    diff = np.zeros(len(t))
    if len(held):
        local = np.stack([rotate(np.asarray(f["tip"][:2]) - p[:2], -p[2]) for f, p in zip(frames, q)])
        i0 = held[0]
        diff[i0:] = np.linalg.norm(local[i0:] - local[i0], axis=1) * 1000
        window = t <= run.get("raised_s", run["end_s"])
        run["peak_lift_mm"] = float(diff[window].max())
        if run["success"] and run["peak_lift_mm"] > 5.00001:
            raise ValueError("held position drift")
    if run["success"]:
        first = run["handoff_s"] + t[np.flatnonzero(delta >= 0.0)[0]]
        if abs(first - run["rear_crossing_s"]) > 1.0e-7:
            raise ValueError("gate disagreement")
    for i, sample in enumerate(frames):
        sample["rear"] = round(float(delta[i]), 2)
        sample["grip"] = round(float(diff[i]), 3)
    return run, frames


def check_prefix(old, current, variant):
    j = next(
        (
            i
            for i, (a, b) in enumerate(zip(old, current))
            if a["pose"] != b["pose"] or a["balls"] != b["balls"]
        ),
        None,
    )
    # Wheel control looks 40 ms ahead. The two plans match through the end
    # of the arc; the motor commands may therefore diverge 40 ms earlier.
    if j is not None and j * 0.01 < (EXIT - 0.04 if variant in ("return", "fixed") else 4.5) - 1.0e-8:
        raise ValueError(f"premature divergence at sample {j}")
    return None if j is None else j * 0.01


def stage_paths(work, reference, team):
    tag = f"wheels-rgb-{team}-plane"
    return {
        "baseline": reference / tag,
        "return": work / ("return-" + tag),
        "fixed": work / "fixed" / ("return-" + tag),
        "arm": work / ("arm-" + tag),
        "both": work / ("both-" + tag),
    }


def movie(work, reference):
    paths = stage_paths(work, reference, "red")
    runs = []
    for variant in ("baseline", "return"):
        result, frames = physical(paths[variant])
        if not result["success"]:
            raise ValueError("a successful complete pair is required")
        runs.append(
            {
                "label": variant,
                "crossing": result["rear_crossing_s"],
                "frames": frames,
                "handoff": result["handoff_s"],
            }
        )
    check_prefix(runs[0]["frames"], runs[1]["frames"], "return")
    write(work / "paired.json", runs)


def repeat_check(work, reference):
    """Same-seed aborted arm trial and a new paired sensor seed on red."""
    target = "wheels-rgb-red-plane"
    repeat = work / "repeat"
    original, frames = physical(stage_paths(work, reference, "red")["arm"])
    replay, again = physical(repeat / ("arm-" + target))
    before, base = physical(repeat / target)
    after, fixed = physical(repeat / ("return-" + target))
    if (
        original["options"] != replay["options"]
        or before["options"] != after["options"]
        or original["options"]["seed"] == after["options"]["seed"]
    ):
        raise ValueError("expected matched observations and an independent additional seed")
    return {
        "arm": replay,
        "same_samples": len(frames) == len(again)
        and all(a["pose"] == b["pose"] and a["balls"] == b["balls"] for a, b in zip(frames, again)),
        "frames": len(again),
        "baseline": before,
        "fixed": after,
        "first_change_s": check_prefix(base, fixed, "fixed"),
    }


def review(work, reference, out, *, repeat=False):
    out.mkdir(parents=True, exist_ok=True)
    results = {
        "tests": read(work / "holdout/stats.json"),
        "paths": read(work / "turn43/paths.json"),
        "wheels": {},
        "training": {},
    }
    view = {"hull": np.round(LOW, 5).tolist(), "teams": {}}
    policies = {
        "baseline": (None, None),
        "return": (None, "departure.json"),
        "fixed": (None, "fixed.json"),
        "arm": ("selected.json", None),
        "both": ("selected.json", "departure.json"),
    }
    for team in ("red", "blue"):
        stats, plots = {}, {}
        for variant, path in stage_paths(work, reference, team).items():
            score, frames = physical(path)
            if (score.get("arm_policy"), score.get("return_policy")) != policies[variant]:
                raise ValueError(f"incorrect policy pairing for {path}")
            if variant == "baseline":
                baseline = frames
            else:
                if score["options"] != stats["baseline"]["options"]:
                    raise ValueError(f"sensor settings do not match for {path}")
                score["first_change_s"] = check_prefix(baseline, frames, variant)
            stats[variant] = score
            rows = []
            # Begin at acquisition. 100 Hz through pickup and entry.
            for f in frames[450:]:
                rows.append(
                    [
                        *np.round(f["pose"][:3], 5),
                        *np.round(f["balls"][IDX], 5),
                        *np.round(f["tip"][:2], 5),
                        f["rear"],
                        f["grip"],
                    ]
                )
            plots[variant] = {
                "events": score["events"],
                "t0": score["handoff_s"],
                "crossing": score.get("rear_crossing_s"),
                "reason": score["reason"],
                "rows": rows,
            }
        view["teams"][team] = plots
        results["wheels"][team] = stats
    for name in ("seed31", "seed47", "seed73", "turn43"):
        rows = [json.loads(line) for line in (work / name / "history.jsonl").read_text().splitlines()]
        results["training"][name] = rows
    if repeat:
        results["red_recheck"] = repeat_check(work, reference)
    write(out / "results.json", results)
    view["comparisons"] = {
        variant: {k: row[k] for k in ("base", "held", "gained", "lost", "n")}
        for variant, row in results["tests"]["all"].items()
    }
    content = json.dumps(view, separators=(",", ":"), allow_nan=False)
    template = Path(__file__).with_name("review.html").read_text()
    (out / "index.html").write_text(template.replace("__RUNS__", content))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--repeat", action="store_true", help="include additional red physical rollouts")
    args = parser.parse_args()
    if args.out:
        review(args.work, args.reference, args.out, repeat=args.repeat)
    else:
        movie(args.work, args.reference)
