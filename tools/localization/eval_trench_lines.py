"""Compare one-scan pose corrections along a synthetic rear-first trench entry."""

from collections import Counter
import math

import numpy as np

from .core import GridMatcher, Localizer, Odom, Pose, Scan, rotate
from .timber_lines import TimberLineMatcher, TimberSegment


MOUNT = Pose(0.0, -.275, -math.pi / 2)
BEARINGS = np.deg2rad(np.linspace(-135., 135., 1081))
RANGE_MIN, RANGE_MAX = .10, 4.0

# Mesh extents at scan height 39.8 mm, in metres, from
# simulation/isaac_sim/fields/kantou_haru_robocon_2027.usda:/Field/Timber.
# The perimeter and each closed bay consist of four 38 mm timber strips.
TIMBER_BOXES = {
    "West": (0., .038, .038, 6.886),
    "East": (6.962, .038, 7., 6.886),
    "South": (0., 0., 7., .038),
    "North": (0., 6.886, 7., 6.924),
    "Bay1_South": (1.962, 1., 5.038, 1.038),
    "Bay1_North": (1.962, 1.962, 5.038, 2.),
    "Bay1_West": (1.962, 1.038, 2., 1.962),
    "Bay1_East": (5., 1.038, 5.038, 1.962),
    "Bay2_South": (1.962, 2.962, 5.038, 3.),
    "Bay2_North": (1.962, 3.924, 5.038, 3.962),
    "Bay2_West": (1.962, 3., 2., 3.924),
    "Bay2_East": (5., 3., 5.038, 3.924),
    "Bay3_South": (1.962, 4.924, 5.038, 4.962),
    "Bay3_North": (1.962, 5.886, 5.038, 5.924),
    "Bay3_West": (1.962, 4.962, 2., 5.886),
    "Bay3_East": (5., 4.962, 5.038, 5.886),
}

# Trench3_West tape spans Y=2.000..2.962 and is not a reflector at scan height.
# The West inner face (high X) faces the rear-first scanner. Bay1_North high Y
# and Bay2_South low Y bound the lane. The two bay end faces at X=1.962
# are additional X references where the oblique beams can see the entrance.
TRENCH_SEGMENTS = (
    TimberSegment("West:x+", (.038, .038), (.038, 6.886), (1., 0.), "front"),
    TimberSegment("Bay1_North:y+", (1.962, 2.), (5.038, 2.), (0., 1.), "side"),
    TimberSegment("Bay2_South:y-", (1.962, 2.962), (5.038, 2.962), (0., -1.), "side"),
    TimberSegment("Bay1_West:x-", (1.962, 1.038), (1.962, 1.962), (-1., 0.), "front"),
    TimberSegment("Bay2_West:x-", (1.962, 3.), (1.962, 3.924), (-1., 0.), "front"),
)


def _grid_matcher():
    cell = .01
    x = (np.arange(700) + .5) * cell
    y = (np.arange(693) + .5) * cell
    occupied = np.zeros((len(y), len(x)), dtype=bool)
    for xmin, ymin, xmax, ymax in TIMBER_BOXES.values():
        occupied |= ((ymin <= y) & (y <= ymax))[:, None] & ((xmin <= x) & (x <= xmax))
    return GridMatcher(occupied, ~occupied, (0., 0.), cell)


def _box_ranges(origin, rays, box):
    low, high = np.array(box).reshape(2, 2)
    ranges = np.full(len(rays), np.inf)
    for axis in (0, 1):
        tangent = 1 - axis
        for face in (low[axis], high[axis]):
            with np.errstate(divide="ignore", invalid="ignore"):
                distance = (face - origin[axis]) / rays[:, axis]
                hit = origin[tangent] + distance * rays[:, tangent]
            valid = (distance > 0) & (hit >= low[tangent]) & (hit <= high[tangent])
            ranges = np.minimum(ranges, np.where(valid, distance, np.inf))
    return ranges


def _ball_ranges(origin, rays, center, radius):
    offset = np.subtract(center, origin)
    ahead = rays @ offset
    discriminant = ahead ** 2 - offset @ offset + radius ** 2
    distance = ahead - np.sqrt(np.maximum(0., discriminant))
    return np.where((discriminant >= 0.) & (distance > 0.), distance, np.inf)


