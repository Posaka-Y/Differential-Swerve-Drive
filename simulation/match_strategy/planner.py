"""Team-local route planning and policies for the two-sided event simulation."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .geometry import COLUMN, COURSE, MID, OPENING, lane, trapezoid, travel

SUPPLIES = (4, 9, 10, 11)
SETS = {n: [a for a in OPENING["actions"] if a["ball"] == n] for n in SUPPLIES}
BEFORE = [tuple(SETS[n][0]["path"][0][1:]) for n in SUPPLIES]
PUSH = [a for a in OPENING["actions"] if a["ball"] is None]
EXTRAS = (12, 13, 14, 15, 8)
LOAD_TIME = COURSE["refill"]["12"]["seconds"]


def column_pose(number):
    return tuple(COURSE["refill"][str(number)]["pose"])


def connect(a, b, blend=True):
    """Never cross the camp through x=1.462. Cross the ball column at a lane, not on the plants."""
    a, b = tuple(a), tuple(b)
    if math.dist(a, b) < 1e-3:
        return [a]
    src_side = a[1] > MID
    dst_side = b[1] > MID
    bend_a = 4.443 if src_side else 2.481
    bend_b = 4.443 if dst_side else 2.481
    path = [a]
    # The .56 m corridor is on the start side of the stationary supplies.
    # Keep x=1.462 between adjacent trenches on the same half of the field.
    if a[0] > 1 and b[0] > 1 and src_side == dst_side:
        if a[2] != b[2]:
            path.extend([(1.462, bend_a, a[2]), (1.462, bend_a, b[2])])
    else:
        # Start and end each spin in a gap between plants. On the blended
        # route the chassis yaws during the lateral stride, never next to a pickup.
        if a[0] > 1:
            if abs(a[1] - bend_a) > 0.005:
                path.append((1.462, bend_a, a[2]))
            heading = b[2] if blend and b[0] <= 1 else a[2]
            path.append((COLUMN, bend_a + (0.17 if src_side else -0.17), heading))
        elif not blend:
            path.append((COLUMN, a[1], a[2]))
        if b[0] > 1:
            path.append((COLUMN, bend_b + (0.17 if dst_side else -0.17), a[2]))
            if not blend:
                path.append((COLUMN, bend_b + (0.17 if dst_side else -0.17), b[2]))
            path.append((1.462, bend_b, b[2]))
        elif not blend:
            path.extend([(COLUMN, b[1], a[2]), (COLUMN, b[1], b[2])])
    path.append(b)
    return [p for j, p in enumerate(path) if not j or math.dist(p, path[j - 1]) > 1e-5]


@lru_cache(maxsize=1024)
def transit(a, b, blend=True):
    return travel(connect(a, b, blend))


CAP = json.loads(Path(__file__).with_name("zr35.json").read_text())["factors35"]


def timing(g, turn, slow, cap35=False):
    if cap35:
        steps = g["fast_turn"].copy()
        for phase, key in (
            ("close_on_rim", "grip"),
            ("lift_front", "raise"),
            ("lower_front", "lower"),
            ("release_rim", "release_grip"),
            ("stow_with_supply", "stow"),
            ("catcher_over_front", "over_front"),
            ("stow_arm", "retract_front"),
        ):
            steps[phase] *= CAP[key]
        return steps, g["fast_pre"] * CAP["pregrasp"]

    if not slow:
        return g["fast_turn" if turn else "fast_steps"], g["fast_pre"]
    slow_steps = g["turn_steps" if turn else "steps"].copy()
    for phase in ("close_on_rim", "release_rim"):
        slow_steps[phase] += 0.74
    return slow_steps, g["pregrasp"]


def estimates(g, retake, turn, slow=False, cap35=False):
    steps, pre = timing(g, turn, slow, cap35)
    approach = g["retake_in"] if retake else g["entry_s"] + g["presteer"]
    carry = g["retake_carry"] if retake else steps["carry_to_head_zone"]
    place = (
        approach
        + pre
        + steps["close_on_rim"]
        + steps["lift_front"]
        + carry
        + steps["lower_front"]
        + steps["release_rim"]
    )
    rotate = max(steps["turn_for_drop"], trapezoid(math.pi / 2, 1.5, 3.0) if turn else 0)
    bonus = steps["stow_with_supply"] + rotate + steps["catcher_over_front"] + 1.35
    return place, bonus


@dataclass(frozen=True)
class Policy:
    name: str
    bank: int = 4  # store this many before each sortie, within remaining opening
    priority: str = "fixed"  # fixed / close / swing / watch
    load: str = "all"  # all / bare / last / clock
    turn: bool = False
    retries: int = 1
    wait: float = 0.0
    recover: bool = True
    first: int = 3  # in red-local lane numbering
    pace: float = 1.0  # time multiplier for sensitivity experiments only
    retake: bool = True
    refill: int = 0  # 0 repeats the initial batch; 1 tries one more at a time

    extra: int = 0  # maximum further banks, from the five unpushed plants
    blend: bool = True
    slow: bool = False  # use older guarded arm timing after the opening
    rim_delay: float = 0.4  # stationary rim observation, excluding any 180 degree camera turn
    reserve: float = 0.0  # clock at which to spend the last credit, seconds remaining
    cap35: bool = False  # sensitivity to the 35 mm/s command cap, not a firmware simulation
    order: tuple = ()
    supplies: tuple = EXTRAS

    def __post_init__(self):
        if self.cap35 and (not self.turn or self.slow or self.pace != 1.0):
            raise ValueError("35 mm/s timing requires the audited turning path and unit pace")
        if (self.order and sorted(self.order) != [1, 2, 3, 4]) or sorted(self.supplies) != sorted(EXTRAS):
            raise ValueError("lane and supply order must be permutations")
        if (
            self.priority not in {"fixed", "close", "swing", "watch", "endgame"}
            or self.load not in {"all", "bare", "last", "clock", "opportunistic", "decide"}
            or self.bank not in range(1, 5)
            or self.first not in range(1, 5)
            or self.retries not in range(4)
            or self.extra not in range(6)
            or self.refill not in range(5)
            or not 0 <= self.reserve <= 90
            or not 0 <= self.rim_delay <= 15
            or not 0 < self.pace <= 3
            or not 0 <= self.wait <= 60
        ):
            raise ValueError("invalid policy")

    def choose(self, board, side, pose, remaining, blocked):
        """Observe only the present board; no opponent ETA, noise seed or future action."""
        me, other = board.teams[side], board.teams[1 - side]
        candidates = []
        order = self.order or [self.first] + [k for k in (3, 2, 4, 1) if k != self.first]
        for i, f in enumerate(board.fronts):
            if i in blocked or f.holder is not None or f.inside(side):
                continue
            reclaim = f.inside(1 - side)
            if reclaim and not self.retake:
                continue
            if other.in_lane == i and (reclaim or other.in_head):
                continue
            g = lane(side, i)
            drive = transit(pose, tuple(g["stage"]), self.blend)[0]
            place, _ = estimates(g, reclaim, self.turn, self.slow, self.cap35)
            cost = (drive + place + self.rim_delay) * self.pace
            rank = order.index(4 - i if side else i + 1)
            swing = 20 + 5 * f.count(side) + (20 + 5 * f.count(1 - side) if reclaim else 0)
            if self.priority == "endgame":
                # Forecast points that can still change before the buzzer.
                # A successful lift erases C+D earlier than our own release.
                steps, _ = timing(g, self.turn, self.slow, self.cap35)
                after_lift = (
                    steps["lift_front"] + g["retake_carry"] + steps["lower_front"] + steps["release_rim"]
                ) * self.pace
                denial = (20 + 5 * f.count(1 - side)) if reclaim and cost - after_lift < remaining else 0
                placing = (20 + 5 * f.count(side)) if cost < remaining else 0
                risk = 10 if other.in_lane == i else 0
                key = (-(denial + placing - risk) / (cost + 1), cost, rank)
            elif self.priority == "fixed":
                key = (rank,)
            elif self.priority == "close":
                key = (cost, rank)
            else:
                # A recapture both removes their 20 and makes ours. Stored balls
                # retain their colors. Discount a visibly contested neutral lane.
                penalty = 12 if other.in_lane == i else 0
                key = (cost > remaining, -(swing - penalty) / (cost + 1), rank)
            candidates.append((key, i, cost))
        if not candidates:
            return None
        _, i, cost = min(candidates)
        g = lane(side, i)
        _, extra = estimates(g, board.fronts[i].inside(1 - side), self.turn, self.slow, self.cap35)
        pick_time = LOAD_TIME * (CAP["pickup"] if self.cap35 else 1.0)
        load = self.load == "all"
        if self.load == "last":
            load = me.credit == 1 and remaining > cost + (pick_time + extra + 6) * self.pace
        if self.load == "clock":
            # Spend time on the extra 5 only when it does not displace
            # another likely 20 or when it completes a possession bid.
            second = (28 if me.credit > 1 else 0) * self.pace
            load = (
                remaining >= cost + (pick_time + extra + 6) * self.pace + second
                or sum(f.awarded(side) and f.count(side) > 0 for f in board.fronts) == 3
            )
        if self.load == "decide":
            # Keep a possession attempt alive until its schedule slips or the
            # opponent has made a contested placement. Switch to point swings.
            lost = any(f.inside(1 - side) for f in board.fronts)
            unfinished = sum(not (f.awarded(side) and f.count(side)) for f in board.fronts)
            enough = (
                remaining >= (unfinished - 1) * 36 * self.pace + cost + (pick_time + extra + 5) * self.pace
            )
            load = not lost and enough and unfinished <= me.credit
            if me.credit == 1 and not lost and remaining > cost + (pick_time + extra + 12) * self.pace:
                load = True
        if self.load == "opportunistic":
            # Spend a pickup only when an actual route detour fits the budget.
            n = next((k for k in self.supplies if k in me.floor), None)
            if n is not None:
                stop = column_pose(n)
                direct = transit(pose, tuple(g["stage"]), self.blend)[0]
                detour = (
                    transit(pose, stop, self.blend)[0]
                    + transit(stop, tuple(g["stage"]), self.blend)[0]
                    - direct
                )
                load = (
                    not board.fronts[i].inside(1 - side)
                    and detour < 6
                    and remaining
                    > cost + (pick_time + detour + extra + 20 * min(3, me.credit - 1)) * self.pace
                )
        return i, load and not board.fronts[i].count(side)


BASE = Policy("four_fill")
BARE = Policy("four_bare", 4, "fixed", "bare")
OPPONENTS = (
    Policy("four_fill", 4, "fixed", "all"),
    Policy("three_center", 3, "close", "bare", True, 1, first=2),
    Policy("two_counter", 2, "swing", "clock", True, 1),
    Policy("one_rush", 1, "close", "bare", True, 1),
    Policy("fast_fill", 3, "swing", "all", True, 1, pace=0.80),
    Policy("fast_counter", 3, "swing", "bare", True, 2, pace=0.82, extra=3),
    Policy("bank_more", 4, "swing", "bare", True, 1, extra=3),
    Policy("opportunist", 4, "swing", "opportunistic", True, 2, extra=2),
)
