"""Frozen paired comparison. Independent noise seeds, same inputs in each pair."""

import argparse
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from .departure import load_departure
from .policy import load
from .tasks import pool, simulate

GROUPS = ("nominal", "rough", "drag", "scatter")
VARIANTS = ("baseline", "arm", "return", "both", "fixed", "replica47", "replica73")
FAULTS = (
    "no_lidar",
    "no_candidate",
    "generation",
    "stop",
    "empty",
    "occlusion",
    "ambiguous",
    "late",
    "invalid",
    "no_compensation",
)


@lru_cache(maxsize=12)
def policies(root, variant):
    if variant not in VARIANTS:
        raise ValueError(variant)
    name = {"arm": 31, "both": 31, "replica47": 47, "replica73": 73}.get(variant)
    if root is None:
        folder = Path(__file__).with_name("policies")
        actor_file, path_file, fixed_file = (
            folder / f"arm-{name}.json",
            folder / "return.json",
            folder / "fixed.json",
        )
    else:
        actor_file = root / f"seed{name}/selected.json"
        path_file, fixed_file = root / "turn43/departure.json", root / "turn43/fixed.json"
    actor = None if name is None else load(actor_file)
    departure = load_departure(path_file) if variant in ("return", "both") else None
    if variant == "fixed":
        departure = load_departure(fixed_file)
    return actor, departure


def test_case(args):
    root, label, group, seed, fault = args
    weights, departure = policies(root, label)
    row, _ = simulate(group, seed, weights, 0.0, departure=departure, fault=fault)
    return {**row, "variant": label, "fault": fault}


def paired(base, runs, *, seed=43):
    if not base or len(base) != len(runs):
        raise ValueError("incomplete pairs")
    keys = [(s["group"], s["seed"]) for s in base]
    if len(set(keys)) != len(keys) or keys != [(s["group"], s["seed"]) for s in runs]:
        raise ValueError("mismatched pairs")
    ok = np.array([r["success"] for r in runs], bool)
    old = np.array([r["success"] for r in base], bool)
    delta = ok.astype(int) - old
    plus, minus = int(np.sum(delta == 1)), int(np.sum(delta == -1))
    # Resample the differences, never the two policies separately.
    rng = np.random.default_rng(seed)
    n = len(base)
    diffs = rng.multinomial(n, [minus / n, 1 - (minus + plus) / n, plus / n], size=10000)
    interval = np.percentile((diffs[:, 2] - diffs[:, 0]) * 100.0 / n, [2.5, 97.5])
    common = [(a, b) for a, b in zip(base, runs) if a["success"] and b["success"]]
    matched = {}
    for k in (
        "peak_error_mm",
        "peak_relative_mm_s",
        "dwell_error_mm",
        "dwell_slip_mm_s",
        "contact_s",
        "raised_s",
        "end_s",
    ):
        if common:
            before, after = np.array([(a[k], b[k]) for a, b in common]).T
            matched[k] = {
                "before": float(before.mean()),
                "after": float(after.mean()),
                "p95_before": float(np.percentile(before, 95)),
                "p95_after": float(np.percentile(after, 95)),
            }
    return {
        "n": n,
        "base": int(old.sum()),
        "held": int(ok.sum()),
        "gained": plus,
        "lost": minus,
        "difference_pp": 100.0 * (plus - minus) / n,
        "interval_pp": interval.tolist(),
        "exact_p": float(binomtest(plus, plus + minus).pvalue) if plus + minus else 1.0,
        "common": len(common),
        "matched": matched,
        "bypass": sum(r["bypassed"] for r in runs),
        "reasons": dict(Counter(r["reason"] for r in runs if r["reason"])),
        "candidate_paths": sum(r["departure"] is not None for r in runs),
        "accepted_paths": sum(bool(r["departure"] and r["departure"]["accepted"]) for r in runs),
    }


def evaluate(args):
    work, record = args.work.resolve(), args.record.resolve()
    n = args.count
    if not 1 <= n <= 1000:
        raise ValueError("use 1..1000 independent seeds per group")
    out = args.dest
    out.mkdir(parents=True, exist_ok=False)
    rows = {v: [] for v in VARIANTS}
    scores = {}
    source = None if args.bundled else work
    with pool(work, record, args.jobs) as workers:
        for j, group in enumerate(GROUPS):
            cases = [(source, v, group, 950000 + 1000 * j + i, None) for i in range(n) for v in VARIANTS]
            results = list(workers.map(test_case, cases))
            (out / f"{group}.json").write_text(json.dumps(results, allow_nan=False) + "\n")
            current = {v: [r for r in results if r["variant"] == v] for v in VARIANTS}
            for v in VARIANTS:
                rows[v].extend(current[v])
                if any(
                    r["peak_error_mm"] > 5.0 or r["peak_relative_mm_s"] > 25.0
                    for r in current[v]
                    if r["success"]
                ):
                    raise ValueError("contact outside guard")
                if [r["bypassed"] for r in current[v]] != [r["bypassed"] for r in current["baseline"]]:
                    raise ValueError("policy affected initial LiDAR decision")
            scores[group] = {v: paired(current["baseline"], current[v]) for v in VARIANTS[1:]}
            print(
                group,
                "baseline",
                sum(r["success"] for r in current["baseline"]),
                {k: z["held"] for k, z in scores[group].items()},
                flush=True,
            )
        guards = list(
            workers.map(
                test_case, [(source, v, "nominal", 42, fault) for v in VARIANTS[:5] for fault in FAULTS]
            )
        )
        if any(row["success"] or (row["fault"] == "no_candidate") != row["bypassed"] for row in guards):
            raise ValueError("guard regression")
        (out / "faults.json").write_text(json.dumps(guards, allow_nan=False) + "\n")
    scores["all"] = {v: paired(rows["baseline"], rows[v]) for v in VARIANTS[1:]}
    scores["faults"] = {
        v: {r["fault"]: r["reason"] or "bypass" for r in guards if r["variant"] == v} for v in VARIANTS[:5]
    }
    (out / "stats.json").write_text(json.dumps(scores, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("record", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--count", type=int, default=256)
    p.add_argument("--bundled", action="store_true", help="use the checked-in actors without training")
    p.add_argument("--jobs", type=int, default=10)
    evaluate(p.parse_args())
