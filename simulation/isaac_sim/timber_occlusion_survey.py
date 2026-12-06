"""Paired test of floor-ball shadows on the timber map and one-scan localization."""
import argparse
import json
from pathlib import Path

import numpy as np

from competition_localization import (
    DEFAULT_LIBRARY, FIELD, FIELD_ROBOT, MOUNT, SCAN_HEIGHT_M, Pose, Scan,
    field_hits, open_bench, start_app, timber_map,
)
from field_ball_survey import localize, viewpoints


def timber_corners():
    """Find exposed right-angle vertices of the union of axis-aligned timber boxes."""
    from pxr import Usd, UsdGeom

    stage = Usd.Stage.Open(str(FIELD))
    bounds = UsdGeom.BBoxCache(0, [UsdGeom.Tokens.default_])
    boxes = []
    for prim in stage.GetPrimAtPath("/Field/Timber").GetChildren():
        box = bounds.ComputeWorldBound(prim).ComputeAlignedRange()
        boxes.append((np.round(box.GetMin()[:2], 5), np.round(box.GetMax()[:2], 5)))
    edges = np.array(boxes)
    corners = []
    for x in np.unique(edges[:, :, 0]):
        for y in np.unique(edges[:, :, 1]):
            quadrants = np.array([(x+dx, y+dy) for dx in (-.0001, .0001) for dy in (-.0001, .0001)])
            inside = np.any(np.all((quadrants[:, None] > edges[:, 0]) &
                                   (quadrants[:, None] < edges[:, 1]), axis=2), axis=1)
            if inside.sum() in (1, 3):
                corners.append((x, y))
    return np.array(corners)


def survey(repeats):
    from omni.physx import get_physx_scene_query_interface

    origin = Pose(1.35, 2.481, 0.)
    angles = np.radians(np.linspace(90, -90, 721))
    matcher = timber_map()
    corners = timber_corners()
    rng = np.random.default_rng(248)
    rows = []
    with open_bench(FIELD_ROBOT, DEFAULT_LIBRARY, course_usd=FIELD.resolve(),
                    map_start=(origin.x, origin.y, 0.)):
        query = get_physx_scene_query_interface()
        for side, laser in viewpoints():
            local_laser = origin.inverse().compose(laser)
            args = (query, local_laser, SCAN_HEIGHT_M)
            present, paths = field_hits(*args, bearings=angles)
            clear, clear_paths = field_hits(*args, bearings=angles, ignore_supplies=True)
            balls = np.array(["/Supplies/" in path for path in paths])
            timber = np.array(["/Timber/" in path for path in clear_paths])
            np.testing.assert_allclose(present[~balls], clear[~balls], atol=1e-6, rtol=0)
            near_corner = np.zeros_like(balls)
            bearings = angles[timber] + laser.yaw
            xy = (laser.x, laser.y) + clear[timber, None] * np.column_stack((np.cos(bearings), np.sin(bearings)))
            near_corner[timber] = np.min(np.linalg.norm(xy[:, None]-corners, axis=2), axis=1) <= .05
            shadows = balls & timber
            modes = dict(clear=clear, balls=present,
                         # Oracle diagnostic: preserve all occlusions but discard the foreground returns.
                         shadow_only=np.where(balls, np.inf, present),
                         corner_shadow_only=np.where(shadows & near_corner, np.inf, clear),
                         face_shadow_only=np.where(shadows & ~near_corner, np.inf, clear))
            results = []
            for _ in range(repeats):
                noise = rng.normal(0., .012, len(angles))
                sample = {}
                for mode, ranges in modes.items():
                    scan = Scan(0., angles[0], angles[1]-angles[0], 0., .1, 6., ranges+noise)
                    sample[mode] = localize(matcher, laser.compose(MOUNT.inverse()), scan)
                results.append(sample)
            rows.append(dict(side=side, laser=[laser.x, laser.y, laser.yaw], timber=int(timber.sum()),
                             shadowed=int(shadows.sum()), corner=int(near_corner.sum()),
                             corner_shadowed=int((shadows & near_corner).sum()), samples=results))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=8)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    app = start_app()
    try:
        args.output.write_text(json.dumps(survey(args.repeats), indent=2, allow_nan=False) + "\n")
    finally:
        app.close()
