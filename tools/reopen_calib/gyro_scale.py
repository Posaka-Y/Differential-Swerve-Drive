"""180-deg round-trip gyro scale factor, bias & directional asymmetry identifier.

Supports CSV, JSONL, and MCAP (/imu/data or /f405/imu) time series of yaw rate.
Performs static-window bias estimation, spike & dropout-gap protection, robust
IRLS-Huber scale/bias/asymmetry identification, and holdout turn residual scoring.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .io_loaders import load_table_records, parse_float
from .linalg import irls_huber, mad, mean, median, percentile, rmse, std


@dataclass
class GyroSample:
    t_s: float
    gyro_z_rad_s: float
    segment_id: str
    phase: str  # "rest" | "turn" | ""
    known_angle_deg: Optional[float]
    split: str


@dataclass
class TurnSegment:
    segment_id: str
    split: str
    t_start: float
    t_end: float
    duration_s: float
    known_angle_deg: float
    raw_integral_rad: float
    n_samples: int
    rejected_spikes: int
    dropout_gaps: int


def _extract_gyro_rad_s(rec: Dict[str, Any]) -> Optional[float]:
    for key in ("gyro_z_rad_s", "gyro_rad_s", "wz_rad_s", "yaw_rate_rad_s"):
        v = parse_float(rec.get(key))
        if v is not None:
            return v
    for key in ("gyro_z_deg_s", "yaw_rate_deg_s"):
        v = parse_float(rec.get(key))
        if v is not None:
            return math.radians(v)
    return None


def load_gyro_samples(path: Path) -> Tuple[List[GyroSample], Dict[str, Any]]:
    records, io_meta = load_table_records(path)
    samples: List[GyroSample] = []
    dropped_missing = 0

    for rec in records:
        t = parse_float(rec.get("t_s"))
        if t is None:
            t = parse_float(rec.get("t"))
        gz = _extract_gyro_rad_s(rec)
        if t is None or gz is None:
            dropped_missing += 1
            continue
        seg = str(rec.get("segment_id") or rec.get("segment") or "").strip()
        phase = str(rec.get("phase") or "").strip().lower()
        known = parse_float(rec.get("known_angle_deg"))
        if known is None:
            krad = parse_float(rec.get("known_angle_rad"))
            if krad is not None:
                known = math.degrees(krad)
        split = str(rec.get("split") or "").strip().lower()
        samples.append(GyroSample(t, gz, seg, phase, known, split))

    samples.sort(key=lambda s: s.t_s)
    quality = {
        **io_meta,
        "dropped_missing": dropped_missing,
        "valid_samples": len(samples),
    }
    return samples, quality


def _despike_series(values: Sequence[float]) -> Tuple[List[float], int]:
    """3-point Hampel-style local spike suppressor for single-sample IMU glitches."""
    n = len(values)
    if n < 5:
        return list(values), 0
    diffs = [abs(values[i + 1] - values[i]) for i in range(n - 1)]
    scale = max(mad(diffs), 0.02)
    thr = max(0.35, 8.0 * scale)
    out = list(values)
    rejected = 0
    for i in range(1, n - 1):
        neighbor_med = 0.5 * (values[i - 1] + values[i + 1])
        if abs(values[i] - neighbor_med) > thr and abs(values[i + 1] - values[i - 1]) < 0.5 * thr:
            out[i] = neighbor_med
            rejected += 1
    return out, rejected


def _integrate_segment(samples: Sequence[GyroSample], max_gap_s: float = 0.12) -> Tuple[float, float, int, int]:
    """Trapezoidal integration with spike suppression and dropout-gap protection."""
    ts = [s.t_s for s in samples]
    ws_raw = [s.gyro_z_rad_s for s in samples]
    ws, spikes = _despike_series(ws_raw)
    total = 0.0
    gaps = 0
    dts = [ts[i + 1] - ts[i] for i in range(len(ts) - 1) if ts[i + 1] > ts[i]]
    nom_dt = median(dts) if dts else 0.01
    for i in range(len(ts) - 1):
        dt = ts[i + 1] - ts[i]
        if dt <= 0.0:
            continue
        if dt > max(max_gap_s, 5.0 * nom_dt):
            gaps += 1
            # Linear bridge across dropout gap
            total += 0.5 * (ws[i] + ws[i + 1]) * dt
        else:
            total += 0.5 * (ws[i] + ws[i + 1]) * dt
    duration = max(0.0, ts[-1] - ts[0])
    return total, duration, spikes, gaps


def _extract_rest_and_turns(
    samples: Sequence[GyroSample],
    default_turn_deg: float = 180.0,
) -> Tuple[List[GyroSample], List[TurnSegment]]:
    has_explicit_turns = any(s.segment_id and s.known_angle_deg is not None for s in samples)
    rest_samples: List[GyroSample] = []
    turns: List[TurnSegment] = []

    if has_explicit_turns:
        rest_samples = [s for s in samples if s.phase == "rest" or s.known_angle_deg == 0.0]
        grouped: Dict[str, List[GyroSample]] = {}
        for s in samples:
            if s.segment_id and s.known_angle_deg is not None and abs(s.known_angle_deg) > 1.0:
                grouped.setdefault(s.segment_id, []).append(s)
        for seg_id in sorted(grouped.keys()):
            seg_s = sorted(grouped[seg_id], key=lambda x: x.t_s)
            if len(seg_s) < 5:
                continue
            integ, dur, spikes, gaps = _integrate_segment(seg_s)
            known = float(seg_s[0].known_angle_deg or default_turn_deg)
            splits = [x.split for x in seg_s if x.split in {"train", "holdout"}]
            turns.append(
                TurnSegment(
                    segment_id=seg_id,
                    split=splits[0] if splits else "",
                    t_start=seg_s[0].t_s,
                    t_end=seg_s[-1].t_s,
                    duration_s=dur,
                    known_angle_deg=known,
                    raw_integral_rad=integ,
                    n_samples=len(seg_s),
                    rejected_spikes=spikes,
                    dropout_gaps=gaps,
                )
            )
    else:
        # Auto-segment rest vs turns for raw MCAP streams
        ws, _ = _despike_series([s.gyro_z_rad_s for s in samples])
        moving = [abs(w) > 0.08 for w in ws]
        rest_samples = [s for s, mv in zip(samples, moving) if not mv]
        i = 0
        seg_idx = 0
        n = len(samples)
        while i < n:
            if not moving[i]:
                i += 1
                continue
            j = i
            while j < n and moving[j]:
                j += 1
            if j - i >= 10:
                seg_s = samples[i:j]
                integ, dur, spikes, gaps = _integrate_segment(seg_s)
                if abs(math.degrees(integ)) > 45.0:
                    sign = 1.0 if integ >= 0.0 else -1.0
                    turns.append(
                        TurnSegment(
                            segment_id=f"auto_turn_{seg_idx:02d}",
                            split="",
                            t_start=seg_s[0].t_s,
                            t_end=seg_s[-1].t_s,
                            duration_s=dur,
                            known_angle_deg=sign * default_turn_deg,
                            raw_integral_rad=integ,
                            n_samples=len(seg_s),
                            rejected_spikes=spikes,
                            dropout_gaps=gaps,
                        )
                    )
                    seg_idx += 1
            i = j

    return rest_samples, turns


def _assign_turn_splits(turns: Sequence[TurnSegment]) -> Tuple[List[TurnSegment], List[TurnSegment]]:
    exp_tr = [t for t in turns if t.split == "train"]
    exp_ho = [t for t in turns if t.split == "holdout"]
    if exp_tr and exp_ho:
        return exp_tr, exp_ho
    ccw = [t for t in turns if t.known_angle_deg > 0.0]
    cw = [t for t in turns if t.known_angle_deg < 0.0]
    train: List[TurnSegment] = []
    hold: List[TurnSegment] = []
    for grp in (ccw, cw):
        if len(grp) < 3:
            train.extend(grp)
        else:
            n_ho = max(1, int(round(0.30 * len(grp))))
            train.extend(grp[:-n_ho])
            hold.extend(grp[-n_ho:])
    return train, hold


def identify_gyro_scale(
    path: Path,
    *,
    rmse_gate_deg: float = 0.80,
    max_gate_deg: float = 1.50,
    asymmetry_gate_pct: float = 1.50,
    default_turn_deg: float = 180.0,
) -> Dict[str, Any]:
    """Identify gyro yaw scale factor, bias & CW/CCW asymmetry from 180-deg round-trips."""
    samples, quality = load_gyro_samples(path)
    if len(samples) < 20:
        raise ValueError(f"Gyro calibration requires >=20 samples, got {len(samples)}")

    rest_samples, turns = _extract_rest_and_turns(samples, default_turn_deg=default_turn_deg)
    if len(turns) < 2:
        raise ValueError(f"Gyro calibration requires >=2 turn segments, got {len(turns)}")

    # Static rest bias & drift
    if rest_samples:
        rest_w, _ = _despike_series([s.gyro_z_rad_s for s in rest_samples])
        bias_rest_rad_s = median(rest_w)
        rest_noise_rad_s = mad(rest_w)
        mid = len(rest_w) // 2
        bias_drift_rad_s = (median(rest_w[mid:]) - median(rest_w[:mid])) if mid >= 5 else 0.0
    else:
        bias_rest_rad_s = 0.0
        rest_noise_rad_s = 0.0
        bias_drift_rad_s = 0.0

    train_turns, holdout_turns = _assign_turn_splits(turns)

    # Fit scale (and bias only when independent rest windows are unavailable;
    # otherwise rest windows directly measure bias without confounding CW/CCW asymmetry).
    A = [[t.raw_integral_rad - bias_rest_rad_s * t.duration_s, -t.duration_s] for t in train_turns]
    b = [math.radians(t.known_angle_deg) for t in train_turns]
    has_both_dirs = any(t.known_angle_deg > 0 for t in train_turns) and any(t.known_angle_deg < 0 for t in train_turns)
    has_rest_bias = len(rest_samples) >= 20

    if not has_rest_bias and has_both_dirs and len(train_turns) >= 3:
        params, _, weights = irls_huber(A, b, huber_k=1.345)
        scale = params[0]
        delta_bias_rad_s = params[1] / max(abs(scale), 1e-6)
        bias_total_rad_s = bias_rest_rad_s + delta_bias_rad_s
    else:
        A1 = [[row[0]] for row in A]
        params1, _, weights = irls_huber(A1, b, huber_k=1.345)
        scale = params1[0]
        bias_total_rad_s = bias_rest_rad_s

    # Directional scales (CCW positive vs CW negative) using identified bias
    ccw_scales = [
        math.radians(t.known_angle_deg) / (t.raw_integral_rad - bias_total_rad_s * t.duration_s)
        for t in train_turns
        if t.known_angle_deg > 0 and abs(t.raw_integral_rad - bias_total_rad_s * t.duration_s) > 0.1
    ]
    cw_scales = [
        math.radians(t.known_angle_deg) / (t.raw_integral_rad - bias_total_rad_s * t.duration_s)
        for t in train_turns
        if t.known_angle_deg < 0 and abs(t.raw_integral_rad - bias_total_rad_s * t.duration_s) > 0.1
    ]
    scale_ccw = median(ccw_scales) if ccw_scales else scale
    scale_cw = median(cw_scales) if cw_scales else scale
    mean_dir_scale = 0.5 * (scale_ccw + scale_cw)
    asymmetry_pct = 100.0 * (scale_ccw - scale_cw) / max(abs(mean_dir_scale), 1e-6)

    def eval_turns(seg_list: Sequence[TurnSegment]) -> List[Dict[str, Any]]:
        rows = []
        for t in seg_list:
            raw_deg = math.degrees(t.raw_integral_rad)
            cal_deg = math.degrees(scale * (t.raw_integral_rad - bias_total_rad_s * t.duration_s))
            dir_s = scale_ccw if t.known_angle_deg > 0 else scale_cw
            cal_dir_deg = math.degrees(dir_s * (t.raw_integral_rad - bias_total_rad_s * t.duration_s))
            rows.append(
                {
                    "segment_id": t.segment_id,
                    "split": "holdout" if t in holdout_turns else "train",
                    "direction": "CCW" if t.known_angle_deg > 0 else "CW",
                    "known_angle_deg": t.known_angle_deg,
                    "duration_s": t.duration_s,
                    "raw_deg": raw_deg,
                    "cal_deg": cal_deg,
                    "raw_err_deg": raw_deg - t.known_angle_deg,
                    "cal_err_deg": cal_deg - t.known_angle_deg,
                    "cal_dir_err_deg": cal_dir_deg - t.known_angle_deg,
                }
            )
        return rows

    all_eval = eval_turns(turns)
    hold_eval = [r for r in all_eval if r["split"] == "holdout"]
    raw_hold_rmse = rmse([r["raw_err_deg"] for r in hold_eval]) if hold_eval else None
    cal_hold_rmse = rmse([r["cal_err_deg"] for r in hold_eval]) if hold_eval else None
    cal_hold_max = max((abs(r["cal_err_deg"]) for r in hold_eval), default=None)
    cal_dir_hold_rmse = rmse([r["cal_dir_err_deg"] for r in hold_eval]) if hold_eval else None

    gate_pass = bool(
        cal_hold_rmse is not None
        and cal_hold_max is not None
        and len(hold_eval) >= 2
        and cal_hold_rmse <= rmse_gate_deg
        and cal_hold_max <= max_gate_deg
        and abs(asymmetry_pct) <= asymmetry_gate_pct
    )

    candidate_patch = {
        "odometry_gyro_z": {
            "scale_factor": round(scale, 6),
            "bias_rad_s": round(bias_total_rad_s, 6),
            "bias_deg_s": round(math.degrees(bias_total_rad_s), 5),
            "ccw_scale": round(scale_ccw, 6),
            "cw_scale": round(scale_cw, 6),
            "asymmetry_pct": round(asymmetry_pct, 4),
        }
    }

    # Downsampled trace for HTML preview (max ~240 points)
    step = max(1, len(samples) // 240)
    trace_t = [samples[i].t_s - samples[0].t_s for i in range(0, len(samples), step)]
    trace_w_deg_s = [math.degrees(samples[i].gyro_z_rad_s) for i in range(0, len(samples), step)]

    return {
        "module": "gyro_scale",
        "gate_pass": gate_pass,
        "gates": {
            "holdout_rmse_deg_max": rmse_gate_deg,
            "holdout_max_deg_max": max_gate_deg,
            "asymmetry_pct_max": asymmetry_gate_pct,
        },
        "data_quality": {
            **quality,
            "rest_samples": len(rest_samples),
            "total_turns": len(turns),
            "train_turns": len(train_turns),
            "holdout_turns": len(holdout_turns),
            "rejected_spikes": sum(t.rejected_spikes for t in turns),
            "dropout_gaps": sum(t.dropout_gaps for t in turns),
            "downweighted_turns": sum(1 for w in weights if w < 0.5),
        },
        "parameters": {
            "scale_factor": scale,
            "bias_rad_s": bias_total_rad_s,
            "bias_deg_s": math.degrees(bias_total_rad_s),
            "bias_rest_rad_s": bias_rest_rad_s,
            "bias_drift_rad_s": bias_drift_rad_s,
            "rest_noise_deg_s": math.degrees(rest_noise_rad_s),
            "ccw_scale": scale_ccw,
            "cw_scale": scale_cw,
            "asymmetry_pct": asymmetry_pct,
        },
        "validation": {
            "raw_holdout_rmse_deg": raw_hold_rmse,
            "cal_holdout_rmse_deg": cal_hold_rmse,
            "cal_holdout_max_deg": cal_hold_max,
            "cal_dir_holdout_rmse_deg": cal_dir_hold_rmse,
            "turns": all_eval,
        },
        "candidate_patch": candidate_patch,
        "plot_data": {
            "turns": all_eval,
            "trace_t_s": trace_t,
            "trace_gyro_deg_s": trace_w_deg_s,
        },
    }
