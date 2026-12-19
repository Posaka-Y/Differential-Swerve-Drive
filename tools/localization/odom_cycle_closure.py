"""Check a completed odometry circuit's return pose against its departure LiDAR scan."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from tools.localization.f405_field_drift import read_trial
from tools.localization.f405_floor_check import windows
from tools.localization.u_frame_score import (associate, extract_faces, load_run,
                                              points, solve, static_windows)


def static_faces(path, index):
    run, steps, kinds = load_run(path)
    frames = dict(static_windows(steps, kinds, run))[index]
    ranges = np.median([r for _, r in frames], axis=0)
    return extract_faces(points(run, ranges, max_range=.80), min_length=.20)


def compare(first, last, xy_limit=30., yaw_limit=2.):
    for path in (first, last):
        # The replay helper insists on valid clock/frame and a fully completed profile.
        windows(read_trial(path / "manual.jsonl", odometry_only=True).events)
    pairs = associate(static_faces(first, 0), static_faces(last, 2), np.zeros(3))
    pairs = [(a,b) for a,b in pairs if sum(b is y for _,y in pairs) == 1]
    found = solve(pairs)
    result = dict(matched_faces=len(pairs), xy_limit_mm=xy_limit, yaw_limit_deg=yaw_limit,
                  measurement="fixed_face_lidar", delta_mm_deg=None, position_error_mm=None,
                  within_limits=None)
    if found is None:
        return result
    values = found * np.array([1000.,1000.,180./math.pi])
    result["delta_mm_deg"] = [float(v) if np.isfinite(v) else None for v in values]
    if np.isfinite(values).all():
        err = float(np.linalg.norm(values[:2]))
        result["position_error_mm"] = err
        result["within_limits"] = err <= xy_limit and abs(float(values[2])) <= yaw_limit
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("last", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    summary = json.dumps(compare(args.first,args.last), indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(summary)
    print(summary,end="")
