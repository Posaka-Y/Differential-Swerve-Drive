"""Repeatable moving corridor trials with wheel drift, yaw drift and partial scan loss."""
import argparse
import json
import math

import numpy as np

from .course_map import CourseMap
from tools.localization.core import GridMatcher, Localizer, Match, Odom, Pose, Scan


class FullPoseOnly(GridMatcher):
    """Reference policy used before corridor corrections were introduced."""

    def match(self, points, prediction, mount):
        result = super().match(points, prediction, mount)
        if result.reason == "accepted_partial":
            return Match("weak_geometry")
        return result


def trial(seed, matcher_type, partial_gain=Localizer.PARTIAL_GAIN, scan_bias_m=0.):
    rng = np.random.default_rng(seed)
    grid = np.zeros((160, 700), dtype=bool)
    grid[[15, 145], :] = True
    mount = (.12, -.24, 6.)
    course = CourseMap(grid, ~grid, (-7., -1.6), .02, (0., 0., 0.), mount)
    localizer = Localizer(matcher_type(grid, ~grid, course.origin, .02),
                          Pose(*mount[:2], math.radians(mount[2])))
    localizer.PARTIAL_GAIN = partial_gain
    angles = np.linspace(-2.35, 2.35, 281)
    errors = []
    reasons = {}
    for tick in range(301):
        t = tick / 100
        sign = 1 if seed % 2 else -1
        x, y, yaw = sign * .6 * t, .1 * math.sin(2*t), .18 * math.sin(t)
        odom = Pose(x * 1.02, y + sign * .025*t, yaw + sign * .012*t)
        sample = Odom(t, (1, 0, 5), odom)
        if tick == 0:
            localizer.initialize(sample, odom)
        else:
            localizer.add_odom(sample)
        if tick % 10 == 0 and not 100 <= tick < 150:
            ranges = course.scan((x, y, math.degrees(yaw)), angles)
            ranges += rng.normal(0., .012, len(angles))
            if scan_bias_m:
                # Alternate realizations of a scan-wide side-wall offset.
                ranges += rng.normal(0., scan_bias_m) * np.sin(angles)
            ranges[rng.random(len(angles)) < .2] = np.inf
            scan = Scan(t, angles[0], angles[1]-angles[0], 0., .1, 6., ranges)
            reason = localizer.match_scan(scan, t).reason
            reasons[reason] = reasons.get(reason, 0) + 1
        estimate = localizer.estimate(t).map_T_base
        errors.append((estimate.x-x, estimate.y-y, math.degrees(estimate.yaw-yaw)))
    return dict(seed=seed, rmse_x_y_m_yaw_deg=np.sqrt(np.mean(np.square(errors), axis=0)).tolist(),
                scans=reasons)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gain-sweep", action="store_true",
                        help="Compare partial gains on independent and scan-correlated range noise")
    if parser.parse_args().gain_sweep:
        for bias, seeds in [(0., (1, 2, 17, 28)), (.025, (71, 82))]:
            for gain in (.5, .75, 1.):
                for seed in seeds:
                    print(json.dumps(dict(gain=gain, scan_bias_m=bias,
                                          **trial(seed, GridMatcher, gain, bias))))
        raise SystemExit(0)
    results = []
    for seed in (1, 2, 17, 28):
        baseline = trial(seed, FullPoseOnly)
        candidate = trial(seed, GridMatcher)
        old_x, old_y, old_yaw = baseline["rmse_x_y_m_yaw_deg"]
        new_x, new_y, new_yaw = candidate["rmse_x_y_m_yaw_deg"]
        passed = (new_x <= old_x + .001 and new_y < old_y and new_yaw < old_yaw
                  and candidate["scans"].get("accepted_partial", 0) > 0)
        results.append(dict(seed=seed, baseline=baseline, candidate=candidate, passed=passed))
    print(json.dumps(results, indent=2))
    raise SystemExit(0 if all(result["passed"] for result in results) else 1)
