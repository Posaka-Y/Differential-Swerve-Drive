"""Does calibrating the F405 odometry bring its return closer to LiDAR / camera?

Offline only. For each run directory (rc.jsonl with 0x304 pose and 0x344 raw
counts, lidar-raw.jsonl, optional cam/tape_baseline.csv):

1. Find the rest before the first motion and the rest after the last motion.
2. Reference displacement start->end: LiDAR on the outer-frame map
   (chassis centre, map X along the robot's start heading) and, where the
   cross tape is seen, the camera.
3. Replay the F405 pose from the recorded 0x344 counts and 0x304 gyro yaw with
   the firmware's SE(2) step (odometry.c) and calibration parameters
       g   gyro yaw scale          (yaw increments x g)
       sx  forward wheel scale     (J5/J6 mean)
       sy  transverse wheel scale  (J4)
       L   J4 lever arm [mm]       (firmware 200)
   The nominal parameters reproduce the firmware pose to sub-mm.
4. Fit the parameters on all runs but one, score the held-out run
   (leave-one-out), and compare with the nominal error.

usage (repo root):
  python tools/localization/odom_recal.py RUN_DIR [RUN_DIR ...] [--json out.json]
"""
import argparse
import csv
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, os.getcwd())
from tools.localization import outer_frame_map as ofm  # noqa: E402
from tools.localization.scan_map import scan_frames  # noqa: E402

MAP = Path("output/sim-review/outer-frame-20261213/map.json")
MM_PER_COUNT = 58 * math.pi / 8192
NOMINAL = dict(g=1.0, sx=1.0, sy=1.0, L=200.0)
CAMERA_X_M = None  # camera return is reported raw; LiDAR is the scored reference


def load(run):
    pose, counts, events = [], [], []
    for line in open(run / "rc.jsonl"):
        if not line.strip():
            continue
        r = json.loads(line)
        rec = r.get("odom_rec")
        if rec is None:
            if "event" in r:
                events.append(r)
            continue
        if rec["id"] == "0x304":
            v = rec["value"]
            if v["validity"] & 7 != 7:
                continue
            pose.append((rec["capture_us"], rec["received_monotonic_s"], v["x_mm"], v["y_mm"],
                         math.radians(v["yaw_deg"]), v["vx_mps"], v["vy_mps"], v["yaw_degps"]))
        elif rec["id"] == "0x344":
            counts.append((rec["capture_us"], *rec["value"]["counts"]))
    pose = np.array(sorted(set(pose)), float)
    counts = np.array(sorted(set(counts)), float)
    return pose, counts, events


def rest_windows(pose, min_rest=1.5):
    """Host-time windows of every rest (>= min_rest s) from the one before the first motion on."""
    t = pose[:, 1]
    moving = (np.hypot(pose[:, 5], pose[:, 6]) > 0.005) | (np.abs(pose[:, 7]) > 0.5)
    idx = np.flatnonzero(moving)
    if len(idx) == 0:
        raise ValueError("no motion")
    wins = [(t[idx[0]] - 2.5, t[idx[0]] - 0.1)]
    gaps = np.flatnonzero(np.diff(t[idx]) >= min_rest)
    for g in gaps:
        a, b = t[idx[g]], t[idx[g + 1]]
        wins.append((a + 0.5, b - 0.1))
    wins.append((t[idx[-1]] + 0.5, min(t[idx[-1]] + 3.0, t[-1] - 0.05)))
    return [w for w in wins if w[1] - w[0] >= 0.8]


def replay(pose, counts, p):
    """Firmware SE(2) step on 0x344 count deltas with the gyro yaw from 0x304."""
    tc = counts[:, 0]
    yaw_c = np.interp(tc, pose[:, 0], np.unwrap(pose[:, 4]))
    d = np.diff(counts[:, 1:], axis=0)
    a = np.diff(yaw_c) * p["g"]
    left = d[:, 2] * MM_PER_COUNT * p["sx"]
    right = -d[:, 1] * MM_PER_COUNT * p["sx"]
    trans = -d[:, 0] * MM_PER_COUNT * p["sy"]
    dx = (left + right) / 2
    dy = trans - p["L"] * a
    small = np.abs(a) < 1e-3
    a_safe = np.where(small, 1.0, a)
    sinc = np.where(small, 1 - a * a / 6, np.sin(a) / a_safe)
    cosc = np.where(small, a * (0.5 - a * a / 24), (1 - np.cos(a)) / a_safe)
    lx = sinc * dx - cosc * dy
    ly = cosc * dx + sinc * dy
    yaw = yaw_c[0] + np.concatenate(([0.0], np.cumsum(a)))
    c, s = np.cos(yaw[:-1]), np.sin(yaw[:-1])
    x = np.concatenate(([0.0], np.cumsum(c * lx - s * ly)))
    y = np.concatenate(([0.0], np.cumsum(s * lx + c * ly)))
    return tc, x, y, yaw


