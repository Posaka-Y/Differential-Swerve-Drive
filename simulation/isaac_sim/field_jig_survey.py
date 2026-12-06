"""Compare jig shadows on identical static timber scans before a jig CAD model is available."""
import argparse
from collections import Counter, defaultdict
import json
import math
import numpy as np

from competition_localization import ANGLES, MOUNT, timber_map
from course_map import CourseMap
from tools.localization.core import Pose, rotate


def survey(varied_seed=False):
    matcher = timber_map()
    course = CourseMap(~matcher.free, matcher.free, matcher.origin, matcher.resolution,
                       (0., 0., 0.), (MOUNT.x, MOUNT.y, math.degrees(MOUNT.yaw)))
    rng = np.random.default_rng(251 if varied_seed else 109)
    angles = -ANGLES
    deg = np.degrees(angles)
    front = abs(deg) <= 90
    masks = {"270": np.ones(len(deg), dtype=bool), "180": front}
    for name, center in (("center", 0), ("left", 45), ("right", -45), ("edge", 80)):
        masks[name] = front & (abs(deg-center) > 10.000001)
    masks["both_45"] = masks["left"] & masks["right"]
    counts = defaultdict(Counter)
    failures = defaultdict(list)
    for y in (.519, 2.481, 4.443, 6.405):
        # Side lanes and trench entries, avoiding the basket at each trench center.
        for x in (.75, 1.45, 2.45, 4.55, 5.55, 6.25):
            for heading in range(0, 360, 45):
                yaw = heading - math.degrees(MOUNT.yaw)
                ranges = course.scan((x, y, yaw), angles)
                ranges += rng.normal(0., .012, len(angles))
                dx, dy, angle = .06, -.04, 3.
                if varied_seed:
                    dx, dy = rng.uniform(-.09, .09, 2)
                    angle = rng.uniform(-5., 5.)
                prediction = Pose(x + dx, y + dy, math.radians(yaw + angle))
                for name, mask in masks.items():
                    valid = mask & np.isfinite(ranges) & (ranges >= .1) & (ranges <= 6)
                    xy = ranges[valid, None] * np.column_stack((np.cos(angles[valid]), np.sin(angles[valid])))
                    points = rotate(xy, MOUNT.yaw) + (MOUNT.x, MOUNT.y)
                    match = matcher.match(points, prediction, MOUNT)
                    counts[name][match.reason] += 1
                    d = match.correction
                    accurate = (match.reason == "accepted" and math.hypot(dx+d.x, dy+d.y) <= .025
                                and abs(angle+math.degrees(d.yaw)) <= 1.)
                    if accurate:
                        counts[name]["within_tolerance"] += 1
                    else:
                        failures[name].append((x, y, heading, match.reason))
    return dict(counts=counts, failures=failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--varied-seed", action="store_true",
                        help="Vary initial XY error within ±90 mm and yaw within ±5 degrees")
    print(json.dumps(survey(parser.parse_args().varied_seed), indent=2))
