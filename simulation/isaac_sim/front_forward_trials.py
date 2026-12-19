"""Try head-on first. If the grip is unreachable, turn near the target, then square up after placement."""

import argparse
import json
import multiprocessing as mp

import front_sequence_trials as t
import numpy as np
from front_drop_trials import OUT


def run(job):
    x, y = job
    results = []
    for yaw in [90, 100, 110, 115]:
        t.MODES["forward"] = yaw
        r = t.trial(("forward", x, y, True, True, 0.300), square_dock=True)
        r["yaw"] = yaw
        results.append(r)
        if r.get("passed"):
            break
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    t.setup()
    OUT.mkdir(exist_ok=True, parents=True)
    rng = np.random.default_rng(20261212)
    jobs = [(x, y) for x in t.X_GRID for y in t.OFFSETS if abs(y) <= 0.25]
    name = "forward.jsonl"
    if args.holdout:
        jobs = [(rng.uniform(2.15, 4.0), rng.uniform(-0.25, 0.25)) for _ in range(60)]
        name = "forward-random.jsonl"
    with mp.get_context("fork").Pool(10) as pool, (OUT / name).open("w") as file:
        for row in pool.imap_unordered(run, jobs):
            print(json.dumps(row), file=file, flush=True)
