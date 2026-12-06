"""Export the competition timber grid and compare legacy/F405 on the recorded input."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from scipy.ndimage import binary_erosion

from competition_localization import Localizer, Odom, Pose, Scan, timber_map, timber_occupancy
from f405_ball_row_trials import FORWARD_MOUNT


def prepare(log, path, gap, offset, gap_start=2.):
    matcher = timber_map()
    legacy = Localizer(matcher, FORWARD_MOUNT)
    initial = Pose(*log["initial"])
    seed = initial.compose(Pose(*offset))
    dt = log["dt"]
    scans = {s["tick"]:s for s in log["scans"]}
    ts, ranges, odom, truth, old, raw, enabled, ball_beams = [], [], [], [], [], [], [], []
    for tick, p in enumerate(log["f405"]):
        if tick and tick not in scans and tick % max(1, round(.01/dt)):
            continue
        t = tick*dt
        pose = Pose(*p)
        sample = Odom(t, (1, 0, 5), pose)
        if not tick:
            legacy.initialize(sample, seed)
        else:
            legacy.add_odom(sample)
        if tick not in scans:
            continue
        r = np.array(scans[tick]["ranges"], dtype=float)
        r[~np.isfinite(r)] = np.inf
        active = not (gap and gap_start <= t < gap_start + 2)
        if active:
            legacy.match_scan(Scan(t, math.pi/2, -math.pi/720, 0., .1, 6., r), t)
        ts.append(t)
        odom.append(p)
        for dest, point in ((truth, initial.compose(Pose(*log["truth"][tick]))),
                            (raw, seed.compose(pose)), (old, legacy.estimate(t).map_T_base)):
            dest.append([point.x, point.y, point.yaw])
        ranges.append(r)
        enabled.append(active)
        ball_beams.append(scans[tick]["ball_beams"])
    resolution = .005
    timber = timber_occupancy(resolution)
    # The endpoint likelihood should peak at the visible face. Interior cells
    # carry no return and must also be excluded from AMCL free-space sampling.
    grid = np.where(binary_erosion(timber), -1, np.where(timber, 100, 0)).astype(np.int8)
    np.savez_compressed(path, grid=grid, origin=matcher.origin, resolution=resolution,
                        seed=[seed.x,seed.y,seed.yaw], laser=[FORWARD_MOUNT.x,FORWARD_MOUNT.y,FORWARD_MOUNT.yaw],
                        t=ts, odom=odom, truth=truth, legacy=old, raw=raw, ranges=ranges, enabled=enabled,
                        ball_beams=ball_beams)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--gap", action="store_true")
    parser.add_argument("--gap-start", type=float, help="Withhold two seconds of scans starting at this time (seconds)")
    parser.add_argument("--seed-offset", type=float, nargs=3, default=(0.,0.,0.), metavar=("X_M","Y_M","YAW_RAD"))
    args = parser.parse_args()
    if args.gap_start is not None and (not math.isfinite(args.gap_start) or args.gap_start < 0):
        parser.error("--gap-start requires a finite nonnegative time")
    prepare(json.loads(args.log.read_text()), args.output, args.gap or args.gap_start is not None,
            args.seed_offset, 2. if args.gap_start is None else args.gap_start)