def odom_return(run_data, p, w0, w1):
    pose, counts, _, host_of = run_data
    tc, x, y, yaw = replay(pose, counts, p)
    th = host_of(tc)
    def med(w):
        sel = (th >= w[0]) & (th <= w[1])
        if sel.sum() < 3:
            raise ValueError("rest window without counts")
        return np.median(x[sel]), np.median(y[sel]), np.median(yaw[sel])
    x0, y0, a0 = med(w0)
    x1, y1, a1 = med(w1)
    c, s = math.cos(a0), math.sin(a0)
    dx, dy = x1 - x0, y1 - y0
    return np.array([c * dx + s * dy, -s * dx + c * dy, math.degrees(a1 - a0)])


def lidar_return(run, w0, w1):
    dims = ofm.load_dimensions(MAP)
    with ofm.level_scans(run).open() as stream:
        h = json.loads(next(stream))
        rays = h["angle_min"] + np.arange(1081) * h["angle_increment"]
        rows = scan_frames(stream, 1081, w0[0] - 0.5, w1[1] + 0.5)
    t = np.array([s for s, _ in rows])
    P = ofm.observe([r for _, r in rows], rays, 0.0).poses(dims)
    def med(w, col):
        sel = (t >= w[0]) & (t <= w[1]) & np.isfinite(P[:, col])
        return float(np.median(P[sel, col])) if sel.sum() >= 5 else float("nan")
    s = [med(w0, c) for c in range(3)]
    e = [med(w1, c) for c in range(3)]
    # Map X is along the start heading; rotate by the (small) start yaw.
    c, sn = math.cos(s[2]), math.sin(s[2])
    dx, dy = (e[0] - s[0]) * 1000, (e[1] - s[1]) * 1000
    return np.array([c * dx + sn * dy, -sn * dx + c * dy, math.degrees(e[2] - s[2])])


def camera_return(run, w0, w1):
    path = run / "cam/tape_baseline.csv"
    if not path.exists():
        return np.full(3, np.nan)
    cam = list(csv.DictReader(open(path)))
    ct = np.array([float(r["host_mono_s"]) for r in cam])
    def med(w, key, flag):
        v = np.array([float(r[key]) if r.get(flag) == "1" else np.nan for r in cam])
        sel = (ct >= w[0]) & (ct <= w[1]) & np.isfinite(v)
        return float(np.median(v[sel])) if sel.sum() >= 5 else float("nan")
    # Same sign convention as fig8_frame_eval (aligned to LiDAR).
    return np.array([-(med(w1, "x_err_mm", "cross_detected") - med(w0, "x_err_mm", "cross_detected")),
                     -(med(w1, "y_err_mm", "detected") - med(w0, "y_err_mm", "detected")),
                     -(med(w1, "yaw_err_deg", "detected") - med(w0, "yaw_err_deg", "detected"))])


def prepare(run):
    pose, counts, _ = load(run)
    wins = rest_windows(pose)
    w0 = wins[0]
    # node capture clock -> host monotonic, from the pose stream
    k = np.polyfit(pose[:, 0], pose[:, 1], 1)
    host_of = lambda tc: np.polyval(k, tc)  # noqa: E731
    data = (pose, counts, wins, host_of)
    # sanity: nominal replay vs firmware pose path length
    tc, x, y, _ = replay(pose, counts, NOMINAL)
    fx = np.interp(tc, pose[:, 0], pose[:, 2]) - np.interp(tc[0], pose[:, 0], pose[:, 2])
    fy = np.interp(tc, pose[:, 0], pose[:, 3]) - np.interp(tc[0], pose[:, 0], pose[:, 3])
    fw_gap = float(np.max(np.hypot(x - fx, y - fy)))
    legs = [dict(w1=w1, lidar=lidar_return(run, w0, w1), camera=camera_return(run, w0, w1)) for w1 in wins[1:]]
    return dict(name=f"{run.parent.name}/{run.name}", data=data, fw_gap_mm=fw_gap, legs=legs,
                path_mm=float(np.sum(np.hypot(np.diff(x), np.diff(y)))))


KEYS = ("g", "sx", "sy", "L")


