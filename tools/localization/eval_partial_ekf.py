"""Regression benchmark: ODOM-only vs Simple Correction (Localizer) vs PartialObservationEKF.

Evaluates three complementary suites:
  1. Real 32 m 4-trench closed-loop MCAP logs (2026-12-23..24) + real-MCAP fault injection
     (single-side occlusion, mixed-pixel/outlier bursts, parallel-wall range cap).
  2. Real 2026-12-18 lateral round-trip logs (a1..a3, c1..c3) reproducing the
     +8.5..+24.3 mm LiDAR-ODOM longitudinal discrepancy after lateral cycles.
  3. Synthetic ground-truth benchmarks on the competition field geometry
     (lateral round-trip, long multi-trench loop, parallel-wall corridor,
     single-side occlusion, outlier/mixed-pixel bursts).

Usage:
  python3 -m tools.localization.eval_partial_ekf --out output/sim-review/lidar-ekf-20261228
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
from pathlib import Path

import numpy as np

from tools.bagpack import mcap_reader
from tools.constants.robot_constants import ODOMETRY
from tools.localization import outer_frame_map as ofm
from tools.localization.core import GridMatcher, Localizer, Match, Odom, Pose, Scan, rotate
from tools.localization.odom_recal import load as load_1218, profile_start, rest_windows
from tools.localization.partial_ekf import (
    EKFConfig,
    GyroSample,
    PartialObservationEKF,
    imu_gyro_z_to_base,
    wrap_angle,
)
from tools.localization.scan_map import scan_frames
from tools.localization.timber_lines import TimberLineMatcher, TimberSegment

ROOT = Path(__file__).resolve().parents[2]
FIELD_USDA = ROOT / "simulation/isaac_sim/fields/kantou_haru_robocon_2027.usda"
OUTER_MAP_JSON = ROOT / "output/sim-review/outer-frame-20261213/map.json"
DEFAULT_MCAP_DIR = Path("/home/posaka/Desktop/Differential-Swerve-Drive/.local/logs")
DEFAULT_1218_DIR = Path("/home/posaka/Desktop/Differential-Swerve-Drive/.local/firmware/tests")

REAL_MCAP_RUNS = (
    "trench_four_smooth_yaw6r6_20261224_181938_a1e0d7",
    "trench_four_smooth_yaw6r6tx_20261224_184927_595bef",
    "trench_four_smooth_ff40_20261223_223157_ef8459",
    "trench_four_smooth_b40_20261223_215255_8ad47c",
)

REAL_1218_RUNS = (
    ("2026-12-18_axis-dev12", "a1"),
    ("2026-12-18_axis-dev12", "a2"),
    ("2026-12-18_axis-dev12", "a3"),
    ("2026-12-18_axis-spring2", "c1"),
    ("2026-12-18_axis-spring2", "c2"),
    ("2026-12-18_axis-spring2", "c3"),
)

MOUNT_BASE = Pose(*ODOMETRY["lidar_link"]["xyz_m"][:2], 0.0)


def build_field_grid(resolution: float = 0.015) -> tuple[GridMatcher, list[tuple[float, float, float, float]]]:
    """Build GridMatcher from kantou_haru_robocon_2027.usda (identical to field_map_node)."""
    field = FIELD_USDA.read_text().split('def Xform "Field"', 1)[1]
    floor, timber = field.split('def Xform "Timber"', 1)
    timber = timber.split("\n    }", 1)[0]

    def bounds(line: str):
        (x, y, _), (r, t, _) = ast.literal_eval(line)
        return float(x), float(y), float(r), float(t)

    extent = r"float3\[\] extent = (.+)"
    (base_line,) = re.findall(extent, floor.split('def Mesh "Floor"', 1)[1])
    walls = [bounds(line) for line in re.findall(extent, timber)]
    x0, y0, x1, y1 = bounds(base_line)
    w = math.ceil((x1 - x0) / resolution)
    h = math.ceil((y1 - y0) / resolution)
    occ = np.zeros((h, w), dtype=bool)
    for l, b, r, t in walls:
        lo = math.floor((l - x0) / resolution)
        hi = math.ceil((r - x0) / resolution)
        rlo = math.floor((b - y0) / resolution)
        rhi = math.ceil((t - y0) / resolution)
        occ[rlo:rhi, lo:hi] = True
    return GridMatcher(occ, ~occ, (x0, y0), resolution), walls


def build_outer_frame_matcher() -> TimberLineMatcher:
    """Build exact continuous-wall TimberLineMatcher from outer-frame map.json."""
    cfg = json.loads(OUTER_MAP_JSON.read_text())
    segs = [
        TimberSegment(s["id"], tuple(s["start"]), tuple(s["end"]), tuple(s["normal"]), s["axis"])
        for s in cfg["segments"]
    ]
    return TimberLineMatcher(segs)


def lidar_angles_to_base(angle_min: float, angle_increment: float) -> tuple[float, float]:
    rot = np.asarray(ODOMETRY["lidar_link"]["rotation_to_base"], dtype=float)
    v0 = rot @ np.array([math.cos(angle_min), math.sin(angle_min), 0.0])
    v1 = rot @ np.array([math.cos(angle_min + angle_increment), math.sin(angle_min + angle_increment), 0.0])
    a0, a1 = math.atan2(v0[1], v0[0]), math.atan2(v1[1], v1[0])
    da = (a1 - a0 + math.pi) % math.tau - math.pi
    return a0, da


def decode_laserscan_cdr(b: bytes) -> tuple[float, float, float, float, float, float, np.ndarray]:
    c = mcap_reader.Cursor(b[4:], "<" if b[1] else ">")
    sec, ns = c.get("iI", 4)
    c.string(True)  # frame_id
    angle_min, _angle_max, angle_inc, time_inc, _scan_time, rmin, rmax = c.get("7f", 4)
    n_ranges = c.get("I", 4)
    dtype = "<f4" if b[1] else ">f4"
    ranges = np.frombuffer(c.take(4 * n_ranges), dtype=dtype).astype(np.float64)
    return sec + ns * 1e-9, angle_min, angle_inc, max(0.0, time_inc), rmin, rmax, ranges


def parse_start_pose_from_session(run_dir: Path) -> Pose:
    sj = run_dir / "session.json"
    if sj.exists():
        cmd = " ".join(json.loads(sj.read_text()).get("cmd", []))
        mx = re.search(r"start_x_m:=([-\d.]+)", cmd)
        my = re.search(r"start_y_m:=([-\d.]+)", cmd)
        myaw = re.search(r"start_yaw_deg:=([-\d.]+)", cmd)
        if mx and my and myaw:
            return Pose(float(mx.group(1)), float(my.group(1)), math.radians(float(myaw.group(1))))
    return Pose(6.452, 3.462, math.pi)


def scan_wall_rms_mm(matcher: GridMatcher, pose: Pose, scan: Scan, mount: Pose = MOUNT_BASE) -> float:
    """Independent scan-to-map wall distance RMS (inliers < 60 mm) in mm."""
    vals = scan.ranges
    idx = np.flatnonzero(np.isfinite(vals) & (vals >= scan.range_min) & (vals <= min(scan.range_max, 6.0)))
    if len(idx) < 20:
        return float("nan")
    stride = max(1, len(idx) // 180)
    idx = idx[::stride]
    ang = scan.angle_min + scan.angle_increment * idx
    pts_l = vals[idx, None] * np.column_stack((np.cos(ang), np.sin(ang)))
    pts_b = rotate(pts_l, mount.yaw) + (mount.x, mount.y)
    pts_m = rotate(pts_b, pose.yaw) + (pose.x, pose.y)
    dists, _ = matcher.distances(pts_m)
    inliers = np.abs(dists) < 0.060
    if inliers.sum() < 15:
        return float("nan")
    return float(np.sqrt(np.mean(dists[inliers] ** 2)) * 1000.0)


def load_mcap_stream(mcap_path: Path, scan_stride: int = 2):
    """Load ordered (odom, gyro, scans) from a real MCAP file."""
    odoms: list[Odom] = []
    gyros: list[GyroSample] = []
    scans: list[Scan] = []
    scan_idx = 0
    for _t, topic, name, enc, b in mcap_reader.raw(mcap_path, "pure"):
        if topic == "/odom":
            d = mcap_reader.decode(name, b, enc)
            odoms.append(
                Odom(
                    d["stamp_ns"] * 1e-9,
                    (1, 0, 0),
                    Pose(d["x_m"], d["y_m"], d["yaw_rad"]),
                    (d["vx_m_s"], d["vy_m_s"], d["yaw_rate_rad_s"]),
                )
            )
        elif topic == "/imu/data_raw":
            d = mcap_reader.decode(name, b, enc)
            gyros.append(GyroSample(d["stamp_ns"] * 1e-9, imu_gyro_z_to_base(d["gyro_rad_s"])))
        elif topic == "/scan":
            if scan_idx % scan_stride == 0:
                ts, amin, ainc, tinc, rmin, rmax, ranges = decode_laserscan_cdr(b)
                a0, da = lidar_angles_to_base(amin, ainc)
                scans.append(Scan(ts, a0, da, tinc, rmin, rmax, ranges))
            scan_idx += 1
    odoms.sort(key=lambda s: s.stamp)
    gyros.sort(key=lambda s: s.stamp)
    scans.sort(key=lambda s: s.stamp)
    return odoms, gyros, scans


def _inject_fault_on_scan(
    scan: Scan, t_rel: float, idx: int, fault_mode: str, rng: np.random.Generator
) -> Scan:
    """Apply realistic fault injection to a real LaserScan."""
    if fault_mode == "none":
        return scan
    ranges = scan.ranges.copy()
    bearings = scan.angle_min + scan.angle_increment * np.arange(len(ranges))
    if fault_mode == "single_side_occlusion":
        # Occlude right half (bearings < 0) during mid-run trench segment [20s, 55s].
        if 20.0 <= t_rel <= 55.0:
            ranges[bearings < 0.0] = np.inf
    elif fault_mode == "parallel_wall_cap":
        # Cap range to 2.2 m during [15s, 65s] so end walls vanish inside trenches.
        if 15.0 <= t_rel <= 65.0:
            ranges[ranges > 2.2] = np.inf
    elif fault_mode == "outlier_mixed_pixels":
        # Periodic bursts of mixed pixels + false closer wall shifts (simulating opponent/clutter).
        in_burst = any(abs(t_rel - tc) <= 1.2 for tc in (18.0, 38.0, 58.0))
        if in_burst:
            fin = np.flatnonzero(np.isfinite(ranges))
            if len(fin) > 0:
                # 45% of beams shifted closer by 130-180 mm (false obstacle / mixed pixels).
                pick = rng.random(len(fin)) < 0.45
                ranges[fin[pick]] = np.maximum(
                    scan.range_min + 0.02,
                    ranges[fin[pick]] - rng.uniform(0.13, 0.18, pick.sum()),
                )
    return Scan(
        scan.stamp,
        scan.angle_min,
        scan.angle_increment,
        scan.time_increment,
        scan.range_min,
        scan.range_max,
        ranges,
    )


def run_estimators_on_stream(
    matcher: GridMatcher,
    odoms: list[Odom],
    gyros: list[GyroSample],
    scans: list[Scan],
    init_pose: Pose,
    *,
    mount: Pose = MOUNT_BASE,
    fault_mode: str = "none",
    ekf_config: EKFConfig | None = None,
    seed: int = 20261228,
):
    """Run ODOM-only, Simple Localizer, and PartialObservationEKF on a synchronized stream."""
    t0 = odoms[0].stamp
    odom_map_T_odom = init_pose.compose(odoms[0].pose.inverse())
    loc = Localizer(matcher, mount)
    loc.initialize(odoms[0], init_pose)
    ekf = PartialObservationEKF(matcher, mount, config=ekf_config or EKFConfig())
    ekf.initialize(odoms[0], init_pose)

    rng = np.random.default_rng(seed)
    g_idx = 0
    s_idx = 0
    pending_scan: Scan | None = None
    pending_clean: Scan | None = None

    traj = {"t": [], "odom": [], "simple": [], "ekf": []}
    jumps = {"simple": [], "ekf": []}
    yaw_jumps = {"simple": [], "ekf": []}
    wall_rms = {"odom": [], "simple": [], "ekf": []}
    simple_counts = {"accepted": 0, "accepted_partial": 0, "rejected": 0}
    ekf_counts = {"accepted": 0, "accepted_partial": 0, "mahalanobis_rejected": 0, "other_rejected": 0}

    prev_simple = init_pose
    prev_ekf = init_pose

    for k, od in enumerate(odoms):
        while g_idx < len(gyros) and gyros[g_idx].stamp <= od.stamp:
            ekf.add_gyro(gyros[g_idx])
            g_idx += 1

        if k > 0:
            loc.add_odom(od)
            ekf.add_odom(od)

        while s_idx < len(scans) and scans[s_idx].end <= od.stamp:
            pending_clean = scans[s_idx]
            pending_scan = _inject_fault_on_scan(
                pending_clean, pending_clean.stamp - t0, s_idx, fault_mode, rng
            )
            s_idx += 1

        p_odom = odom_map_T_odom.compose(od.pose)
        p_simple_before = loc.estimate(od.stamp).map_T_base
        p_ekf_before = ekf.estimate(od.stamp).map_T_base

        if pending_scan is not None and pending_scan.end <= od.stamp:
            m_simple = loc.match_scan(pending_scan, od.stamp)
            if m_simple.reason == "accepted":
                simple_counts["accepted"] += 1
            elif m_simple.reason == "accepted_partial":
                simple_counts["accepted_partial"] += 1
            else:
                simple_counts["rejected"] += 1

            m_ekf = ekf.match_scan(pending_scan, od.stamp)
            if m_ekf.reason == "accepted":
                ekf_counts["accepted"] += 1
            elif m_ekf.reason == "accepted_partial":
                ekf_counts["accepted_partial"] += 1
            elif m_ekf.reason == "mahalanobis_rejected":
                ekf_counts["mahalanobis_rejected"] += 1
            else:
                ekf_counts["other_rejected"] += 1

            p_simple_after = loc.estimate(od.stamp).map_T_base
            p_ekf_after = ekf.estimate(od.stamp).map_T_base
            jumps["simple"].append(
                math.hypot(p_simple_after.x - p_simple_before.x, p_simple_after.y - p_simple_before.y) * 1000.0
            )
            jumps["ekf"].append(
                math.hypot(p_ekf_after.x - p_ekf_before.x, p_ekf_after.y - p_ekf_before.y) * 1000.0
            )
            yaw_jumps["simple"].append(abs(math.degrees(wrap_angle(p_simple_after.yaw - p_simple_before.yaw))))
            yaw_jumps["ekf"].append(abs(math.degrees(wrap_angle(p_ekf_after.yaw - p_ekf_before.yaw))))

            # Evaluate independent scan-to-map wall RMS against the clean scan every 5th scan.
            if s_idx % 5 == 0 and pending_clean is not None:
                for key, pose in (("odom", p_odom), ("simple", p_simple_after), ("ekf", p_ekf_after)):
                    r_mm = scan_wall_rms_mm(matcher, pose, pending_clean, mount)
                    if math.isfinite(r_mm):
                        wall_rms[key].append(r_mm)

            pending_scan = None
            pending_clean = None

        p_simple = loc.estimate(od.stamp).map_T_base
        p_ekf = ekf.estimate(od.stamp).map_T_base
        prev_simple, prev_ekf = p_simple, p_ekf

        if k % 5 == 0 or k == len(odoms) - 1:
            traj["t"].append(od.stamp - t0)
            traj["odom"].append([p_odom.x, p_odom.y, p_odom.yaw])
            traj["simple"].append([p_simple.x, p_simple.y, p_simple.yaw])
            traj["ekf"].append([p_ekf.x, p_ekf.y, p_ekf.yaw])

    # Compute traveled distance from odom.
    pts = np.array(traj["odom"])
    path_m = float(np.sum(np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))))

    def closure(final_p: Pose):
        return {
            "xy_mm": round(math.hypot(final_p.x - init_pose.x, final_p.y - init_pose.y) * 1000.0, 2),
            "dx_mm": round((final_p.x - init_pose.x) * 1000.0, 2),
            "dy_mm": round((final_p.y - init_pose.y) * 1000.0, 2),
            "yaw_deg": round(math.degrees(wrap_angle(final_p.yaw - init_pose.yaw)), 3),
        }

    def rms_stats(arr):
        if not arr:
            return {"median_mm": None, "p95_mm": None}
        return {
            "median_mm": round(float(np.median(arr)), 2),
            "p95_mm": round(float(np.percentile(arr, 95)), 2),
        }

    final_odom = odom_map_T_odom.compose(odoms[-1].pose)
    summary = {
        "duration_s": round(odoms[-1].stamp - t0, 2),
        "path_m": round(path_m, 2),
        "scans_used": len(scans),
        "closure": {
            "odom": closure(final_odom),
            "simple": closure(prev_simple),
            "ekf": closure(prev_ekf),
        },
        "wall_rms": {k: rms_stats(v) for k, v in wall_rms.items()},
        "max_step_jump_mm": {
            "simple": round(float(max(jumps["simple"])) if jumps["simple"] else 0.0, 2),
            "ekf": round(float(max(jumps["ekf"])) if jumps["ekf"] else 0.0, 2),
        },
        "max_yaw_jump_deg": {
            "simple": round(float(max(yaw_jumps["simple"])) if yaw_jumps["simple"] else 0.0, 3),
            "ekf": round(float(max(yaw_jumps["ekf"])) if yaw_jumps["ekf"] else 0.0, 3),
        },
        "update_counts": {"simple": simple_counts, "ekf": ekf_counts},
        "ekf_stats": dict(ekf.stats),
    }
    return summary, traj


def evaluate_real_mcaps(mcap_dir: Path, matcher: GridMatcher, scan_stride: int = 2):
    """Suite A: Real 32 m 4-trench closed-loop MCAP runs + real-MCAP fault injection."""
    results = {"runs": {}, "stress": {}, "sample_traj": None}
    if not mcap_dir.exists():
        return results

    clean_ref_traj = None
    primary_stream = None
    primary_init = None
    primary_name = REAL_MCAP_RUNS[0]

    for name in REAL_MCAP_RUNS:
        run_dir = mcap_dir / name
        mcaps = sorted(run_dir.glob("rosbag2*/*.mcap"))
        if not mcaps:
            continue
        init_pose = parse_start_pose_from_session(run_dir)
        odoms, gyros, scans = load_mcap_stream(mcaps[0], scan_stride=scan_stride)
        summary, traj = run_estimators_on_stream(matcher, odoms, gyros, scans, init_pose)
        results["runs"][name] = summary
        if name == primary_name:
            clean_ref_traj = traj
            primary_stream = (odoms, gyros, scans)
            primary_init = init_pose
            results["sample_traj"] = traj

    # Fault injection on primary real MCAP run, scored against clean EKF trajectory.
    if primary_stream is not None and clean_ref_traj is not None:
        odoms, gyros, scans = primary_stream
        ref_xy = np.array(clean_ref_traj["ekf"])[:, :2]
        ref_yaw = np.array(clean_ref_traj["ekf"])[:, 2]
        for fault in ("single_side_occlusion", "parallel_wall_cap", "outlier_mixed_pixels"):
            summary, traj = run_estimators_on_stream(
                matcher, odoms, gyros, scans, primary_init, fault_mode=fault
            )
            diff_metrics = {}
            for est in ("odom", "simple", "ekf"):
                arr = np.array(traj[est])
                dxy = np.hypot(arr[:, 0] - ref_xy[:, 0], arr[:, 1] - ref_xy[:, 1]) * 1000.0
                dyaw = np.abs(np.array([math.degrees(wrap_angle(a - b)) for a, b in zip(arr[:, 2], ref_yaw)]))
                diff_metrics[est] = {
                    "rms_xy_mm": round(float(np.sqrt(np.mean(dxy**2))), 2),
                    "max_xy_mm": round(float(np.max(dxy)), 2),
                    "rms_yaw_deg": round(float(np.sqrt(np.mean(dyaw**2))), 3),
                    "max_yaw_deg": round(float(np.max(dyaw)), 3),
                }
            summary["vs_clean_ref"] = diff_metrics
            results["stress"][fault] = summary

    return results


def evaluate_real_1218_axis(tests_dir: Path):
    """Suite B: Real 2026-12-18 lateral round-trip logs (a1..a3, c1..c3) on outer-frame map."""
    out = {"runs": {}}
    if not tests_dir.exists() or not OUTER_MAP_JSON.exists():
        return out
    matcher = build_outer_frame_matcher()
    dims = ofm.load_dimensions(OUTER_MAP_JSON)

    for group, run_name in REAL_1218_RUNS:
        run_dir = tests_dir / group / run_name
        if not (run_dir / "rc.jsonl").exists():
            continue
        pose_arr, _counts, events = load_1218(run_dir)
        wins = rest_windows(pose_arr, profile_start(events))
        if len(wins) < 2:
            continue
        t_start, t_end = wins[0][0], wins[-1][1]
        with ofm.level_scans(run_dir).open() as stream:
            hdr = json.loads(next(stream))
            angle_min = float(hdr["angle_min"])
            angle_inc = float(hdr["angle_increment"])
            rays = angle_min + np.arange(1081) * angle_inc
            raw_scans = scan_frames(stream, 1081, t_start - 0.5, t_end + 0.5)

        scan_ts = np.array([s for s, _ in raw_scans])
        lidar_poses = ofm.observe([r for _, r in raw_scans], rays, 0.0).poses(dims)

        def med_lidar(w):
            sel = (scan_ts >= w[0]) & (scan_ts <= w[1])
            vals = []
            for c in range(3):
                ok = sel & np.isfinite(lidar_poses[:, c])
                vals.append(float(np.median(lidar_poses[ok, c])) if ok.sum() >= 5 else float("nan"))
            return vals

        start_ref = med_lidar(wins[0])
        if not all(math.isfinite(v) for v in start_ref):
            continue
        init_pose = Pose(*start_ref)

        # Build Odom stream on host monotonic clock (pose_arr col 1) with pose in metres.
        sel_p = (pose_arr[:, 1] >= wins[0][0]) & (pose_arr[:, 1] <= wins[-1][1])
        p_sub = pose_arr[sel_p]
        odoms = [
            Odom(
                float(row[1]),
                (1, 0, 0),
                Pose(float(row[2]) * 1e-3, float(row[3]) * 1e-3, float(row[4])),
                (float(row[5]), float(row[6]), math.radians(float(row[7]))),
            )
            for row in p_sub
        ]
        # Scans from level_scans are already in base-aligned level angles (angle_min..+135 deg).
        scans = [
            Scan(float(ts), angle_min, angle_inc, 0.0, 0.08, 6.0, np.asarray(r, dtype=float))
            for ts, r in raw_scans[::2]
            if wins[0][0] <= ts <= wins[-1][1]
        ]
        gyros = [GyroSample(float(row[1]), math.radians(float(row[7]))) for row in p_sub]

        # Run estimators.
        odom_map_T_odom = init_pose.compose(odoms[0].pose.inverse())
        loc = Localizer(matcher, MOUNT_BASE)
        loc.initialize(odoms[0], init_pose)
        ekf = PartialObservationEKF(matcher, MOUNT_BASE, config=EKFConfig(gyro_weight=0.5))
        ekf.initialize(odoms[0], init_pose)

        s_i = 0
        g_i = 0
        hist_t, hist_o, hist_s, hist_e = [], [], [], []
        for k, od in enumerate(odoms):
            while g_i < len(gyros) and gyros[g_i].stamp <= od.stamp:
                ekf.add_gyro(gyros[g_i])
                g_i += 1
            if k > 0:
                loc.add_odom(od)
                ekf.add_odom(od)
            while s_i < len(scans) and scans[s_i].end <= od.stamp:
                loc.match_scan(scans[s_i], od.stamp)
                ekf.match_scan(scans[s_i], od.stamp)
                s_i += 1
            po = odom_map_T_odom.compose(od.pose)
            ps = loc.estimate(od.stamp).map_T_base
            pe = ekf.estimate(od.stamp).map_T_base
            hist_t.append(od.stamp)
            hist_o.append((po.x, po.y, po.yaw))
            hist_s.append((ps.x, ps.y, ps.yaw))
            hist_e.append((pe.x, pe.y, pe.yaw))

        hist_t = np.array(hist_t)
        arrs = {"odom": np.array(hist_o), "simple": np.array(hist_s), "ekf": np.array(hist_e)}
        legs = []
        for w_idx, w in enumerate(wins[1:], 1):
            ref = med_lidar(w)
            if not all(math.isfinite(v) for v in ref):
                continue
            sel = (hist_t >= w[0]) & (hist_t <= w[1])
            leg_err = {}
            for key, arr in arrs.items():
                mx, my, myaw = np.median(arr[sel], axis=0)
                ex = (ref[0] - mx) * 1000.0
                ey = (ref[1] - my) * 1000.0
                eyaw = math.degrees(wrap_angle(ref[2] - myaw))
                leg_err[key] = {
                    "dx_mm": round(ex, 2),
                    "dy_mm": round(ey, 2),
                    "xy_mm": round(math.hypot(ex, ey), 2),
                    "yaw_deg": round(eyaw, 3),
                }
            legs.append({"rest": w_idx, "errors": leg_err})
        out["runs"][f"{group}/{run_name}"] = {"legs": legs, "ekf_stats": dict(ekf.stats)}

    return out


# ---------------------------------------------------------------------------
# Suite C: Synthetic Ground-Truth Benchmarks on Competition Field Geometry
# ---------------------------------------------------------------------------

def _raycast_boxes(origin: np.ndarray, rays: np.ndarray, boxes: list[tuple[float, float, float, float]]) -> np.ndarray:
    ranges = np.full(len(rays), np.inf)
    for xmin, ymin, xmax, ymax in boxes:
        low = (xmin, ymin)
        high = (xmax, ymax)
        for axis in (0, 1):
            tang = 1 - axis
            for face in (low[axis], high[axis]):
                with np.errstate(divide="ignore", invalid="ignore"):
                    dist = (face - origin[axis]) / rays[:, axis]
                    hit = origin[tang] + dist * rays[:, tang]
                valid = (dist > 0.0) & (hit >= low[tang]) & (hit <= high[tang])
                ranges = np.minimum(ranges, np.where(valid, dist, np.inf))
    return ranges


def _synthetic_scan(
    t: float,
    truth: Pose,
    boxes: list[tuple[float, float, float, float]],
    rng: np.random.Generator,
    *,
    range_max: float = 6.0,
    noise_std: float = 0.004,
    occlude_right: bool = False,
    outlier_burst: bool = False,
) -> Scan:
    angles = np.deg2rad(np.linspace(-135.0, 135.0, 541))
    laser = truth.compose(MOUNT_BASE)
    origin = np.array([laser.x, laser.y], dtype=float)
    rays = rotate(np.column_stack((np.cos(angles), np.sin(angles))), laser.yaw)
    ranges = _raycast_boxes(origin, rays, boxes)
    if occlude_right:
        ranges[angles < 0.0] = np.inf
    fin = (ranges >= 0.08) & (ranges <= range_max)
    ranges[~fin] = np.inf
    ranges[fin] += rng.normal(0.0, noise_std, fin.sum())
    if outlier_burst:
        fin_idx = np.flatnonzero(np.isfinite(ranges))
        pick = rng.random(len(fin_idx)) < 0.45
        ranges[fin_idx[pick]] = np.maximum(0.10, ranges[fin_idx[pick]] - rng.uniform(0.14, 0.19, pick.sum()))
    return Scan(t, float(angles[0]), float(angles[1] - angles[0]), 0.0, 0.08, range_max, ranges)


def _polyline_trajectory(waypoints: list[tuple[float, float, float]], speed: float = 0.7, dt: float = 0.02):
    """Generate smooth constant-speed ground-truth Pose samples along waypoints."""
    ts, poses = [0.0], [Pose(*waypoints[0])]
    t = 0.0
    for (x0, y0, a0), (x1, y1, a1) in zip(waypoints[:-1], waypoints[1:]):
        dist = math.hypot(x1 - x0, y1 - y0)
        da = wrap_angle(a1 - a0)
        dur = max(dist / speed, abs(da) / 0.8, 0.4)
        n = max(1, int(round(dur / dt)))
        for i in range(1, n + 1):
            u = i / n
            t += dt
            ts.append(t)
            poses.append(Pose(x0 + u * (x1 - x0), y0 + u * (y1 - y0), wrap_angle(a0 + u * da)))
    return ts, poses


def _simulate_odom_and_gyro(
    ts: list[float],
    truths: list[Pose],
    rng: np.random.Generator,
    *,
    init_offset: Pose = Pose(0.0, 0.0, 0.0),
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    cross_slip_xy: float = 0.0,
    gyro_bias_deg_s: float = 0.0,
    gyro_noise_deg_s: float = 0.08,
):
    """Synthesize drifted ODOM + realistic Gyro streams from ground-truth SE(2) trajectory."""
    ox, oy, oyaw = init_offset.x, init_offset.y, init_offset.yaw
    odoms = [Odom(ts[0], (1, 0, 0), Pose(ox, oy, oyaw))]
    gyros = [GyroSample(ts[0], 0.0)]
    bias_rad = math.radians(gyro_bias_deg_s)
    noise_rad = math.radians(gyro_noise_deg_s)
    for k in range(1, len(ts)):
        dt = ts[k] - ts[k - 1]
        p0, p1 = truths[k - 1], truths[k]
        c0, s0 = math.cos(p0.yaw), math.sin(p0.yaw)
        dx_w, dy_w = p1.x - p0.x, p1.y - p0.y
        dx_b = c0 * dx_w + s0 * dy_w
        dy_b = -s0 * dx_w + c0 * dy_w
        dyaw_true = wrap_angle(p1.yaw - p0.yaw)

        # Drift model: scale error + lateral-to-longitudinal slip + wheel noise.
        dx_m = dx_b * scale_x + cross_slip_xy * abs(dy_b) + rng.normal(0.0, 0.0005 * math.sqrt(dt))
        dy_m = dy_b * scale_y + rng.normal(0.0, 0.0005 * math.sqrt(dt))
        omega_gyro = dyaw_true / dt + bias_rad + rng.normal(0.0, noise_rad)
        # Odom yaw has slightly larger drift than pure gyro.
        dyaw_odom = dyaw_true + (bias_rad * 1.5 + rng.normal(0.0, noise_rad * 1.4)) * dt

        ym = oyaw + 0.5 * dyaw_odom
        ox += math.cos(ym) * dx_m - math.sin(ym) * dy_m
        oy += math.sin(ym) * dx_m + math.cos(ym) * dy_m
        oyaw = wrap_angle(oyaw + dyaw_odom)
        odoms.append(Odom(ts[k], (1, 0, 0), Pose(ox, oy, oyaw)))
        gyros.append(GyroSample(ts[k], omega_gyro))
    return odoms, gyros


def _eval_synthetic_scenario(
    name: str,
    matcher: GridMatcher,
    boxes: list[tuple[float, float, float, float]],
    waypoints: list[tuple[float, float, float]],
    *,
    speed: float = 0.7,
    init_offset: Pose = Pose(0.0, 0.0, 0.0),
    scale_x: float = 1.006,
    scale_y: float = 0.994,
    cross_slip_xy: float = 0.008,
    gyro_bias_deg_s: float = 0.08,
    range_max_fn=None,
    occlude_fn=None,
    outlier_fn=None,
    corridor_window: tuple[float, float] | None = None,
    seed: int = 20261228,
):
    rng = np.random.default_rng(seed)
    ts, truths = _polyline_trajectory(waypoints, speed=speed, dt=0.02)
    odoms, gyros = _simulate_odom_and_gyro(
        ts,
        truths,
        rng,
        init_offset=Pose(0.0, 0.0, 0.0),
        scale_x=scale_x,
        scale_y=scale_y,
        cross_slip_xy=cross_slip_xy,
        gyro_bias_deg_s=gyro_bias_deg_s,
    )
    init_pose = Pose(
        truths[0].x + init_offset.x,
        truths[0].y + init_offset.y,
        wrap_angle(truths[0].yaw + init_offset.yaw),
    )
    odom_map_T_odom = init_pose.compose(odoms[0].pose.inverse())
    loc = Localizer(matcher, MOUNT_BASE)
    loc.initialize(odoms[0], init_pose)
    init_std = max(0.03, math.hypot(init_offset.x, init_offset.y) * 1.1)
    init_yaw_std = max(math.radians(1.5), abs(init_offset.yaw) * 1.2)
    ekf = PartialObservationEKF(
        matcher,
        MOUNT_BASE,
        config=EKFConfig(init_pos_std_m=init_std, init_yaw_std_rad=init_yaw_std),
    )
    ekf.initialize(odoms[0], init_pose)

    errs = {"odom": [], "simple": [], "ekf": []}
    jumps = {"simple": [], "ekf": []}
    corridor_along = {"simple": [], "ekf": []}
    traj = {"t": [], "truth": [], "odom": [], "simple": [], "ekf": []}

    for k, (t, truth, od, gy) in enumerate(zip(ts, truths, odoms, gyros)):
        ekf.add_gyro(gy)
        if k > 0:
            loc.add_odom(od)
            ekf.add_odom(od)

        p_o = odom_map_T_odom.compose(od.pose)
        p_s_pre = loc.estimate(t).map_T_base
        p_e_pre = ekf.estimate(t).map_T_base

        # 10 Hz LiDAR scans (every 5th 50 Hz odom step).
        if k > 0 and k % 5 == 0:
            rmax = range_max_fn(t, truth) if range_max_fn else 6.0
            occ = occlude_fn(t, truth) if occlude_fn else False
            outl = outlier_fn(t, truth) if outlier_fn else False
            scan = _synthetic_scan(
                t, truth, boxes, rng, range_max=rmax, occlude_right=occ, outlier_burst=outl
            )
            loc.match_scan(scan, t)
            ekf.match_scan(scan, t)

            p_s_post = loc.estimate(t).map_T_base
            p_e_post = ekf.estimate(t).map_T_base
            jumps["simple"].append(math.hypot(p_s_post.x - p_s_pre.x, p_s_post.y - p_s_pre.y) * 1000.0)
            jumps["ekf"].append(math.hypot(p_e_post.x - p_e_pre.x, p_e_post.y - p_e_pre.y) * 1000.0)

        p_s = loc.estimate(t).map_T_base
        p_e = ekf.estimate(t).map_T_base
        for key, p in (("odom", p_o), ("simple", p_s), ("ekf", p_e)):
            errs[key].append(
                [
                    (p.x - truth.x) * 1000.0,
                    (p.y - truth.y) * 1000.0,
                    math.degrees(wrap_angle(p.yaw - truth.yaw)),
                ]
            )
        if corridor_window and corridor_window[0] <= t <= corridor_window[1]:
            corridor_along["simple"].append((p_s.x - truth.x) * 1000.0)
            corridor_along["ekf"].append((p_e.x - truth.x) * 1000.0)

        if k % 3 == 0 or k == len(ts) - 1:
            traj["t"].append(round(t, 3))
            traj["truth"].append([truth.x, truth.y, truth.yaw])
            traj["odom"].append([p_o.x, p_o.y, p_o.yaw])
            traj["simple"].append([p_s.x, p_s.y, p_s.yaw])
            traj["ekf"].append([p_e.x, p_e.y, p_e.yaw])

    metrics = {}
    for key, arr_list in errs.items():
        arr = np.array(arr_list)
        xy = np.hypot(arr[:, 0], arr[:, 1])
        yaw = np.abs(arr[:, 2])
        metrics[key] = {
            "rms_xy_mm": round(float(np.sqrt(np.mean(xy**2))), 2),
            "max_xy_mm": round(float(np.max(xy)), 2),
            "rms_x_mm": round(float(np.sqrt(np.mean(arr[:, 0] ** 2))), 2),
            "rms_y_mm": round(float(np.sqrt(np.mean(arr[:, 1] ** 2))), 2),
            "final_xy_mm": round(float(xy[-1]), 2),
            "rms_yaw_deg": round(float(np.sqrt(np.mean(yaw**2))), 3),
            "max_yaw_deg": round(float(np.max(yaw)), 3),
        }

    result = {
        "name": name,
        "duration_s": round(ts[-1], 2),
        "path_m": round(
            float(
                sum(
                    math.hypot(b.x - a.x, b.y - a.y)
                    for a, b in zip(truths[:-1], truths[1:])
                )
            ),
            2,
        ),
        "metrics": metrics,
        "max_step_jump_mm": {
            "simple": round(float(max(jumps["simple"])) if jumps["simple"] else 0.0, 2),
            "ekf": round(float(max(jumps["ekf"])) if jumps["ekf"] else 0.0, 2),
        },
        "ekf_stats": dict(ekf.stats),
    }
    if corridor_window and corridor_along["ekf"]:
        result["corridor_along_drift_mm"] = {
            "simple": round(float(np.ptp(corridor_along["simple"])), 2),
            "ekf": round(float(np.ptp(corridor_along["ekf"])), 2),
        }
    return result, traj


def evaluate_synthetic_suite(matcher: GridMatcher, boxes: list[tuple[float, float, float, float]]):
    """Suite C: 5 ground-truth scenarios on the competition field."""
    out = {"scenarios": {}, "trajs": {}}

    # 1. Lateral round-trip (5 cycles in open East apron, reproducing 12/18 +12 mm/cycle slip).
    lat_wps = [(6.0, 2.2, math.pi)]
    for _ in range(5):
        lat_wps.extend([(6.0, 4.6, math.pi), (6.0, 2.2, math.pi)])
    res, tr = _eval_synthetic_scenario(
        "lateral_roundtrip",
        matcher,
        boxes,
        lat_wps,
        speed=0.6,
        scale_x=1.004,
        scale_y=0.996,
        cross_slip_xy=0.006,  # ~+14 mm longitudinal slip per 2.4 m lateral cycle
        gyro_bias_deg_s=0.10,
        seed=101,
    )
    out["scenarios"]["lateral_roundtrip"] = res
    out["trajs"]["lateral_roundtrip"] = tr

    # 2. Long multi-trench loop (~26 m through Trench 2 & Trench 3).
    loop_wps = [
        (6.2, 3.46, math.pi),
        (5.5, 2.48, math.pi),
        (1.5, 2.48, math.pi),
        (1.2, 4.44, 0.0),
        (5.5, 4.44, 0.0),
        (6.2, 3.46, math.pi),
        (5.5, 2.48, math.pi),
        (1.5, 2.48, math.pi),
        (1.2, 4.44, 0.0),
        (6.2, 3.46, math.pi),
    ]
    res, tr = _eval_synthetic_scenario(
        "long_trench_loop",
        matcher,
        boxes,
        loop_wps,
        speed=0.85,
        scale_x=1.008,
        scale_y=0.992,
        cross_slip_xy=0.008,
        gyro_bias_deg_s=0.12,
        seed=102,
    )
    out["scenarios"]["long_trench_loop"] = res
    out["trajs"]["long_trench_loop"] = tr

    # 3. Parallel-wall-only corridor (range-limited inside Trench 2 -> exits to West open area).
    corr_wps = [(4.8, 2.48, math.pi), (2.2, 2.48, math.pi), (0.9, 2.48, math.pi)]
    res, tr = _eval_synthetic_scenario(
        "parallel_wall_corridor",
        matcher,
        boxes,
        corr_wps,
        speed=0.5,
        init_offset=Pose(0.065, -0.045, math.radians(2.8)),
        scale_x=1.0,
        scale_y=1.0,
        cross_slip_xy=0.0,
        gyro_bias_deg_s=0.02,
        range_max_fn=lambda t, p: 2.0 if p.x > 2.3 else 6.0,
        corridor_window=(0.2, 4.8),
        seed=103,
    )
    out["scenarios"]["parallel_wall_corridor"] = res
    out["trajs"]["parallel_wall_corridor"] = tr

    # 4. Single-side occlusion in trench (south/right wall blocked inside Trench 2).
    occ_wps = [(5.6, 2.48, math.pi), (1.4, 2.48, math.pi), (1.4, 4.44, 0.0), (5.6, 4.44, 0.0)]
    res, tr = _eval_synthetic_scenario(
        "single_side_occlusion",
        matcher,
        boxes,
        occ_wps,
        speed=0.7,
        scale_x=1.006,
        scale_y=0.994,
        cross_slip_xy=0.006,
        gyro_bias_deg_s=0.10,
        occlude_fn=lambda t, p: 2.0 <= p.x <= 5.0 and p.y < 3.0,
        seed=104,
    )
    out["scenarios"]["single_side_occlusion"] = res
    out["trajs"]["single_side_occlusion"] = tr

    # 5. Outlier / mixed-pixel burst stress test.
    res, tr = _eval_synthetic_scenario(
        "outlier_mixed_pixel_burst",
        matcher,
        boxes,
        occ_wps,
        speed=0.7,
        scale_x=1.006,
        scale_y=0.994,
        cross_slip_xy=0.006,
        gyro_bias_deg_s=0.10,
        outlier_fn=lambda t, p: any(abs(t - tc) <= 0.8 for tc in (3.0, 8.0, 13.0)),
        seed=105,
    )
    out["scenarios"]["outlier_mixed_pixel_burst"] = res
    out["trajs"]["outlier_mixed_pixel_burst"] = tr

    return out


# ---------------------------------------------------------------------------
# Report Generation (HTML + Markdown)
# ---------------------------------------------------------------------------

def _svg_trajectory(traj: dict, title: str, boxes=None, width: int = 560, height: int = 380) -> str:
    """Render an inline SVG trajectory comparison chart."""
    pad = 36
    x_min, x_max, y_min, y_max = 0.0, 7.0, 0.0, 6.924
    sx = (width - 2 * pad) / (x_max - x_min)
    sy = (height - 2 * pad) / (y_max - y_min)
    sc = min(sx, sy)
    ox = (width - sc * (x_max - x_min)) / 2
    oy = (height - sc * (y_max - y_min)) / 2

    def pt(x, y):
        return f"{ox + (x - x_min) * sc:.1f},{height - (oy + (y - y_min) * sc):.1f}"

    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'style="background:#0f172a;border-radius:8px;border:1px solid #334155">',
        f'<text x="14" y="22" fill="#e2e8f0" font-size="13" font-weight="600">{title}</text>',
    ]
    if boxes:
        for l, b, r, t in boxes:
            px = ox + (l - x_min) * sc
            py = height - (oy + (t - y_min) * sc)
            pw = max(1.5, (r - l) * sc)
            ph = max(1.5, (t - b) * sc)
            parts.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" fill="#475569"/>')

    series = [
        ("truth", "#94a3b8", "1.5", "4,3"),
        ("odom", "#f97316", "1.6", ""),
        ("simple", "#38bdf8", "1.6", ""),
        ("ekf", "#22c55e", "2.0", ""),
    ]
    for key, color, sw, dash in series:
        if key not in traj or not traj[key]:
            continue
        pts = " ".join(pt(p[0], p[1]) for p in traj[key])
        d_attr = f' stroke-dasharray="{dash}"' if dash else ""
        parts.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="{sw}"{d_attr} points="{pts}"/>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_bar_comparison(labels: list[str], odom_vals: list[float], simple_vals: list[float], ekf_vals: list[float], title: str, unit: str = "mm") -> str:
    width, height = 640, 280
    pad_l, pad_r, pad_t, pad_b = 56, 20, 36, 56
    vmax = max(max(odom_vals + simple_vals + ekf_vals, default=1.0) * 1.15, 1.0)
    gw = (width - pad_l - pad_r) / max(len(labels), 1)
    bw = min(22.0, gw * 0.24)
    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'style="background:#0f172a;border-radius:8px;border:1px solid #334155">',
        f'<text x="14" y="22" fill="#e2e8f0" font-size="13" font-weight="600">{title} ({unit})</text>',
    ]
    for g in range(5):
        yv = vmax * g / 4.0
        yp = height - pad_b - (height - pad_t - pad_b) * g / 4.0
        parts.append(f'<line x1="{pad_l}" y1="{yp:.1f}" x2="{width - pad_r}" y2="{yp:.1f}" stroke="#1e293b"/>')
        parts.append(f'<text x="{pad_l - 6}" y="{yp + 4:.1f}" fill="#94a3b8" font-size="10" text-anchor="end">{yv:.0f}</text>')

    for i, lbl in enumerate(labels):
        cx = pad_l + (i + 0.5) * gw
        for j, (val, col) in enumerate(((odom_vals[i], "#f97316"), (simple_vals[i], "#38bdf8"), (ekf_vals[i], "#22c55e"))):
            bh = (height - pad_t - pad_b) * (val / vmax)
            x = cx + (j - 1.5) * bw
            y = height - pad_b - bh
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw - 2:.1f}" height="{max(1.0, bh):.1f}" fill="{col}" rx="2"/>')
            parts.append(f'<text x="{x + bw / 2 - 1:.1f}" y="{y - 3:.1f}" fill="#cbd5e1" font-size="9" text-anchor="middle">{val:.1f}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{height - pad_b + 16}" fill="#cbd5e1" font-size="10" text-anchor="middle">{lbl}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def write_html_report(out_dir: Path, data: dict, boxes: list[tuple[float, float, float, float]]):
    synth = data["synthetic"]["scenarios"]
    synth_labels = list(synth.keys())
    short_labels = [s.replace("_", " ")[:18] for s in synth_labels]
    bar_rms = _svg_bar_comparison(
        short_labels,
        [synth[k]["metrics"]["odom"]["rms_xy_mm"] for k in synth_labels],
        [synth[k]["metrics"]["simple"]["rms_xy_mm"] for k in synth_labels],
        [synth[k]["metrics"]["ekf"]["rms_xy_mm"] for k in synth_labels],
        "Synthetic Ground-Truth Position RMS Error",
        "mm",
    )
    bar_max = _svg_bar_comparison(
        short_labels,
        [synth[k]["metrics"]["odom"]["max_xy_mm"] for k in synth_labels],
        [synth[k]["metrics"]["simple"]["max_xy_mm"] for k in synth_labels],
        [synth[k]["metrics"]["ekf"]["max_xy_mm"] for k in synth_labels],
        "Synthetic Ground-Truth Max Position Error",
        "mm",
    )

    real_traj_svg = ""
    if data["real_mcap"].get("sample_traj"):
        real_traj_svg = _svg_trajectory(
            data["real_mcap"]["sample_traj"],
            "Real 31.9 m 4-Trench MCAP (trench_four_smooth_yaw6r6_20261224)",
            boxes,
        )
    synth_traj_svg = _svg_trajectory(
        data["synthetic"]["trajs"]["long_trench_loop"],
        "Synthetic 28 m Multi-Trench Loop (Ground Truth vs Estimators)",
        boxes,
    )

    def synth_rows():
        rows = []
        for k, sc in synth.items():
            m = sc["metrics"]
            rows.append(
                f"<tr><td>{k}</td>"
                f"<td>{m['odom']['rms_xy_mm']:.1f} / {m['odom']['max_xy_mm']:.1f}</td>"
                f"<td>{m['simple']['rms_xy_mm']:.1f} / {m['simple']['max_xy_mm']:.1f}</td>"
                f"<td><b>{m['ekf']['rms_xy_mm']:.1f} / {m['ekf']['max_xy_mm']:.1f}</b></td>"
                f"<td>{m['odom']['rms_yaw_deg']:.2f}° → {m['simple']['rms_yaw_deg']:.2f}° → <b>{m['ekf']['rms_yaw_deg']:.2f}°</b></td>"
                f"<td>{sc['max_step_jump_mm']['simple']:.1f} → <b>{sc['max_step_jump_mm']['ekf']:.1f}</b></td>"
                f"<td>{sc['ekf_stats']['rejected_mahalanobis']}</td></tr>"
            )
        return "\n".join(rows)

    def real_rows():
        rows = []
        for name, r in data["real_mcap"]["runs"].items():
            cl = r["closure"]
            wr = r["wall_rms"]
            rows.append(
                f"<tr><td>{name}</td><td>{r['path_m']:.1f} m</td>"
                f"<td>{cl['odom']['xy_mm']:.1f} mm ({cl['odom']['yaw_deg']:+.2f}°)</td>"
                f"<td>{cl['simple']['xy_mm']:.1f} mm ({cl['simple']['yaw_deg']:+.2f}°)</td>"
                f"<td><b>{cl['ekf']['xy_mm']:.1f} mm ({cl['ekf']['yaw_deg']:+.2f}°)</b></td>"
                f"<td>{wr['odom']['median_mm']} / {wr['simple']['median_mm']} / <b>{wr['ekf']['median_mm']}</b> mm</td>"
                f"<td>{r['max_step_jump_mm']['simple']:.1f} → <b>{r['max_step_jump_mm']['ekf']:.1f}</b> mm</td>"
                f"<td>{r['update_counts']['ekf']['mahalanobis_rejected']}</td></tr>"
            )
        return "\n".join(rows)

    def stress_rows():
        rows = []
        for fault, r in data["real_mcap"]["stress"].items():
            v = r["vs_clean_ref"]
            rows.append(
                f"<tr><td>{fault}</td>"
                f"<td>{v['odom']['rms_xy_mm']:.1f} / {v['odom']['max_xy_mm']:.1f}</td>"
                f"<td>{v['simple']['rms_xy_mm']:.1f} / {v['simple']['max_xy_mm']:.1f}</td>"
                f"<td><b>{v['ekf']['rms_xy_mm']:.1f} / {v['ekf']['max_xy_mm']:.1f}</b></td>"
                f"<td>{r['max_step_jump_mm']['simple']:.1f} → <b>{r['max_step_jump_mm']['ekf']:.1f}</b> mm</td>"
                f"<td>{r['update_counts']['ekf']['mahalanobis_rejected']}</td></tr>"
            )
        return "\n".join(rows)

    html = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8"/>
<title>LiDAR Partial Observation EKF Benchmark (2026-12-28)</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background:#020617; color:#e2e8f0; margin:0; padding:24px; }}
  h1, h2 {{ color:#f8fafc; }}
  .grid {{ display:flex; flex-wrap:wrap; gap:16px; margin:16px 0; }}
  .legend {{ display:flex; gap:18px; font-size:13px; margin:8px 0 16px; }}
  .dot {{ display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:6px; }}
  table {{ border-collapse:collapse; width:100%; margin:12px 0 24px; font-size:13px; background:#0f172a; }}
  th, td {{ border:1px solid #334155; padding:8px 10px; text-align:left; }}
  th {{ background:#1e293b; color:#f1f5f9; }}
</style>
</head>
<body>
<h1>LiDAR 部分観測 EKF ベンチマーク (2026-12-28)</h1>
<p>ODOM単体 / 現行固定ゲイン補正 (<code>Localizer</code>) / <b>部分観測 EKF (<code>PartialObservationEKF</code>)</b> の比較。法線方向射影カルマンゲイン + Joseph形式共分散更新 + Mahalanobis距離ゲート + Gyro/ODOM予測融合。</p>
<div class="legend">
  <span><i class="dot" style="background:#94a3b8"></i>Ground Truth</span>
  <span><i class="dot" style="background:#f97316"></i>ODOM Only</span>
  <span><i class="dot" style="background:#38bdf8"></i>Simple Correction (Localizer)</span>
  <span><i class="dot" style="background:#22c55e"></i>Partial Observation EKF</span>
</div>

<div class="grid">
  {bar_rms}
  {bar_max}
</div>
<div class="grid">
  {real_traj_svg}
  {synth_traj_svg}
</div>

<h2>1. 実機 32 m 4トレンチ閉路 MCAP リプレイ (2026-12-23〜24)</h2>
<table>
  <tr><th>MCAP Run</th><th>走行距離</th><th>ODOM 帰着誤差</th><th>Simple 帰着誤差</th><th>Partial EKF 帰着誤差</th><th>壁残差中央値 (O/S/E)</th><th>最大1歩跳び (S→E)</th><th>EKF ゲート棄却</th></tr>
  {real_rows()}
</table>

<h2>2. 実機 MCAP 故障注入ストレス試験 (vs クリーンEKF基準)</h2>
<table>
  <tr><th>注入故障</th><th>ODOM RMS/Max (mm)</th><th>Simple RMS/Max (mm)</th><th>Partial EKF RMS/Max (mm)</th><th>最大1歩跳び (S→E)</th><th>EKF ゲート棄却</th></tr>
  {stress_rows()}
</table>

<h2>3. 合成 Ground-Truth ベンチマーク (大会フィールド geometry)</h2>
<table>
  <tr><th>シナリオ</th><th>ODOM RMS/Max (mm)</th><th>Simple RMS/Max (mm)</th><th>Partial EKF RMS/Max (mm)</th><th>方位RMS (O→S→E)</th><th>最大1歩跳び (mm)</th><th>EKF ゲート棄却</th></tr>
  {synth_rows()}
</table>
</body>
</html>
"""
    (out_dir / "index.html").write_text(html, encoding="utf-8")


