"""Conditional late-game drills starting outside an available trench, with one lift left.

Report censored completion times against all starts, including stops and misses.
No opponent is moving after the start of a drill. A ball is already in hand.
"""

from __future__ import annotations

import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .engine import CLEAN, Match, Stopped
from .experiment import CONDITIONS, play_case, summary, write
from .geometry import lane, rotate
from .planner import Policy


def drill(policy, retake, side, seed, noise, *, index=None, start=None, held=True, raised=False):
    """Default to the historical loaded gate drill. Optional indices are field-fixed."""
    game = Match(policy, None, seed, side, noise, trace=True)
    actor = game.players[side]
    me, other = actor.me, actor.other
    i = (1 if side else 2) if index is None else index
    g = lane(side, i)
    actor.pose = tuple(g["stage"]) if start is None else tuple(start)
    me.catch(4)
    me.bank()
    if held:
        me.catch(12)
    if retake:
        other.catch(4)
        other.bank()
        other.in_lane = i
        front = game.board.fronts[i]
        front.contacts.add(1 - side)
        game.board.lift(1 - side, i)
        for _ in range(100):
            xy = rotate(
                side,
                (
                    2.162 + actor.draw.normal("opponent_x", noise.placement_sd),
                    g["y"] + actor.draw.normal("opponent_y", noise.placement_sd),
                ),
            )
            front.pos = xy
            if front.inside(1 - side):
                break
        else:
            raise ValueError("no legal initial placement")
        game.board.land(1 - side, i, xy)
        front.contacts.clear()
        other.catch(12)
        game.board.deposit(1 - side, i)
        other.in_lane = None

    def run():
        try:
            yield from actor.sortie(i, False)
        except Stopped as exc:
            actor.finish = str(exc)

    actor.process = run()
    game.play()
    times = {e["kind"]: e["t"] for e in game.events if e["s"] == side}
    lift = times.get("retake" if retake else "lift")
    if raised:
        # Do not count initial lip contact, or even a lift command cut off by the buzzer.
        lift = next(
            (
                m["end"]
                for m in game.moves[side]
                if m["name"] == "raise" and m["end"] - m["t"] >= m["duration"] - 1e-8
            ),
            None,
        )
    return [lift, times.get("placed"), times.get("filled")]


def time_curve(values):
    done = sorted(v for v in values if v is not None)

    def quantile(f):
        n = math.ceil(f * len(values))
        return round(done[n - 1], 3) if n <= len(done) else None

    return {
        "attempts": len(values),
        "success": len(done),
        "half_s": quantile(0.50),
        "eight_in_ten_s": quantile(0.80),
        "nine_in_ten_s": quantile(0.90),
        "by_seconds": [sum(t <= s for t in done) for s in range(55)],
    }


def scenario(job):
    name, policy, retake = job
    trials = [drill(policy, retake, k % 2, 4510000 + k, CONDITIONS[(k // 2) % 3]) for k in range(1000)]
    a = drill(policy, retake, 0, 0, CLEAN)
    b = drill(policy, retake, 1, 0, CLEAN)
    if not all(math.isclose(x, y) for x, y in zip(a, b)):
        raise ValueError("orientation mismatch")
    return {
        "profile": name,
        "retake": retake,
        "clean": [round(t, 3) for t in a],
        **{key: time_curve(series) for key, series in zip(("lift", "place", "loaded"), zip(*trials))},
    }


def mirror(job):
    p, start = job
    rows = [play_case(p, start, j, (p,)) for j in range(1000)]
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--study", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    if not 1 <= args.workers <= 12:
        ap.error("Invalid worker count")
    data = json.loads((args.study / "summary.json").read_text())
    policies = {k: Policy(**data[k]["winner"]) for k in ("fast", "recorded")}
    policies["cap35"] = Policy("cap", 2, "endgame", "clock", True, 2, cap35=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        trials = list(
            pool.map(scenario, [(name, p, r) for name, p in policies.items() for r in (False, True)])
        )
        additional = {}
        for name, p in list(policies.items())[:2]:
            groups = pool.map(mirror, [(p, 4610000 + 1000 * i) for i in range(10)])
            additional[name] = summary([r for batch in groups for r in batch])
        result = {"seed": 4510000, "drills": trials, "self_play_seed": 4610000, "self_play": additional}
    write(args.out, result)
    for r in trials:
        print(
            r["profile"],
            r["retake"],
            r["clean"],
            [(r[x]["success"], r[x]["eight_in_ten_s"]) for x in ("lift", "place", "loaded")],
        )
    for k, m in additional.items():
        print(k, m["wins"], m["losses"], m["judge"])


if __name__ == "__main__":
    main()
