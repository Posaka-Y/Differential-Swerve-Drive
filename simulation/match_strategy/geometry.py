"""Field geometry, continuous CAD-footprint checks and reusable motion primitives.

Metres, seconds, positive counter-clockwise CAD degrees. Planning is in the
west team's frame. Rotate a whole scene by 180° for the east team: the same
physical robot must not turn into a mirror image.
"""

from __future__ import annotations

import itertools
import json
import math
from functools import lru_cache
from pathlib import Path

COURSE = json.loads(Path(__file__).with_name("course.json").read_text())
WIDTH, HEIGHT = 7.0, 6.924
MID = HEIGHT / 2
RIM, BALL = COURSE["rim"], COURSE["ball_radius"]
WALLS = COURSE["walls"]
LANES = COURSE["lanes"]
LOW = COURSE["hulls"]["low"]
STOWED = COURSE["hulls"]["stowed"]
RADIUS = max(math.hypot(*v) for v in LOW)
SPEED, ACCEL = COURSE["speed"], COURSE["accel"]
OPENING = COURSE["opening"]
START = tuple(OPENING["actions"][0]["path"][0][1:])
COLUMN = 0.56


def rotate(side, pose):
    """Involution between team-local and field coordinates, modulo a full turn."""
    if side == 0:
        return tuple(pose)
    x, y, *heading = pose
    # Preserve the sign of exactly 180° turns when rotating an entire path.
    return (WIDTH - x, HEIGHT - y, *(a + 180 for a in heading))


def lane(side, index):
    return LANES[3 - index if side else index]


def transform(pose, hull=LOW):
    x, y, a = pose
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return [(x + c * u - s * v, y + s * u + c * v) for u, v in hull]


def hull_of(points):
    p = sorted(set(points))

    def half(ordered):
        h = []
        for x, y in ordered:
            while len(h) > 1:
                a, b = h[-2]
                c, d = h[-1]
                if (c - a) * (y - b) > (d - b) * (x - a):
                    break
                h.pop()
            h.append((x, y))
        return h

    return half(p)[:-1] + half(reversed(p))[:-1]


def bounds(poly):
    x, y = zip(*poly)
    return min(x), min(y), max(x), max(y)


def project_gap(poly, rect):
    """Exact Euclidean separation of a convex polygon and a rectangle. Zero includes overlap."""
    left, bottom, right, top = rect
    corners = ((left, bottom), (left, top), (right, top), (right, bottom))
    x0, y0, x1, y1 = bounds(poly)
    separated = x1 < left or x0 > right or y1 < bottom or y0 > top
    best = math.inf
    a, b = poly[-1]
    for x, y in poly:
        best = min(best, max(left - x, x - right, 0) ** 2 + max(bottom - y, y - top, 0) ** 2)
        dx, dy = x - a, y - b
        norm = dx * dx + dy * dy
        if norm:
            exterior = True
            for u, v in corners:
                cross = dx * (v - b) - dy * (u - a)
                exterior &= cross < 0
                along = dx * (u - a) + dy * (v - b)
                if 0 <= along <= norm:
                    best = min(best, cross * cross / norm)
            separated |= exterior
        a, b = x, y
    return math.sqrt(best) if separated else 0.0


def pose_between(a, b, f):
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + math.remainder(b[2] - a[2], 360) * f)


def sweeps(a, b):
    """Convex swept bound for translation, with a sagitta bound on rotation."""
    angle = math.radians(math.remainder(b[2] - a[2], 360))
    count = max(1, math.ceil(abs(angle) / math.radians(3)))
    pad = RADIUS * (1 - math.cos(angle / (2 * count)))
    last = transform(a)
    for j in range(1, count + 1):
        now = transform(pose_between(a, b, j / count))
        yield hull_of(last + now), pad
        last = now