def write_markdown_report(out_dir: Path, data: dict):
    lines = [
        "# LiDAR 部分観測 EKF 設計・回帰ベンチマーク (2026-12-28)",
        "",
        "実機 MCAP ログ（2026-12-23〜24 の 32 m 4トレンチ閉路 4 本）、2026-12-18 実機横往復ログ（a1〜a3 / c1〜c3）、および大会フィールド（`kantou_haru_robocon_2027.usda`）の合成 Ground-Truth シナリオ 5 条件を使い、**ODOM単体 / 現行固定ゲイン補正（`Localizer`） / 部分観測 EKF（`PartialObservationEKF`）** を比較評価した。",
        "",
        "- 実装: `tools/localization/partial_ekf.py`",
        "- ベンチマーク: `tools/localization/eval_partial_ekf.py`",
        "- 単体テスト: `tools/localization/test_partial_ekf.py`",
        "- 比較グラフ HTML: `index.html` / 集計 JSON: `results.json`",
        "",
        "## 設計要点",
        "",
        "1. **Gyro + ODOM 予測融合**: 機体座標系の ODOM 増分並進に `imu_link` の Z 軸ジャイロ（`robot_constants.json` の `rotation_to_base[2][2] = -1` を適用）を融合し、走行距離・旋回量・横移動に伴う前後滑り（`alpha_xy`）を反映した SE(2) 共分散 `P` を伝播。",
        "2. **法線方向射影カルマン更新（未観測軸の厳密保護）**: 平行壁のみの区間では観測行列 `H = [[nx, ny, 0], [0, 0, 1]]`（または 1 軸のみ `[[nx, ny, 0]]`）を構築し、カルマンゲインを観測部分空間へ射影（`K = Pi_obs @ K_raw`）＋ Joseph 形式共分散更新を適用。これにより事前共分散に交差相関があっても未観測の接線方向（壁に沿う軸）への状態更新量および分散変化は数値誤差レベルで厳密にゼロとなる。",
        "3. **Mahalanobis 距離ゲート**: 自由度別のカイ二乗閾値（1-DOF: `7.88`, 2-DOF: `10.60`, 3-DOF: `12.84`, 約 99.5%）と RMS・インライア数ガードにより、外れ値・片面遮蔽・混在画素による誤マッチを状態跳びなしで棄却。",
        "",
        "## 1. 実機 32 m 4トレンチ閉路 MCAP リプレイ (2026-12-23〜24)",
        "",
        "| Run | 距離 | ODOM 帰着 XY / Yaw | Simple 帰着 XY / Yaw | Partial EKF 帰着 XY / Yaw | 壁残差中央値 (O/S/E) | 最大1歩跳び (S→E) | EKF ゲート棄却 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, r in data["real_mcap"]["runs"].items():
        cl, wr = r["closure"], r["wall_rms"]
        lines.append(
            f"| `{name}` | {r['path_m']:.1f} m | {cl['odom']['xy_mm']:.1f} mm / {cl['odom']['yaw_deg']:+.2f}° "
            f"| {cl['simple']['xy_mm']:.1f} mm / {cl['simple']['yaw_deg']:+.2f}° "
            f"| **{cl['ekf']['xy_mm']:.1f} mm / {cl['ekf']['yaw_deg']:+.2f}°** "
            f"| {wr['odom']['median_mm']} / {wr['simple']['median_mm']} / **{wr['ekf']['median_mm']}** mm "
            f"| {r['max_step_jump_mm']['simple']:.1f} → **{r['max_step_jump_mm']['ekf']:.1f}** mm "
            f"| {r['update_counts']['ekf']['mahalanobis_rejected']} |"
        )

    lines.extend([
        "",
        "## 2. 実機 MCAP 故障注入ストレス試験 (`trench_four_smooth_yaw6r6_20261224_181938_a1e0d7`)",
        "",
        "| 注入故障 | ODOM RMS / Max (mm) | Simple RMS / Max (mm) | Partial EKF RMS / Max (mm) | 最大1歩跳び (S→E) | EKF ゲート棄却 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for fault, r in data["real_mcap"]["stress"].items():
        v = r["vs_clean_ref"]
        lines.append(
            f"| `{fault}` | {v['odom']['rms_xy_mm']:.1f} / {v['odom']['max_xy_mm']:.1f} "
            f"| {v['simple']['rms_xy_mm']:.1f} / {v['simple']['max_xy_mm']:.1f} "
            f"| **{v['ekf']['rms_xy_mm']:.1f} / {v['ekf']['max_xy_mm']:.1f}** "
            f"| {r['max_step_jump_mm']['simple']:.1f} → **{r['max_step_jump_mm']['ekf']:.1f}** mm "
            f"| {r['update_counts']['ekf']['mahalanobis_rejected']} |"
        )

    if data["real_1218"]["runs"]:
        lines.extend([
            "",
            "## 3. 実機 2026-12-18 横往復ログ リプレイ (`a1〜a3`, `c1〜c3`, 対外枠 LiDAR 基準)",
            "",
            "| Run | Rest #1 (横往復後) dX (O / S / E) mm | Final XY 誤差 (O / S / E) mm | Final Yaw 誤差 (O / S / E) deg |",
            "|---|---:|---:|---:|",
        ])
        for name, r in data["real_1218"]["runs"].items():
            legs = r["legs"]
            if not legs:
                continue
            r1 = legs[0]["errors"]
            rf = legs[-1]["errors"]
            lines.append(
                f"| `{name}` | {r1['odom']['dx_mm']:+.1f} / {r1['simple']['dx_mm']:+.1f} / **{r1['ekf']['dx_mm']:+.1f}** "
                f"| {rf['odom']['xy_mm']:.1f} / {rf['simple']['xy_mm']:.1f} / **{rf['ekf']['xy_mm']:.1f}** "
                f"| {rf['odom']['yaw_deg']:+.2f} / {rf['simple']['yaw_deg']:+.2f} / **{rf['ekf']['yaw_deg']:+.2f}** |"
            )

    lines.extend([
        "",
        "## 4. 合成 Ground-Truth ベンチマーク (大会フィールド geometry)",
        "",
        "| シナリオ | 距離 | ODOM RMS / Max (mm) | Simple RMS / Max (mm) | Partial EKF RMS / Max (mm) | 方位 RMS (O/S/E) | 最大1歩跳び (S→E) | EKF ゲート棄却 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for name, sc in data["synthetic"]["scenarios"].items():
        m = sc["metrics"]
        lines.append(
            f"| `{name}` | {sc['path_m']:.1f} m "
            f"| {m['odom']['rms_xy_mm']:.1f} / {m['odom']['max_xy_mm']:.1f} "
            f"| {m['simple']['rms_xy_mm']:.1f} / {m['simple']['max_xy_mm']:.1f} "
            f"| **{m['ekf']['rms_xy_mm']:.1f} / {m['ekf']['max_xy_mm']:.1f}** "
            f"| {m['odom']['rms_yaw_deg']:.2f}° / {m['simple']['rms_yaw_deg']:.2f}° / **{m['ekf']['rms_yaw_deg']:.2f}°** "
            f"| {sc['max_step_jump_mm']['simple']:.1f} → **{sc['max_step_jump_mm']['ekf']:.1f}** mm "
            f"| {sc['ekf_stats']['rejected_mahalanobis']} |"
        )

    corr = data["synthetic"]["scenarios"].get("parallel_wall_corridor", {}).get("corridor_along_drift_mm")
    if corr:
        lines.extend([
            "",
            f"- 平行壁のみ区間（`parallel_wall_corridor`）での未観測軸（壁沿い X）変動幅: Simple `{corr['simple']:.2f} mm` vs Partial EKF `{corr['ekf']:.2f} mm`。",
        ])

    lines.extend([
        "",
        "## 実機再開時の確認点・残課題",
        "",
        "1. `localization_node.py` への統合時は、`PartialObservationEKF` の共分散 `P` を `/localization/pose` の `PoseWithCovarianceStamped` へそのまま出力し、制御側にはまず shadow モードで比較記録する。",
        "2. 180° 往復でのジャイロ倍率 (`gyro_scale`) と静止バイアス推定を実機で同定し、`EKFConfig` へ反映する。",
        "3. トレンチ入口付近で相手機やメッシュかごが視野を横切る際、Mahalanobis ゲート連続棄却時の縮退遷移（`MODE_ODOM_ONLY` へのフォールバック）と復帰挙動を実機ログで再検証する。",
        "",
    ])
    (out_dir / "README.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mcap-dir", type=Path, default=DEFAULT_MCAP_DIR)
    ap.add_argument("--tests-1218-dir", type=Path, default=DEFAULT_1218_DIR)
    ap.add_argument("--out", type=Path, default=ROOT / "output/sim-review/lidar-ekf-20261228")
    ap.add_argument("--scan-stride", type=int, default=2)
    args = ap.parse_args()

    matcher, boxes = build_field_grid(0.015)
    print("Running Suite A: Real 32 m MCAP replay + fault injection...")
    real_mcap = evaluate_real_mcaps(args.mcap_dir, matcher, scan_stride=args.scan_stride)
    print("Running Suite B: Real 2026-12-18 lateral round-trip replay...")
    real_1218 = evaluate_real_1218_axis(args.tests_1218_dir)
    print("Running Suite C: Synthetic ground-truth benchmarks...")
    synthetic = evaluate_synthetic_suite(matcher, boxes)

    args.out.mkdir(parents=True, exist_ok=True)
    # Strip heavy trajectory arrays from results.json to keep it clean and compact.
    json_payload = {
        "real_mcap": {k: v for k, v in real_mcap.items() if k != "sample_traj"},
        "real_1218": real_1218,
        "synthetic": {"scenarios": synthetic["scenarios"]},
    }
    (args.out / "results.json").write_text(json.dumps(json_payload, indent=2), encoding="utf-8")

    full_data = {"real_mcap": real_mcap, "real_1218": real_1218, "synthetic": synthetic}
    write_html_report(args.out, full_data, boxes)
    write_markdown_report(args.out, full_data)
    print(f"Benchmark complete. Reports written to {args.out}")


if __name__ == "__main__":
    main()
