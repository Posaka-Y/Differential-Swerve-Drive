"""Freeze tactics at the 12/17 speed sensitivity before testing new paired seeds."""

from __future__ import annotations

import argparse
import itertools
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

from .experiment import (
    compare,
    group,
    investigate,
    play_case,
    rank,
    solo,
    summary,
    write,
)
from .planner import BASE, OPPONENTS, PROFILES, Policy

TRAIN, VALID, TEST, MORE, FASTER, STRESS = 3510000, 3610000, 3710000, 3810000, 3910000, 4010000
CASES = (
    (1, "close", "bare", 0),
    (2, "swing", "clock", 1),
    (3, "swing", "bare", 3),
    (4, "fixed", "all", 0),
    (3, "endgame", "clock", 2),
    (4, "endgame", "bare", 2),
    (4, "swing", "opportunistic", 2),
    (2, "fixed", "all", 1),
)
RIVALS = tuple(
    Policy(f"{n}_{style}_{load}", n, style, load, True, 1 + (j % 2), extra=bank, recorded="recorded")
    for j, (n, style, load, bank) in enumerate(CASES)
)
MORE_RIVALS = tuple(
    replace(
        p,
        name="alt_" + str(i),
        bank=5 - p.bank,
        priority=style,
        first=i % 4 + 1,
        wait=8 if i % 3 == 0 else 0,
        extra=4 - p.extra,
        refill=i % 2,
    )
    for i, (p, style) in enumerate(
        zip(RIVALS, ("endgame", "watch", "fixed", "close", "swing", "close", "swing", "endgame"))
    )
)


def grid():
    for n, style, load, bank in itertools.product(
        range(1, 5),
        ("close", "swing", "endgame", "fixed"),
        ("bare", "all", "clock", "last", "opportunistic", "decide"),
        (0, 2, 4),
    ):
        yield Policy(f"{n}_{style}_{load}_e{bank}", n, style, load, True, 2, extra=bank, recorded="recorded")


def entry(job):
    policy, base, n, opponents = job
    rows = [play_case(policy, base, i, opponents) for i in range(n)]
    return {"policy": asdict(policy), "metrics": summary(rows)}


def tournament(job):
    p, base, opponents = job
    return p.name, [play_case(p, base, i, opponents) for i in range(1000)]


def study(pool, policies, base, rivals):
    raw = dict(pool.map(tournament, [(p, base, rivals) for p in policies]))
    chosen = raw["selected"]
    return {
        "n": len(chosen),
        "first_seed": base,
        "results": {
            k: {"metrics": summary(rows), "shift_to_selected": compare(rows, chosen)}
            for k, rows in raw.items()
        },
        "sides": group(chosen, "side"),
        "rivals": group(chosen, "opponent"),
        "noise": group(chosen, "level"),
        "diagnosis": investigate(chosen),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    if not 1 <= args.workers <= 12:
        ap.error("Invalid worker count")
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        screen = sorted(pool.map(entry, [(p, TRAIN, 96, RIVALS) for p in grid()]), key=rank)
        write(out / "screen.json", screen)
        top = {}
        for d in screen:
            p = Policy(**d["policy"])
            top.setdefault((p.bank, p.priority, p.load), p)
            if len(top) == 6:
                break
        print("First stage", [p.name for p in top.values()], flush=True)
        stage2 = [
            replace(p, name=f"{p.name}_r{n}_w{w}_s{t}", retries=n, wait=w, reserve=t)
            for p in top.values()
            for n, w, t in itertools.product((1, 2), (0, 8, 16), (0, 26))
        ]
        valid = sorted(pool.map(entry, [(p, VALID, 240, RIVALS) for p in stage2]), key=rank)
        write(out / "validation.json", valid)
        best = Policy(**valid[0]["policy"])
        write(out / "frozen.json", asdict(best))
        print("Frozen", best, flush=True)
        policies = [
            replace(best, name="selected"),
            replace(BASE, name="fixed", recorded="recorded", turn=True),
            replace(best, name="no_retake", retake=False),
            replace(best, name="no_reload", extra=0),
            replace(best, name="static", priority="fixed"),
            replace(best, name="no_recovery", recover=False, retries=0),
            replace(best, name="without_d", load="bare"),
            replace(best, name="always_d", load="all"),
            Policy("speed_choice", 4, "endgame", "clock", True, 2, extra=2, recorded="recorded"),
            *(
                Policy(f"bank{b}", b, "endgame", "clock", True, 2, extra=2, recorded="recorded")
                for b in (1, 2, 3)
            ),
            replace(best, name="wait_more", rim_delay=best.rim_delay + 2.0),
        ]
        report = {
            "splits": [TRAIN, VALID, TEST, MORE, FASTER, STRESS],
            "winner": asdict(best),
            "opponents": list(map(asdict, RIVALS)),
            "other_opponents": list(map(asdict, MORE_RIVALS)),
            "training_count": len(screen),
            "refinement_count": len(valid),
            "policies": list(map(asdict, policies)),
            "nominal": {p.name: solo(p) for p in policies},
        }
        for key, base, rivals in (
            ("paired", TEST, RIVALS),
            ("other", MORE, MORE_RIVALS),
            ("fast_rival", FASTER, OPPONENTS),
        ):
            report[key] = study(pool, policies, base, rivals)
            print(
                key,
                [(k, d["metrics"]["wins"], d["metrics"]["judge"]) for k, d in report[key]["results"].items()],
                flush=True,
            )
        stress = study(
            pool,
            [replace(best, name=("selected" if k == "recorded" else k), recorded=k) for k in PROFILES],
            STRESS,
            RIVALS,
        )
        report["stress"] = stress["results"]
        write(out / "summary.json", report)


if __name__ == "__main__":
    main()
