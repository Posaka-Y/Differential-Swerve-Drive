"""CPU-only held-out scan replay. Run from repo root, pass allowed recording directories."""
import argparse
import csv
import json
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import numpy as np

from tools.localization.core import GridMatcher, Localizer, Odom, Pose, Scan
from tools.localization.perimeter import CappedHalf, PerimeterMatcher, ProjectedFusion
from tools.localization.outer_frame_map import load_dimensions, observe

SIZE = np.array(load_dimensions(Path("output/sim-review/outer-frame-20261213/map.json")))
MOUNT = Pose(.275, 0., 0.)
UNITS = np.array([1000, 1000, 180 / np.pi])
BEAMS = np.linspace(-.75 * np.pi, .75 * np.pi, 1081)
SPAN = .025 * .75


def grid(resolution=.01):
    # Symmetric rounding of the inner faces. Keep several occupied cells beyond each face.
    width, height = np.rint(SIZE / resolution).astype(int) + 24
    free = np.zeros((height, width), bool)
    free[12:-12, 12:-12] = True
    return GridMatcher(~free, free, -resolution * np.array([width, height]) / 2, resolution)


def camera(path, start, end):
    if not path.exists():
        return None
    with path.open() as stream:
        samples = [(float(r["host_mono_s"]), float(r["x_err_mm"]))
                   for r in csv.DictReader(stream) if r.get("cross_detected") == "1"]
    if not samples:
        return None
    t, x = np.array(samples).T
    a = x[(t > start - 2.5) & (t < start - .1)]
    b = x[(t > end + .3) & (t < end + 2.8)]
    if min(len(a), len(b)) >= 5:
        return float(np.median(b) - np.median(a))
    # The older detector could reject a full cross due to one stray tape edge.
    images = [path.parent / f"frame_{tag}.jpg" for tag in ("start", "end")]
    if all(f.exists() for f in images):
        import cv2
        from tools.vision.tape_baseline import detect_cross_tape

        cv2.setNumThreads(1)
        with path.open() as stream:
            height = float(next(csv.DictReader(stream))["used_lens_h_mm"])
        x0, x1 = [detect_cross_tape(cv2.imread(str(f)), lens_h_mm=height)["x_err_mm"]
                  for f in images]
        if np.isfinite(x0 + x1):
            return x1 - x0


def load(folder):
    log = folder / "rc.jsonl"
    rows, ends = [], []
    if not log.exists():
        log = folder / "manual.jsonl"
    with log.open() as stream:
        for line in stream:
            if '"0x304"' in line:
                r = json.loads(line).get("odom_rec", {})
                if r.get("id") == "0x304":
                    rows.append(r)
            elif '"trajectory_step_end"' in line:
                ends.append(json.loads(line)["t"])
    generation = {(r["boot"], r["frame_epoch"], r["config_revision"]) for r in rows}
    if len(generation) != 1 or any(r["value"]["validity"] != 63 for r in rows):
        raise ValueError("expected contiguous valid pose generation")
    host = np.array([r["received_monotonic_s"] for r in rows])
    stamps = np.array([r["capture_us"] for r in rows]) * 1e-6
    stamps += min(host - stamps)
    if not (np.diff(stamps) > 0).all() or np.diff(stamps).max() > .05:
        raise ValueError("odom discontinuity")
    poses = np.array([[v["x_mm"], v["y_mm"], v["yaw_deg"]]
                      for v in (r["value"] for r in rows)]) / UNITS
    poses[:, 2] = np.unwrap(poses[:, 2])
    with log.open() as stream:
        start = next(json.loads(s)["t"] for s in stream if '"event": "trajectory_fb"' in s)
    with (folder / "lidar-raw.jsonl").open() as stream:
        header = json.loads(next(stream))
        if not header["mount_inverted"] or header["ranges_order"] != "raw_sensor":
            raise ValueError("expected inverted native order")
        scans = [r for r in map(json.loads, stream)
                 if start - 3 <= r["t"] <= ends[-1] + 2.9 and len(r["raw_ranges_mm"]) == 1081]
    if not all(np.allclose([r["angle_min_rad"], r["angle_increment_rad"]],
                           [BEAMS[0], BEAMS[1] - BEAMS[0]]) for r in scans):
        raise ValueError("unexpected angles")
    times = np.array([r["t"] for r in scans]) - SPAN
    ranges = np.array([r["raw_ranges_mm"] for r in scans]) * .001
    # First static interval for the explicit initial pose. Never reuse for scoring.
    init = times < start - 2
    initial = np.nanmedian(observe(ranges[init, ::-1], BEAMS).poses(SIZE), axis=0)
    times, ranges = times[~init], ranges[~init]
    reference = observe(ranges[1::2, ::-1], BEAMS).poses(SIZE)
    cam = camera(folder / "cam/tape_baseline.csv", start, ends[-1])
    return stamps, poses, times, ranges, initial, start, ends, reference, cam


def vector(p):
    return np.array([p.x, p.y, p.yaw])


