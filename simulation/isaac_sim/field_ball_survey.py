"""Score floor-ball candidates and timber localization on the same field scans."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

import numpy as np

from competition_localization import (
    DEFAULT_LIBRARY, FIELD, FIELD_ROBOT, MOUNT, SCAN_HEIGHT_M, Localizer, Odom,
    Pose, Scan, field_hits, open_bench, rotate, start_app, timber_map,
)
from perception.field import BALL_DIAMETER_M
from tools.localization.ball_candidates import detect_balls, without_ball_returns


def viewpoints():
    for side in ("red", "blue"):
        for x, y in ((.5, 3.45), (1.45, 2.48), (1.55, 4.44), (2.15, 2.48)):
            for offset in (-65, 0, 65):
                yaw = math.atan2(3.462-y, 1.088-x) + math.radians(offset)
                laser = Pose(x, y, yaw) if side == "red" else Pose(7.-x, y, math.pi-yaw)
                yield side, laser


def localize(matcher, body, observation):
    estimator = Localizer(matcher, MOUNT)
    estimator.initialize(Odom(0., (1, 0, 5), Pose(0., 0., 0.)),
                         Pose(body.x+.03, body.y-.02, body.yaw+math.radians(1.)))
    match = estimator.match_scan(observation, 0.)
    estimate = estimator.estimate(0.).map_T_base
    return dict(reason=match.reason, error_m=math.hypot(estimate.x-body.x, estimate.y-body.y),
                yaw_error_deg=math.degrees(estimate.yaw-body.yaw))


def survey():
    from omni.physx import get_physx_interface, get_physx_scene_query_interface

    query = get_physx_scene_query_interface()
    physics = get_physx_interface()
    matcher = timber_map()
    angles = np.radians(np.linspace(90, -90, 721))
    rng = np.random.default_rng(148)
    origin = Pose(1.35, 2.481, 0.)
    rows = []
    with open_bench(FIELD_ROBOT, DEFAULT_LIBRARY, course_usd=FIELD.resolve(),
                    map_start=(origin.x, origin.y, 0.)):
        for side, laser in viewpoints():
            body = laser.compose(MOUNT.inverse())
            for height in (.0805, SCAN_HEIGHT_M):
                ranges, paths = field_hits(query, origin.inverse().compose(laser), height, bearings=angles)
                noisy = ranges + rng.normal(0., .012, len(ranges))
                for stride in (1, 4):
                    scan = Scan(0., angles[0], angles[stride]-angles[0], 0., .1, 6., noisy[::stride])
                    visible = Counter(path for path, r in zip(paths[::stride], ranges[::stride])
                                      if "/Supplies/" in path and scan.range_min <= r <= scan.range_max)
                    # Paths and PhysX poses are used only for scoring.
                    truth = {}
                    for path in visible:
                        pose = physics.get_rigidbody_transformation(path)
                        if not pose['ret_val']:
                            raise RuntimeError(f"Missing ball pose {path}")
                        xy = np.asarray(pose['position'][:2]) + [origin.x, origin.y]
                        truth[path] = rotate(xy - [laser.x, laser.y], -laser.yaw)
                    candidates = detect_balls(scan, SCAN_HEIGHT_M, BALL_DIAMETER_M)
                    pairs = sorted((np.linalg.norm(xy-candidate.center), i, path)
                                   for i, candidate in enumerate(candidates) for path, xy in truth.items())
                    matched = {}
                    used = set()
                    for distance, i, path in pairs:
                        if distance <= .05 and i not in used and path not in matched:
                            matched[path] = float(distance)
                            used.add(i)
                    localization = {}
                    for mode, observation in (("raw", scan), ("masked", without_ball_returns(scan, candidates))):
                        localization[mode] = localize(matcher, body, observation)
                    rows.append(dict(side=side, laser_xy_yaw=[laser.x,laser.y,laser.yaw], height_m=height,
                                     step_deg=.25*stride, false_candidates=len(candidates)-len(used),
                                     localization=localization,
                                     balls=[dict(distance_m=float(np.linalg.norm(xy)),
                                                 bearing_deg=math.degrees(math.atan2(xy[1],xy[0])),
                                                 beams=visible[path], error_m=matched.get(path))
                                            for path,xy in truth.items()]))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    app = start_app()
    try:
        rows = survey()
        args.output.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
    finally:
        app.close()
