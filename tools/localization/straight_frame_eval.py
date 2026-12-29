"""Offline LiDAR localization against the known outer-frame map vs F405 ODOM vs camera.

usage (from repo root): python tools/localization/straight_frame_eval.py <run_dir>
run_dir holds rc.jsonl (canable_rc), lidar-raw.jsonl (urg scan logger), cam/tape_baseline.csv.
Map: output/sim-review/outer-frame-20261213/map.json (6.979 x 3.504 m timber rectangle).
LiDAR gives the cross (Y) position and yaw in the map frame; X needs a face within 2.2 m.
"""
import csv
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, os.getcwd())
from tools.localization import outer_frame_map as ofm  # noqa: E402

MAP = Path("output/sim-review/outer-frame-20261213/map.json")


def main(run: Path) -> None:
    dims = ofm.load_dimensions(MAP)
    manual = run / "manual.jsonl"
    if not manual.exists():
        manual.symlink_to("rc.jsonl")
    t, obs, bounds = ofm.read_leg(run, 0.0)
    pose = obs.poses(dims)                    # along (X), across (Y), yaw [m, m, rad]
    recs = [json.loads(line) for line in open(run / "rc.jsonl") if line.strip()]
    tf = [r for r in recs if r.get("event") == "trajectory_fb"]
    f0, b1 = tf[0]["t"], tf[-1]["t"]

    def med(col, t0, t1):
        sel = (t >= t0) & (t <= t1) & np.isfinite(pose[:, col])
        return float(np.median(pose[sel, col])) if sel.sum() >= 5 else float("nan"), int(sel.sum())

    y0, n0 = med(1, f0 - 2.5, f0 - 0.1)
    a0, _ = med(2, f0 - 2.5, f0 - 0.1)
    x0, nx0 = med(0, f0 - 2.5, f0 - 0.1)
    y1, n1 = med(1, b1 + 0.3, b1 + 2.8)
    a1, _ = med(2, b1 + 0.3, b1 + 2.8)
    x1, nx1 = med(0, b1 + 0.3, b1 + 2.8)
    fe = [r for r in tf if r["axis"] == "front"][-1]
    oa_fe = math.radians(fe["local_yaw_deg"])
    od_dx = (fe["local_x_m"] + tf[-1]["local_x_m"] * math.cos(oa_fe) - tf[-1]["local_y_m"] * math.sin(oa_fe)) * 1000
    od_dy = (fe["local_y_m"] + tf[-1]["local_y_m"]) * 1000
    od_da = fe["local_yaw_deg"] + tf[-1]["local_yaw_deg"]
    print(f"LiDAR map pose at start: X {x0:+.3f} m (n={nx0}) Y {y0:+.4f} m yaw {math.degrees(a0):+.3f} deg (n={n0})")
    print(f"LiDAR return:  dX {(x1 - x0) * 1000:+.2f} mm  dY {(y1 - y0) * 1000:+.2f} mm  dyaw {math.degrees(a1 - a0):+.3f} deg")
    print(f"ODOM  return:  dX {od_dx:+.2f} mm  dY {od_dy:+.2f} mm  dyaw {od_da:+.3f} deg (ODOM frame = start heading)")

    # Trajectory: ODOM pose mapped into the map frame through the LiDAR start pose.
    ft = np.array([r["t"] for r in tf])
    leg_off = {"front": (0.0, 0.0, 0.0)}
    fx = []; fy = []; fa = []
    for r in tf:
        ox, oy, oa = (0.0, 0.0, 0.0) if r["axis"] == "front" else (fe["local_x_m"], fe["local_y_m"], math.radians(fe["local_yaw_deg"]))
        lx, ly = r["local_x_m"], r["local_y_m"]
        fx.append(ox + lx * math.cos(oa) - ly * math.sin(oa))
        fy.append(oy + lx * math.sin(oa) + ly * math.cos(oa))
        fa.append(oa + math.radians(r["local_yaw_deg"]))
    fx, fy, fa = map(np.array, (fx, fy, fa))
    sel = (t >= ft[0]) & (t <= ft[-1]) & np.isfinite(pose[:, 1]) & np.isfinite(pose[:, 2])
    ox = np.interp(t[sel], ft, fx); oy = np.interp(t[sel], ft, fy); oa = np.interp(t[sel], ft, fa)
    pred_y = y0 + ox * math.sin(a0) + oy * math.cos(a0)
    pred_a = a0 + oa
    ey = (pose[sel, 1] - pred_y) * 1000
    ea = np.degrees(pose[sel, 2] - pred_a)
    if ey.size:
        print(f"moving (n={ey.size}): LiDAR-ODOM  Y rms {np.sqrt(np.mean(ey**2)):.2f} max {np.abs(ey).max():.2f} mm | yaw rms {np.sqrt(np.mean(ea**2)):.3f} max {np.abs(ea).max():.3f} deg")
    still = (t >= f0 - 2.5) & (t <= f0 - 0.1) & np.isfinite(pose[:, 1])
    print(f"LiDAR static noise: Y std {np.std(pose[still, 1]) * 1000:.2f} mm, yaw std {np.degrees(np.nanstd(pose[still, 2])):.3f} deg")

    rows = [r for r in csv.DictReader(open(run / "cam/tape_baseline.csv")) if r["detected"] == "1"]
    ct = np.array([float(r["host_mono_s"]) for r in rows]); cy = np.array([float(r["y_err_mm"]) for r in rows]); ca = np.array([float(r["yaw_err_deg"]) for r in rows])
    m = lambda a, t0, t1: float(np.median(a[(ct >= t0) & (ct <= t1)]))
    print(f"camera return: dY {m(cy, b1 + .3, b1 + 2.8) - m(cy, f0 - 2.5, f0 - .1):+.2f} mm (tape frame, sign may differ)  dyaw {m(ca, b1 + .3, b1 + 2.8) - m(ca, f0 - 2.5, f0 - .1):+.3f} deg")
    cam_dx = float("nan")
    if "cross_detected" in rows[0] if rows else False:
        xr = [r for r in csv.DictReader(open(run / "cam/tape_baseline.csv")) if r.get("cross_detected") == "1"]
        xt = np.array([float(r["host_mono_s"]) for r in xr]); xv = np.array([float(r["x_err_mm"]) for r in xr])
        s0 = (xt >= f0 - 2.5) & (xt <= f0 - 0.1); s1 = (xt >= b1 + 0.3) & (xt <= b1 + 2.8)
        if s0.sum() >= 5 and s1.sum() >= 5:
            cam_dx = float(np.median(xv[s1]) - np.median(xv[s0]))
            print(f"camera cross tape: start X {np.median(xv[s0]):+.2f} mm (n={s0.sum()}), end {np.median(xv[s1]):+.2f} mm (n={s1.sum()}) -> return dX {cam_dx:+.2f} mm (camera image axis, sign may differ)")
        else:
            print(f"camera cross tape: not seen at both rests (start n={s0.sum()}, end n={s1.sum()})")
        fend = fe["t"]
        sm = (xt >= fend + 0.3) & (xt <= fend + 2.5)
        sel_m = (t >= fend + 0.3) & (t <= fend + 2.5) & np.isfinite(pose[:, 0])
        steps = [r for r in recs if r.get("event") == "trajectory_step_end"]
        if sm.sum() >= 5 and s0.sum() >= 5:
            lid_leg = (float(np.median(pose[sel_m, 0])) - x0) * 1000 if sel_m.sum() >= 5 else float("nan")
            print(f"turn rest: camera cross X {np.median(xv[sm]):+.2f} mm (n={sm.sum()}) vs start {np.median(xv[s0]):+.2f} | "
                  f"LiDAR leg {lid_leg:.2f} mm | ODOM leg {steps[0]['local_x_m'] * 1000:.2f} mm")
            print("  forward leg = tape spacing + (camera X at turn - camera X at start), sign per camera axis")
    out = run / "loc_eval.json"
    json.dump({"lidar_start": [x0, y0, a0], "lidar_return_mm_deg": [(x1 - x0) * 1000, (y1 - y0) * 1000, math.degrees(a1 - a0)],
               "odom_return_mm_deg": [od_dx, od_dy, od_da], "camera_return_dx_mm": cam_dx}, open(out, "w"), indent=1)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
