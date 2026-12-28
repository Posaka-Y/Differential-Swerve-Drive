"""Suction capture tolerance envelope identifier for stationary balls.

Fits an anisotropic elliptical logistic boundary to (dx_mm, dy_mm, [dz_mm]) vs
suction success/fail labels, extracts center bias, 50% decision ellipse, 90%/95%
safe-margin boundaries, and scores holdout accuracy & safe-zone precision.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .io_loaders import load_table_records, parse_bool_int, parse_float
from .linalg import eig_sym_2x2, fit_logistic_newton, mean, sigmoid, solve_linear, std


@dataclass
class SuctionTrial:
    trial_id: str
    dx_mm: float
    dy_mm: float
    dz_mm: float
    success: int
    split: str


def _get_mm(rec: Dict[str, Any], mm_key: str, m_key: str) -> Optional[float]:
    v = parse_float(rec.get(mm_key))
    if v is not None:
        return v
    vm = parse_float(rec.get(m_key))
    return None if vm is None else vm * 1000.0


def load_suction_trials(path: Path) -> Tuple[List[SuctionTrial], Dict[str, Any]]:
    records, io_meta = load_table_records(path)
    trials: List[SuctionTrial] = []
    dropped_missing = 0

    for idx, rec in enumerate(records):
        dx = _get_mm(rec, "dx_mm", "dx_m")
        dy = _get_mm(rec, "dy_mm", "dy_m")
        suc = parse_bool_int(rec.get("success"))
        if suc is None:
            suc = parse_bool_int(rec.get("captured"))
        if dx is None or dy is None or suc is None:
            dropped_missing += 1
            continue
        dz = _get_mm(rec, "dz_mm", "dz_m")
        if dz is None:
            dz = 0.0
        tid = str(rec.get("trial_id") or f"s_{idx:03d}").strip()
        split = str(rec.get("split") or "").strip().lower()
        trials.append(SuctionTrial(tid, dx, dy, dz, suc, split))

    quality = {
        **io_meta,
        "dropped_missing": dropped_missing,
        "valid_trials": len(trials),
        "success_count": sum(t.success for t in trials),
        "fail_count": sum(1 - t.success for t in trials),
    }
    return trials, quality


def _assign_stratified_splits(trials: Sequence[SuctionTrial]) -> Tuple[List[SuctionTrial], List[SuctionTrial]]:
    exp_train = [t for t in trials if t.split == "train"]
    exp_hold = [t for t in trials if t.split == "holdout"]
    if exp_train and exp_hold:
        return exp_train, exp_hold
    pos = [t for t in trials if t.success == 1]
    neg = [t for t in trials if t.success == 0]
    train: List[SuctionTrial] = []
    hold: List[SuctionTrial] = []
    for group in (pos, neg):
        if len(group) < 4:
            train.extend(group)
            continue
        # Deterministic every-3rd-item holdout (~30%) preserving spatial spread
        for i, item in enumerate(group):
            if i % 3 == 2:
                hold.append(item)
            else:
                train.append(item)
    return train, hold


def _make_features(trials: Sequence[SuctionTrial], scale_mm: float, use_dz: bool) -> List[List[float]]:
    inv_s = 1.0 / scale_mm
    rows: List[List[float]] = []
    for t in trials:
        x = t.dx_mm * inv_s
        y = t.dy_mm * inv_s
        row = [1.0, x, y, x * x, x * y, y * y]
        if use_dz:
            z = t.dz_mm * inv_s
            row.extend([z, z * z])
        rows.append(row)
    return rows


def _predict_probs(X: Sequence[Sequence[float]], beta: Sequence[float]) -> List[float]:
    return [sigmoid(sum(xi * bi for xi, bi in zip(row, beta))) for row in X]


def _extract_ellipse(beta: Sequence[float], scale_mm: float, use_dz: bool) -> Optional[Dict[str, Any]]:
    """Convert quadratic logistic coefficients into center bias & 50/90/95% ellipse geometry."""
    inv_s = 1.0 / scale_mm
    b0 = beta[0]
    gx = beta[1] * inv_s
    gy = beta[2] * inv_s
    qxx = beta[3] * inv_s * inv_s
    qxy = beta[4] * inv_s * inv_s
    qyy = beta[5] * inv_s * inv_s

    # Positive-definite matrix M = -Q so logit = b0 + g^T u - u^T M u
    m11 = -qxx
    m12 = -0.5 * qxy
    m22 = -qyy
    (lam1, lam2), (v1, _v2) = eig_sym_2x2(m11, m12, m22)
    if lam1 <= 1e-7 or lam2 <= 1e-7:
        return None

    # Center c = 0.5 * M^-1 g
    cx, cy = solve_linear([[m11, m12], [m12, m22]], [0.5 * gx, 0.5 * gy])
    # Peak logit at center (at dz=0)
    l_max = b0 + 0.5 * (gx * cx + gy * cy)
    if l_max <= 0.0:
        return None

    def axes_at_prob(prob: float) -> Optional[Tuple[float, float]]:
        target_logit = math.log(prob / (1.0 - prob))
        delta = l_max - target_logit
        if delta <= 0.0:
            return None
        return (math.sqrt(delta / lam1), math.sqrt(delta / lam2))

    axes_50 = axes_at_prob(0.50)
    axes_90 = axes_at_prob(0.90)
    axes_95 = axes_at_prob(0.95)
    if axes_50 is None:
        return None

    angle_deg = math.degrees(math.atan2(v1[1], v1[0]))
    if angle_deg <= -90.0:
        angle_deg += 180.0
    elif angle_deg > 90.0:
        angle_deg -= 180.0

    dz_safe_90 = None
    dz_bias_mm = None
    if use_dz and len(beta) >= 8:
        gz = beta[6] * inv_s
        qzz = beta[7] * inv_s * inv_s
        if qzz < -1e-7:
            mz = -qzz
            dz_bias_mm = 0.5 * gz / mz
            l_max_z = l_max + 0.5 * gz * dz_bias_mm
            delta_z90 = l_max_z - math.log(0.90 / 0.10)
            if delta_z90 > 0.0:
                dz_safe_90 = math.sqrt(delta_z90 / mz)

    return {
        "model_type": "anisotropic_quadratic_logistic",
        "center_bias_mm": [cx, cy],
        "peak_prob": sigmoid(l_max),
        "angle_deg": angle_deg,
        "semi_axes_50_mm": [axes_50[0], axes_50[1]],
        "semi_axes_90_mm": None if axes_90 is None else [axes_90[0], axes_90[1]],
        "semi_axes_95_mm": None if axes_95 is None else [axes_95[0], axes_95[1]],
        "anisotropy_ratio": axes_50[0] / max(axes_50[1], 1e-9),
        "r_50_equiv_mm": math.sqrt(axes_50[0] * axes_50[1]),
        "r_safe_90_mm": 0.0 if axes_90 is None else axes_90[1],
        "r_safe_95_mm": 0.0 if axes_95 is None else axes_95[1],
        "dz_bias_mm": dz_bias_mm,
        "dz_safe_90_mm": dz_safe_90,
        "M": [[m11, m12], [m12, m22]],
        "l_max": l_max,
    }


def _fit_isotropic_fallback(train: Sequence[SuctionTrial]) -> Tuple[List[float], Dict[str, Any]]:
    scale = 20.0
    X = [[1.0, math.hypot(t.dx_mm, t.dy_mm) / scale] for t in train]
    y = [float(t.success) for t in train]
    beta = fit_logistic_newton(X, y, l2=1e-2)
    b0, br = beta[0], beta[1] / scale
    r50 = max(0.0, -b0 / br) if br < -1e-6 else 0.0
    r90 = max(0.0, (math.log(0.90 / 0.10) - b0) / br) if br < -1e-6 else 0.0
    r95 = max(0.0, (math.log(0.95 / 0.05) - b0) / br) if br < -1e-6 else 0.0
    geom = {
        "model_type": "isotropic_logistic_fallback",
        "center_bias_mm": [0.0, 0.0],
        "peak_prob": sigmoid(b0),
        "angle_deg": 0.0,
        "semi_axes_50_mm": [r50, r50],
        "semi_axes_90_mm": [r90, r90],
        "semi_axes_95_mm": [r95, r95],
        "anisotropy_ratio": 1.0,
        "r_50_equiv_mm": r50,
        "r_safe_90_mm": r90,
        "r_safe_95_mm": r95,
        "dz_bias_mm": None,
        "dz_safe_90_mm": None,
    }
    return beta, geom


def identify_suction_envelope(
    path: Path,
    *,
    accuracy_gate: float = 0.80,
    safe_precision_gate: float = 0.90,
    min_safe_radius_mm: float = 2.0,
) -> Dict[str, Any]:
    """Identify anisotropic suction capture boundary and safe margin from labeled trials."""
    trials, quality = load_suction_trials(path)
    if len(trials) < 10 or quality["success_count"] < 3 or quality["fail_count"] < 3:
        raise ValueError(
            f"Suction envelope requires >=10 trials with both successes and failures "
            f"(got total={len(trials)}, success={quality['success_count']}, fail={quality['fail_count']})"
        )

    train, holdout = _assign_stratified_splits(trials)
    use_dz = std([t.dz_mm for t in train]) > 0.5
    scale_mm = max(10.0, std([t.dx_mm for t in train] + [t.dy_mm for t in train]))

    X_tr = _make_features(train, scale_mm, use_dz)
    y_tr = [float(t.success) for t in train]

    # Two-stage conservative robust logistic fit: downweight only high-confidence label flips
    beta_stage1 = fit_logistic_newton(X_tr, y_tr, l2=1e-2)
    p_stage1 = _predict_probs(X_tr, beta_stage1)
    weights = [0.15 if abs(yi - pi) > 0.90 else 1.0 for yi, pi in zip(y_tr, p_stage1)]
    downweighted = sum(1 for w in weights if w < 0.5)
    beta = fit_logistic_newton(X_tr, y_tr, sample_weights=weights, l2=1e-2)

    geom = _extract_ellipse(beta, scale_mm, use_dz)
    iso_mode = False
    if geom is None:
        iso_mode = True
        beta, geom = _fit_isotropic_fallback(train)

    # Evaluate on holdout (or train if dataset too small to split)
    eval_set = holdout if holdout else train
    if iso_mode:
        X_ev = [[1.0, math.hypot(t.dx_mm, t.dy_mm) / 20.0] for t in eval_set]
    else:
        X_ev = _make_features(eval_set, scale_mm, use_dz)
    p_ev = _predict_probs(X_ev, beta)

    correct = sum(1 for t, p in zip(eval_set, p_ev) if (p >= 0.5) == (t.success == 1))
    accuracy = correct / len(eval_set)
    brier = mean([(p - t.success) ** 2 for t, p in zip(eval_set, p_ev)])

    safe90_idx = [i for i, p in enumerate(p_ev) if p >= 0.90]
    safe90_prec = (
        sum(eval_set[i].success for i in safe90_idx) / len(safe90_idx)
        if safe90_idx
        else None
    )

    # Empirical 100%-success inscribed radius around estimated center (diagnostic)
    cx, cy = geom["center_bias_mm"]
    fail_dists = [math.hypot(t.dx_mm - cx, t.dy_mm - cy) for t in trials if t.success == 0]
    emp_min_fail_mm = min(fail_dists) if fail_dists else 0.0

    gate_pass = bool(
        len(holdout) >= 4
        and accuracy >= accuracy_gate
        and geom["r_safe_90_mm"] >= min_safe_radius_mm
        and (safe90_prec is None or safe90_prec >= safe_precision_gate)
    )

    candidate_patch = {
        "suction_envelope": {
            "model_type": geom["model_type"],
            "center_bias_mm": [round(cx, 3), round(cy, 3)],
            "semi_axes_50_mm": [round(v, 3) for v in geom["semi_axes_50_mm"]],
            "semi_axes_90_mm": None if geom["semi_axes_90_mm"] is None else [round(v, 3) for v in geom["semi_axes_90_mm"]],
            "angle_deg": round(geom["angle_deg"], 2),
            "anisotropy_ratio": round(geom["anisotropy_ratio"], 3),
            "r_safe_90_mm": round(geom["r_safe_90_mm"], 3),
            "r_safe_95_mm": round(geom["r_safe_95_mm"], 3),
            "dz_safe_90_mm": None if geom["dz_safe_90_mm"] is None else round(geom["dz_safe_90_mm"], 3),
        }
    }

    return {
        "module": "suction_envelope",
        "gate_pass": gate_pass,
        "gates": {
            "holdout_accuracy_min": accuracy_gate,
            "safe_zone_90_precision_min": safe_precision_gate,
            "min_safe_radius_90_mm": min_safe_radius_mm,
        },
        "data_quality": {
            **quality,
            "train_trials": len(train),
            "holdout_trials": len(holdout),
            "downweighted_label_outliers": downweighted,
            "height_dz_included": use_dz,
        },
        "parameters": {
            "model_type": geom["model_type"],
            "center_bias_mm": geom["center_bias_mm"],
            "angle_deg": geom["angle_deg"],
            "semi_axes_50_mm": geom["semi_axes_50_mm"],
            "semi_axes_90_mm": geom["semi_axes_90_mm"],
            "semi_axes_95_mm": geom["semi_axes_95_mm"],
            "anisotropy_ratio": geom["anisotropy_ratio"],
            "r_50_equiv_mm": geom["r_50_equiv_mm"],
            "r_safe_90_mm": geom["r_safe_90_mm"],
            "r_safe_95_mm": geom["r_safe_95_mm"],
            "empirical_nearest_fail_mm": emp_min_fail_mm,
            "dz_bias_mm": geom["dz_bias_mm"],
            "dz_safe_90_mm": geom["dz_safe_90_mm"],
        },
        "validation": {
            "holdout_accuracy": accuracy,
            "holdout_brier": brier,
            "safe_zone_90_count": len(safe90_idx),
            "safe_zone_90_precision": safe90_prec,
        },
        "candidate_patch": candidate_patch,
        "plot_data": {
            "points": [
                {
                    "dx_mm": t.dx_mm,
                    "dy_mm": t.dy_mm,
                    "success": t.success,
                    "split": "holdout" if t in holdout else "train",
                }
                for t in trials
            ],
            "center_bias_mm": geom["center_bias_mm"],
            "angle_deg": geom["angle_deg"],
            "semi_axes_50_mm": geom["semi_axes_50_mm"],
            "semi_axes_90_mm": geom["semi_axes_90_mm"],
        },
    }
