"""Match-clock study of leaving camp early vs carrying a spare on the first sortie.

The referee is unchanged. The first C-score and the modeled low-body
crossing are different events. This match clock uses the stationary supply
column. The separate rolling-ball test is in opening_limits.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import median

from .calibrated import MORE_RIVALS, RIVALS
from .counter import QUICK
from .encounter import opponents
from .engine import CLEAN, Match
from .experiment import CONDITIONS, LEVELS, case, compare, play_case, summary
from .geometry import lane, rotate, sample, transform
from .planner import OPPONENTS, SETS, SUPPLIES, Policy
from .rules import JUDGE

# Eight opponent styles x four observation cues x two waits, both sides,
# three noise levels. Separate blocks from preliminary 7000000/7150000.
FAMILIES = {"recorded": (7240000, RIVALS), "other": (7250000, MORE_RIVALS), "fast": (7260000, OPPONENTS)}
HALVE = {
    "full": ("full_gap",),
    "vision": ("vision_sd",),
    "release": ("release_sd",),
    "placement": ("placement_sd",),
    "grip": ("grip_failure",),
    "ball": ("deflect", "drop"),
    "occlusion": ("occlusion",),
    "stuck": ("stuck",),
}


@dataclass(frozen=True)
class Opening(Policy):
    straight: bool = False
    opening_factors: tuple = ()

    @property
    def factors(self):
        current = super().factors
        return current if not self.opening_factors else {**current, **dict(self.opening_factors)}

    def choose(self, board, side, pose, remaining, blocked):
        choice = super().choose(board, side, pose, remaining, blocked)
        if choice is not None and self.straight and not board.teams[side].lifts:
            return choice[0], False
        return choice


def phase_factors(clock):
    """Change only the first four fetch/return durations. Leave all later moves alone."""
    phases = [action for n in SUPPLIES for action in SETS[n]]
    stamps = clock["events"][1:]
    if (
        len(stamps) != len(phases) + 1
        or not all(map(math.isfinite, stamps))
        or any(b <= a for a, b in itertools.pairwise(stamps))
    ):
        raise ValueError("incomplete opening clock")
    return tuple(
        (action["phase"] + str(action["ball"]), (stamps[i + 1] - stamps[i]) / action["seconds"])
        for i, action in enumerate(phases)
    )


def choices(clocks=None):
    # Frozen 12/26 opponent-cue benchmark, including the short R12 approach.
    base = Opening(
        "four",
        4,
        "watch",
        "clock",
        True,
        2,
        extra=2,
        near=True,
        supplies=QUICK,
        stage_wait=16,
        retake_when="ground",
        recorded="recorded",
    )
    yield base
    yield replace(base, name="four_direct", straight=True)
    # Match the lane-selection rule across batch sizes. Put all remaining
    # opening balls in camp at the next refill, without waiting on one credit.
    for bank in (1, 2, 3, 4):
        p = replace(base, name=f"bank{bank}", bank=bank, near=bank == 4, refill=4, priority="endgame")
        yield p
        yield replace(p, name=f"bank{bank}_direct", straight=True)
    yield replace(base, name="long", near=False)
    if clocks:
        for speed in ("1.4", "1.6", "2.0"):
            yield replace(base, name="opening_" + speed, opening_factors=phase_factors(clocks[speed]))


def crossing(action, side):
    """First low-hull crossing on the completed neutral-lane approach."""
    g = lane(side, action["i"])
    path = [(t, *rotate(side, (x, y, yaw))) for t, x, y, yaw in action["path"]]

    def inside(t):
        return min(x for x, _ in transform(sample(path, t))) >= g["mouth"]

    if action["name"] != "enter" or inside(0.0) or not inside(1.0):
        raise ValueError("expected a full neutral entry")
    left, right = 0.0, 1.0
    for _ in range(35):
        mid = (left + right) / 2
        if inside(mid):
            right = mid
        else:
            left = mid
    return action["t"] + right * action["duration"]


def clear_run(p, side):
    game = Match(p, None, 0, side, CLEAN, True)
    result = game.play()["players"][side]
    moves = game.moves[side]
    entry = next(a for a in moves if a["name"] == "enter")
    bank = next(a for a in moves if a["name"] == "camp_settle")
    first = next(a for a in moves if a["name"] == "release_grip")
    if abs(first["end"] - result["first"]) > 1e-8:
        raise AssertionError("first release was not scored")
    return {
        "camp_s": bank["end"],
        "lane": entry["i"] + 1,
        "rear_s": crossing(entry, side),
        "first_s": result["first"],
        "points": result["points"],
        "extra_first": any(a["name"] == "pickup" and a["end"] < entry["t"] for a in moves),
        "refill_s": sum(a["end"] - a["t"] for a in moves if a["name"] in ("back_to_camp", "resume_arm")),
        "placements_s": [e["t"] for e in game.events if e["kind"] == "placed" and e["s"] == side],
    }


def sensitivity(base, index, rivals, policy, settings):
    """Isolate one risk on our side. Do not change the opponent, fault handling or the clock."""
    seed, side, rival, level = case(base, index, rivals)
    noise = CONDITIONS[level]
    game = Match(policy, rival, seed, side, noise)
    game.players[side].noise = replace(noise, **{k: getattr(noise, k) * 0.5 for k in settings})
    result = game.play()
    return {
        "seed": seed,
        "side": side,
        "opponent": rival.name,
        "level": LEVELS[level],
        "result": "J" if result["winner"] == JUDGE else "W" if result["winner"] == side else "L",
        "finish": result["players"][side]["finish"],
    }


def batch(job):
    p, group, block = job
    start, styles = FAMILIES[group]
    rivals = opponents(styles)
    n = 2 * 3 * len(rivals)
    if isinstance(p, str):
        policy = next(choices())
        return [sensitivity(start, block * n + j, rivals, policy, HALVE[p]) for j in range(n)]
    return [play_case(p, start, block * n + j, rivals) for j in range(n)]


def results(rows, base):
    s = summary(rows)
    return {
        k: s[k]
        for k in (
            "n",
            "wins",
            "losses",
            "judge",
            "points",
            "margin",
            "median_first",
            "first_missing",
            "stopped",
            "utility",
        )
    } | {
        "first_by_45": sum(r["first"] is not None and r["first"] <= 45.0 for r in rows),
        "median_lifts": median(r["lifts"] for r in rows),
        "vs_four": compare(base, rows),
    }


def run(folder, blocks, workers, limits=None):
    if blocks < 1 or blocks > 26:
        raise ValueError("one to 26 disjoint blocks required")
    folder.mkdir(exist_ok=True, parents=True)
    plans = list(choices(json.loads(limits.read_text())["clocks"] if limits else None))
    data = {"clean": {p.name: [clear_run(p, s) for s in (0, 1)] for p in plans}, "matches": {}, "risks": {}}
    with ProcessPoolExecutor(workers) as pool:
        for group in FAMILIES:
            jobs = [(p, group, k) for p in plans for k in range(blocks)]
            rows = {p.name: [] for p in plans}
            for (p, _, _), trials in zip(jobs, pool.map(batch, jobs)):
                rows[p.name].extend(trials)
            metrics = {key: results(table, rows["four"]) for key, table in rows.items()}
            data["matches"][group] = metrics
            changed = {k: [] for k in HALVE}
            risk_jobs = [(k, group, i) for k in HALVE for i in range(blocks)]
            for (key, _, _), trials in zip(risk_jobs, pool.map(batch, risk_jobs)):
                changed[key].extend(trials)
            data["risks"][group] = {
                key: {
                    "wins": sum(r["result"] == "W" for r in block),
                    "full_lost": sum(r["finish"] == "full_lost" for r in block),
                    "vs_four": compare(rows["four"], block),
                }
                for key, block in {"four": rows["four"], **changed}.items()
            }
            print(
                group,
                [(name, m["wins"], m["losses"], m["median_first"]) for name, m in metrics.items()],
                flush=True,
            )
            (folder / (group + ".json")).write_text(json.dumps(rows, allow_nan=False))
    (folder / "results.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    export_review(folder, data)


def export_review(folder, data):
    """Archive the few values required by the offline interactive clock."""
    terms = {}
    for name, runs in data["clean"].items():
        red = runs[0]
        terms[name] = {
            "cross": red["rear_s"],
            "score": red["first_s"],
            "opponents": {
                group: {key: rows[name][key] for key in ("n", "wins", "losses", "judge")}
                for group, rows in data["matches"].items()
            },
        }
    page = Path(__file__).with_name("opening_race.html").read_text()
    (folder / "race.html").write_text(page.replace("__OPENINGS__", json.dumps(terms, allow_nan=False)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--blocks", type=int, default=8)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limits", type=Path, help="add opening-only sensitivity from opening_limits")
    args = ap.parse_args()
    run(args.folder, args.blocks, args.workers, args.limits)
