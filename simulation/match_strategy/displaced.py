"""Offline retake geometry for an observed, stationary front.

Plans in the team's west-facing field frame, in metres and CAD degrees.
Only a measured centre goes into the plan. The scorer has private access
to truth to expose miss distance and transport errors.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

from .geometry import LANES, RADIUS, RIM, WIDTH, clearance, rotate, trapezoid, travel

PAD = 0.005
SPIN_V, SPIN_A = 0.85, 1.1
METHODS = ("fixed", "slide", "pivot")
LOOK_BACK = 0.16


def look_path(g):
    """Survey at rest. Both 180° turns follow the same arc in opposite directions."""
    x, y, a = g["stage"]
    gate = (x, y, a)
    look = (x, y, a - 180.0)
    return (gate, look, (x - LOOK_BACK, y, a - 180.0), look, gate)


def look_time(g):
    # Three 25 ms scans. Processing, manual observation and re-lock are extra.
    return travel(look_path(g))[0] + 3 * 0.025


def turn(xy, angle):
    c, s = math.cos(angle), math.sin(angle)
    return (c * xy[0] - s * xy[1], s * xy[0] + c * xy[1])


def plus(x, y):
    return x[0] + y[0], x[1] + y[1]


def minus(x, y):
    return x[0] - y[0], x[1] - y[1]


def home(g):
    return WIDTH - sum(g["head"]) / 2, g["y"]


def trench_gap(g, pos):
    x, y = pos
    return min(x - g["mouth"], WIDTH - g["mouth"] - x, y - g["min_y"], g["max_y"] - y) - RIM


def head_gap(g, pos):
    x, y = pos
    return min(x - g["head"][0], g["head"][1] - x, y - g["min_y"], g["max_y"] - y) - RIM


def interval_extrema(center, vector, start, end):
    """Endpoints plus all interior coordinate extrema of a rigidly carried circle."""
    lo, hi = sorted([math.atan2(vector[1], vector[0]) + a for a in (start, end)])
    radius = math.hypot(*vector)
    seq = [lo, hi] + [
        k * math.pi / 2 for k in range(math.ceil(2 * lo / math.pi), math.floor(2 * hi / math.pi) + 1)
    ]
    return [plus(center, (radius * math.cos(a), radius * math.sin(a))) for a in seq]


@dataclass(frozen=True)
class RecoveryPath:
    index: int
    method: str
    source: tuple
    pickup: tuple
    aligned: tuple
    angle: float
    approach_s: float
    reset_s: float
    carry_s: float
    wood_m: float

    @property
    def g(self):
        return LANES[self.index]

    @property
    def time(self):
        return self.approach_s + self.reset_s + self.carry_s

    def basket_at(self, pose, start=None):
        initial = self.source if start is None else start
        angle = math.radians(pose[2] - self.pickup[2])
        return plus(pose, turn(minus(initial, self.pickup), angle))

    def swept_front_gap(self, start):
        g = self.g
        points = [start, self.basket_at(self.aligned, start), self.basket_at(g["place"], start)]
        if self.angle:
            points.extend(interval_extrema(self.pickup, minus(start, self.pickup), 0.0, -self.angle))
        return min(trench_gap(g, p) for p in points)

    def allowed(self, uncertainty=0.0):
        """Reserve a radial uncertainty envelope. No access to the true front."""
        if not math.isfinite(uncertainty) or uncertainty < 0:
            raise ValueError("invalid observation bound")
        need = PAD + uncertainty
        return (
            self.wood_m >= PAD - 1e-9
            and self.swept_front_gap(self.source) >= need - 1e-9
            and head_gap(self.g, self.basket_at(self.g["place"])) >= need - 1e-9
        )

    def errors(self, truth):
        # Numerical TCP model: a radial normal to the near lip. The actual
        # jaw capture window is not known. Evaluate the residual two ways.
        delta = turn(minus(truth, self.source), -self.angle)
        normal = RIM + delta[0]
        return {
            "radial_mm": 1000 * abs(math.hypot(normal, delta[1]) - RIM),
            "tangent_deg": abs(math.degrees(math.atan2(delta[1], normal))),
            "xy_mm": math.hypot(*delta) * 1000,
            "head_mm": head_gap(self.g, self.basket_at(self.g["place"], truth)) * 1000,
            "front_mm": self.swept_front_gap(truth) * 1000,
        }


@lru_cache(maxsize=16384)
def route(index, observed, method="pivot"):
    if not (
        0 <= index < 4 and method in METHODS and len(observed) == 2 and all(map(math.isfinite, observed))
    ):
        raise ValueError("expected a lane, an observed XY and a retake method")
    g = LANES[index]
    source = home(g) if method == "fixed" else observed
    if trench_gap(g, source) < -1e-8 or source[0] >= g["head"][0] + RIM - 1e-8:
        raise ValueError("outside the matching trench or already fully inside the far head")
    start, placed = tuple(g["stage"]), tuple(g["place"])
    # Keep the wrist joint targets from the verified rim handoff. Yawing
    # rotates both the grip and its normal around the same base origin.
    v = minus(g["target"], placed)
    if method == "pivot":
        base_y = g["retake_grasp"][1]
        angle = math.asin((source[1] - base_y) / math.hypot(*v)) - math.atan2(v[1], v[0])
        if abs(angle) < 1e-9:
            angle = 0.0
    else:
        angle = 0.0
    pickup = (*minus(source, turn(v, angle)), -90.0 + math.degrees(angle))
    aligned = (pickup[0], g["retake_grasp"][1], -90.0)
    # For the pivot all poses have the same Y. The entire low CAD disk
    # lies inside the uninterrupted corridor. Exact swept hull for translation.
    if method == "pivot":
        wood = min(g["stage"][1], aligned[1]) - g["min_y"] - RADIUS
        wood = min(wood, g["max_y"] - max(g["stage"][1], aligned[1]) - RADIUS)
    else:
        wood = min(clearance(start, pickup), clearance(pickup, aligned), clearance(aligned, placed))
    return RecoveryPath(
        index,
        method,
        source,
        pickup,
        aligned,
        angle,
        max(trapezoid(math.dist(start[:2], pickup[:2])), trapezoid(abs(angle), 1.5, 3.0)),
        max(trapezoid(abs(pickup[1] - aligned[1])), trapezoid(abs(angle), SPIN_V, SPIN_A)),
        trapezoid(math.dist(aligned[:2], placed[:2])),
        wood,
    )


def measured_route(side, global_lane, field_xy, method="pivot"):
    """blue is a 180° rotation, never a reflection of the arm."""
    if side not in (0, 1) or global_lane not in range(4):
        raise ValueError("invalid side or lane")
    return route(3 - global_lane if side else global_lane, rotate(side, field_xy), method)