def replay(data, matcher, delay=0., drop=0., seed=0, shift=0., fusion=None):
    stamps, poses, times, ranges, initial, start, ends, ref, cam = data
    loc = Localizer(matcher, MOUNT, fusion=fusion)
    rng = np.random.default_rng(seed)
    j = np.searchsorted(stamps, times[0] - .1)
    loc.initialize(Odom(stamps[j], (1, 1, 1), Pose(*poses[j])), Pose(*initial))
    elapsed, jumps, estimates = [], [], []
    accepted = partial = 0
    delivery = np.searchsorted(stamps, np.maximum(times + SPAN + delay, times + shift + SPAN))
    order = np.where(np.arange(len(times)) % 2, times + SPAN / 2,
                     stamps[np.minimum(delivery, len(stamps) - 1)])
    for i in np.argsort(order, kind="stable"):
        t, r = times[i], ranges[i]
        # A delayed update must not affect a held-out estimate before delivery.
        if i % 2:
            mid = t + SPAN / 2
            od = Pose(*(np.interp(mid, stamps, a) for a in poses.T))
            estimates.append(vector(loc.map_T_odom.compose(od)))
            continue
        if matcher is None or delivery[i] >= len(stamps) or rng.random() < drop:
            continue
        scan = Scan(t + shift, -BEAMS[0], BEAMS[0] - BEAMS[1], SPAN / 1080, .30, 7., r)
        while j < delivery[i]:
            j += 1
            loc.add_odom(Odom(stamps[j], (1, 1, 1), Pose(*poses[j])))
        before = loc.estimate(stamps[j]).map_T_base
        tick = perf_counter()
        match = loc.match_scan(scan, stamps[j])
        elapsed.append((perf_counter() - tick) * 1000)
        if match.correction is not None:
            accepted += 1
            partial += match.wall_normal_xy is not None
            jumps.append((vector(loc.estimate(stamps[j]).map_T_base) - vector(before)) * UNITS)
    t = times[1::2] + SPAN / 2
    est = np.array(estimates)
    diffs = (est - ref) * UNITS
    stops = []
    for end in ends:
        mask = (t >= end + .5) & (t < end + 2.5)
        good = np.isfinite(ref[mask]).sum(axis=0) >= 5
        stops.append([np.median(d[np.isfinite(d)]) if ok else np.nan
                      for ok, d in zip(good, diffs[mask].T)])
    stops = np.array(stops)
    motion = (t >= start) & (t <= ends[-1])
    pos = np.linalg.norm(diffs[motion, :2], axis=1)
    jumps = np.array(jumps or [[0., 0., 0.]])
    dx = np.median(est[mask, 0]) - np.median(est[t < start - .1, 0])
    return dict(stops=stops.tolist(), camera=cam, dx=dx * 1000,
                motion=[int(np.isfinite(pos).sum()), len(pos), np.nanmax(pos),
                        *np.nanmax(abs(diffs[motion]), axis=0)],
                jump=[np.linalg.norm(jumps[:, :2], axis=1).max(), abs(jumps[:, 2]).max()],
                counts=[len(elapsed), accepted, partial],
                ms=np.percentile(elapsed or [0.], [50, 95, 100]).tolist())



class IndependentReturns(PerimeterMatcher):
    def match(self, points, prediction, mount):
        match = super().match(points, prediction, mount)
        if match.correction is None:
            return match
        cov = np.eye(len(match.measurement_covariance)) * max(match.rms_m, .01)**2 / match.inliers
        return replace(match, measurement_covariance=cov)


def effective_offset(data):
    """Constant + velocity fit per axis. Slip and scan distortion remain confounded."""
    stamps, poses, times, _, initial, start, ends, ref, _ = data
    mid = times[1::2] + SPAN / 2
    yaw = initial[2] - np.interp(start - 2., stamps, poses[:, 2])
    c, s = np.cos(yaw), np.sin(yaw)
    xy = poses[:, :2] @ [[c, s], [-s, c]]
    out = []
    for i in range(2):
        x = np.interp(mid, stamps, xy[:, i])
        v = np.gradient(x, mid)
        good = np.isfinite(ref[:, i]) & (mid > start) & (mid < ends[-1])
        if good.sum() >= 30 and np.std(v[good]) > .08:
            out.append(float(np.polyfit(v[good], (ref[:, i] - x)[good], 1)[0] * 1000))
        else:
            out.append(None)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--stress", action="store_true")
    parser.add_argument("--ablate", action="store_true")
    args = parser.parse_args()
    for folder in args.folders:
        data = load(folder)
        print(folder.name, effective_offset(data), flush=True)
        field = grid()
        line = PerimeterMatcher(SIZE)
        variants = [("grid", field, None), ("ekf", line, ProjectedFusion()),
                    ("capline", line, CappedHalf())]
        if not args.stress:
            variants.extend([("odom", None, None), ("line", line, None)])
        if args.ablate:
            variants.extend([("capgrid", field, CappedHalf()),
                             ("naive", IndependentReturns(SIZE), ProjectedFusion())])
        scenarios = {"": {}} if not args.stress else {
            "_lag": dict(delay=.12), "_lost": dict(delay=.36),
            "_drop": dict(drop=.6, seed=991), "_early": dict(shift=-.015),
            "_late": dict(shift=.015), "_mixed": dict(drop=.6, delay=.12, seed=6329)}
        for suffix, kwargs in scenarios.items():
            for name, matcher, fusion in variants:
                print(name + suffix, json.dumps(replay(data, matcher, fusion=fusion, **kwargs)), flush=True)
