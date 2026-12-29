"""Additional timing, strategy-order and opponent sensitivity checks.

Runs on fixed policies after training. No selection on the two final test splits.
"""

from __future__ import annotations

import argparse
import itertools
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from statistics import median

from .engine import CLEAN, Match
from .experiment import CONDITIONS, play_case, solo, summary, write
from .planner import BASE, EXTRAS, Policy

CAP_RIVALS = tuple(
    Policy(f"cap_{n}_{name}", n, "swing", name, True, 1, cap35=True)
    for name in ("all", "bare")
    for n in range(1, 5)
)


def clean_search():
    """Enumerate all distinct 4-lane × 5P4-supply × two dock choices."""
    results = []
    for order, balls, turn in itertools.product(
        itertools.permutations((1, 2, 3, 4)), itertools.permutations(EXTRAS), (True, False)
    ):
        p = replace(BASE, turn=turn, order=order, supplies=balls)
        r = Match(p, None, 0, 0, CLEAN).play()
        results.append(
            {"order": order, "balls": balls, "turn": turn, "seconds": r["time"], "possession": r["early"]}
        )
    return sorted(results, key=lambda v: (round(v["seconds"], 6), v["order"], v["balls"], v["turn"]))


def limited_trial(job):
    p, start, n = job
    rows = [play_case(p, start, k, CAP_RIVALS) for k in range(n)]
    return {"policy": asdict(p), "result": summary(rows), "clear": solo(p)}


def head_to_head(job):
    p, opp, n, start = job
    rows = [play_case(p, start, k, (opp,)) for k in range(n)]
    return p.name, opp.name, summary(rows)


def independent(job):
    p, n, start = job
    finish = []
    all_scores = []
    tag = []
    for k in range(n):
        side = k % 2
        res = Match(p, None, start + k, side, CONDITIONS[(k // 2) % 3]).play()
        if res["early"]:
            finish.append(res["time"])
        m = res["players"][side]
        all_scores.append(m["points"])
        tag.append(m["finish"])
    return {
        "name": p.name,
        "n": n,
        "complete": len(finish),
        "median_s": round(median(finish), 2) if finish else None,
        "mean_points": sum(all_scores) / n,
        "timeout": sum(s.startswith("deadline") for s in tag),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    best = Policy(**json.loads((args.run / "frozen.json").read_text()))
    champion = replace(best, name="chosen")
    goal = Policy("bid", turn=True, order=(3, 1, 2, 4), supplies=(12, 13, 8, 14, 15))
    cap = [
        Policy(f"{n}_{load}", n, "endgame", load, True, 2, cap35=True)
        for n, load in itertools.product(range(1, 5), ("bare", "all", "clock"))
    ]
    group = [
        champion,
        goal,
        replace(champion, name="no_bonus", load="bare"),
        replace(champion, name="no_retake", retake=False),
        replace(champion, name="no_extra", extra=0),
        replace(champion, name="extra4", extra=4),
        replace(champion, name="earliest", bank=1),
        replace(champion, name="slow_grip", rim_delay=4.4),
    ]
    runs = clean_search()
    write(args.run / "orders.json", runs)
    print("Order trials:", len(runs), "best", runs[0], flush=True)
    cases = [dict(regime="sequential", **solo(replace(goal, blend=False)))]
    cases.extend(
        dict(regime=f"extra_{t}s", **solo(replace(goal, rim_delay=goal.rim_delay + t)))
        for t in (0, 1, 2, 2.4, 2.5, 3, 4)
    )
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        limited = list(pool.map(limited_trial, [(p, 3110000, 480) for p in cap]))
        finalists = sorted(
            limited, key=lambda d: (-d["result"]["utility"], -d["result"]["margin"], d["policy"]["name"])
        )
        cap_frozen = Policy(**finalists[0]["policy"])
        holdout = list(pool.map(limited_trial, [(p, 3210000, 1000) for p in cap]))
        print("35 mm/s (frozen before holdout):", cap_frozen.name, flush=True)
        # Independent role-randomized matches against each template, including
        # identical algorithms. The other corner is not inferred by subtraction.
        matrix = list(pool.map(head_to_head, [(a, b, 192, 3310000) for a in group for b in group]))
        solo_trials = list(
            pool.map(
                independent,
                [
                    (p, 1000, 3410000)
                    for p in (
                        goal,
                        champion,
                        replace(goal, name="slow", slow=True),
                        replace(goal, name="serial", blend=False),
                        replace(goal, name="rim_plus2", rim_delay=2.4),
                    )
                ],
            )
        )
    result = {
        "n": len(runs),
        "success": sum(r["possession"] for r in runs),
        "fastest": runs[0],
        "replayed": next(
            r
            for r in runs
            if r["order"] == goal.order and r["balls"] == goal.supplies and r["turn"] == goal.turn
        ),
        "tied_fastest": sum(round(r["seconds"], 6) == round(runs[0]["seconds"], 6) for r in runs),
        "slowest": runs[-1],
        "best_fixed_first": [next(r for r in runs if r["order"][0] == n) for n in range(1, 5)],
        "best_straight": next(r for r in runs if not r["turn"]),
        "extra_wait": cases,
        "cap_training": limited,
        "cap_pick": cap_frozen.name,
        "cap_holdout": holdout,
        "matrix": matrix,
        "policies": [asdict(p) for p in group],
        "solo_trials": solo_trials,
    }
    write(args.run / "depth.json", result)
    print("Single robot with disturbances:", solo_trials)


if __name__ == "__main__":
    main()
