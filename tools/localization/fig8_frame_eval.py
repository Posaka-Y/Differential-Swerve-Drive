"""Crossed-eight evaluation: return error by LiDAR (outer frame map), camera cross tape, ODOM; tracking error."""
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


def main(run: Path) -> None:
    recs = [json.loads(line) for line in open(run / "rc.jsonl") if line.strip()]
    steps = {r["index"]: r["t"] for r in recs if r.get("event") == "float_step"}
    done = next((r["t"] for r in recs if r.get("event") == "float_profile_done"), None)
    end_reason = next((r.get("reason") for r in recs if r.get("event") == "manual_end"), None)
    follow = next((r.get("follower") or r.get("pose_fb") for r in recs if r.get("event") == "float_profile"), None)
    print("end:", end_reason)
    if 1 not in steps:
        print("trajectory never started"); return
    t1 = steps[1]
    w0 = (t1 - 2.5, t1 - 0.1)
    w1 = (steps[2] + 0.5, (done or steps[2] + 3.0) - 0.1) if 2 in steps else None
    tf = [r for r in recs if r.get("event") == "trajectory_fb"]
    if tf:
        pe = np.array([r["pos_err_mm"] for r in tf]); ye = np.array([r["yaw_err_deg"] for r in tf])
        print(f"tracking (ODOM): pos_err median {np.median(pe):.1f} p95 {np.percentile(pe, 95):.1f} max {pe.max():.1f} mm | yaw_err max {np.abs(ye).max():.2f} deg | final pos_err {pe[-1]:.2f} mm")
        last = tf[-1]
        print(f"ODOM return: dX {last['local_x_m'] * 1000:+.2f} dY {last['local_y_m'] * 1000:+.2f} mm dyaw {last['local_yaw_deg']:+.3f} deg")
    se = [r for r in recs if r.get("event") == "trajectory_step_end"]
    if se:
        print("step_end:", {k: se[-1].get(k) for k in ("t_s", "pos_err_mm", "yaw_err_deg", "settling", "done")})
    if w1 is None:
        print("no end rest"); return
    dims = ofm.load_dimensions(MAP)
    with ofm.level_scans(run).open() as stream:
        h = json.loads(next(stream))
        rays = h["angle_min"] + np.arange(1081) * h["angle_increment"]
        rows = scan_frames(stream, 1081, w0[0] - 0.5, w1[1] + 0.5)
    t = np.array([s for s, _ in rows])
    obs = ofm.observe([r for _, r in rows], rays, 0.0)
    P = obs.poses(dims)
    def med(win, col):
        sel = (t >= win[0]) & (t <= win[1]) & np.isfinite(P[:, col])
        return (float(np.median(P[sel, col])) if sel.sum() >= 5 else float("nan")), int(sel.sum())
    s = [med(w0, c) for c in range(3)]; e = [med(w1, c) for c in range(3)]
    print(f"LiDAR start: X {s[0][0]:+.4f} (n={s[0][1]}) Y {s[1][0]:+.4f} (n={s[1][1]}) yaw {math.degrees(s[2][0]):+.3f} deg")
    print(f"LiDAR return: dX {(e[0][0] - s[0][0]) * 1000:+.2f} dY {(e[1][0] - s[1][0]) * 1000:+.2f} mm dyaw {math.degrees(e[2][0] - s[2][0]):+.3f} deg")
    cam = [r for r in csv.DictReader(open(run / "cam/tape_baseline.csv"))]
    ct = np.array([float(r["host_mono_s"]) for r in cam])
    def cmed(win, key, flag):
        v = np.array([float(r[key]) if r[flag] == "1" else np.nan for r in cam])
        sel = (ct >= win[0]) & (ct <= win[1]) & np.isfinite(v)
        return (float(np.median(v[sel])) if sel.sum() >= 5 else float("nan")), int(sel.sum())
    cx0, cx1 = cmed(w0, "x_err_mm", "cross_detected"), cmed(w1, "x_err_mm", "cross_detected")
    cy0, cy1 = cmed(w0, "y_err_mm", "detected"), cmed(w1, "y_err_mm", "detected")
    ca0, ca1 = cmed(w0, "yaw_err_deg", "detected"), cmed(w1, "yaw_err_deg", "detected")
    # camera sign: robot forward = -(x_err change), robot left/yaw opposite to LiDAR (run14-18)
    print(f"camera return: dX {-(cx1[0] - cx0[0]):+.2f} (n={cx0[1]}/{cx1[1]}) dY {-(cy1[0] - cy0[0]):+.2f} mm dyaw {-(ca1[0] - ca0[0]):+.3f} deg  (signs aligned to LiDAR)")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
