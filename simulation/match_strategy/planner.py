"""Team-local route planning and policies for the two-sided event simulation."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .geometry import COLUMN, COURSE, LANES, MID, OPENING, lane, trapezoid, travel

SUPPLIES = (4, 9, 10, 11)
SETS = {n: [a for a in OPENING["actions"] if a["ball"] == n] for n in SUPPLIES}
BEFORE = [tuple(SETS[n][0]["path"][0][1:]) for n in SUPPLIES]
PUSH = [a for a in OPENING["actions"] if a["ball"] is None]
EXTRAS = (12, 13, 14, 15, 8)
LOAD_TIME = COURSE["refill"]["12"]["seconds"]


# Camera case 32 leaves the column's south end free. Only the two end
# plants admit a useful short approach with all remaining obstacles present.
NEAR = {12: (1.255, 3.090, 95.0), 8: (1.460, 4.200, -90.0)}
ANCHOR = {NEAR[12]: tuple(LANES[2]["stage"]), NEAR[8]: tuple(LANES[1]["stage"])}
LAST_DROP = tuple(SETS[11][-1]["path"][-1][1:])


def column_pose(number, near=False):
    if near and number in NEAR:
        return NEAR[number]
    return tuple(COURSE["refill"][str(number)]["pose"])


def connect(a, b, blend=True):
    """Never cross the camp through x=1.462. Cross the ball column at a lane, not on the plants."""
    a, b = tuple(a), tuple(b)
    if math.dist(a, b) < 1e-3:
        return [a]
    if a == LAST_DROP and b == NEAR[12]:
        return [a, b]
    if a in ANCHOR or b in ANCHOR:
        # Connect locally via the certified gate, crossing the middle of the
        # field only through the original unobstructed corridor.
        path = connect(ANCHOR.get(a, a), ANCHOR.get(b, b), blend)
        return ([a] if a in ANCHOR else []) + path + ([b] if b in ANCHOR else [])
    src_side = a[1] > MID
    dst_side = b[1] > MID
    bend_a = 4.443 if src_side else 2.481
    bend_b = 4.443 if dst_side else 2.481
    path = [a]
    # The .56 m corridor is on the start side of the stationary supplies.
    # Keep x=1.462 between adjacent trenches on the same half of the field.
    if a[0] > 1 and b[0] > 1 and src_side == dst_side:
        if abs(math.remainder(a[2] - b[2], 360)) > 1e-6:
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
PROFILES = json.loads(Path(__file__).with_name("recorded.json").read_text())["cases"]


def timing(g, turn, slow, factors=None):
    if factors:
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
            steps[phase] *= factors[key]
        return steps, g["fast_pre"] * factors["pregrasp"]

    if not slow:
        return g["fast_turn" if turn else "fast_steps"], g["fast_pre"]
    slow_steps = g["turn_steps" if turn else "steps"].copy()
    for phase in ("close_on_rim", "release_rim"):
        slow_steps[phase] += 0.74
    return slow_steps, g["pregrasp"]


def estimates(g, retake, turn, slow=False, factors=None):
    steps, pre = timing(g, turn, slow, factors)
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

    near: bool = False  # take R12 and R08 at the ends of the column
    stage_wait: float = 0.0  # approach only our outside gate while a rival is carrying
    recorded: str = ""  # direction-specific Z timing, or "" for the original profile
    # Decision cues are supplied by the simulated referee. No sensor is
    # assumed able to recognize them autonomously. "exit" retains the comparison.
    retake_when: str = "exit"
    confirmation_s: float = 0.0

    @property
    def factors(self):
        if self.cap35:
            return CAP
        return PROFILES[self.recorded]["factors"] if self.recorded else None

    def __post_init__(self):
        if self.near and (self.bank != 4 or self.supplies[0] != 12):
            raise ValueError("near approach requires the four-ball opening and R12 first")
        if self.recorded and (self.cap35 or self.recorded not in PROFILES):
            raise ValueError("unknown or overlapping timing profiles")
        if (self.cap35 or self.recorded) and (not self.turn or self.slow or self.pace != 1.0):
            raise ValueError("retiming requires the audited turning path and unit pace")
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
            or not 0 <= self.stage_wait <= 20
            or self.retake_when not in {"exit", "withdraw", "release", "ground"}
            or not 0 <= self.confirmation_s <= 20
        ):
            raise ValueError("invalid policy")

    def can_approach(self, board, side, i):
        """Permission in the event model to approach from one's own head only.

        R2.3.5 bars entry throughout the opposing lift. R2.3.7 exempts
        our own head after landing. Waiting for the entire exit is a policy.
        """
        front, other = board.fronts[i], board.teams[1 - side]
        if front.holder is not None or front.inside(side):
            return False
        if not front.inside(1 - side):
            return not (other.in_lane == i and other.in_head)
        if not self.retake:
            return False
        if other.in_lane != i:
            return True
        if self.retake_when == "ground":
            return True
        if self.retake_when == "release":
            return 1 - side not in front.contacts
        return self.retake_when == "withdraw" and other.withdrawing

    def choose(self, board, side, pose, remaining, blocked):
        """Observe only the present board; no opponent ETA, noise seed or future action."""
        me, other = board.teams[side], board.teams[1 - side]
        candidates = []
        order = self.order or [self.first] + [k for k in (3, 2, 4, 1) if k != self.first]
        for i, f in enumerate(board.fronts):
            # A visible lift is a cue to move to our own *outside* gate.
            # It never authorizes entry. The approach can be wasted if the
            # opponent fails to score or does not clear before our timeout.
            inbound = bool(self.stage_wait and self.retake and f.holder == 1 - side)
            if i in blocked or (not inbound and (f.holder is not None or f.inside(side))):
                continue
            reclaim = inbound or f.inside(1 - side)
            if reclaim and not self.retake:
                continue
            if not (self.stage_wait and reclaim) and not self.can_approach(board, side, i):
                continue
            g = lane(side, i)
            drive = transit(pose, tuple(g["stage"]), self.blend)[0]
            place, _ = estimates(g, reclaim, self.turn, self.slow, self.factors)
            cost = (drive + place + self.rim_delay) * self.pace
            if reclaim:
                cost += self.confirmation_s
            rank = order.index(4 - i if side else i + 1)
            swing = 20 + 5 * f.count(side) + (20 + 5 * f.count(1 - side) if reclaim else 0)
            if self.priority == "endgame":
                # Forecast points that can still change before the buzzer.
                # A successful lift erases C+D earlier than our own release.
                steps, _ = timing(g, self.turn, self.slow, self.factors)
                after_lift = (
                    steps["lift_front"] + g["retake_carry"] + steps["lower_front"] + steps["release_rim"]
                ) * self.pace
                denial = (20 + 5 * f.count(1 - side)) if reclaim and cost - after_lift < remaining else 0
                placing = (20 + 5 * f.count(side)) if cost < remaining else 0
                risk = 10 if other.in_lane == i and not (self.stage_wait and reclaim) else 0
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
        _, extra = estimates(
            g,
            board.fronts[i].inside(1 - side) or board.fronts[i].holder == 1 - side,
            self.turn,
            self.slow,
            self.factors,
        )
        pick_time = LOAD_TIME * (self.factors["pickup"] if self.factors else 1.0)
        load = self.load == "all"
        if self.load == "last":
            load = me.credit == 1 and remaining > cost + (pick_time + extra + 6) * self.pace
        if self.load == "clock":
            # Spend time on the extra 5 only when it does not displace
            # another likely 20 or when it completes a possession bid.
            second = (28 if me.credit > 1 else 0) * self.pace
            final = sum(f.awarded(side) and f.count(side) > 0 for f in board.fronts) == 3
            load = remaining >= cost + (pick_time + extra + 6) * self.pace + (0 if final else second)
            if final and me.held is None:
                # The last D is optional. Budget its actual detour and exit,
                # so it cannot displace a reachable C at the deadline.
                n = next((k for k in self.supplies if k in me.floor), None)
                if n is None:
                    return i, False
                stop = column_pose(n, self.near and not any(k in me.floor for k in SUPPLIES))
                via = transit(pose, stop, self.blend)[0] + transit(stop, tuple(g["stage"]), self.blend)[0]
                detour = via - transit(pose, tuple(g["stage"]), self.blend)[0]
                steps, _ = timing(g, self.turn, self.slow, self.factors)
                finish = steps["stow_arm"] * self.pace + trapezoid(0.15)
                load = remaining >= cost + (pick_time + detour + extra) * self.pace + finish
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
                stop = column_pose(n, self.near)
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
