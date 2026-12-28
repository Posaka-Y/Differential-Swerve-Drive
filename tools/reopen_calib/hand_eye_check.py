"""Multi-pose (theta, R, Z) camera-origin-nozzle hand-eye alignment identifier.

Identifies arm-frame camera-to-nozzle mount offset (dr_mount, dt_mount),
Z-rail tilt slopes (z_slope_r, z_slope_t), theta zero offset (dtheta_zero),
and base-origin offset (dx_base, dy_base) via pose-level IRLS-Huber least squares.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .io_loaders import load_table_records, parse_float
from .linalg import matvec, median, percentile, rmse, std, weighted_lstsq


@dataclass
class HandEyePose:
    pose_id: str
    theta_rad: float
    r_m: float
    z_m: float
    cam_x_m: float
    cam_y_m: float
    ref_x_m: float
    ref_y_m: float
    split: str


def _get_m(rec: Dict[str, Any], m_key: str, mm_key: str) -> Optional[float]:
    v = parse_float(rec.get(m_key))
    if v is not None:
        return v
    vmm = parse_float(rec.get(mm_key))
    return None if vmm is None else vmm * 1e-3


def load_hand_eye_poses(path: Path) -> Tuple[List[HandEyePose], Dict[str, Any]]:
    records, io_meta = load_table_records(path)
    poses: List[HandEyePose] = []
    dropped_missing = 0

    for idx, rec in enumerate(records):
        th_deg = parse_float(rec.get("theta_deg"))
        th_rad = parse_float(rec.get("theta_rad"))
        if th_rad is None and th_deg is not None:
            th_rad = math.radians(th_deg)
        r_m = _get_m(rec, "r_m", "r_mm")
        z_m = _get_m(rec, "z_m", "z_mm")
        cx = _get_m(rec, "cam_x_m", "cam_x_mm")
        cy = _get_m(rec, "cam_y_m", "cam_y_mm")
        rx = _get_m(rec, "ref_x_m", "ref_x_mm")
        ry = _get_m(rec, "ref_y_m", "ref_y_mm")
        if None in (th_rad, r_m, z_m, cx, cy, rx, ry):
            dropped_missing += 1
            continue
        pid = str(rec.get("pose_id") or f"p_{idx:03d}").strip()
        split = str(rec.get("split") or "").strip().lower()
        poses.append(
            HandEyePose(
                pose_id=pid,
                theta_rad=float(th_rad),
                r_m=float(r_m),
                z_m=float(z_m),
                cam_x_m=float(cx),
                cam_y_m=float(cy),
                ref_x_m=float(rx),
                ref_y_m=float(ry),
                split=split,
            )
        )

    quality = {
        **io_meta,
        "dropped_missing": dropped_missing,
        "valid_poses": len(poses),
    }
    return poses, quality


def _assign_pose_splits(poses: Sequence[HandEyePose]) -> Tuple[List[HandEyePose], List[HandEyePose]]:
    exp_tr = [p for p in poses if p.split == "train"]
    exp_ho = [p for p in poses if p.split == "holdout"]
    if exp_tr and exp_ho:
        return exp_tr, exp_ho
    if len(poses) < 8:
        return list(poses), []
    train: List[HandEyePose] = []
    hold: List[HandEyePose] = []
    for i, p in enumerate(poses):
        if i % 3 == 2:
            hold.append(p)
        else:
            train.append(p)
    return train, hold


def _build_design(poses: Sequence[HandEyePose]) -> Tuple[List[List[float]], List[float]]:
    """Build 2N x 7 Jacobian for [dr_mount, dt_mount, z_slope_r, z_slope_t, dtheta_zero, dx_base, dy_base]."""
    A: List[List[float]] = []
    b: List[float] = []
    for p in poses:
        c = math.cos(p.theta_rad)
        s = math.sin(p.theta_rad)
        z = p.z_m
        r = p.r_m
        # e_x = cam_x - ref_x
        A.append([c, -s, c * z, -s * z, -r * s, 1.0, 0.0])
        b.append(p.cam_x_m - p.ref_x_m)
        # e_y = cam_y - ref_y
        A.append([s, c, s * z, c * z, r * c, 0.0, 1.0])
        b.append(p.cam_y_m - p.ref_y_m)
    return A, b


def _fit_pose_huber(poses: Sequence[HandEyePose], max_iter: int = 35) -> Tuple[List[float], List[float]]:
    """Pose-level Huber warm-start followed by redescending Tukey biweight IRLS.

    Uses the Rayleigh median-to-sigma ratio (sqrt(2 ln 2) ~= 1.1774) for 2D residual
    norms so gross outlier poses are zeroed out while inliers retain full weight.
    """
    A, b = _build_design(poses)
    n_poses = len(poses)
    ridge = 1e-8
    x = weighted_lstsq(A, b, weights=None, ridge=ridge)
    pose_weights = [1.0] * n_poses

    for it in range(max_iter):
        pred = matvec(A, x)
        norms = [
            math.hypot(b[2 * i] - pred[2 * i], b[2 * i + 1] - pred[2 * i + 1])
            for i in range(n_poses)
        ]
        sigma = median(norms) / 1.1774100225154747
        if sigma < 1e-9:
            sigma = std(norms)
        if sigma < 1e-9:
            break
        if it < 6:
            thr = max(1.345 * sigma, 1e-6)
            pose_weights = [1.0 if r <= thr else thr / r for r in norms]
        else:
            cutoff = max(4.685 * sigma, 1e-6)
            pose_weights = [
                (1.0 - (r / cutoff) ** 2) ** 2 if r < cutoff else 0.0
                for r in norms
            ]
        if sum(pose_weights) < 4.0:
            break
        row_weights = [w for w in pose_weights for _ in range(2)]
        x_new = weighted_lstsq(A, b, weights=row_weights, ridge=ridge)
        step = math.sqrt(sum((a - c) ** 2 for a, c in zip(x_new, x)))
        x = x_new
        if it >= 8 and step < 1e-9:
            break
    return x, pose_weights


def identify_hand_eye(
    path: Path,
    *,
    rmse_gate_mm: float = 3.0,
    p95_gate_mm: float = 5.5,
) -> Dict[str, Any]:
    """Identify camera-origin-nozzle offsets & Z-rail tilt across (theta, R, Z) poses."""
    poses, quality = load_hand_eye_poses(path)
    if len(poses) < 6:
        raise ValueError(f"Hand-eye check requires >=6 poses, got {len(poses)}")

    train, holdout = _assign_pose_splits(poses)
    params, pose_weights = _fit_pose_huber(train)
    dr_m, dt_m, sr, st, dth_rad, dxb_m, dyb_m = params

    def eval_poses(subset: Sequence[HandEyePose]) -> List[Dict[str, Any]]:
        A_s, b_s = _build_design(subset)
        pred = matvec(A_s, params)
        rows = []
        for i, p in enumerate(subset):
            raw_ex = b_s[2 * i] * 1000.0
            raw_ey = b_s[2 * i + 1] * 1000.0
            cal_ex = (b_s[2 * i] - pred[2 * i]) * 1000.0
            cal_ey = (b_s[2 * i + 1] - pred[2 * i + 1]) * 1000.0
            rows.append(
                {
                    "pose_id": p.pose_id,
                    "split": "holdout" if p in holdout else "train",
                    "theta_deg": math.degrees(p.theta_rad),
                    "r_mm": p.r_m * 1000.0,
                    "z_mm": p.z_m * 1000.0,
                    "raw_ex_mm": raw_ex,
                    "raw_ey_mm": raw_ey,
                    "raw_norm_mm": math.hypot(raw_ex, raw_ey),
                    "cal_ex_mm": cal_ex,
                    "cal_ey_mm": cal_ey,
                    "cal_norm_mm": math.hypot(cal_ex, cal_ey),
                }
            )
        return rows

    all_eval = eval_poses(poses)
    hold_eval = [r for r in all_eval if r["split"] == "holdout"]
    raw_norms = [r["raw_norm_mm"] for r in hold_eval]
    cal_norms = [r["cal_norm_mm"] for r in hold_eval]

    raw_hold_rmse = rmse(raw_norms) if raw_norms else None
    cal_hold_rmse = rmse(cal_norms) if cal_norms else None
    cal_hold_p95 = percentile(cal_norms, 95.0) if cal_norms else None
    cal_hold_max = max(cal_norms) if cal_norms else None

    gate_pass = bool(
        cal_hold_rmse is not None
        and cal_hold_p95 is not None
        and len(hold_eval) >= 4
        and cal_hold_rmse <= rmse_gate_mm
        and cal_hold_p95 <= p95_gate_mm
    )

    tilt_ry_delta_deg = math.degrees(math.atan(sr))
    tilt_rx_delta_deg = math.degrees(math.atan(st))
    dtheta_zero_deg = math.degrees(dth_rad)

    candidate_patch = {
        "camera_hand_eye": {
            "mount_offset_r_mm": round(dr_m * 1000.0, 3),
            "mount_offset_t_mm": round(dt_m * 1000.0, 3),
            "z_slope_r_mm_per_m": round(sr * 1000.0, 3),
            "z_slope_t_mm_per_m": round(st * 1000.0, 3),
            "tilt_ry_delta_deg": round(tilt_ry_delta_deg, 4),
            "tilt_rx_delta_deg": round(tilt_rx_delta_deg, 4),
            "theta_zero_offset_deg": round(dtheta_zero_deg, 4),
            "base_origin_offset_mm": [round(dxb_m * 1000.0, 3), round(dyb_m * 1000.0, 3)],
        }
    }

    return {
        "module": "hand_eye_check",
        "gate_pass": gate_pass,
        "gates": {
            "holdout_rmse_mm_max": rmse_gate_mm,
            "holdout_p95_mm_max": p95_gate_mm,
            "min_holdout_poses": 4,
        },
        "data_quality": {
            **quality,
            "train_poses": len(train),
            "holdout_poses": len(holdout),
            "downweighted_outlier_poses": sum(1 for w in pose_weights if w < 0.5),
            "theta_span_deg": round(
                math.degrees(max(p.theta_rad for p in poses) - min(p.theta_rad for p in poses)), 2
            ),
            "r_span_mm": round((max(p.r_m for p in poses) - min(p.r_m for p in poses)) * 1000.0, 1),
            "z_span_mm": round((max(p.z_m for p in poses) - min(p.z_m for p in poses)) * 1000.0, 1),
        },
        "parameters": {
            "mount_offset_r_mm": dr_m * 1000.0,
            "mount_offset_t_mm": dt_m * 1000.0,
            "z_slope_r_mm_per_m": sr * 1000.0,
            "z_slope_t_mm_per_m": st * 1000.0,
            "tilt_ry_delta_deg": tilt_ry_delta_deg,
            "tilt_rx_delta_deg": tilt_rx_delta_deg,
            "theta_zero_offset_deg": dtheta_zero_deg,
            "base_origin_offset_mm": [dxb_m * 1000.0, dyb_m * 1000.0],
        },
        "validation": {
            "raw_holdout_rmse_mm": raw_hold_rmse,
            "cal_holdout_rmse_mm": cal_hold_rmse,
            "cal_holdout_p95_mm": cal_hold_p95,
            "cal_holdout_max_mm": cal_hold_max,
            "poses": all_eval,
        },
        "candidate_patch": candidate_patch,
        "plot_data": {
            "poses": all_eval,
        },
    }
