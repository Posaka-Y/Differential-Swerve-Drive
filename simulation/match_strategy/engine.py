"""Asynchronous two-team trials with one shared clock and a separate referee.

Actions report completion to a coroutine. A deadline or an opponent's lift
can interrupt the current action. No command is sent outside this process.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from .geometry import (
    BALL,
    COURSE,
    OPENING,
    RADIUS,
    RIM,
    START,
    STOWED,
    lane,
    path_clearance,
    rotate,
    sample,
    setup_gap,
    transform,
    travel,
)
from .planner import (
    BEFORE,
    LOAD_TIME,
    PUSH,
    SETS,
    SUPPLIES,
    column_pose,
    timing,
    transit,
)
from .rules import END, TEAMS, Board


@dataclass(frozen=True)
class Noise:
    """Stress assumptions, not observed match probabilities. Lengths in metres."""

    plant: float = 0.005
    friction_sd: float = 0.07
    drift_sd: float = 0.007
    yaw_deg: float = 1.0
    vision_sd: float = 0.0013
    occlusion: float = 0.075
    deflect: float = 0.045
    drop: float = 0.035
    full_gap: float = 0.12
    stuck: float = 0.025
    grip_failure: float = 0.055
    placement_sd: float = 0.018
    release_sd: float = 0.012
    forced: tuple = ()  # (side, channel, occurrence) for deterministic incident tests

    def __post_init__(self):
        for k, v in vars(self).items():
            if k == "forced":
                continue
            if (
                not math.isfinite(v)
                or v < 0
                or (k in ("occlusion", "deflect", "drop", "full_gap", "stuck", "grip_failure") and v > 1)
            ):
                raise ValueError("invalid disturbance " + k)
        if self.plant > 0.010:
            raise ValueError("plant displacement exceeds sticker radius")


CLEAN = Noise(**{k: 0.0 for k in vars(Noise()) if k != "forced"})


class Draws:
    """Independent streams, keyed by team role and physical channel, shared by policies."""

    def __init__(self, seed, role, side, forced):
        self.prefix = f"{seed}/{role}/"
        self.streams = {}
        self.count = Counter()
        self.side = side
        self.forced = forced

    def rng(self, key):
        if key not in self.streams:
            self.streams[key] = random.Random(self.prefix + key)
        return self.streams[key]

    def hit(self, key, p):
        self.count[key] += 1
        value = self.rng(key).random()
        return (self.side, key, self.count[key]) in self.forced or value < p

    def normal(self, key, sigma):
        return self.rng(key).gauss(0.0, sigma)

    def disk(self, key, radius):
        rng = self.rng(key)
        a, r = rng.random() * math.tau, math.sqrt(rng.random()) * radius
        return r * math.cos(a), r * math.sin(a)


@dataclass
class Action:
    name: str
    duration: float
    path: list | tuple
    lane: int | None = None
    ball: int | None = None
    at: float = 0.0
    miss: float | None = None
    notes: dict = field(default_factory=dict)

    @property
    def end(self):
        return self.at + self.duration

    def fraction(self, now):
        # Subtracting a large start time can otherwise give 0.99999999999999
        # on completion. A completed move must land on the actual waypoint.
        if now >= self.end:
            return 1.0
        return max(0.0, (now - self.at) / self.duration)


class YieldTrench(Exception):
    pass


class Stopped(Exception):
    pass


def still(pose):
    return ((0.0, *pose), (1.0, *pose))


@lru_cache(maxsize=4096)
def certified(path):
    return path_clearance(path)


def score_view(board):
    return [board.score(s).total for s in TEAMS]


class Agent:
    def __init__(self, game, side, policy, draw):
        self.game, self.side, self.policy, self.draw = game, side, policy, draw
        self.board = game.board
        self.me = self.board.teams[side]
        self.other = self.board.teams[1 - side]
        self.noise = game.noise
        self.pose = START
        self.index = 0
        self.seen = set()
        self.extra_banked = 0
        self.blocked = set()
        self.events = Counter()
        self.timing = Counter()
        self.finish = None
        self.first_score = None
        self.last_score = None
        self.min_gap = math.inf
        self.action = None
        self.process = self.run()
        self.delay = 1 + abs(self.draw.normal("friction", self.noise.friction_sd))
        self.step_count = 0
        self.watch_spent = False
        self.wait_spent = False

    @property
    def left(self):
        return END - self.game.now

    def mark(self, kind, **details):
        self.events[kind] += 1
        self.game.note(self.side, kind, **details)

    def wait(self, name, seconds, i=None, ball=None, **notes):
        if self.policy.factors:
            if name in ("repick", "pickup"):
                seconds *= self.policy.factors["pickup"]
            elif name in ("camp_stow", "resume_arm", "reload_place"):
                seconds *= self.policy.factors["camp_stow"]
        return Action(name, seconds, still(self.pose), i, ball, notes=notes)

    def motion(self, name, duration, path, i=None, ball=None, *, align=False, offset=0.0):
        if duration < 1e-6:
            return
        if (
            math.dist(self.pose[:2], path[0][1:3]) > 0.003
            or abs(math.remainder(self.pose[2] - path[0][3], 360)) > 0.1
        ):
            raise AssertionError((name, self.pose, path[0]))
        gap = certified(tuple(tuple(row) for row in path)) - 0.00025
        # Conservative swept bound after a sampled tracking error. This is not
        # a measured collision. Omit the lateral stress on the fixed start jig.
        drift = abs(self.draw.normal("slip", self.noise.drift_sd))
        yaw = math.radians(abs(self.draw.normal("yaw", self.noise.yaw_deg)))
        error = 0 if align else drift + 2 * RADIUS * math.sin(min(math.pi, yaw) / 2)
        if i is not None and gap - error < 0.020 and self.policy.recover:
            self.mark("clearance_brake", lane=i)
            yield self.wait("recenter", 1.40, i)
            error *= 0.35
        reserve = gap - error - offset
        if i is not None and name in ("home_grasp", "enter", "transport", "dock", "exit", "yield"):
            self.min_gap = min(self.min_gap, reserve)
        if reserve <= 0:
            self.mark("wood_bound", lane=i)
            raise Stopped("wood_bound")
        if i is not None and reserve < 0.020:
            self.mark("near_wall", lane=i)
        if self.policy.factors and name in ("fetch", "deposit"):
            duration *= self.policy.factors[name + str(ball)]
        yield Action(name, duration * self.delay * self.policy.pace, path, i, ball, miss=reserve)

    def move_to(self, name, goal, i=None, ball=None):
        dt, path = transit(self.pose, tuple(goal), self.policy.blend)
        yield from self.motion(name, dt, path, i, ball)

    def verify_full(self, i):
        # No fresh pose means no new commitment. Only model a transient wait
        # before the action. An actual stop never causes a simulated restart.
        if not self.draw.hit("full_gap", self.noise.full_gap):
            return
        self.mark("full_gap", lane=i)
        outage = self.draw.rng("gap_time").uniform(0.15, 3.8)
        budget = 3.5 if self.policy.recover else 0.75
        yield self.wait("wait_full", min(budget, outage), i)
        if outage > budget:
            self.mark("full_lost", lane=i)
            raise Stopped("full_lost")
        self.mark("full_recovered", lane=i)

    def acquire(self, ball, base_time):
        """Color and pose observation, one suction at a time, then bounded re-observation."""
        p = self.policy
        target = COURSE["plants"][str(ball)]
        for attempt in range(p.retries + 1):
            if attempt:
                yield self.wait("rescan", 0.85, ball=ball)
            if self.draw.hit("occlusion", self.noise.occlusion):
                self.mark("occluded", ball=ball)
                yield self.wait("color_wait", 1.15, ball=ball)
                continue
            # Only re-target a ball that is still in a local search window.
            delta = math.dist(self.me.floor[ball], target)
            if delta > 0.06:
                self.mark("out_of_reach", ball=ball)
                break
            residual = math.hypot(
                self.draw.normal("camera", self.noise.vision_sd),
                self.draw.normal("camera", self.noise.vision_sd),
            )
            miss = (
                self.draw.hit("deflect", self.noise.deflect)
                or residual + (0.10 * delta if not attempt else 0) > 0.005
            )
            if attempt or base_time:
                yield self.wait(
                    "repick" if attempt else "pickup",
                    (LOAD_TIME if attempt else base_time) * p.pace,
                    ball=ball,
                )
            self.me.touched = True
            if miss:
                self.mark("deflected", ball=ball)
                dx, dy = self.draw.disk("bounce", 0.075)
                self.me.floor[ball] = (target[0] + dx, target[1] + dy)
                continue
            self.me.catch(ball)
            if self.draw.hit("drop", self.noise.drop):
                self.mark("dropped", ball=ball)
                dx, dy = self.draw.disk("fall", 0.080)
                self.me.drop((target[0] + dx, target[1] + dy))
                continue
            self.mark("recovered_ball" if attempt else "caught", ball=ball)
            return True
        self.mark("skip_ball", ball=ball)
        return False

    def store_ball(self, number, offset, *, settled=False):
        # Position is stored in the fixed field frame. Never use the actual
        # camp or front as a moving coordinate origin for release commands.
        off = math.hypot(
            self.draw.normal("camp_xy", self.noise.release_sd),
            offset + self.draw.normal("camp_xy", self.noise.release_sd),
        )
        if self.me.held != number:
            raise ValueError("wrong ball at camp")
        if off + BALL + 0.005 < RIM:
            if settled:
                self.me.bank()
                self.mark("banked", ball=number)
            else:
                # Camera case 32 overlaps the next fetch with the drop. The
                # credit only exists once the ball has had time to settle.
                self.me.settling.add(number)
                self.me.held = None
                self.game.confirmations.append((self.game.now + 0.6, self.side, number))
        else:
            self.me.drop((1.60, 3.36))
            self.mark("camp_miss", ball=number)

    def opening_ball(self, ball):
        """Fetch and deposit already overlap base/arm axes in camera case 32."""
        fetch, drop = SETS[ball]
        yield from self.motion("fetch", fetch["seconds"], fetch["path"], ball=ball)
        yield from self.acquire(ball, 0.0)
        # Keep the pre-checked return movement even if the pickup failed.
        yield from self.motion("deposit", drop["seconds"], drop["path"], ball=ball)
        if self.me.held is not None:
            self.mark("camp_release", ball=ball)
            offset = OPENING["physical_releases"][self.index]["center_offset_mm"] / 1000
            self.store_ball(ball, offset)
        self.index += 1

    def next_supply(self):
        return next((n for n in self.policy.supplies if n not in self.seen and n in self.me.floor), None)

    def pickup_extra(self):
        ball = self.next_supply()
        if ball is None:
            return False
        self.seen.add(ball)
        # The short pickup assumes all four adjacent opening plants are clear.
        # A missed ball invalidates that geometry. Use the long approach.
        near = self.policy.near and not any(n in self.me.floor for n in SUPPLIES)
        if self.policy.near and not near:
            self.mark("long_route", ball=ball)
        yield from self.move_to("supply_approach", column_pose(ball, near), ball=ball)
        return (yield from self.acquire(ball, LOAD_TIME))

    def refill_credit(self):
        # One additional ground pickup, return through the lower gap to the
        # known Red11 release pose, stow again. No free credit after a loss.
        if self.me.held is None and not (yield from self.pickup_extra()):
            return
        ball = self.me.held
        last = SETS[11][-1]
        yield from self.move_to("reload_drive", last["path"][-1][1:], ball=ball)
        yield self.wait("reload_place", (last["stow_s"] + 0.25) * self.policy.pace, ball=ball)
        yield self.wait("camp_settle", 1.0, ball=ball)
        self.store_ball(ball, 0.082, settled=True)
        self.extra_banked += 1
        yield self.wait("camp_stow", last["stow_s"] * self.policy.pace, ball=ball)

    def retreat(self, i, forced=False):
        self.board.fronts[i].contacts.discard(self.side)
        g = lane(self.side, i)
        # Straight retreat has priority over all other actions. A contested
        # front cannot advance while the losing robot is still in its lane.
        end = g["stage"] if forced else g["exit"]
        dt, path = travel([self.pose, end])
        if dt > 0:
            yield from self.motion("yield" if forced else "exit", dt, path, i)
        self.me.in_lane = None
        self.me.in_head = False
        self.mark("left_trench", lane=i)

    def sortie(self, i, load):
        p, me, s = self.policy, self.me, self.side
        g = lane(s, i)
        if load and me.held is None:
            yield from self.pickup_extra()
        yield from self.move_to("to_gate", g["stage"], i)
        f = self.board.fronts[i]
        if p.stage_wait and self.other.in_lane == i and (f.holder == 1 - s or f.inside(1 - s)):
            bound = max(x for x, _ in transform(self.pose, STOWED))
            if bound >= g["mouth"] or me.in_lane is not None:
                raise AssertionError("waiting position must be outside the opponent's lane")
            self.mark("staging", lane=i)
            until = self.game.now + p.stage_wait
            while self.other.in_lane == i and not p.can_approach(self.board, s, i) and self.game.now < until:
                yield self.wait("outside", min(0.25, until - self.game.now), i)
            if self.other.in_lane == i and not p.can_approach(self.board, s, i):
                self.mark("staging_timeout", lane=i)
                self.blocked.add(i)
                return
        if p.confirmation_s and f.inside(1 - s):
            # Exogenous time cost only. It supplies no estimate of lift/exit.
            yield self.wait("confirm_head", p.confirmation_s, i)
        yield from self.verify_full(i)
        if self.draw.hit("stuck", self.noise.stuck):
            self.mark("stuck", lane=i)
            yield self.wait("progress_check", 1.0, i)
            if not p.recover:
                raise Stopped("stuck")
            self.blocked.add(i)
            self.mark("reroute", lane=i)
            return
        f = self.board.fronts[i]
        if not p.can_approach(self.board, s, i):
            self.mark("gate_busy", lane=i)
            return
        retake = f.inside(1 - s)
        # Neither calibrated approach represents a failed placement outside
        # the head. Never "snap" a displaced basket back to the centre.
        if not retake and abs(f.pos[0] - 3.5) > 1e-5:
            self.blocked.add(i)
            self.mark("unknown_dock", lane=i)
            return
        me.in_lane = i
        # Own-head recapture: stay upstream of the mouth and lift first.
        correction = 0.0
        if retake:
            if self.other.in_lane == i:
                self.mark("early_approach", lane=i)
            home = rotate(s, f.pos)
            correction = math.hypot(home[0] - 2.162, home[1] - g["y"])
            dt, path = travel([self.pose, g["retake_grasp"]])
            yield from self.motion("home_grasp", dt, path, i, offset=correction)
            yield self.wait("rim_localize", 0.35 + correction / 0.12, i)
        else:
            yield self.wait("presteer", g["presteer"] * p.pace, i)
            yield from self.motion("enter", g["entry_s"], g["entry"], i)
        yield from self.verify_full(i)
        steps, pre = timing(g, p.turn, p.slow, p.factors)
        if p.rim_delay:
            yield self.wait("observe_rim", p.rim_delay, i)
        yield self.wait("pregrasp", pre * p.pace, i)
        for attempt in range(1 + p.retries):
            f.contacts.add(s)
            yield self.wait("grip", steps["close_on_rim"] * p.pace, i)
            if not self.draw.hit("grip_failure", self.noise.grip_failure):
                break
            f.contacts.discard(s)
            self.mark("missed_rim", lane=i)
            yield self.wait("open_grip", steps["release_rim"] * p.pace, i)
        else:
            self.blocked.add(i)
            yield from self.retreat(i, True)
            return
        if retake and self.other.in_lane == i:
            # Q&A R2-605 allows simultaneous contact with a grounded front.
            # Never lift through their grip or an ongoing supply transfer.
            rival = self.game.players[1 - s]
            while self.other.in_lane == i:
                if rival.action is None:
                    raise Stopped("lane_not_clear")
                if 1 - s not in f.contacts and rival.action.name not in (
                    "over_front",
                    "front_settle",
                    "retract_front",
                ):
                    break
                yield self.wait("wait_release", 0.1, i)
            if self.other.in_lane == i:
                self.mark("early_lift", lane=i)
        self.board.lift(s, i)
        self.mark("retake" if retake else "lift", lane=i)
        if self.other.in_lane == i:
            self.game.displace(1 - s, i)
        yield self.wait("raise", steps["lift_front"] * p.pace, i)
        if self.other.in_lane == i:
            rival = self.game.players[1 - s]
            if not rival.action or rival.action.name not in ("yield", "exit"):
                raise Stopped("lane_not_clear")
            yield self.wait("let_exit", max(0.001, rival.action.end - self.game.now + 0.01), i)
        if self.other.in_lane == i:
            raise Stopped("lane_not_clear")
        yield from self.verify_full(i)
        dt, path = travel([self.pose, g["place"]])
        me.in_head = True
        yield from self.motion("transport", dt, path, i, offset=correction)
        # A front stays in its own trench. Both ends of the straight transfer
        # must lie in the same eroded rectangle. Do not drag a placed front.
        dx = self.draw.normal("place_x", self.noise.placement_sd)
        dy = self.draw.normal("place_y", self.noise.placement_sd)
        target = g["target"]
        landed = rotate(s, (target[0] + dx, target[1] + dy))
        if not f.in_trench(landed):
            self.mark("trench_limit", lane=i)
            raise Stopped("trench_limit")
        yield self.wait("lower", steps["lower_front"] * p.pace, i)
        self.board.land(s, i, landed)
        self.mark("grounded", lane=i)
        yield self.wait("release_grip", steps["release_rim"] * p.pace, i)
        f.contacts.remove(s)
        if f.awarded(s):
            if self.first_score is None:
                self.first_score = self.game.now
            self.last_score = self.game.now
            self.mark("placed", lane=i)
        else:
            self.mark("outside_head", lane=i)
            self.blocked.add(i)
        yield self.wait("stow", steps["stow_with_supply"] * p.pace, i)
        if me.held is not None and f.awarded(s):
            dock = g["turn_dock" if p.turn else "dock"]
            dt, path = travel([self.pose, dock])
            yield from self.motion("dock", max(dt, steps["turn_for_drop"]), path, i)
            yield self.wait("over_front", steps["catcher_over_front"] * p.pace, i)
            ball = me.held
            # Field-fixed release, without recentering on truth after placement.
            miss = math.hypot(
                dx + g["release_offset"] + self.draw.normal("release", self.noise.release_sd),
                dy + self.draw.normal("release", self.noise.release_sd),
            )
            yield self.wait("front_settle", 1.35, i, ball)
            if miss + BALL + 0.005 < RIM:
                self.board.deposit(s, i)
                self.mark("filled", lane=i, ball=ball)
            else:
                me.drop((target[0] - 0.20, target[1]))
                self.mark("front_miss", lane=i, ball=ball)
            yield self.wait("retract_front", steps["stow_arm"] * p.pace, i)
            # Clear the head with the entire stowed robot, not just its centre.
            # The extra withdrawal is charged only for the final possession.
            if all(b.awarded(s) and b.count(s) for b in self.board.fronts):
                away = (self.pose[0] - 0.15, self.pose[1], self.pose[2])
                dt, path = travel([self.pose, away])
                yield from self.motion("clear_head", dt, path, i)
                if max(x for x, _ in transform(self.pose, STOWED)) < g["head"][0]:
                    self.me.in_head = False
                    self.mark("clear_head", lane=i)
                    self.finish = "possession"
                    return
        yield from self.retreat(i)

    def run(self):
        if self.policy is None:
            self.finish = "idle"
            return
        p = self.policy
        try:
            for j, a in enumerate(PUSH):
                yield from self.motion(a["phase"], a["seconds"], a["path"], align=j == 0)
                self.me.touched = True
            for n, xy in OPENING["pushed"].items():
                self.me.floor[int(n)] = tuple(xy)
            while self.left > 0:
                if self.finish == "possession":
                    return
                if not self.me.credit:
                    if self.me.held is not None or self.index >= len(SUPPLIES):
                        if self.extra_banked >= p.extra or (
                            self.me.held is None and self.next_supply() is None
                        ):
                            self.finish = "out_of_credits"
                            return
                        yield from self.refill_credit()
                    else:
                        if self.index:
                            prev = SETS[SUPPLIES[self.index - 1]][-1]
                            yield from self.move_to("back_to_camp", BEFORE[self.index])
                            yield self.wait("resume_arm", prev["stow_s"] * p.pace)
                        target = min(4, self.index + ((p.refill or p.bank) if self.index else p.bank))
                        while self.index < target:
                            yield from self.opening_ball(SUPPLIES[self.index])
                        yield self.wait("camp_settle", OPENING["post_release"])
                        last = SETS[SUPPLIES[self.index - 1]][-1]
                        yield self.wait("camp_stow", last["stow_s"] * p.pace)
                    if not self.me.credit:
                        continue
                if (
                    self.me.credit == 1
                    and p.reserve
                    and self.index == 4
                    and self.left > p.reserve
                    and (self.extra_banked >= p.extra or self.next_supply() is None)
                ):
                    yield self.wait("reserve", self.left - p.reserve)
                if self.me.credit == 1 and p.wait and not self.wait_spent:
                    self.wait_spent = True
                    if self.left > p.wait + 20:
                        yield self.wait("delay", p.wait)
                if p.priority == "watch" and self.me.credit == 1 and not self.watch_spent:
                    self.watch_spent = True
                    # Observe the opponent's last commitment without entering its trench.
                    limit = self.game.now + min(20, max(0, self.left - 28 * p.pace))
                    while (
                        self.game.now < limit
                        and (self.other.credit or self.other.in_lane is not None)
                        and not any(f.inside(1 - self.side) for f in self.board.fronts)
                    ):
                        yield self.wait("watch", min(0.5, limit - self.game.now))
                decision = p.choose(self.board, self.side, self.pose, self.left, self.blocked)
                if not decision:
                    if self.game.players[1 - self.side].action and not all(
                        k in self.blocked for k in range(4)
                    ):
                        yield self.wait("wait_lane", 0.5)
                        continue
                    self.finish = "no_route"
                    return
                i, load = decision
                self.mark("target", lane=i, load=load)
                try:
                    yield from self.sortie(i, load)
                except YieldTrench:
                    self.mark("forced_exit", lane=i)
                    yield from self.retreat(i, True)
            self.finish = "clock"
        except Stopped as exc:
            self.finish = str(exc)
            self.mark("stopped", reason=self.finish)


class Match:
    def __init__(self, policy, opponent, seed, side=0, noise=Noise(), trace=False):
        if side not in TEAMS or setup_gap(START) <= 0:
            raise ValueError("invalid team or initial envelope")
        self.now = 0.0
        self.side = side
        self.noise = noise
        self.seed = seed
        self.trace = trace
        self.events = []
        self.confirmations = []
        self.moves = [[], []]
        self.frames = []
        self.order = (side, 1 - side) if (seed // 2) % 2 == 0 else (1 - side, side)
        streams = [Draws(seed, int(s != side), s, noise.forced) for s in TEAMS]
        floors = []
        for rng in streams:
            floor = {}
            for number, (x, y) in COURSE["plants"].items():
                dx, dy = rng.disk("plant", noise.plant)
                floor[int(number)] = (x + dx, y + dy)
            floors.append(floor)
        self.board = Board(floors)
        self.players = [Agent(self, s, policy if s == side else opponent, streams[s]) for s in TEAMS]

    def note(self, s, name, **info):
        if self.trace:
            self.events.append(dict(t=self.now, s=s, kind=name, **info))

    def frame(self):
        if not self.trace:
            return
        self.frames.append(
            {
                "t": self.now,
                "score": score_view(self.board),
                "teams": [
                    {
                        "bank": len(t.camp),
                        "lifts": t.lifts,
                        "held": t.held,
                        "floor": {n: rotate(s, p) for n, p in t.floor.items()},
                        "lane": t.in_lane,
                    }
                    for s, t in enumerate(self.board.teams)
                ],
                "fronts": [{"p": f.pos, "held": f.holder, "balls": list(f.balls)} for f in self.board.fronts],
            }
        )

    def advance(self, p, interrupt=False):
        try:
            a = p.process.throw(YieldTrench()) if interrupt else next(p.process)
        except StopIteration:
            p.action = None
            return
        p.step_count += 1
        if p.step_count > 1000 or a.duration <= 0 or not math.isfinite(a.duration):
            raise AssertionError("non-progressing decision loop")
        a.at = self.now
        p.action = a
        p.me.withdrawing = a.name in ("exit", "yield")

    def close(self, p):
        a = p.action
        f = a.fraction(self.now)
        p.pose = sample(a.path, f)
        p.timing[a.name] += self.now - a.at
        if self.trace:
            rows = [[t, *rotate(p.side, pose)] for t, *pose in a.path if t < f]
            rows.append([f, *rotate(p.side, p.pose)])
            self.moves[p.side].append(
                {
                    "t": a.at,
                    "end": self.now,
                    "duration": a.duration,
                    "name": a.name,
                    "i": a.lane,
                    "ball": a.ball,
                    "path": rows,
                    "wall": a.miss,
                }
            )
        p.action = None
        p.me.withdrawing = False

    def displace(self, side, i):
        p = self.players[side]
        if p.action is None or p.action.name in ("exit", "yield"):
            return
        self.close(p)
        self.advance(p, interrupt=True)

    def play(self):
        for s in self.order:
            self.advance(self.players[s])
        self.frame()
        winner = None
        while self.now < END:
            pending = [self.players[s] for s in self.order if self.players[s].action]
            if self.confirmations:
                event = min(self.confirmations)
                if event[0] <= min([END] + [p.action.end for p in pending]):
                    self.confirmations.remove(event)
                    self.now, s, number = event
                    team = self.board.teams[s]
                    team.settling.remove(number)
                    team.camp.add(number)
                    self.players[s].mark("banked", ball=number)
                    self.frame()
                    continue
            if not pending:
                break
            p = min(pending, key=lambda t: t.action.end)
            if p.action.end > END:
                break
            self.now = p.action.end
            self.close(p)
            self.advance(p)
            if self.trace:
                self.board.validate()
            self.frame()
            for s in TEAMS:
                if self.board.possession(s):
                    winner = s
                    break
            if winner is not None:
                break
        early = winner is not None
        if not early:
            self.now = END
        for p in self.players:
            if p.action:
                p.finish = ("possession:" if early else "deadline:") + p.action.name
                self.close(p)
        self.board.validate()
        self.frame()
        if winner is None:
            winner = self.board.winner()
        return {
            "seed": self.seed,
            "side": self.side,
            "time": self.now,
            "winner": winner,
            "early": early,
            "players": [self.stats(s) for s in TEAMS],
        }

    def stats(self, side):
        p = self.players[side]
        score = self.board.score(side)
        return {
            "name": p.policy.name if p.policy else "idle",
            "finish": p.finish,
            "points": score.total,
            "abcd": [score.a, score.b, score.c, score.d],
            "fouls": score.fouls,
            "bank": len(p.me.camp),
            "lifts": p.me.lifts,
            "first": p.first_score,
            "last": p.last_score,
            "events": dict(p.events),
            "gap_mm": None if not math.isfinite(p.min_gap) else round(1000 * p.min_gap, 2),
            "timing": {k: round(v, 4) for k, v in p.timing.items()},
        }

    def replay(self):
        if not self.trace:
            raise ValueError("enable trace")
        return {"actions": self.moves, "states": self.frames, "events": self.events}