def _scan(truth, rng, *, bias=0., visibility="full", clutter=False):
    laser = truth.compose(MOUNT)
    origin = np.array((laser.x, laser.y))
    rays = rotate(np.column_stack((np.cos(BEARINGS), np.sin(BEARINGS))), laser.yaw)
    names = tuple(TIMBER_BOXES)
    returns = np.array([_box_ranges(origin, rays, box) for box in TIMBER_BOXES.values()])
    nearest = returns.argmin(axis=0)
    ranges = np.min(returns, axis=0)
    # Mask first returns without revealing surfaces behind the occlusion.
    visible = {
        "full": names,
        "south_occluded": tuple(name for name in names if not name.startswith("Bay1")),
        "front_only": ("West",),
        "side_only": ("Bay1_North", "Bay2_South"),
        "no_returns": (),
    }[visibility]
    ranges[~np.isin(nearest, [names.index(name) for name in visible])] = np.inf
    if clutter:
        ranges = np.minimum(ranges, _ball_ranges(origin, rays, (.88, 2.69), .032))
        ranges = np.minimum(ranges, _ball_ranges(origin, rays, (1.20, 2.17), .032))
        ranges = np.minimum(ranges, _box_ranges(origin, rays, (.64, 2.03, 1.02, 2.36)))
    finite = (ranges >= RANGE_MIN) & (ranges <= RANGE_MAX)
    ranges[~finite] = np.inf
    ranges[finite] += bias + rng.normal(0., .004, finite.sum())
    return Scan(0., BEARINGS[0], BEARINGS[1] - BEARINGS[0], 0., RANGE_MIN, RANGE_MAX, ranges)


def _match_scan(matcher, scan, prediction):
    localizer = Localizer(matcher, MOUNT)
    localizer.initialize(Odom(scan.stamp, (1, 1, 1), Pose(0., 0., 0.)), prediction)
    return localizer.match_scan(scan, scan.end)


def _evaluate(matchers):
    conditions = (
        ("clear", "full", 0., False),
        ("south_occluded", "south_occluded", 0., False),
        ("front_only", "front_only", 0., False),
        ("side_only", "side_only", 0., False),
        ("no_returns", "no_returns", 0., False),
        ("bias_minus_10_mm", "full", -.010, False),
        ("bias_plus_10_mm", "full", .010, False),
        ("clutter", "full", 0., True),
    )
    rng = np.random.default_rng(20261204)
    for label, visibility, bias, clutter in conditions:
        errors = {name: [] for name in matchers}
        counts = {name: Counter() for name in matchers}
        for x in np.linspace(1.35, 2.55, 13):
            for sign in (-1, 1):
                truth = Pose(x, 2.481, -math.pi / 2)
                prior = np.array((sign * .050, -sign * .050, sign * math.radians(5.)))
                prediction = Pose(truth.x + prior[0], truth.y + prior[1], truth.yaw + prior[2])
                scan = _scan(truth, rng, bias=bias, visibility=visibility, clutter=clutter)
                for name, matcher in matchers.items():
                    match = _match_scan(matcher, scan, prediction)
                    error = prior.copy()
                    if match.correction is not None:
                        correction = match.correction
                        error += (correction.x, correction.y, correction.yaw)
                    mode = getattr(match, "mode", "none" if match.correction is None else match.reason)
                    counts[name][mode] += 1
                    counts[name]["partial"] += match.reason == "accepted_partial"
                    counts[name]["rejected"] += match.correction is None
                    errors[name].append(error)
        yield label, errors, counts


def main():
    matchers = {"TimberLineMatcher": TimberLineMatcher(TRENCH_SEGMENTS), "GridMatcher": _grid_matcher()}
    totals = {name: [] for name in matchers}
    total_counts = {name: Counter() for name in matchers}
    for label, errors, counts in _evaluate(matchers):
        print(label)
        for name in matchers:
            _print_result(name, errors[name], counts[name])
            totals[name].extend(errors[name])
            total_counts[name].update(counts[name])
    print("overall")
    for name in matchers:
        _print_result(name, totals[name], total_counts[name])


def _print_result(name, errors, counts):
    x, y, yaw = np.sqrt(np.mean(np.square(errors), axis=0))
    modes = ("both", "front_only", "side_only", "none", "ambiguous") if name == "TimberLineMatcher" else (
        "accepted", "accepted_partial", "none")
    summary = " ".join(f"{mode}={counts[mode]}" for mode in (*modes, "partial", "rejected"))
    print(f"  {name:17s} N={len(errors):3d} RMSE X={x * 1000:6.2f} mm "
          f"Y={y * 1000:6.2f} mm yaw={math.degrees(yaw):5.2f} deg  {summary}")


if __name__ == "__main__":
    main()
