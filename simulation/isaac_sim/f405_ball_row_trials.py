"""Replay a prescribed side-step and retreat with native F405 odometry and field rays."""
import argparse
import ctypes
import json
import math
from pathlib import Path

import numpy as np
from competition_localization import (DEFAULT_LIBRARY, FIELD, FIELD_ROBOT, MOUNT, SCAN_HEIGHT_M,
                                     Localizer, Odom, Pose, Scan, field_hits, open_bench, start_app, timber_map)

# The firmware odometry frame has +X forward. Rotate CAD axes into that frame.
FORWARD_MOUNT = Pose(0., 0., -MOUNT.yaw).compose(MOUNT)
MM_PER_COUNT = 58 * math.pi / 8192


def native_track(api, side, scale):
    """Inject quantized J4/J5/J6 counts and a bias-corrected gyro sample at 50 Hz."""
    start = Pose(1.55, 3.00, math.pi) if side == "red" else Pose(5.45, 3.00, 0.)
    handle = api.dsd_f405_create()
    if not handle:
        raise MemoryError("F405 allocation failed")
    try:
        total = np.zeros(3)
        previous = np.zeros(3, dtype=int)
        truth = Pose(0., 0., 0.)
        out = (ctypes.c_float * 3)()
        track = []
        for tick in range(8001):
            # Fixed heading; 0.60 m alongside the row, then 0.45 m backwards.
            lateral = (1 if side == "red" else -1) * .20 if 0 < tick <= 3000 else 0.
            forward = -.15 if 3000 < tick <= 6000 else 0.
            truth = Pose(truth.x + forward * .001, truth.y + lateral * .001, 0.)
            total += np.array([-lateral, -forward, forward]) * (1 + scale) / MM_PER_COUNT
            counts = np.rint(total).astype(int)
            delta = (ctypes.c_int32 * 3)(*(counts - previous))
            previous = counts
            fault = api.dsd_trial_pose(handle, tick*1000, delta, tick % 20 == 0,
                                       math.radians(.05), not (forward or lateral), out)
            if fault:
                raise RuntimeError(f"F405 fault {fault} at {tick}")
            if tick % 20 == 0:
                track.append((tick, start.compose(truth), Pose(out[0]/1000, out[1]/1000, out[2])))
        return track
    finally:
        api.dsd_f405_destroy(handle)


class TrackingMatcher:
    """Trial only: a known initial pose and a short route bound the expected drift."""
    def __init__(self, matcher):
        self.matcher = matcher

    def match(self, points, prediction, mount):
        from tools.localization.core import Match
        match = self.matcher.match(points, prediction, mount)
        d = match.correction
        if d and (math.hypot(d.x, d.y) > .025 or abs(d.yaw) > math.radians(1)):
            return Match("prediction_disagreement")
        return match


def run(api):
    from omni.physx import get_physx_scene_query_interface
    query = get_physx_scene_query_interface()
    origin = Pose(1.35, 2.481, 0.)
    angles = np.radians(np.linspace(90, -90, 721))
    matcher = timber_map()
    rows = []
    with open_bench(FIELD_ROBOT, DEFAULT_LIBRARY, course_usd=FIELD.resolve(), map_start=(origin.x, origin.y, 0.)):
        for side in ("red", "blue"):
            scans = {}
            rng = np.random.default_rng(195)
            for scale in (.01, .03):
                track = native_track(api, side, scale)
                estimators = {mode: Localizer(matcher, FORWARD_MOUNT) for mode in ("odom", "all_scans", "two_second_gap")}
                estimators["tracking_gate"] = Localizer(TrackingMatcher(matcher), FORWARD_MOUNT)
                for tick, truth, odom in track:
                    t = tick / 1000
                    sample = Odom(t, (1, 0, 5), odom)
                    if tick % 100 == 0 and tick not in scans:
                        laser = origin.inverse().compose(truth.compose(FORWARD_MOUNT))
                        ranges, _ = field_hits(query, laser, SCAN_HEIGHT_M, bearings=angles)
                        scans[tick] = Scan(t, angles[0], angles[1]-angles[0], 0., .1, 6.,
                                           ranges + rng.normal(0., .012, len(angles)))
                    for mode, est in estimators.items():
                        if not tick:
                            est.initialize(sample, truth)
                        else:
                            est.add_odom(sample)
                        reason = None
                        if tick % 100 == 0 and mode != "odom" and not (mode == "two_second_gap" and 2000 <= tick < 4000):
                            reason = est.match_scan(scans[tick], t).reason
                        pose = est.estimate(t).map_T_base
                        rows.append(dict(t=t, side=side, scale=scale, mode=mode, match=reason,
                                         error_mm=1000*math.hypot(truth.x-pose.x, truth.y-pose.y)))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    api = ctypes.CDLL(str(args.library.resolve()))
    api.dsd_f405_create.restype = ctypes.c_void_p
    api.dsd_f405_destroy.argtypes = [ctypes.c_void_p]
    api.dsd_trial_pose.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_int32),
                                   ctypes.c_uint, ctypes.c_float, ctypes.c_uint, ctypes.POINTER(ctypes.c_float)]
    if api.odom_gyro_selftest() or api.odom_selftest():
        raise RuntimeError("Native F405 self-test failed")
    app = start_app()
    status = 1
    try:
        args.output.write_text(json.dumps(run(api), allow_nan=False))
        status = 0
    except Exception:
        import traceback
        traceback.print_exc()
        raise
    finally:
        app.close(exit_code=status)
