"""Rolling resistance, initial speed & stop distribution identifier for pushed balls.

Identifies constant rolling deceleration a_r (m/s^2) and equivalent rolling friction
coefficient mu_r = a_r / g from post-push 2D ball position time series, with
outlier-resistant IRLS-Huber fitting and holdout stop-position prediction scoring.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .io_loaders import load_table_records, parse_float
from .linalg import irls_huber, mean, median, percentile, rmse, std

G_ACCEL = 9.80665
DEFAULT_BALL_RADIUS_M = 0.050  # 100 mm diameter competition ball nominal


@dataclass
class RollingTrial:
    trial_id: str
    split: str  # "train" | "holdout" | ""
    t_s: List[float]
    x_m: List[float]
    y_m: List[float]
    restitution_samples: List[float]


def _extract_xy_m(rec: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    x = parse_float(rec.get("x_m"))
    if x is None:
        xmm = parse_float(rec.get("x_mm"))
        x = None if xmm is None else xmm * 1e-3
    y = parse_float(rec.get("y_m"))
    if y is None:
        ymm = parse_float(rec.get("y_mm"))
        y = None if ymm is None else ymm * 1e-3
    return x, y


def load_rolling_trials(path: Path) -> Tuple[List[RollingTrial], Dict[str, Any]]:
    records, io_meta = load_table_records(path)
    grouped: Dict[str, List[Tuple[float, float, float, str, Optional[float]]]] = {}
    dropped_missing = 0

    for rec in records:
        t = parse_float(rec.get("t_s"))
        if t is None:
            t = parse_float(rec.get("t"))
        x, y = _extract_xy_m(rec)
        if t is None or x is None or y is None:
            dropped_missing += 1
            continue
        tid = str(rec.get("trial_id") or rec.get("trial") or "trial_0").strip()
        split = str(rec.get("split") or "").strip().lower()
        rest = parse_float(rec.get("restitution"))
        if rest is None:
            vb = parse_float(rec.get("v_before_m_s"))
            va = parse_float(rec.get("v_after_m_s"))
            if vb is not None and va is not None and abs(vb) > 1e-3:
                rest = abs(va) / abs(vb)
        grouped.setdefault(tid, []).append((t, x, y, split, rest))

    trials: List[RollingTrial] = []
    for tid in sorted(grouped.keys()):
        pts = sorted(grouped[tid], key=lambda p: p[0])
        if len(pts) < 5:
            continue
        t0 = pts[0][0]
        splits = [p[3] for p in pts if p[3] in {"train", "holdout"}]
        split = splits[0] if splits else ""
        rests = [p[4] for p in pts if p[4] is not None and 0.0 <= p[4] <= 1.2]
        trials.append(
            RollingTrial(
                trial_id=tid,
                split=split,
                t_s=[p[0] - t0 for p in pts],
                x_m=[p[1] for p in pts],
                y_m=[p[2] for p in pts],
                restitution_samples=rests,
            )
        )

    quality = {
        **io_meta,
        "dropped_missing": dropped_missing,
        "valid_trials": len(trials),
    }
    return trials, quality


def _fit_single_trial(trial: RollingTrial) -> Dict[str, Any]:
    """Fit longitudinal s(t) = s0 + v0*t - 0.5*a*t^2 on the moving phase of one trial."""
    n = len(trial.t_s)
    # Robust start & end positions
    k_start = min(2, n)
    k_end = max(3, min(8, n // 5))
    x0 = median(trial.x_m[:k_start])
    y0 = median(trial.y_m[:k_start])
    x_stop = median(trial.x_m[-k_end:])
    y_stop = median(trial.y_m[-k_end:])

    dx = x_stop - x0
    dy = y_stop - y0
    total_dist = math.hypot(dx, dy)
    if total_dist < 0.02:
        raise ValueError(f"Trial {trial.trial_id} moved less than 20 mm ({total_dist * 1000:.1f} mm)")
    ux, uy = dx / total_dist, dy / total_dist

    s = [(x - x0) * ux + (y - y0) * uy for x, y in zip(trial.x_m, trial.y_m)]
    lat = [-(x - x0) * uy + (y - y0) * ux for x, y in zip(trial.x_m, trial.y_m)]

    # Initial moving-phase mask: stop once trajectory stays within 2.5% (or 15 mm) of s_stop
    s_stop = median(s[-k_end:])
    tol_stop = max(0.015, 0.025 * s_stop)
    moving_end = n
    consec = 0
    for i in range(n):
        if s[i] >= s_stop - tol_stop:
            consec += 1
            if consec >= 3:
                moving_end = max(6, i - 1)
                break
        else:
            consec = 0

    # Iterative Huber quadratic fit on moving phase to avoid post-stop flat bias
    fit_idx = list(range(moving_end))
    params = [0.0, 0.5, 0.2]
    weights = [1.0] * len(fit_idx)
    residuals = [0.0] * len(fit_idx)
    for _ in range(3):
        A = [[1.0, trial.t_s[i], -0.5 * trial.t_s[i] * trial.t_s[i]] for i in fit_idx]
        b = [s[i] for i in fit_idx]
        params, residuals, weights = irls_huber(A, b, huber_k=1.345, max_iter=35)
        s0_fit, v0_fit, a_fit = params
        if a_fit > 0.02 and v0_fit > 0.05:
            t_stop_est = v0_fit / a_fit
            refined = [i for i in range(n) if trial.t_s[i] <= 0.94 * t_stop_est]
            if len(refined) >= 6:
                fit_idx = refined
            else:
                break
        else:
            break

    s0_fit, v0_fit, a_fit = params
    t_stop_fit = (v0_fit / a_fit) if (a_fit > 1e-4 and v0_fit > 0.0) else trial.t_s[moving_end - 1]
    s_pred_all = []
    for ti in trial.t_s:
        tau = min(ti, max(0.0, t_stop_fit))
        s_pred_all.append(s0_fit + v0_fit * tau - 0.5 * a_fit * tau * tau)

    inlier_res = [r for r, w in zip(residuals, weights) if w >= 0.5]
    outlier_count = sum(1 for w in weights if w < 0.5)

    return {
        "trial_id": trial.trial_id,
        "split": trial.split,
        "n_samples": n,
        "n_moving_samples": len(fit_idx),
        "outlier_samples": outlier_count,
        "start_xy_m": [x0, y0],
        "stop_xy_m": [x_stop, y_stop],
        "heading_deg": math.degrees(math.atan2(uy, ux)),
        "unit_dir": [ux, uy],
        "stop_distance_m": total_dist,
        "s0_m": s0_fit,
        "v0_m_s": v0_fit,
        "decel_m_s2": a_fit,
        "t_stop_s": t_stop_fit,
        "fit_rmse_mm": rmse(inlier_res) * 1000.0 if inlier_res else rmse(residuals) * 1000.0,
        "lateral_std_mm": std(lat) * 1000.0,
        "t_s": trial.t_s,
        "s_obs_m": s,
        "s_pred_m": s_pred_all,
    }


def _assign_splits(trials: Sequence[RollingTrial]) -> Tuple[List[RollingTrial], List[RollingTrial]]:
    explicit_holdout = [t for t in trials if t.split == "holdout"]
    explicit_train = [t for t in trials if t.split == "train"]
    if explicit_holdout and explicit_train:
        return explicit_train, explicit_holdout
    n = len(trials)
    if n < 4:
        return list(trials), []
    n_hold = max(2, int(round(0.30 * n)))
    n_hold = min(n_hold, n - 2)
    return list(trials[:-n_hold]), list(trials[-n_hold:])


def _predict_holdout_stop(
    trial: RollingTrial,
    decel_train: float,
    early_window_s: float = 0.28,
) -> Dict[str, Any]:
    """Predict stop position of an unseen trial using only its early release observations."""
    n = len(trial.t_s)
    k_end = max(3, min(8, n // 5))
    x_stop_actual = median(trial.x_m[-k_end:])
    y_stop_actual = median(trial.y_m[-k_end:])

    early_idx = [i for i, ti in enumerate(trial.t_s) if ti <= early_window_s]
    if len(early_idx) < 5:
        early_idx = list(range(min(6, n)))

    # Robustly estimate initial release origin and direction from early window only
    t_early = [trial.t_s[i] for i in early_idx]
    x_early = [trial.x_m[i] for i in early_idx]
    y_early = [trial.y_m[i] for i in early_idx]

    # Fit x(t) = x0 + vx*t + 0.5*ax*t^2 is noisy on short window; linear fit + decel prior is much cleaner:
    # First get unit direction from robust linear fit of x(t) and y(t) on early window
    A_lin = [[1.0, ti] for ti in t_early]
    px, _, _ = irls_huber(A_lin, x_early, huber_k=1.345)
    py, _, _ = irls_huber(A_lin, y_early, huber_k=1.345)
    x0_est, vx_lin = px[0], px[1]
    y0_est, vy_lin = py[0], py[1]
    v_lin_norm = math.hypot(vx_lin, vy_lin)
    if v_lin_norm < 1e-4:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = vx_lin / v_lin_norm, vy_lin / v_lin_norm

    # Given trained decel_train: s(t) + 0.5 * decel_train * t^2 = s0 + v0 * t
    s_early_shifted = [
        ((xi - x0_est) * ux + (yi - y0_est) * uy) + 0.5 * decel_train * ti * ti
        for xi, yi, ti in zip(x_early, y_early, t_early)
    ]
    p_sv, _, _ = irls_huber(A_lin, s_early_shifted, huber_k=1.345)
    s0_est, v0_est = p_sv[0], max(0.0, p_sv[1])

    s_stop_pred = s0_est + (v0_est * v0_est) / max(2.0 * decel_train, 1e-6)
    x_stop_pred = x0_est + s_stop_pred * ux
    y_stop_pred = y0_est + s_stop_pred * uy

    err_x_mm = (x_stop_pred - x_stop_actual) * 1000.0
    err_y_mm = (y_stop_pred - y_stop_actual) * 1000.0
    err_mm = math.hypot(err_x_mm, err_y_mm)
    return {
        "trial_id": trial.trial_id,
        "v0_est_m_s": v0_est,
        "actual_stop_xy_m": [x_stop_actual, y_stop_actual],
        "pred_stop_xy_m": [x_stop_pred, y_stop_pred],
        "err_x_mm": err_x_mm,
        "err_y_mm": err_y_mm,
        "stop_error_mm": err_mm,
    }


def identify_rolling_resistance(
    path: Path,
    *,
    rmse_gate_mm: float = 45.0,
    p95_gate_mm: float = 85.0,
) -> Dict[str, Any]:
    """Run rolling resistance identification and holdout stop-position validation."""
    trials, quality = load_rolling_trials(path)
    if len(trials) < 2:
        raise ValueError(f"Rolling resistance requires at least 2 valid trials, got {len(trials)}")

    train_trials, holdout_trials = _assign_splits(trials)
    train_fits = [_fit_single_trial(t) for t in train_trials]
    holdout_fits = [_fit_single_trial(t) for t in holdout_trials]

    valid_decels = [f["decel_m_s2"] for f in train_fits if f["decel_m_s2"] > 0.01]
    if not valid_decels:
        raise ValueError("No positive rolling deceleration identified from training trials")

    decel_med = median(valid_decels)
    decel_std = std(valid_decels, ddof=1) if len(valid_decels) > 1 else 0.0
    mu_r = decel_med / G_ACCEL

    v0s = [f["v0_m_s"] for f in train_fits]
    stop_dists = [f["stop_distance_m"] for f in train_fits]
    lat_stds = [f["lateral_std_mm"] for f in train_fits]
    rest_all = [r for t in trials for r in t.restitution_samples]
    rest_med = median(rest_all) if rest_all else None

    holdout_preds = [_predict_holdout_stop(t, decel_med) for t in holdout_trials]
    hold_errs = [p["stop_error_mm"] for p in holdout_preds]
    hold_rmse = rmse(hold_errs) if hold_errs else None
    hold_p95 = percentile(hold_errs, 95.0) if hold_errs else None
    hold_max = max(hold_errs) if hold_errs else None

    gate_pass = bool(
        hold_rmse is not None
        and hold_p95 is not None
        and len(holdout_preds) >= 2
        and hold_rmse <= rmse_gate_mm
        and hold_p95 <= p95_gate_mm
    )

    total_outliers = sum(f["outlier_samples"] for f in train_fits + holdout_fits)
    # Approximate equivalent angular damping for PhysX ball of radius R rolling at typical speed
    v_typ = max(0.1, median(v0s))
    ang_damp_equiv = round(decel_med / max(v_typ, 0.1), 4)

    candidate_patch = {
        "ball_rolling": {
            "rolling_decel_m_s2": round(decel_med, 5),
            "rolling_mu": round(mu_r, 5),
            "angular_damping_equiv_1_s": ang_damp_equiv,
            "restitution": None if rest_med is None else round(rest_med, 4),
            "initial_speed_median_m_s": round(median(v0s), 4),
            "stop_distance_median_m": round(median(stop_dists), 4),
            "lateral_drift_std_mm": round(median(lat_stds), 2),
        }
    }

    return {
        "module": "rolling_resistance",
        "gate_pass": gate_pass,
        "gates": {
            "holdout_stop_rmse_mm_max": rmse_gate_mm,
            "holdout_stop_p95_mm_max": p95_gate_mm,
            "min_holdout_trials": 2,
        },
        "data_quality": {
            **quality,
            "train_trials": len(train_trials),
            "holdout_trials": len(holdout_trials),
            "rejected_outlier_samples": total_outliers,
        },
        "parameters": {
            "rolling_decel_m_s2": decel_med,
            "rolling_decel_std_m_s2": decel_std,
            "rolling_mu": mu_r,
            "restitution": rest_med,
            "initial_speed_m_s": {
                "mean": mean(v0s),
                "std": std(v0s, ddof=1) if len(v0s) > 1 else 0.0,
                "median": median(v0s),
                "p95": percentile(v0s, 95.0),
            },
            "stop_distance_m": {
                "mean": mean(stop_dists),
                "std": std(stop_dists, ddof=1) if len(stop_dists) > 1 else 0.0,
                "median": median(stop_dists),
                "p95": percentile(stop_dists, 95.0),
            },
            "lateral_drift_std_mm": median(lat_stds),
        },
        "validation": {
            "holdout_stop_rmse_mm": hold_rmse,
            "holdout_stop_p95_mm": hold_p95,
            "holdout_stop_max_mm": hold_max,
            "holdout_predictions": holdout_preds,
        },
        "candidate_patch": candidate_patch,
        "plot_data": {
            "representative_trials": [
                {
                    "trial_id": f["trial_id"],
                    "split": "holdout" if f in holdout_fits else "train",
                    "t_s": f["t_s"],
                    "s_obs_m": f["s_obs_m"],
                    "s_pred_m": f["s_pred_m"],
                    "decel_m_s2": f["decel_m_s2"],
                    "v0_m_s": f["v0_m_s"],
                }
                for f in (holdout_fits[:2] + train_fits[:2])
            ],
            "holdout_predictions": holdout_preds,
        },
    }
