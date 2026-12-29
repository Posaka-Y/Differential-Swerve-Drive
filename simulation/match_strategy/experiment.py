"""Pre-declared policy search and *disjoint* common-random-number comparisons."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from statistics import mean, median, stdev

from .engine import CLEAN, Match, Noise
from .geometry import LANES, audit, clearance
from .planner import BARE, BASE, OPPONENTS, Policy
from .rules import JUDGE

TRAIN, VALIDATION, HOLDOUT, CHALLENGE = 2410000, 2510000, 2610000, 2710000
LEVELS = ("low", "mid", "high")


def noise_at(factor):
    a = Noise()
    return replace(a, **{k: v * factor for k, v in vars(a).items() if k not in {"forced", "plant"}})


CONDITIONS = (noise_at(0.65), Noise(), noise_at(1.45))
RIVALS = (
    Policy("outer", 2, "fixed", "bare", True, 2, first=1, refill=1),
    Policy("slow", 3, "close", "last", True, 1, pace=1.14),
    Policy("fast_one", 1, "swing", "bare", True, 1, pace=0.72),
    Policy("delayed", 3, "watch", "last", True, 2, wait=10.0),
    Policy("fast_three", 3, "swing", "bare", True, 2, pace=0.68),
    Policy("two_plus", 2, "watch", "bare", True, 2, refill=1, extra=2),
    Policy("deny", 4, "endgame", "bare", True, 2, extra=4),
    Policy("deliberate", 4, "endgame", "clock", True, 2, extra=2, reserve=26.0),
)


def case(base, j, rivals=OPPONENTS):
    """Two sides × opponent templates × noise levels. No shared seeds across splits."""
    opponent = rivals[(j // 2) % len(rivals)]
    level = (j // (2 * len(rivals))) % len(CONDITIONS)
    return base + j, j % 2, opponent, level


def play_case(policy, base, j, rivals=OPPONENTS, trace=False):
    seed, side, opponent, level = case(base, j, rivals)
    game = Match(policy, opponent, seed, side, CONDITIONS[level], trace)
    final = game.play()
    me, other = final["players"][side], final["players"][1 - side]
    row = {
        "seed": seed,
        "side": side,
        "opponent": opponent.name,
        "level": LEVELS[level],
        "name": policy.name,
        "result": "J" if final["winner"] == JUDGE else "W" if final["winner"] == side else "L",
        "points": me["points"],
        "against": other["points"],
        "finish": me["finish"],
        "first": me["first"],
        "bank": me["bank"],
        "lifts": me["lifts"],
        "fronts": me["abcd"][2] // 20,
        "balls": me["abcd"][3] // 5,
        "early": final["early"] and final["winner"] == side,
        "gap": me["gap_mm"],
        "events": me["events"],
        "op_events": other["events"],
    }
    return (row, game.replay()) if trace else row


def median_of(items):
    xs = [x for x in items if x is not None]
    return round(median(xs), 3) if xs else None


def summary(rows):
    n = len(rows)
    count = Counter(r["result"] for r in rows)
    tally = Counter()
    for row in rows:
        tally.update(k for k, v in row["events"].items() if v)
    return {
        "n": n,
        "wins": count["W"],
        "losses": count["L"],
        "judge": count["J"],
        "utility": round((count["W"] + 0.5 * count["J"]) / n, 6),
        "margin": round(mean(r["points"] - r["against"] for r in rows), 3),
        "points": round(mean(r["points"] for r in rows), 3),
        "against": round(mean(r["against"] for r in rows), 3),
        "median_first": median_of(r["first"] for r in rows),
        "first_missing": sum(r["first"] is None for r in rows),
        "possession": sum(r["early"] for r in rows),
        "fronts": round(mean(r["fronts"] for r in rows), 3),
        "balls": round(mean(r["balls"] for r in rows), 3),
        "stopped": sum(
            r["finish"] in ("full_lost", "stuck", "wood_bound", "lane_not_clear", "trench_limit")
            for r in rows
        ),
        "events": dict(tally),
    }


def compare(left, right):
    """Paired right minus left; interval reflects sampling, not parameter uncertainty."""
    if not left or len(left) != len(right):
        raise ValueError("unpaired results")

    def value(r):
        return {"W": 1.0, "J": 0.5, "L": 0.0}[r["result"]]

    diffs = []
    for a, b in zip(left, right):
        if any(a[k] != b[k] for k in ("seed", "side", "opponent", "level")):
            raise ValueError("mismatched scenario")
        diffs.append(value(b) - value(a))
    delta = mean(diffs)
    half = 1.96 * stdev(diffs) / math.sqrt(len(diffs)) if len(diffs) > 1 else 0
    return {
        "delta": round(100 * delta, 3),
        "ci95": [round(100 * (delta - half), 3), round(100 * (delta + half), 3)],
        "better": sum(x > 0 for x in diffs),
        "worse": sum(x < 0 for x in diffs),
        "same": diffs.count(0.0),
    }


def group(rows, key):
    parts = defaultdict(list)
    for r in rows:
        parts[r[key]].append(r)
    return {str(k): summary(v) for k, v in sorted(parts.items())}


def candidates():
    for n, order, load, extra in itertools.product(
        range(1, 5),
        ("fixed", "close", "swing", "endgame", "watch"),
        ("bare", "all", "clock", "last", "opportunistic", "decide"),
        (0, 2, 4),
    ):
        name = f"B{n}-{order}-{load}-E{extra}"
        yield Policy(name, n, order, load, True, 1, extra=extra)


def rank(item):
    m = item["metrics"]
    return (-m["utility"], -m["margin"], m["stopped"], item["policy"]["name"])


def run_sample(job):
    p, base, n = job
    rows = [play_case(p, base, i) for i in range(n)]
    return {"policy": asdict(p), "metrics": summary(rows)}


def search(pool, train_n=96, valid_n=240):
    first = sorted(pool.map(run_sample, [(p, TRAIN, train_n) for p in candidates()]), key=rank)
    print("Screen", [(v["policy"]["name"], v["metrics"]["utility"]) for v in first[:5]], flush=True)
    # Refine several families rather than tuning only aliases of the same route.
    top = {}
    for v in first:
        p = Policy(**v["policy"])
        top.setdefault((p.bank, p.priority, p.load), p)
        if len(top) == 6:
            break
    grid = []
    for p in top.values():
        for retry, delay, reserve in itertools.product((0, 1, 2), (0, 8, 16), (0, 26)):
            grid.append(
                replace(
                    p,
                    name=f"{p.name}-r{retry}-w{delay}-s{reserve}",
                    retries=retry,
                    wait=delay,
                    reserve=reserve,
                )
            )
    second = sorted(pool.map(run_sample, [(p, VALIDATION, valid_n) for p in grid]), key=rank)
    best = Policy(**second[0]["policy"])
    print("Refine", best, flush=True)
    return best, first, second


def comparisons(best):
    return [
        BASE,
        replace(BASE, name="four_turn", turn=True),
        BARE,
        *(Policy(f"bank{n}", n, "swing", "bare", True, 1) for n in range(1, 5)),
        replace(BASE, name="possession", turn=True, order=(3, 1, 2, 4), supplies=(12, 13, 8, 14, 15)),
        replace(BASE, name="separate", turn=True, blend=False),
        replace(best, name="no_refill", extra=0),
        replace(best, name="no_blend", blend=False),
        replace(best, name="slow_front", slow=True),
        replace(best, name="rim_plus4", rim_delay=best.rim_delay + 4.0),
        replace(best, name="fixed_order", priority="fixed"),
        replace(best, name="no_bonus", load="bare"),
        replace(best, name="no_retake", retake=False),
        replace(best, name="no_recovery", recover=False, retries=0),
        replace(
            best,
            name="no_wait",
            wait=0.0,
            reserve=0.0,
            priority="swing" if best.priority == "watch" else best.priority,
        ),
        replace(best, name="chosen"),
    ]


def run_batch(job):
    p, base, n, rivals = job
    return p.name, [play_case(p, base, i, rivals) for i in range(n)]


def batch(pool, policies, base, n, rivals, folder):
    raw = dict(pool.map(run_batch, [(p, base, n, rivals) for p in policies]))
    with (folder / f"paired-{base}.jsonl").open("w") as out:
        for rows in raw.values():
            for row in rows:
                out.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
    result = {
        p.name: {
            "policy": asdict(p),
            "metrics": summary(raw[p.name]),
            "versus": group(raw[p.name], "opponent"),
            "colors": group(raw[p.name], "side"),
            "noise": group(raw[p.name], "level"),
            "paired_to_chosen": compare(raw[p.name], raw["chosen"]),
        }
        for p in policies
    }
    return raw, result


def investigate(rows):
    losses = [r for r in rows if r["result"] == "L"]
    outcomes = {}
    for key in (
        "forced_exit",
        "retake",
        "full_lost",
        "stuck",
        "deflected",
        "occluded",
        "camp_miss",
        "missed_rim",
        "dropped",
        "near_wall",
        "wood_bound",
        "outside_head",
    ):
        subset = [r for r in rows if r["events"].get(key)]
        outcomes[key] = [len(subset), sum(r["result"] == "L" for r in subset)]
    return {
        "losses": len(losses),
        "loss_end": Counter(r["finish"] for r in losses),
        "end": Counter(r["finish"] for r in rows),
        "incident_and_loss": outcomes,
        "retaken_by_rival": sum(r["op_events"].get("retake", 0) > 0 for r in losses),
        "deficit": Counter(str(r["against"] - r["points"]) for r in losses),
    }


def solo(policy):
    game = Match(policy, None, 0, 0, CLEAN, trace=True)
    r = game.play()
    return {
        "score": r["players"][0]["points"],
        "possession": r["early"],
        "time": round(r["time"], 4),
        "end": r["players"][0]["finish"],
        "milestones": [
            [a["name"], round(a["end"], 3), a["i"]]
            for a in game.moves[0]
            if a["name"] in ("camp_settle", "release_grip", "front_settle", "clear_head")
            and a["end"] - a["t"] >= a["duration"] - 1e-6
        ],
    }


def possession_limit(policy):
    lo, hi = 0.1, 2.0
    if not solo(replace(policy, pace=lo))["possession"]:
        raise ValueError("Even the fast sensitivity run cannot achieve possession")
    for _ in range(14):
        mid = (lo + hi) / 2
        if solo(replace(policy, pace=mid))["possession"]:
            lo = mid
        else:
            hi = mid
    return round(lo, 5)


def geometry_report():
    d = audit()
    for v, g in zip(d["lanes"], LANES):
        v["turn_mm"] = round(
            1000
            * min(
                clearance(tuple(a), tuple(b))
                for a, b in ((g["place"], g["turn_dock"]), (g["turn_dock"], g["exit"]))
            ),
            3,
        )
    return d


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--matches", type=int, default=1000)
    args = ap.parse_args()
    if not 2 <= args.matches < 100000 or not 1 <= args.workers <= 12:
        ap.error("invalid trial or worker count")
    folder = args.out
    folder.mkdir(parents=True, exist_ok=False)
    summary_data = {
        "geometry": geometry_report(),
        "course_hash": hashlib.sha256(Path(__file__).with_name("course.json").read_bytes()).hexdigest(),
        "noise": dict(zip(LEVELS, map(asdict, CONDITIONS))),
        "opponents": list(map(asdict, OPPONENTS)),
        "challengers": list(map(asdict, RIVALS)),
        "splits": [TRAIN, VALIDATION, HOLDOUT, CHALLENGE],
    }
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        best, first, second = search(pool)
        write(folder / "screen.json", first)
        write(folder / "validation.json", second)
        write(folder / "frozen.json", asdict(best))
        ps = comparisons(best)
        raw, table = batch(pool, ps, HOLDOUT, args.matches, OPPONENTS, folder)
        _external, extra = batch(
            pool, [ps[0], ps[6], ps[7], ps[9], ps[-1]], CHALLENGE, args.matches, RIVALS, folder
        )
    summary_data.update(
        winner=asdict(best),
        train_top=first[:5],
        validation_top=second[:5],
        holdout=table,
        challenge=extra,
        diagnosis=investigate(raw["chosen"]),
        baseline_losses=investigate(raw[BASE.name]),
        solo={p.name: solo(p) for p in ps},
        possession_limit={p.name: possession_limit(p) for p in [ps[0], ps[1], ps[7], ps[8]]},
    )
    write(folder / "summary.json", summary_data)
    print([(k, d["metrics"]["wins"], d["metrics"]["judge"]) for k, d in table.items()])
    print("Unseen rivals", extra["chosen"]["metrics"])


if __name__ == "__main__":
    main()
