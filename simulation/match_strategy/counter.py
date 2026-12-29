"""Challenge the fast and recorded-time policies with short pickups and outside waits.

Select on one split, then report unseen fixtures for the same assumption,
faster/slower rivals, and a mirror-policy opponent. Uses no recorded match odds.
"""

from __future__ import annotations

import argparse
import itertools
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

from .calibrated import RIVALS, study
from .depth import independent
from .experiment import OPPONENTS, rank, solo, write
from .planner import BASE, Policy

QUICK = (12, 13, 8, 14, 15)
DIRECT = replace(BASE, name="direct", turn=True, near=True, order=(3, 1, 2, 4), supplies=QUICK)


def choices(current):
    for near, seconds, load in itertools.product((False, True), (0, 4, 8, 12, 16), ("clock", "bare", "all")):
        yield replace(
            current,
            name=f"{'short' if near else 'long'}_{seconds}_{load}",
            near=near,
            supplies=QUICK if near else current.supplies,
            stage_wait=seconds,
            load=load,
        )


def sweep(pool, out, base, current, opponents, alt):
    screen = sorted(
        pool.map(run_sample_rivals, [(p, base, 480, opponents) for p in choices(current)]), key=rank
    )
    best = Policy(**screen[0]["policy"])
    write(out / f"frozen-{base}.json", asdict(best))
    print("freeze", base, best.name, flush=True)
    near = replace(current, name="endplants", near=True, supplies=QUICK)
    variants = [
        replace(best, name="selected"),
        replace(current, name="original"),
        near,
        replace(DIRECT, recorded=current.recorded),
        replace(best, name="no_stage", stage_wait=0),
        replace(best, name="no_retake", retake=False, stage_wait=0),
        replace(best, name="no_reload", extra=0),
        replace(best, name="no_recovery", recover=False, retries=0),
        replace(best, name="fixed_order", priority="fixed"),
        replace(best, name="no_d", load="bare"),
        replace(best, name="always_d", load="all"),
    ]
    result = {
        "train_seed": base,
        "winner": asdict(best),
        "screen": [{"name": r["policy"]["name"], "utility": r["metrics"]["utility"]} for r in screen],
        "policies": list(map(asdict, variants)),
        "clean": {p.name: solo(p) for p in variants},
    }
    for key, offset, rivals, group in (
        ("paired", 10000, opponents, variants),
        ("other", 20000, alt, variants),
        ("mirror", 30000, (best,), variants[:4]),
    ):
        result[key] = study(pool, group, base + offset, rivals)
        print(
            key,
            [(k, x["metrics"]["wins"], x["metrics"]["judge"]) for k, x in result[key]["results"].items()],
            flush=True,
        )
    return result


def run_sample_rivals(job):
    from .calibrated import entry

    return entry(job)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--rates", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    if not 1 <= args.workers <= 12:
        ap.error("Invalid worker count")
    args.out.mkdir(parents=True)
    fast = Policy(**json.loads((args.run / "frozen.json").read_text()))
    logged = Policy(**json.loads((args.rates / "frozen.json").read_text()))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = {
            "fast": sweep(pool, args.out, 4210000, fast, OPPONENTS, RIVALS),
            "recorded": sweep(pool, args.out, 4310000, logged, RIVALS, OPPONENTS),
        }
        nominal = replace(DIRECT, name="long", near=False)
        proposals = [
            nominal,
            DIRECT,
            replace(DIRECT, name="plus2", rim_delay=2.4),
            replace(DIRECT, name="plus4", rim_delay=4.4),
            replace(DIRECT, name="logs", recorded="recorded"),
            replace(fast, name="adaptive", near=True, supplies=QUICK),
        ]
        results["unopposed"] = list(pool.map(independent, [(p, 1000, 4410000) for p in proposals]))
        results["timing"] = [
            {"extra_s": v, **solo(replace(DIRECT, rim_delay=DIRECT.rim_delay + v))}
            for v in (0, 2, 4, 5, 5.9, 6)
        ]
        write(args.out / "summary.json", results)
        print(results["unopposed"], flush=True)


if __name__ == "__main__":
    main()