def residuals(runs, p, ref="lidar", yaw_weight=10.0):
    """Start->rest displacement errors; components LiDAR could not observe stay NaN."""
    out = []
    for r in runs:
        w0 = r["data"][2][0]
        for leg in r["legs"]:
            e = odom_return(r["data"], p, w0, leg["w1"]) - leg[ref]
            e[2] *= yaw_weight  # 0.1 deg ~ 1 mm
            out.append(e)
    return np.concatenate(out) if out else np.zeros(0)


def fit(runs, free=KEYS, ref="lidar"):
    p = dict(NOMINAL)
    scale = dict(g=1e-3, sx=1e-3, sy=1e-3, L=1.0)
    for _ in range(8):  # Gauss-Newton with numeric Jacobian
        r0 = residuals(runs, p, ref)
        mask = np.isfinite(r0)
        J = []
        for k in free:
            q = dict(p); q[k] += scale[k]
            J.append((residuals(runs, q, ref) - r0) / scale[k])
        J = np.array(J).T[mask]
        step, *_ = np.linalg.lstsq(J, -r0[mask], rcond=None)
        for k, s in zip(free, step):
            p[k] += s
        if np.all(np.abs(step) < [scale[k] * 1e-3 for k in free]):
            break
    return p


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--free", default="g,sx,sy,L", help="parameters to fit (default g,sx,sy,L)")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    free = tuple(a.free.split(","))
    runs = []
    for run in a.runs:
        try:
            runs.append(prepare(run))
        except Exception as exc:  # noqa: BLE001
            print(f"skip {run}: {exc}")
    f = lambda v: f"{v[0]:+7.1f} {v[1]:+7.1f} {v[2]:+6.2f}"  # noqa: E731
    print(f"{'run / rest':34s} {'fw gap':>6s} | {'LiDAR dX dY dyaw':>24s} | {'camera dX dY dyaw':>24s} | {'ODOM nominal':>24s}")
    for r in runs:
        w0 = r["data"][2][0]
        for i, leg in enumerate(r["legs"], 1):
            o = odom_return(r["data"], NOMINAL, w0, leg["w1"])
            print(f"{r['name'] + ' #' + str(i):34s} {r['fw_gap_mm']:6.2f} | {f(leg['lidar'])} | {f(leg['camera'])} | {f(o)}")
    all_p = fit(runs, free)
    print("fit on all runs:", {k: round(float(v), 5) for k, v in all_p.items()})
    rows = []
    for i, r in enumerate(runs):
        p = fit(runs[:i] + runs[i + 1:], free)
        e0 = residuals([r], NOMINAL).reshape(-1, 3); e1 = residuals([r], p).reshape(-1, 3)
        e0[:, 2] /= 10; e1[:, 2] /= 10
        rows.append(dict(run=r["name"], nominal=e0.tolist(), calibrated=e1.tolist(), params={k: float(v) for k, v in p.items()}))
        def mag(e):
            return np.nanmax(np.hypot(np.nan_to_num(e[:, 0]), np.nan_to_num(e[:, 1])))
        print(f"held out {r['name']:30s} worst rest XY {mag(e0):6.1f} -> {mag(e1):6.1f} mm, |dyaw| {np.nanmax(np.abs(e0[:, 2])):.2f} -> {np.nanmax(np.abs(e1[:, 2])):.2f} deg"
              f"   (g {p['g']:.4f} sx {p['sx']:.4f} sy {p['sy']:.4f} L {p['L']:.1f})")
    E0 = np.concatenate([np.array(r["nominal"]) for r in rows]); E1 = np.concatenate([np.array(r["calibrated"]) for r in rows])
    rms = lambda E, c: float(np.sqrt(np.nanmean(E[:, c] ** 2)))  # noqa: E731
    print(f"leave-one-run-out vs LiDAR (all rests): RMS dX {rms(E0,0):.1f}->{rms(E1,0):.1f} mm, dY {rms(E0,1):.1f}->{rms(E1,1):.1f} mm, dyaw {rms(E0,2):.2f}->{rms(E1,2):.2f} deg")
    if a.json:
        a.json.write_text(json.dumps(dict(fit_all={k: float(v) for k, v in all_p.items()}, held_out=rows,
                                          runs=[dict(name=r["name"], path_mm=r["path_mm"], fw_gap_mm=r["fw_gap_mm"],
                                                     legs=[dict(lidar=l["lidar"].tolist(), camera=l["camera"].tolist()) for l in r["legs"]])
                                                for r in runs]), indent=1))


if __name__ == "__main__":
    main()