def walls_gap(poly, best=math.inf):
    x0, y0, x1, y1 = bounds(poly)
    # The outer rails are a closed boundary; the 12 interior timbers are
    # separate rectangles. For a path starting outside a bay, no wall crossing
    # also excludes crossing the inaccessible interior.
    best = min(best, x0 - 0.038, WIDTH - 0.038 - x1, y0 - 0.038, HEIGHT - 0.038 - y1)
    if best <= 0:
        return 0.0
    for r in WALLS[4:]:
        if max(r[0] - x1, x0 - r[2], r[1] - y1, y0 - r[3]) < best:
            best = min(best, project_gap(poly, r))
    return best


@lru_cache(maxsize=16384)
def clearance(a, b):
    """Lower bound, before disturbances. Keep the complete segment in the test."""
    best = math.inf
    for poly, pad in sweeps(a, b):
        best = min(best, walls_gap(poly, best + pad) - pad)
    return max(0.0, best)


def path_clearance(path):
    return min(
        (clearance(tuple(a[1:]), tuple(b[1:])) for a, b in itertools.pairwise(path)),
        default=clearance(tuple(path[0][1:]), tuple(path[0][1:])),
    )


def trapezoid(length, v=SPEED, a=ACCEL):
    return 2 * math.sqrt(length / a) if length < v * v / a else length / v + v / a


def travel(poses):
    """Stop at each bend. A turn is charged even for a zero length XY segment."""
    rows = [(0.0, *poses[0])]
    t = 0.0
    for p, q in itertools.pairwise(poses):
        cost = max(
            trapezoid(math.dist(p[:2], q[:2])),
            trapezoid(abs(math.radians(math.remainder(q[2] - p[2], 360))), 1.5, 3.0),
        )
        if cost > 1e-6:
            t += cost
            rows.append((t, *q))
    if t == 0:
        return 0.0, [(0.0, *poses[0]), (1.0, *poses[-1])]
    return t, [(dt / t, x, y, angle) for dt, x, y, angle in rows]


def sample(path, f):
    if f >= 1.0:
        return tuple(path[-1][1:])
    if f <= 0:
        return tuple(path[0][1:])
    for a, b in itertools.pairwise(path):
        if f <= b[0]:
            return pose_between(a[1:], b[1:], (f - a[0]) / (b[0] - a[0]))
    return tuple(path[-1][1:])


def reflect_path(side, path):
    return [[t, *rotate(side, pose)] for t, *pose in path]


def setup_gap(start, shape="initial"):
    x0, y0, x1, y1 = bounds(transform(start, COURSE["hulls"][shape]))
    return min(x0 - 0.038, 0.738 - x1, y0 - 3.112, 3.812 - y1, 0.7 - COURSE["setup"]["height_m"])


def audit():
    """Resolve separate questions: side wall, in-lane turns, transfer and starting box."""
    rows = []
    for k, g in enumerate(LANES):
        p, gx, d = g["grasp"], g["place"], g["dock"]
        mapping = {
            "in": path_clearance(g["entry"]),
            "carry": clearance(tuple(p), tuple(gx)),
            "dock": clearance(tuple(gx), tuple(d)),
            "exit": clearance(tuple(d), tuple(g["exit"])),
            "rotation": min(clearance((3.5, g["y"], a), (3.5, g["y"], a + 3)) for a in range(0, 360, 3)),
        }
        rows.append(
            {
                "trench": k + 1,
                "circle_mm": round(1000 * ((g["max_y"] - g["min_y"]) / 2 - 0.4), 2),
                "centered_mm": round(1000 * clearance((2.3, g["y"], -90.0), (4.3, g["y"], -90.0)), 3),
                **{key + "_mm": round(1000 * gap, 3) for key, gap in mapping.items()},
            }
        )
    return {
        "lanes": rows,
        "start_mm": round(1000 * setup_gap(START), 3),
        "old_chassis_mm": round(1000 * setup_gap((0.388, MID, 90.0), "chassis"), 3),
        "old_stowed_mm": round(1000 * setup_gap((0.388, MID, 90.0), "stowed"), 3),
        "stowed_max_radius_mm": round(1000 * max(math.hypot(*v) for v in STOWED), 3),
        "max_radius_mm": round(RADIUS * 1000, 3),
        "opening_mm": round(1000 * min(path_clearance(a["path"]) for a in OPENING["actions"]), 3),
    }
