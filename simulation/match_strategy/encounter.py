"""Paired sensitivity to the opposing lift, release and exit assumptions.

These are referee observations, not output of the installed sensors.
The legacy benchmark is intentionally retained as an exit-only control.
"""

from __future__ import annotations

import argparse
import itertools
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

from .calibrated import MORE_RIVALS, entry
from .calibrated import RIVALS as RECORDED
from .counter import QUICK
from .experiment import RIVALS as ALTERNATE
from .experiment import compare, play_case, rank, summary, write
from .planner import EXTRAS, OPPONENTS, Policy

CUES = ("exit", "withdraw", "release", "ground")
PROFILES = (
    ("fast", OPPONENTS, ALTERNATE, 4220000, 5300000),
    ("recorded", RECORDED, MORE_RIVALS, 4320000, 5400000),
)


def opponents(family):
    """Balance both outside staging choices within every clearance policy."""
    return tuple(
        replace(p, name=f"{p.name}_{cue}_{stage}", retake_when=cue, stage_wait=stage)
        for p, cue, stage in itertools.product(family, CUES, (0, 16))
    )


def proposals(profile):
    for bank, priority, load, stage, cue in itertools.product(
        range(1, 5), ("endgame", "watch", "swing"), ("clock", "bare", "last"), (0, 16), CUES
    ):
        for near in (True, False) if bank == 4 else (False,):
            yield Policy(
                f"{bank}_{priority}_{load}_{stage}_{cue}_{int(near)}",
                bank,
                priority,
                load,
                True,
                2,
                extra=2,
                near=near,
                supplies=QUICK if near else EXTRAS,
                stage_wait=stage,
                retake_when=cue,
                recorded="recorded" if profile == "recorded" else "",
            )


def run_batch(job):
    policy, seed, n, rivals = job
    return [play_case(policy, seed, j, rivals) for j in range(n)]


def metrics(rows):
    d = summary(rows)
    return {
        k: d[k] for k in ("n", "wins", "losses", "judge", "margin", "utility", "possession", "stopped")
    } | {k: d["events"].get(k, 0) for k in ("early_approach", "early_lift", "forced_exit", "full_lost")}


def compare_loads(pool, ours, rivals, seed, n):
    clock, bare = pool.map(
        run_batch, [(replace(ours, load=load), seed, n, rivals) for load in ("clock", "bare")]
    )
    return {"clock": metrics(clock), "bare": metrics(bare), "clock_minus_bare": compare(bare, clock)}


def profile_sweep(pool, base, profile, family, alternate, old_seed, start, folder):
    mix = opponents(family)
    # One balanced full block, then a disjoint confirmation block per finalist.
    n = 2 * len(mix) * 3
    training = sorted(pool.map(entry, [(p, start, n, mix) for p in proposals(profile)]), key=rank)
    write(folder / f"{profile}-screen.json", training)
    candidates = [Policy(**v["policy"]) for v in training[:12]]
    valid = sorted(pool.map(entry, [(p, start + 10000, n * 3, mix) for p in candidates]), key=rank)
    best = Policy(**valid[0]["policy"])
    write(folder / f"{profile}-frozen.json", asdict(best))
    print(profile, "frozen", best.name, "of", len(training), flush=True)
    cases = {}
    # Replay the old evaluation under the same seeds. Change the entry cue,
    # without silently changing the eight opponents' pickup or staging choices.
    for label, own, other in (
        ("exit_both", "exit", "exit"),
        ("rival_only", "exit", "ground"),
        ("ground_both", "ground", "ground"),
        ("release_both", "release", "release"),
        ("withdraw_both", "withdraw", "withdraw"),
    ):
        ps = tuple(replace(p, retake_when=other) for p in family)
        cases[label] = compare_loads(pool, replace(base, retake_when=own), ps, old_seed, 1000)
        print(
            profile,
            label,
            [
                (k, cases[label][k]["wins"], cases[label][k]["losses"], cases[label][k]["judge"])
                for k in ("clock", "bare")
            ],
            flush=True,
        )
    # An isolated change of timing on one side. This is an extra delay
    # per attempted retake. The base/arm are not physically turned in this study.
    variants = {
        "winner": best,
        "previous": base,
        **{cue: replace(base, retake_when=cue) for cue in CUES if cue != "exit"},
        "no_retake": replace(base, retake=False, stage_wait=0),
        **{
            f"withdraw_plus_{t}": replace(base, retake_when="withdraw", confirmation_s=t)
            for t in (0.5, 2.0, 4.14)
        },
    }
    data = {}
    for label, rivals, seed in (
        ("fresh", mix, start + 20000),
        ("other", opponents(alternate), start + 30000),
    ):
        runs = dict(zip(variants, pool.map(run_batch, [(p, seed, 1000, rivals) for p in variants.values()])))
        outcome = {
            k: {"metrics": metrics(rows), "vs_previous": compare(runs["previous"], rows)}
            for k, rows in runs.items()
        }
        data[label] = {
            "seed": seed,
            "outcomes": outcome,
            "clock_vs_bare": compare_loads(pool, best, rivals, seed, 1000),
        }
        print(profile, label, [(k, v["metrics"]["wins"]) for k, v in outcome.items()], flush=True)
    # Direct meetings against the former winner's bare-only twin. Compare
    # clock vs bare policies with symmetric cues and matched role/side seeds.
    matches = {}
    for cue in CUES:
        q = replace(base, retake_when=cue)
        rivals = (replace(q, load="bare"),)
        matches[cue] = metrics(run_batch((replace(q, load="clock"), start + 40000, 2000, rivals)))
    return {
        "training_seed": start,
        "n": n,
        "candidates": len(training),
        "validation_seed": start + 10000,
        "validation_n": n * 3,
        "winner": asdict(best),
        "original": asdict(base),
        "old_seed": old_seed,
        "matched": cases,
        "variants": {k: asdict(v) for k, v in variants.items()},
        "direct_seed": start + 40000,
        "clock_v_bare": matches,
        **data,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--study", type=Path, required=True, help="output of counter.py")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    if not 1 <= args.workers <= 12:
        ap.error("worker count")
    args.out.mkdir(parents=True, exist_ok=False)
    frozen = json.loads((args.study / "summary.json").read_text())
    result = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for config in PROFILES:
            name = config[0]
            result[name] = profile_sweep(pool, Policy(**frozen[name]["winner"]), *config, args.out)
            write(args.out / "summary.json", result)


if __name__ == "__main__":
    main()
