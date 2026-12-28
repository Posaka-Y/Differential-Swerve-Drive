"""Synthetic Day-1 rehearsal generator (CSV / JSONL / MCAP) & ground-truth verifier.

Injects realistic sensor noise, gross outlier spikes/label-flips, and missing/NaN
dropouts across all 4 calibration modules to verify end-to-end truth recovery.
"""

from __future__ import annotations

import csv
import json
import math
import random
import struct
from pathlib import Path
from typing import Any, Dict, List, Tuple

from tools.bagpack.mcap_reader import MAGIC


def _pack_mcap_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack("<I", len(b)) + b


def _pack_mcap_record(op: int, payload: bytes) -> bytes:
    return struct.pack("<BQ", op, len(payload)) + payload


def write_minimal_json_mcap(path: Path, topic: str, rows: List[Tuple[int, Dict[str, Any]]]) -> None:
    """Write a valid uncompressed MCAP file with JSON-encoded messages (zero dependencies)."""
    chunks = [MAGIC]
    # Opcode 3: Schema (id=1, name="json")
    chunks.append(_pack_mcap_record(3, struct.pack("<H", 1) + _pack_mcap_str("json")))
    # Opcode 4: Channel (id=1, schema_id=1, topic, encoding="json")
    chunks.append(
        _pack_mcap_record(
            4,
            struct.pack("<HH", 1, 1) + _pack_mcap_str(topic) + _pack_mcap_str("json"),
        )
    )
    for seq, (t_ns, payload_dict) in enumerate(rows):
        data = json.dumps(payload_dict, separators=(",", ":")).encode("utf-8")
        chunks.append(_pack_mcap_record(5, struct.pack("<HIQQ", 1, seq, t_ns, t_ns) + data))
    chunks.append(_pack_mcap_record(15, b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(chunks))


DEFAULT_GROUND_TRUTH: Dict[str, Any] = {
    "rolling": {
        "rolling_decel_m_s2": 0.42,
        "rolling_mu": 0.42 / 9.80665,
        "restitution": 0.08,
    },
    "suction": {
        "center_bias_mm": [1.8, -1.2],
        "semi_axes_50_mm": [14.5, 11.0],
        "angle_deg": 25.0,
        "anisotropy_ratio": 14.5 / 11.0,
        "r_safe_90_mm": 7.75,
        "dz_safe_90_mm": 4.2,
    },
    "gyro": {
        "scale_factor": 1.0185,
        "bias_rad_s": -0.0042,
        "bias_deg_s": math.degrees(-0.0042),
        "asymmetry_pct": 0.12,
    },
    "hand_eye": {
        "mount_offset_r_mm": 6.4,
        "mount_offset_t_mm": -3.8,
        "z_slope_r_mm_per_m": 12.5,
        "z_slope_t_mm_per_m": -8.2,
        "theta_zero_offset_deg": 1.35,
        "base_origin_offset_mm": [2.7, -1.9],
    },
}


def generate_rehearsal_dataset(out_dir: Path, seed: int = 20261228) -> Dict[str, Any]:
    """Generate realistic noisy/outlier/missing datasets for all 4 modules in out_dir."""
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    gt = DEFAULT_GROUND_TRUTH

    # --- 1. Rolling Resistance (CSV, 14 trials: 10 train + 4 holdout) ---
    rolling_path = out_dir / "rolling.csv"
    a_true = gt["rolling"]["rolling_decel_m_s2"]
    rest_true = gt["rolling"]["restitution"]
    with rolling_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["trial_id", "split", "t_s", "x_m", "y_m", "v_before_m_s", "v_after_m_s"])
        for k in range(14):
            tid = f"roll_{k:02d}"
            split = "holdout" if k >= 10 else "train"
            v0 = rng.uniform(0.55, 1.05)
            a_k = a_true * rng.gauss(1.0, 0.025)
            heading = math.radians(rng.uniform(-35.0, 35.0))
            ux, uy = math.cos(heading), math.sin(heading)
            x0, y0 = rng.uniform(-0.1, 0.1), rng.uniform(-0.1, 0.1)
            t_stop = v0 / a_k
            t_end = t_stop + 0.55
            dt = 0.02
            n_steps = int(t_end / dt) + 1
            for i in range(n_steps):
                ti = i * dt
                # 4% missing/dropout rows
                if 2 <= i < n_steps - 2 and rng.random() < 0.04:
                    w.writerow([tid, split, f"{ti:.4f}", "nan", "nan", "", ""])
                    continue
                tau = min(ti, t_stop)
                s = v0 * tau - 0.5 * a_k * tau * tau
                lat = rng.gauss(0.0, 0.0022)
                xi = x0 + s * ux - lat * uy + rng.gauss(0.0, 0.0020)
                yi = y0 + s * uy + lat * ux + rng.gauss(0.0, 0.0020)
                # 5% gross LiDAR glitch outlier (25-60 mm jump)
                if 3 <= i < n_steps - 4 and rng.random() < 0.05:
                    xi += rng.choice([-1.0, 1.0]) * rng.uniform(0.030, 0.065)
                    yi += rng.choice([-1.0, 1.0]) * rng.uniform(0.020, 0.050)
                vb = f"{v0:.4f}" if i == 0 and k % 3 == 0 else ""
                va = f"{v0 * (rest_true + rng.gauss(0.0, 0.008)):.4f}" if vb else ""
                w.writerow([tid, split, f"{ti:.4f}", f"{xi:.5f}", f"{yi:.5f}", vb, va])

    # --- 2. Suction Envelope (CSV, 180 trials with anisotropic ellipse + dz + 3% label flips + missing) ---
    suction_path = out_dir / "suction.csv"
    bx, by = gt["suction"]["center_bias_mm"]
    a50, b50 = gt["suction"]["semi_axes_50_mm"]
    ang = math.radians(gt["suction"]["angle_deg"])
    ca, sa = math.cos(ang), math.sin(ang)
    # Construct true logit: L(u) = L0 * (1 - (u_rot/a50)^2 - (v_rot/b50)^2 - (dz/dz50)^2)
    # Choose L0 = 4.5 so at P=90% (logit=2.197), radius factor = sqrt(1 - 2.197/4.5) = 0.715 -> 11.0 * 0.715 = 7.87 mm
    L0 = 4.5
    dz50 = 6.0
    # Update expected exact truth for r_safe_90 and dz_safe_90
    scale_90 = math.sqrt(1.0 - math.log(0.90 / 0.10) / L0)
    gt["suction"]["r_safe_90_mm"] = b50 * scale_90
    gt["suction"]["dz_safe_90_mm"] = dz50 * scale_90

    with suction_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["trial_id", "split", "dx_mm", "dy_mm", "dz_mm", "success"])
        for i in range(200):
            tid = f"suc_{i:03d}"
            split = "holdout" if i % 4 == 3 else "train"
            if i in {17, 73, 129}:
                w.writerow([tid, split, "nan", "1.0", "0.0", "1"])
                continue
            rad = 21.0 * math.sqrt(rng.random())
            th = rng.uniform(0.0, math.tau)
            dx = bx + rad * math.cos(th)
            dy = by + rad * math.sin(th)
            dz = rng.uniform(-5.5, 5.5) if i % 2 == 0 else 0.0
            rx = (dx - bx) * ca + (dy - by) * sa
            ry = -(dx - bx) * sa + (dy - by) * ca
            q_val = (rx / a50) ** 2 + (ry / b50) ** 2 + (dz / dz50) ** 2
            logit = L0 * (1.0 - q_val)
            prob = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))
            suc = 1 if rng.random() < prob else 0
            # Inject 3% corrupted label-flip outliers in training set
            if split == "train" and rng.random() < 0.03:
                suc = 1 - suc
            w.writerow([tid, split, f"{dx:.3f}", f"{dy:.3f}", f"{dz:.3f}", str(suc)])

    # --- 3. Gyro 180-deg Round-Trips (MCAP! Testing pure-Python MCAP reader end-to-end) ---
    gyro_path = out_dir / "gyro.mcap"
    s_true = gt["gyro"]["scale_factor"]
    b_true = gt["gyro"]["bias_rad_s"]
    asym = gt["gyro"]["asymmetry_pct"] / 100.0
    s_ccw = s_true * (1.0 + 0.5 * asym)
    s_cw = s_true * (1.0 - 0.5 * asym)
    mcap_rows: List[Tuple[int, Dict[str, Any]]] = []
    t_cur = 0.0
    dt = 0.01

    def add_rest(dur_s: float, seg_id: str) -> None:
        nonlocal t_cur
        n = int(dur_s / dt)
        for _ in range(n):
            w_meas = b_true + rng.gauss(0.0, 0.0025)
            mcap_rows.append(
                (
                    int(round(t_cur * 1e9)),
                    {"t_s": round(t_cur, 5), "gyro_z_rad_s": w_meas, "segment_id": seg_id, "phase": "rest", "known_angle_deg": 0.0},
                )
            )
            t_cur += dt

    add_rest(1.5, "rest_start")
    for k in range(10):
        direction = 1.0 if k % 2 == 0 else -1.0
        known_deg = 180.0 * direction
        split = "holdout" if k >= 6 else "train"
        seg_id = f"turn_{k:02d}"
        dur = 2.4
        n = int(dur / dt)
        s_dir = s_ccw if direction > 0 else s_cw
        # Smooth raised-cosine angular velocity profile integrating to exactly +/-pi
        for j in range(n + 1):
            tau = j * dt
            # 3% dropped frames
            if 5 < j < n - 5 and rng.random() < 0.025:
                t_cur += dt
                continue
            w_true = (math.pi * direction / dur) * (1.0 - math.cos(math.tau * tau / dur))
            w_meas = (w_true / s_dir) + b_true + rng.gauss(0.0, 0.003)
            # Inject occasional single-sample IMU spike
            if 10 < j < n - 10 and j % 83 == 0:
                w_meas += rng.choice([-1.0, 1.0]) * 3.5
            mcap_rows.append(
                (
                    int(round(t_cur * 1e9)),
                    {
                        "t_s": round(t_cur, 5),
                        "gyro_z_rad_s": w_meas,
                        "segment_id": seg_id,
                        "phase": "turn",
                        "known_angle_deg": known_deg,
                        "split": split,
                    },
                )
            )
            t_cur += dt
        add_rest(0.6, f"rest_{k:02d}")
    add_rest(1.5, "rest_end")
    write_minimal_json_mcap(gyro_path, "/f405/imu_calib", mcap_rows)

    # --- 4. Hand-Eye Alignment (JSONL, 36 poses across theta x R x Z + 6% outliers + missing) ---
    hand_eye_path = out_dir / "hand_eye.jsonl"
    he = gt["hand_eye"]
    dr = he["mount_offset_r_mm"] * 1e-3
    dt_m = he["mount_offset_t_mm"] * 1e-3
    sr = he["z_slope_r_mm_per_m"] * 1e-3
    st = he["z_slope_t_mm_per_m"] * 1e-3
    dth = math.radians(he["theta_zero_offset_deg"])
    dxb = he["base_origin_offset_mm"][0] * 1e-3
    dyb = he["base_origin_offset_mm"][1] * 1e-3

    thetas_deg = [-315.0, -270.0, -225.0, -180.0, -135.0, -100.0]
    r_vals = [0.08, 0.18, 0.28]
    z_vals = [0.04, 0.16, 0.28]
    with hand_eye_path.open("w", encoding="utf-8") as f:
        idx = 0
        for th_deg in thetas_deg:
            for r_m in r_vals:
                for z_m in z_vals:
                    pid = f"pose_{idx:02d}"
                    split = "holdout" if idx % 3 == 2 else "train"
                    th = math.radians(th_deg)
                    c, s = math.cos(th), math.sin(th)
                    ref_x = 0.25 + r_m * c
                    ref_y = 0.10 + r_m * s
                    ex = c * dr - s * dt_m + (c * z_m) * sr - (s * z_m) * st + (-r_m * s) * dth + dxb
                    ey = s * dr + c * dt_m + (s * z_m) * sr + (c * z_m) * st + (r_m * c) * dth + dyb
                    cam_x = ref_x + ex + rng.gauss(0.0, 0.0007)
                    cam_y = ref_y + ey + rng.gauss(0.0, 0.0007)
                    # Inject 2 gross camera mis-detection outliers in train
                    if split == "train" and idx in {4, 19}:
                        cam_x += 0.022
                        cam_y -= 0.018
                    rec = {
                        "pose_id": pid,
                        "split": split,
                        "theta_deg": th_deg,
                        "r_m": r_m,
                        "z_m": z_m,
                        "cam_x_m": round(cam_x, 6),
                        "cam_y_m": round(cam_y, 6),
                        "ref_x_m": round(ref_x, 6),
                        "ref_y_m": round(ref_y, 6),
                    }
                    f.write(json.dumps(rec) + "\n")
                    idx += 1
        # Inject 2 missing/NaN rows
        f.write(json.dumps({"pose_id": "pose_nan_1", "theta_deg": -200.0, "r_m": 0.15, "z_m": 0.10, "cam_x_m": None, "cam_y_m": 0.1, "ref_x_m": 0.1, "ref_y_m": 0.1}) + "\n")

    manifest = {
        "rolling": "rolling.csv",
        "suction": "suction.csv",
        "gyro": "gyro.mcap",
        "hand_eye": "hand_eye.jsonl",
        "seed": seed,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out_dir / "ground_truth.json").write_text(json.dumps(gt, indent=2) + "\n", encoding="utf-8")
    return gt


