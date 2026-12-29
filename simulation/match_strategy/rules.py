"""Small event referee for the local Rule 2.00 / Q&A 1.00 game model.

A supply is always in exactly one location. Front contents belong to the
basket, not to the team that last transported it.
"""

from dataclasses import dataclass, field

from .geometry import LANES, RIM, WIDTH, lane, rotate

END = 180.0
RED, BLUE = 0, 1
TEAMS = (RED, BLUE)
JUDGE = -1


@dataclass
class Team:
    floor: dict
    camp: set = field(default_factory=set)
    held: int | None = None
    settling: set = field(default_factory=set)
    touched: bool = False
    lifts: int = 0
    fouls: int = 0
    in_lane: int | None = None
    in_head: bool = False
    withdrawing: bool = False

    @property
    def credit(self):
        return len(self.camp) - self.lifts

    def catch(self, number):
        if self.held is not None or number not in self.floor:
            raise ValueError("require one available supply")
        self.touched = True
        self.held = number
        del self.floor[number]

    def drop(self, local_position):
        if self.held is None:
            raise ValueError("empty catcher")
        self.floor[self.held] = local_position
        self.held = None

    def bank(self):
        if self.held is None:
            raise ValueError("no supply to store")
        self.camp.add(self.held)
        self.held = None


@dataclass
class Front:
    i: int
    pos: tuple
    holder: int | None = None
    contacts: set = field(default_factory=set)
    balls: list = field(default_factory=list)

    def in_trench(self, pos):
        g = LANES[self.i]
        x, y = pos
        return g["mouth"] + RIM <= x <= WIDTH - g["mouth"] - RIM and g["min_y"] + RIM <= y <= g["max_y"] - RIM

    def inside(self, side):
        """Opponent's head zone, whole projection including the rim."""
        x, y = rotate(side, self.pos)
        g = lane(side, self.i)
        return g["head"][0] + RIM <= x <= g["head"][1] - RIM and g["min_y"] + RIM <= y <= g["max_y"] - RIM

    def awarded(self, side):
        # Q&A R2.7-505, R2.8-611: the other robot merely touching
        # the grounded front does not neutralize an existing score.
        return self.holder is None and side not in self.contacts and self.inside(side)

    def count(self, side):
        return sum(owner == side for owner, _ in self.balls)


@dataclass(frozen=True)
class Score:
    a: int
    b: int
    c: int
    d: int
    bonus: int
    fouls: int

    @property
    def total(self):
        return self.a + self.b + self.c + self.d + self.bonus

    def key(self):
        return self.total, self.d, self.c, self.b, self.a, -self.fouls


class Board:
    def __init__(self, floors):
        self.teams = [Team(dict(f)) for f in floors]
        self.fronts = [Front(i, (WIDTH / 2, g["y"])) for i, g in enumerate(LANES)]
        self.initial = tuple(set(f) for f in floors)

    def score(self, side):
        player = self.teams[side]
        held = [f for f in self.fronts if f.awarded(side)]
        return Score(
            5 * int(player.touched),
            5 * bool(player.camp),
            20 * len(held),
            5 * sum(f.count(side) for f in held),
            5 * self.teams[1 - side].fouls,
            player.fouls,
        )

    def possession(self, side):
        return not self.teams[side].in_head and all(f.awarded(side) and f.count(side) for f in self.fronts)

    def winner(self):
        if self.possession(RED):
            return RED
        if self.possession(BLUE):
            return BLUE
        a, b = (self.score(s).key() for s in TEAMS)
        return RED if a > b else BLUE if b > a else JUDGE

    def lift(self, side, i):
        player, f = self.teams[side], self.fronts[i]
        if (
            player.credit <= 0
            or player.in_lane != i
            or side not in f.contacts
            or f.holder is not None
            or any(b.holder == side for b in self.fronts)
        ):
            raise ValueError("unavailable front or lift credit")
        player.lifts += 1
        f.holder = side

    def land(self, side, i, position):
        f = self.fronts[i]
        if f.holder != side or not f.in_trench(position):
            raise ValueError("front cannot be placed here")
        f.pos = tuple(position)
        f.holder = None

    def deposit(self, side, i):
        actor, f = self.teams[side], self.fronts[i]
        # This planner deliberately waits until the gripper has released.
        if actor.held is None or not f.awarded(side) or actor.in_lane != i:
            raise ValueError("unconfirmed deposit")
        f.balls.append((side, actor.held))
        actor.held = None

    def validate(self):
        for s, p in enumerate(self.teams):
            objects = (
                list(p.floor)
                + list(p.camp)
                + list(p.settling)
                + [n for f in self.fronts for k, n in f.balls if k == s]
            )
            if p.held is not None:
                objects.append(p.held)
            if p.credit < 0 or set(objects) != self.initial[s] or len(set(objects)) != len(objects):
                raise AssertionError("illegal lift count or duplicate/missing supply")
            if sum(f.holder == s for f in self.fronts) > 1:
                raise AssertionError("more than one front")
        for f in self.fronts:
            if not f.in_trench(f.pos) or (f.holder is not None and f.holder not in f.contacts):
                raise AssertionError("invalid front")
