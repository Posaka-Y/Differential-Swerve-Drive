"""Closed matches with a referee supplying the current four observable labels.

The observations are idealised: no unseen moves, input latency, camera use,
or projected guess that an opponent will finish a placement. Alternative
rankings share current availability, the arm and all random-number streams.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .advisor import STARTS
from .encounter import MORE_RIVALS, RECORDED, metrics, opponents
from .engine import Match
from .experiment import CONDITIONS, case, compare
from .planner import Policy
from .rules import JUDGE

COUNT = 1152
INDEX = {}


def load(intent=False):
    source = Path(__file__).with_name("advisor_table.cjs")
    args = ["node", str(source)] + (["--intent"] if intent else [])
    data = json.loads(subprocess.check_output(args, timeout=30))
    for rule in data.values():
        if len(rule) != 5 or any(
            len(layouts) != 81 or any(len(row) != 181 for row in layouts) for layouts in rule
        ):
            raise ValueError("incomplete decision table")
    return data


def initialize(table):
    global INDEX
    INDEX = table


@dataclass(frozen=True)
class Ranked(Policy):
    def choose(self, board, side, pose, remaining, blocked):
        actor, other = board.teams[side], board.teams[1 - side]
        if actor.credit < 1 or actor.in_lane is not None:
            raise ValueError("decision taken while busy or without credit")
        # The exit pose differs from the named gate by 1.5 mm. The
        # opening/refill discharge uses the nearest available start preset.
        start = min(range(5), key=lambda n: math.dist(pose[:2], STARTS[n][:2]))
        key = 0
        for i, f in enumerate(board.fronts):
            if i in blocked or other.in_lane == i or f.holder is not None or f.inside(side):
                continue
            symbol = 2 if f.inside(1 - side) else 1 if abs(f.pos[0] - 3.5) < 1e-5 else 0
            local = 3 - i if side else i
            key += symbol * (3**local)
        variant, _, case_name = self.name.partition("/")
        rule = "advisor" if case_name else variant
        k = int(INDEX[rule][start][key][math.ceil(remaining)])
        if k and case_name and board.manual_target() == k:
            alternative = int(INDEX[variant][start][key][math.ceil(remaining)])
            if k != alternative:
                board.reordered = True
            k = alternative
        if not k:
            return None
        i = 4 - k if side else k - 1
        if not self.can_approach(board, side, i) or other.in_lane == i or i in blocked:
            raise ValueError("inadmissible lane selected")
        return i, False


def trial(policy, seed, j, rivals):
    """Re-score interrupted rises as still grounded for the sensitivity check."""
    actual, side, opponent, level = case(seed, j, rivals)
    game = Match(policy, opponent, actual, side, CONDITIONS[level])
    cue = policy.name.partition("/")[2]
    game.board.reordered = False
    if cue:

        def manual_target():
            # Artificial observer: an approach becomes visible 0.5 s into a
            # to_gate action, until it ends or 10 s elapse. No future inputs.
            action = game.players[1 - side].action
            if not action or action.name != "to_gate" or not 0.5 <= game.now - action.at < 10.5:
                return 0
            local = 3 - action.lane if side else action.lane
            if cue == "wrong":
                other = random.Random(actual * 1000000 + round(action.at * 1000)).randrange(1, 4)
                local = (local + other) % 4
            return local + 1

        game.board.manual_target = manual_target
    result = game.play()
    me, foe = result["players"][side], result["players"][1 - side]

    def outcome(winner):
        return "J" if winner == JUDGE else "W" if winner == side else "L"

    conservative = result["winner"]
    if not result["early"]:
        for f in game.board.fronts:
            if f.holder is not None and result["players"][f.holder]["finish"] in (
                "deadline:raise",
                "full_lost",
                "stuck",
                "wood_bound",
                "lane_not_clear",
                "trench_limit",
            ):
                # Position is the pre-lift placement until land() is called.
                # This is only a counterfactual re-score, never fed to anyone.
                f.holder = None
        conservative = game.board.winner()
    return {
        "seed": actual,
        "side": side,
        "opponent": opponent.name,
        "level": level,
        "result": outcome(result["winner"]),
        "reordered": game.board.reordered,
        "conservative": outcome(conservative),
        "points": me["points"],
        "against": foe["points"],
        "first": me["first"],
        "finish": me["finish"],
        "early": result["early"] and result["winner"] == side,
        "events": me["events"],
        "fronts": me["abcd"][2] // 20,
        "balls": me["abcd"][3] // 5,
    }


def run(job):
    group, method, seed, first = job
    rivals = opponents(RECORDED if group == "recorded" else MORE_RIVALS)
    policy = Ranked(
        name=method,
        priority="swing",
        bank=4,
        load="bare",
        turn=True,
        retries=2,
        recorded="recorded",
        extra=2,
        retake_when="exit",
        stage_wait=0,
    )
    return [trial(policy, seed, i, rivals) for i in range(first, min(COUNT, first + 96))]


def write_comparison(folder):
    match=json.loads((folder/"advisor-games.json").read_text())
    forecast=json.loads((folder/"advisor-intent.json").read_text())
    def total(groups,strict=False):
        column="conservative_outcomes" if strict else "results"
        keys=("W","L","J") if strict else ("wins","losses","judge")
        values={}
        for strategy in groups["recorded"][column]:
            entry=[sum(g[column][strategy][key] for g in groups.values())for key in keys]
            if sum(entry) != 2304:
                raise ValueError("unexpected comparison size")
            values[strategy]=entry
        return values
    table={"match":total(match),"recheck":total(match,True),"forecast":total(forecast)}
    source=Path(__file__).with_name("advisor-results.html").read_text()
    (folder/"advisor-results.html").write_text(source.replace("/*SERIES*/null",json.dumps(table)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--intent", action="store_true", help="compare dependable and misleading synthetic approach cues"
    )
    parser.add_argument("--workers", type=int, choices=range(1, 13), default=4)
    parser.add_argument("--chart",action="store_true",help="also render the two co-located decision result files")
    args = parser.parse_args()
    table = load(args.intent)
    data = {}
    seeds = (7510000, 7610000) if args.intent else (7310000, 7410000)
    methods = (
        ["advisor", "penalty/correct", "penalty/wrong", "exclude/correct", "exclude/wrong"]
        if args.intent
        else list(table)
    )
    with ProcessPoolExecutor(max_workers=args.workers, initializer=initialize, initargs=(table,)) as pool:
        for group, seed in zip(("recorded", "alternate"), seeds, strict=True):
            rows = {}
            for method in methods:
                jobs = [(group, method, seed, start) for start in range(0, COUNT, 96)]
                rows[method] = [r for chunk in pool.map(run, jobs) for r in chunk]
            result = {name: metrics(values) for name, values in rows.items()}
            if args.intent:
                data[group] = {
                    "seed": seed,
                    "results": result,
                    "changed_match_count": {
                        k: sum(v["reordered"] for v in values) for k, values in rows.items()
                    },
                    "versus_no_intent": {
                        k: compare(rows["advisor"], values) for k, values in rows.items() if k != "advisor"
                    },
                }
                print(group, [(k, v["wins"], v["losses"], v["judge"]) for k, v in result.items()], flush=True)
                continue
            pairs = {
                name: compare(values, rows["advisor"]) for name, values in rows.items() if name != "advisor"
            }
            alt = {key: [{**v, "result": v["conservative"]} for v in values] for key, values in rows.items()}
            re_scored = {
                name: compare(values, alt["advisor"]) for name, values in alt.items() if name != "advisor"
            }
            print(
                group, [(k, v["wins"], v["losses"], v["judge"]) for k, v in result.items()], pairs, flush=True
            )
            improved = Counter()
            changed = []
            for a, b in zip(rows["place_only"], rows["advisor"], strict=True):
                if a["result"] == b["result"]:
                    continue
                direction = "better" if "LJW".index(b["result"]) > "LJW".index(a["result"]) else "worse"
                improved[direction + " " + b["finish"]] += 1
                changed.append([a["seed"], a["side"], a["result"], b["result"], b["finish"]])
            data[group] = {
                "seed": seed,
                "results": result,
                "advisor_minus": pairs,
                "conservative_advisor_minus": re_scored,
                "conservative_outcomes": {
                    k: dict(Counter(v["result"] for v in values)) for k, values in alt.items()
                },
                "changed_endings": dict(improved),
                "examples": changed[:8],
            }
    args.out.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    if args.chart:
        write_comparison(args.out.parent)


if __name__ == "__main__":
    main()