def evaluate_rehearsal_accuracy(results: Dict[str, Dict[str, Any]], gt: Dict[str, Any]) -> Dict[str, Any]:
    """Compare identified parameters against synthetic ground truth with explicit tolerances."""
    checks: Dict[str, Dict[str, Dict[str, Any]]] = {}

    def chk(mod: str, name: str, truth: float, est: float, tol: float) -> None:
        err = abs(est - truth)
        checks.setdefault(mod, {})[name] = {
            "truth": truth,
            "estimated": est,
            "abs_error": err,
            "tolerance": tol,
            "pass": err <= tol,
        }

    if "rolling" in results:
        p = results["rolling"]["parameters"]
        g = gt["rolling"]
        chk("rolling", "rolling_decel_m_s2", g["rolling_decel_m_s2"], p["rolling_decel_m_s2"], 0.03)
        chk("rolling", "rolling_mu", g["rolling_mu"], p["rolling_mu"], 0.003)
        if p["restitution"] is not None:
            chk("rolling", "restitution", g["restitution"], p["restitution"], 0.02)

    if "suction" in results:
        p = results["suction"]["parameters"]
        g = gt["suction"]
        chk("suction", "center_bias_x_mm", g["center_bias_mm"][0], p["center_bias_mm"][0], 1.5)
        chk("suction", "center_bias_y_mm", g["center_bias_mm"][1], p["center_bias_mm"][1], 1.5)
        chk("suction", "anisotropy_ratio", g["anisotropy_ratio"], p["anisotropy_ratio"], 0.25)
        chk("suction", "r_safe_90_mm", g["r_safe_90_mm"], p["r_safe_90_mm"], 2.0)

    if "gyro" in results:
        p = results["gyro"]["parameters"]
        g = gt["gyro"]
        chk("gyro", "scale_factor", g["scale_factor"], p["scale_factor"], 0.0025)
        chk("gyro", "bias_deg_s", g["bias_deg_s"], p["bias_deg_s"], 0.04)
        chk("gyro", "asymmetry_pct", g["asymmetry_pct"], p["asymmetry_pct"], 0.25)

    if "hand_eye" in results:
        p = results["hand_eye"]["parameters"]
        g = gt["hand_eye"]
        chk("hand_eye", "mount_offset_r_mm", g["mount_offset_r_mm"], p["mount_offset_r_mm"], 1.0)
        chk("hand_eye", "mount_offset_t_mm", g["mount_offset_t_mm"], p["mount_offset_t_mm"], 1.0)
        chk("hand_eye", "z_slope_r_mm_per_m", g["z_slope_r_mm_per_m"], p["z_slope_r_mm_per_m"], 2.5)
        chk("hand_eye", "z_slope_t_mm_per_m", g["z_slope_t_mm_per_m"], p["z_slope_t_mm_per_m"], 2.5)
        chk("hand_eye", "theta_zero_offset_deg", g["theta_zero_offset_deg"], p["theta_zero_offset_deg"], 0.35)
        chk("hand_eye", "base_origin_x_mm", g["base_origin_offset_mm"][0], p["base_origin_offset_mm"][0], 1.0)
        chk("hand_eye", "base_origin_y_mm", g["base_origin_offset_mm"][1], p["base_origin_offset_mm"][1], 1.0)

    all_pass = all(c["pass"] for m in checks.values() for c in m.values())
    return {"all_recovery_pass": all_pass, "checks": checks}
