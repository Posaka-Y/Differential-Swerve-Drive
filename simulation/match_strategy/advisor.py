"""Generate the read-only trench advisor's timing table from match drills.

The policy is given one lift credit, an empty suction cup and an unoccupied
trench. A prediction ends at a successful release in the target head; misses,
timeouts and stops count against the denominator. No robot interface.
"""

from __future__ import annotations

import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .displaced import home, look_time, plus, route
from .experiment import CONDITIONS
from .gate import drill
from .geometry import LANES
from .offset_study import DX, DY
from .planner import LAST_DROP, Policy

POLICY = Policy("advisor", bank=4, priority="watch", load="bare", turn=True, retries=2, recorded="recorded")
STARTS = (LAST_DROP, *(tuple(l["stage"]) for l in LANES))
CALIBRATION = 6710000
VALIDATION = 6810000
REPEATS = 1000


def additional_time():
    origin = home(LANES[0])
    baseline = route(0, origin).time
    candidates = [route(0, plus(origin, (x / 1000, y / 1000))) for x in DX for y in DY]
    worst = max(p.time - baseline for p in candidates if p.allowed())
    return math.ceil(look_time(LANES[0]) + worst)


def batch(job):
    start, target, retake, n = job
    packs = []
    lifts = []
    for seed in (CALIBRATION, VALIDATION):
        durations = []
        airborne = []
        for j in range(n):
            side = j % 2
            field_lane = 3 - target if side else target
            raised, t, _ = drill(
                POLICY,
                retake,
                side,
                seed + j,
                CONDITIONS[(j // 2) % len(CONDITIONS)],
                index=field_lane,
                start=STARTS[start],
                held=False,
                raised=True,
            )
            if raised is not None:
                airborne.append(raised)
            if t is not None:
                durations.append(t)
        packs.append(sorted(durations))
        lifts.append(sorted(airborne))
    train, independent = packs
    threshold = math.ceil(n * 0.80)
    if len(train) < threshold:
        raise ValueError(f"cannot quote a budget for {job}")
    budget = math.ceil(train[threshold - 1])
    lift = math.ceil(lifts[0][threshold - 1])
    early_lift = math.ceil(lifts[0][math.ceil(n * 0.20) - 1])
    return {
        "start": start,
        "target": target + 1,
        "retake": retake,
        "seconds": budget,
        "raised_s": lift,
        "validation_raised_within": sum(t <= lift for t in lifts[1]),
        "early_lift_s": early_lift,
        "validation_early_within": sum(t <= early_lift for t in lifts[1]),
        "n": n,
        "training_completions": len(train),
        "validation_completions": len(independent),
        "validation_within": sum(t <= budget for t in independent),
    }


def study(workers):
    jobs = [(s, t, r, REPEATS) for r in (False, True) for s in range(5) for t in range(4)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(batch, jobs))
    table = [[[0] * 4 for _ in STARTS] for _ in range(2)]
    late = [[0] * 4 for _ in STARTS]
    optimistic = [[0] * 4 for _ in STARTS]
    for row in rows:
        table[int(row["retake"])][row["start"]][row["target"] - 1] = row["seconds"]
        if row["retake"]:
            late[row["start"]][row["target"] - 1] = row["raised_s"]
            optimistic[row["start"]][row["target"] - 1] = row["early_lift_s"]
    return {
        "profile": POLICY.recorded,
        "seed": CALIBRATION,
        "validation_seed": VALIDATION,
        "unit": "s",
        "rows": rows,
        "budget": table,
        "retake_lift": late,
        "early_lift": optimistic,
        "shift": additional_time(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 13))
    args = parser.parse_args()
    data = study(args.workers)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    print(data["budget"], data["shift"])
    print("validation", sum(r["validation_within"] for r in data["rows"]), "/", len(data["rows"]) * REPEATS)


if __name__ == "__main__":
    main()
