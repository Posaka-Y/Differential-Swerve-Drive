"""Score distributions for uncontested 12/17-timed practice, including failed runs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from statistics import mean, median

from .calibrated import RIVALS, study
from .engine import Match
from .experiment import CONDITIONS, solo, write
from .planner import OPPONENTS, Policy


@dataclass(frozen=True)
class Practice(Policy):
    loaded_first: int | None = None

    def choose(self, board, side, pose, remaining, blocked):
        selected = super().choose(board, side, pose, remaining, blocked)
        if selected is None or self.loaded_first is None:
            return selected
        i, load = selected
        return i, load and board.teams[side].lifts < self.loaded_first


def coverage(policy):
    bins = Counter()
    placed = Counter()
    clears = 0
    points = []
    for j in range(1000):
        s = j % 2
        match = Match(policy, None, 4710000 + j, s, CONDITIONS[(j // 2) % 3])
        final = match.play()
        me = final["players"][s]
        bins[me["points"]] += 1
        placed[me["abcd"][2] // 20] += 1
        points.append(me["points"])
        clears += final["early"]
    return {
        "name": policy.name,
        "clean": solo(policy),
        "n": len(points),
        "mean": mean(points),
        "median": median(points),
        "score_histogram": dict(sorted(bins.items())),
        "front_histogram": dict(sorted(placed.items())),
        "at_least": {
            threshold: sum(v >= threshold for v in points)
            for threshold in (60, 80, 85, 90, 95, 100, 105, 110)
        },
        "possession": clears,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--study", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    if not 1 <= args.workers <= 12:
        ap.error("Invalid worker count")
    best = json.loads((args.study / "summary.json").read_text())["recorded"]["winner"]
    # Match the 100-point video. An uncontested team need not bank a fifth
    # ball. The additional banks remain part of the adversarial evaluation.
    p = {**best, "extra": 0, "stage_wait": 0}
    variants = [Practice(**{**p, "name": "clock"})] + [
        Practice(**{**p, "name": f"first_{i}", "load": "all"}, loaded_first=i) for i in range(5)
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(coverage, variants))
        # The practice comparison prompted this separate match test. Restore
        # the selected banking and outside-wait logic and change only the load.
        adversarial = [Practice(**{**best, "name": "selected"})] + [
            Practice(**{**best, "name": f"first_{i}", "load": "all"}, loaded_first=i) for i in range(5)
        ]
        challenges = {
            key: study(pool, adversarial, base, rivals)
            for key, base, rivals in (
                ("matched", 4810000, RIVALS),
                ("fast", 4910000, OPPONENTS),
                ("mirror", 5010000, (Policy(**best),)),
            )
        }
        for name, c in challenges.items():
            print(
                name,
                [
                    (k, d["metrics"]["wins"], d["metrics"]["losses"], d["metrics"]["judge"])
                    for k, d in c["results"].items()
                ],
            )
    write(args.out, {"seed": 4710000, "trials": results, "matches": challenges})
    for r in results:
        print(r["name"], r["mean"], r["median"], r["at_least"], r["front_histogram"])


if __name__ == "__main__":
    main()
