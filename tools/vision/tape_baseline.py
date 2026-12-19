#!/usr/bin/env python3
"""Pink masking-tape floor baseline detector, 30 fps recorder, and straightness diagnostics.

Uses the 2026-12-16 Z-sweep calibrated AK-Camera model (simulation/isaac_sim/perception/ak_camera.py)
and CIE Lab a* thresholding for glare-immune subpixel centerline extraction.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import signal
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

# Locate ak_camera.py relative to repository root or PYTHONPATH
_THIS = Path(__file__).resolve()
for _cand in [
    _THIS.parents[2] / "simulation" / "isaac_sim" / "perception",
    _THIS.parent,
]:
    if (_cand / "ak_camera.py").exists() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

import ak_camera  # noqa: E402

CSV_FIELDS = [
    "frame_idx",
    "host_mono_s",
    "utc_s",
    "detected",
    "y_err_mm",
    "yaw_err_deg",
    "width_px_full",
    "est_lens_h_mm",
    "used_lens_h_mm",
    "resid_rms_mm",
    "rows_used",
    "inlier_ratio",
    "cross_detected",
    "x_err_mm",
    "cross_yaw_deg",
    "cross_cols",
]


def detect_pink_tape(
    bgr: np.ndarray,
    *,
    tape_width_mm: float = 15.0,
    lens_h_mm: Optional[float] = None,
    roi_y_frac: Tuple[float, float] = (0.05, 0.81),
    a_thresh: float = 16.0,
    row_step: int = 4,
) -> Dict[str, Any]:
    """Detect vertical pink masking tape in a BGR frame and return floor-plane offset & yaw."""
    import cv2

    h_img, w_img = bgr.shape[:2]
    scale_x = ak_camera.SIZE[0] / float(w_img)
    scale_y = ak_camera.SIZE[1] / float(h_img)

    y0 = max(0, int(round(h_img * roi_y_frac[0])))
    y1 = min(h_img, int(round(h_img * roi_y_frac[1])))
    roi = bgr[y0:y1, :]
    lab = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB)
    a = lab[:, :, 1].astype(np.float32) - 128.0

    min_run_px = max(4, int(round(12.0 / scale_x)))
    max_run_px = max(20, int(round(260.0 / scale_x)))
    step = max(1, int(round(row_step / scale_y)))

    ys: List[float] = []
    xs: List[float] = []
    widths_full: List[float] = []
    sampled_rows = 0

    for row in range(0, a.shape[0], step):
        sampled_rows += 1
        cols = np.where(a[row] > a_thresh)[0]
        if len(cols) < min_run_px:
            continue
        splits = np.where(np.diff(cols) > 2)[0] + 1
        runs = np.split(cols, splits)
        valid = [r for r in runs if min_run_px <= len(r) <= max_run_px]
        if not valid:
            continue
        best = max(valid, key=len)
        w = np.clip(a[row, best] - (a_thresh - 4.0), 0.1, None)
        cx = float(np.sum(best * w) / np.sum(w))
        xs.append((cx + 0.5) * scale_x - 0.5)
        ys.append((row + y0 + 0.5) * scale_y - 0.5)
        widths_full.append(float(len(best)) * scale_x)

    if len(ys) < 12:
        return {
            "detected": 0,
            "y_err_mm": float("nan"),
            "yaw_err_deg": float("nan"),
            "width_px_full": float("nan"),
            "est_lens_h_mm": float("nan"),
            "used_lens_h_mm": float(lens_h_mm) if lens_h_mm is not None else float("nan"),
            "resid_rms_mm": float("nan"),
            "rows_used": len(ys),
            "inlier_ratio": 0.0,
            "pts_full": None,
        }

    pts_full = np.column_stack([xs, ys])
    sl = ak_camera.world_slopes(pts_full, divisor=1)
    # 2-pass robust linear fit: x_slope = m * y_slope + b
    m, b = np.polyfit(sl[:, 1], sl[:, 0], 1)
    resid = sl[:, 0] - (m * sl[:, 1] + b)
    mad = float(np.median(np.abs(resid - np.median(resid))))
    thresh = max(3.5 * 1.4826 * mad, 0.0025)
    inliers = np.abs(resid) <= thresh
    if int(np.sum(inliers)) >= 10:
        m, b = np.polyfit(sl[inliers, 1], sl[inliers, 0], 1)
        resid = sl[inliers, 0] - (m * sl[inliers, 1] + b)
        pts_in = pts_full[inliers]
        w_in = np.asarray(widths_full)[inliers]
    else:
        pts_in = pts_full
        w_in = np.asarray(widths_full)

    width_px_full = float(np.median(w_in))
    est_h = tape_width_mm * ak_camera.Z_CALIB_FOCAL / max(width_px_full, 1.0)
    used_h = float(lens_h_mm) if (lens_h_mm is not None and lens_h_mm > 50.0) else est_h
    resid_rms_mm = float(np.sqrt(np.mean(resid ** 2))) * used_h

    return {
        "detected": 1,
        "y_err_mm": float(b * used_h),
        "yaw_err_deg": float(math.degrees(math.atan(m))),
        "width_px_full": width_px_full,
        "est_lens_h_mm": float(est_h),
        "used_lens_h_mm": float(used_h),
        "resid_rms_mm": resid_rms_mm,
        "rows_used": int(len(pts_in)),
        "inlier_ratio": float(len(pts_in) / max(sampled_rows, 1)),
        "pts_full": pts_in,
    }


def detect_cross_tape(
    bgr: np.ndarray,
    *,
    lens_h_mm: Optional[float],
    roi_y_frac: Tuple[float, float] = (0.05, 0.81),
    a_thresh: float = 16.0,
    col_step: int = 4,
    tape_width_mm: float = 15.0,
) -> Dict[str, Any]:
    """Detect a pink tape running across the image (perpendicular to the main tape).

    Columns are scanned for a short vertical pink run. The main (along-track) tape
    gives a run as long as the ROI and is rejected by the run-length limit, so the
    two tapes do not mix. Returns the floor offset of the cross tape along the image
    vertical (robot forward axis): x_err_mm. Comparing x_err_mm between two rests
    gives the travelled distance relative to the tape, independent of ODOM.
    """
    import cv2

    nan = float("nan")
    empty = {"cross_detected": 0, "x_err_mm": nan, "cross_yaw_deg": nan, "cross_cols": 0}
    if lens_h_mm is None or not lens_h_mm > 50.0:
        return empty
    h_img, w_img = bgr.shape[:2]
    scale_x = ak_camera.SIZE[0] / float(w_img)
    scale_y = ak_camera.SIZE[1] / float(h_img)
    y0 = max(0, int(round(h_img * roi_y_frac[0])))
    y1 = min(h_img, int(round(h_img * roi_y_frac[1])))
    a = cv2.cvtColor(bgr[y0:y1, :], cv2.COLOR_BGR2LAB)[:, :, 1].astype(np.float32) - 128.0
    min_run_px = max(4, int(round(12.0 / scale_y)))
    max_run_px = max(20, int(round(260.0 / scale_y)))
    step = max(1, int(round(col_step / scale_x)))
    xs: List[float] = []
    ys: List[float] = []
    for col in range(0, a.shape[1], step):
        rows = np.where(a[:, col] > a_thresh)[0]
        if len(rows) < min_run_px:
            continue
        runs = np.split(rows, np.where(np.diff(rows) > 2)[0] + 1)
        valid = [r for r in runs if min_run_px <= len(r) <= max_run_px]
        if not valid:
            continue
        best = max(valid, key=len)
        w = np.clip(a[best, col] - (a_thresh - 4.0), 0.1, None)
        cy = float(np.sum(best * w) / np.sum(w))
        xs.append((col + 0.5) * scale_x - 0.5)
        ys.append((cy + y0 + 0.5) * scale_y - 0.5)
    if len(xs) < 12:
        return empty
    sl = ak_camera.world_slopes(np.column_stack([xs, ys]), divisor=1)
    # Seed with a median band so a stray run (e.g. at the main tape edge) cannot
    # drag the first least-squares line (2026-12-17 run18: one outlier rejected all).
    ys_a = np.asarray(ys)
    band = np.abs(ys_a - np.median(ys_a)) <= max(5.0 * 1.4826 * float(np.median(np.abs(ys_a - np.median(ys_a)))), 40.0)
    if int(np.sum(band)) < 12:
        return empty
    m, b = np.polyfit(sl[band, 0], sl[band, 1], 1)
    resid = sl[:, 1] - (m * sl[:, 0] + b)
    mad = float(np.median(np.abs(resid - np.median(resid))))
    inl = np.abs(resid) <= max(3.5 * 1.4826 * mad, 0.0025)
    if int(np.sum(inl)) < 12:
        return empty
    m, b = np.polyfit(sl[inl, 0], sl[inl, 1], 1)
    # require the tape to span a good part of the width (a real cross tape, not a speck)
    if float(np.ptp(sl[inl, 0])) * lens_h_mm < 4 * tape_width_mm:
        return empty
    return {
        "cross_detected": 1,
        "x_err_mm": float(b * lens_h_mm),
        "cross_yaw_deg": float(math.degrees(math.atan(m))),
        "cross_cols": int(np.sum(inl)),
    }


def draw_overlay(bgr: np.ndarray, det: Dict[str, Any]) -> np.ndarray:
    """Draw detected tape centerline and metrics onto a copy of the frame."""
    import cv2

    vis = bgr.copy()
    h_img, w_img = vis.shape[:2]
    scale_x = ak_camera.SIZE[0] / float(w_img)
    scale_y = ak_camera.SIZE[1] / float(h_img)
    y0 = int(round(h_img * 0.05))
    y1 = int(round(h_img * 0.81))
    cv2.rectangle(vis, (4, y0), (w_img - 5, y1), (80, 80, 80), 2)
    cv2.line(vis, (w_img // 2, y0), (w_img // 2, y1), (200, 200, 0), 1)
    if det.get("detected") and det.get("pts_full") is not None:
        pts = det["pts_full"]
        for x_f, y_f in pts[::4]:
            cv2.circle(vis, (int(round(x_f / scale_x)), int(round(y_f / scale_y))), 3, (0, 255, 0), -1)
        txt = (
            f"y={det['y_err_mm']:+.2f}mm  yaw={det['yaw_err_deg']:+.3f}deg  "
            f"w={det['width_px_full']:.1f}px  H={det['used_lens_h_mm']:.1f}mm  "
            f"rms={det['resid_rms_mm']:.2f}mm"
        )
        color = (0, 255, 0)
        if det.get("cross_detected"):
            txt += f"  X={det['x_err_mm']:+.2f}mm"
    else:
        txt = "NO PINK TAPE DETECTED"
        color = (0, 0, 255)
    cv2.putText(vis, txt, (20, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(vis, txt, (20, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2, cv2.LINE_AA)
    return vis


def cmd_record(args: argparse.Namespace) -> int:
    import cv2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "tape_baseline.csv"

    cap = cv2.VideoCapture(args.device, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_FPS, args.fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        raise RuntimeError(f"failed to open video device {args.device}")

    # Warm-up AE/AWB and lock static lens height if not provided
    locked_h = args.lens_h_mm
    init_hs: List[float] = []
    last_frame = None
    for _ in range(10):
        ok, fr = cap.read()
        if ok:
            last_frame = fr
            d = detect_pink_tape(fr, tape_width_mm=args.tape_width_mm, a_thresh=args.a_thresh)
            if d["detected"]:
                init_hs.append(d["est_lens_h_mm"])
        time.sleep(0.02)

    if locked_h is None and init_hs:
        locked_h = float(np.median(init_hs))

    stop = False

    def _handle(_sig, _frm):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _handle)
    signal.signal(signal.SIGTERM, _handle)

    print(
        json.dumps(
            {
                "phase": "camera_ready",
                "device": args.device,
                "resolution": [int(last_frame.shape[1]), int(last_frame.shape[0])] if last_frame is not None else [args.width, args.height],
                "locked_lens_h_mm": round(locked_h, 2) if locked_h is not None else None,
                "tape_width_mm": args.tape_width_mm,
                "init_detected_frames": len(init_hs),
            }
        ),
        flush=True,
    )

    frame_idx = 0
    detected_cnt = 0
    last_key_t = -1e9
    key_idx = 0
    t_start = time.monotonic()

    with csv_path.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        wr.writeheader()
        try:
            while not stop:
                if args.duration_s is not None and (time.monotonic() - t_start) >= args.duration_s:
                    break
                ok, frame = cap.read()
                t_mono = time.monotonic()
                t_utc = time.time()
                if not ok:
                    time.sleep(0.005)
                    continue
                det = detect_pink_tape(
                    frame,
                    tape_width_mm=args.tape_width_mm,
                    lens_h_mm=locked_h,
                    a_thresh=args.a_thresh,
                )
                det.update(detect_cross_tape(frame, lens_h_mm=locked_h, a_thresh=args.a_thresh,
                                             tape_width_mm=args.tape_width_mm))
                row = {k: det[k] for k in CSV_FIELDS if k in det}
                row["frame_idx"] = frame_idx
                row["host_mono_s"] = f"{t_mono:.6f}"
                row["utc_s"] = f"{t_utc:.6f}"
                wr.writerow(row)
                if det["detected"]:
                    detected_cnt += 1
                if frame_idx == 0:
                    cv2.imwrite(str(out_dir / "frame_start.jpg"), draw_overlay(frame, det), [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                    last_key_t = t_mono
                elif args.save_every_s > 0 and (t_mono - last_key_t) >= args.save_every_s:
                    key_idx += 1
                    cv2.imwrite(str(out_dir / f"key_{key_idx:03d}.jpg"), draw_overlay(frame, det), [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                    last_key_t = t_mono
                last_frame = (frame, det)
                frame_idx += 1
                if frame_idx % 15 == 0:
                    f.flush()
        finally:
            cap.release()
            f.flush()
            if isinstance(last_frame, tuple):
                cv2.imwrite(str(out_dir / "frame_end.jpg"), draw_overlay(last_frame[0], last_frame[1]), [int(cv2.IMWRITE_JPEG_QUALITY), 85])

    dt = max(time.monotonic() - t_start, 1e-6)
    print(
        json.dumps(
            {
                "phase": "camera_done",
                "frames": frame_idx,
                "detected": detected_cnt,
                "fps": round(frame_idx / dt, 2),
                "csv": str(csv_path),
            }
        ),
        flush=True,
    )
    return 0


def _leg_metrics(
    t: np.ndarray,
    y: np.ndarray,
    yaw: np.ndarray,
    dist_m: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Compute straightness metrics for a single motion or rest segment."""
    if len(t) < 3:
        return {"n": int(len(t)), "valid": False}
    y_rel = y - y[0]
    y_rms = float(np.sqrt(np.mean(y_rel ** 2)))
    y_max = float(np.max(np.abs(y_rel)))
    y_abs_rms = float(np.sqrt(np.mean(y ** 2)))
    y_abs_max = float(np.max(np.abs(y)))

    # Linear detrend against progress (distance if available, else time)
    prog = dist_m if (dist_m is not None and len(dist_m) == len(t) and np.ptp(dist_m) > 0.05) else (t - t[0])
    slope, intercept = np.polyfit(prog, y_rel, 1)
    detrended = y_rel - (slope * prog + intercept)
    wobble_rms = float(np.sqrt(np.mean(detrended ** 2)))
    wobble_pp = float(np.max(detrended) - np.min(detrended))

    yaw_mean = float(np.mean(yaw))
    yaw_drift = float(yaw[-1] - yaw[0])
    yaw_pp = float(np.max(yaw) - np.min(yaw))

    out: Dict[str, Any] = {
        "n": int(len(t)),
        "valid": True,
        "duration_s": round(float(t[-1] - t[0]), 3),
        "y_start_mm": round(float(y[0]), 3),
        "y_end_mm": round(float(y[-1]), 3),
        "y_rel_rms_mm": round(y_rms, 3),
        "y_rel_max_abs_mm": round(y_max, 3),
        "y_abs_rms_mm": round(y_abs_rms, 3),
        "y_abs_max_abs_mm": round(y_abs_max, 3),
        "wobble_rms_mm": round(wobble_rms, 3),
        "wobble_pp_mm": round(wobble_pp, 3),
        "yaw_mean_deg": round(yaw_mean, 3),
        "yaw_drift_deg": round(yaw_drift, 3),
        "yaw_pp_deg": round(yaw_pp, 3),
    }
    if dist_m is not None and np.ptp(dist_m) > 0.05:
        out["distance_m"] = round(float(np.ptp(dist_m)), 3)
        out["skew_mm_per_m"] = round(float(slope), 3)
        launch_mask = (dist_m - dist_m[0]) <= 0.20
        if np.sum(launch_mask) >= 2:
            out["launch_20cm_y_peak_mm"] = round(float(np.max(np.abs(y_rel[launch_mask]))), 3)
            out["launch_20cm_yaw_peak_deg"] = round(float(np.max(np.abs(yaw[launch_mask] - yaw[0]))), 3)
    return out


def _svg_polyline(xs: np.ndarray, ys: np.ndarray, w: int, h: int, pad: int, color: str, y_lim: Tuple[float, float]) -> str:
    if len(xs) < 2:
        return ""
    x0, x1 = float(xs[0]), float(xs[-1])
    if x1 <= x0:
        x1 = x0 + 1.0
    y0, y1 = y_lim
    if y1 <= y0:
        y1 = y0 + 1.0
    pts = []
    for xv, yv in zip(xs, ys):
        px = pad + (float(xv) - x0) / (x1 - x0) * (w - 2 * pad)
        py = h - pad - (float(yv) - y0) / (y1 - y0) * (h - 2 * pad)
        pts.append(f"{px:.1f},{py:.1f}")
    return f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{" ".join(pts)}"/>'


def _render_html(summary: Dict[str, Any], t: np.ndarray, y: np.ndarray, yaw: np.ndarray, odom_t: Optional[np.ndarray], odom_y: Optional[np.ndarray], odom_yaw: Optional[np.ndarray]) -> str:
    w, h, pad = 920, 260, 42
    t0 = float(t[0])
    tr = t - t0
    y_all = y if odom_y is None or len(odom_y) == 0 else np.concatenate([y, odom_y])
    y_lim = (float(np.min(y_all)) - 2.0, float(np.max(y_all)) + 2.0)
    yaw_all = yaw if odom_yaw is None or len(odom_yaw) == 0 else np.concatenate([yaw, odom_yaw])
    yaw_lim = (float(np.min(yaw_all)) - 0.5, float(np.max(yaw_all)) + 0.5)

    svg_y = (
        f'<svg width="{w}" height="{h}" style="background:#111827;border-radius:8px">'
        f'<line x1="{pad}" y1="{h - pad - (0 - y_lim[0]) / max(y_lim[1] - y_lim[0], 1e-6) * (h - 2 * pad):.1f}" '
        f'x2="{w - pad}" y2="{h - pad - (0 - y_lim[0]) / max(y_lim[1] - y_lim[0], 1e-6) * (h - 2 * pad):.1f}" '
        f'stroke="#374151" stroke-dasharray="4,4"/>'
        f'{_svg_polyline(tr, y, w, h, pad, "#f472b6", y_lim)}'
        + (_svg_polyline(odom_t - t0, odom_y, w, h, pad, "#38bdf8", y_lim) if odom_t is not None and odom_y is not None else "")
        + f'<text x="{pad}" y="22" fill="#e5e7eb" font-size="13">Lateral Offset y_err [mm] (Pink=Camera, Blue=Odom) | range [{y_lim[0]:.1f}, {y_lim[1]:.1f}] mm</text>'
        + "</svg>"
    )
    svg_yaw = (
        f'<svg width="{w}" height="{h}" style="background:#111827;border-radius:8px">'
        f'<line x1="{pad}" y1="{h - pad - (0 - yaw_lim[0]) / max(yaw_lim[1] - yaw_lim[0], 1e-6) * (h - 2 * pad):.1f}" '
        f'x2="{w - pad}" y2="{h - pad - (0 - yaw_lim[0]) / max(yaw_lim[1] - yaw_lim[0], 1e-6) * (h - 2 * pad):.1f}" '
        f'stroke="#374151" stroke-dasharray="4,4"/>'
        f'{_svg_polyline(tr, yaw, w, h, pad, "#fbbf24", yaw_lim)}'
        + (_svg_polyline(odom_t - t0, odom_yaw, w, h, pad, "#38bdf8", yaw_lim) if odom_t is not None and odom_yaw is not None else "")
        + f'<text x="{pad}" y="22" fill="#e5e7eb" font-size="13">Heading Angle yaw_err [deg] (Yellow=Camera, Blue=Odom) | range [{yaw_lim[0]:.2f}, {yaw_lim[1]:.2f}] deg</text>'
        + "</svg>"
    )

    rows_html = ""
    for name, m in summary.get("segments", {}).items():
        if not m.get("valid"):
            continue
        rows_html += (
            f"<tr><td>{name}</td><td>{m.get('duration_s', '-')}</td>"
            f"<td>{m.get('y_rel_rms_mm', '-')}</td><td>{m.get('y_rel_max_abs_mm', '-')}</td>"
            f"<td>{m.get('wobble_rms_mm', '-')} / {m.get('wobble_pp_mm', '-')}</td>"
            f"<td>{m.get('skew_mm_per_m', '-')}</td>"
            f"<td>{m.get('yaw_mean_deg', '-')} / {m.get('yaw_drift_deg', '-')}</td>"
            f"<td>{m.get('launch_20cm_y_peak_mm', '-')}</td></tr>"
        )

    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>Straightness Diagnostic Report</title>
<style>
body {{ font-family: system-ui, sans-serif; background:#0b1120; color:#e5e7eb; max-width:980px; margin:24px auto; padding:0 16px; }}
table {{ border-collapse: collapse; width: 100%; margin: 16px 0; font-size: 14px; }}
th, td {{ border: 1px solid #334155; padding: 8px 10px; text-align: right; }}
th {{ background: #1e293b; }} td:first-child, th:first-child {{ text-align: left; }}
.card {{ background:#111827; padding:14px 18px; border-radius:8px; margin:14px 0; border:1px solid #1f2937; }}
</style></head><body>
<h1>Camera Baseline Straightness Diagnostic</h1>
<div class="card">
  <strong>Frames:</strong> {summary['total_frames']} (detected {summary['detected_frames']}, {summary['detect_rate_pct']:.1f}%) |
  <strong>Return Error (Camera):</strong> dy={summary.get('return_dy_mm', 'N/A')} mm, dyaw={summary.get('return_dyaw_deg', 'N/A')} deg |
  <strong>Diagnosis:</strong> {summary.get('diagnosis_note', '')}
</div>
<h2>Lateral Offset &amp; Heading Time Series</h2>
{svg_y}
<div style="height:12px"></div>
{svg_yaw}
<h2>Segment Metrics</h2>
<table>
<tr><th>Segment</th><th>Dur [s]</th><th>y_rel RMS [mm]</th><th>y_rel Max [mm]</th><th>Wobble RMS/p-p [mm]</th><th>Skew [mm/m]</th><th>Yaw mean/drift [deg]</th><th>Launch 20cm [mm]</th></tr>
{rows_html}
</table>
<pre class="card" style="overflow-x:auto;font-size:12px">{json.dumps(summary, indent=2, ensure_ascii=False)}</pre>
</body></html>"""


def _load_rc_odom(rc_log_path: Path) -> Tuple[Optional[np.ndarray], Optional[np.ndarray], Optional[np.ndarray], Optional[np.ndarray], Dict[str, Tuple[float, float]]]:
    """Parse optional canable_rc / runlog JSONL for host_mono_s, x_mm, y_mm, yaw_deg, and leg windows."""
    ts, xs, ys, yaws = [], [], [], []
    leg_windows: Dict[str, List[float]] = {}
    with rc_log_path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            t_m = rec.get("mono_s") or rec.get("host_mono_s") or rec.get("t_mono")
            pose = rec.get("pose") or rec.get("odom")
            if t_m is not None and isinstance(pose, dict) and "x_mm" in pose and "y_mm" in pose:
                ts.append(float(t_m))
                xs.append(float(pose["x_mm"]))
                ys.append(float(pose["y_mm"]))
                yaws.append(float(pose.get("yaw_deg", 0.0)))
                axis = (rec.get("trajectory") or {}).get("axis") or rec.get("step_kind")
                if axis:
                    leg_windows.setdefault(str(axis), []).append(float(t_m))
    if not ts:
        return None, None, None, None, {}
    windows = {k: (min(v), max(v)) for k, v in leg_windows.items() if len(v) >= 2}
    return np.asarray(ts), np.asarray(xs), np.asarray(ys), np.asarray(yaws), windows


def cmd_analyze(args: argparse.Namespace) -> int:
    tape_csv = Path(args.tape)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = list(csv.DictReader(tape_csv.open()))
    det_rows = [r for r in rows if int(r["detected"]) == 1]
    if len(det_rows) < 5:
        raise RuntimeError(f"too few detected frames in {tape_csv}: {len(det_rows)}/{len(rows)}")

    t = np.asarray([float(r["host_mono_s"]) for r in det_rows])
    y = np.asarray([float(r["y_err_mm"]) for r in det_rows])
    yaw = np.asarray([float(r["yaw_err_deg"]) for r in det_rows])

    odom_t = odom_x = odom_y = odom_yaw = None
    windows: Dict[str, Tuple[float, float]] = {}
    if args.rc_log:
        odom_t, odom_x, odom_y, odom_yaw, windows = _load_rc_odom(Path(args.rc_log))

    # Overall and start/end rest return difference (first 1.5s vs last 1.5s)
    start_mask = (t - t[0]) <= 1.5
    end_mask = (t[-1] - t) <= 1.5
    y_start_rest = float(np.median(y[start_mask]))
    y_end_rest = float(np.median(y[end_mask]))
    yaw_start_rest = float(np.median(yaw[start_mask]))
    yaw_end_rest = float(np.median(yaw[end_mask]))

    segments: Dict[str, Any] = {
        "full_run": _leg_metrics(t, y, yaw),
        "rest_start": _leg_metrics(t[start_mask], y[start_mask], yaw[start_mask]),
        "rest_end": _leg_metrics(t[end_mask], y[end_mask], yaw[end_mask]),
    }

    if windows and odom_t is not None and odom_x is not None:
        for name, (tw0, tw1) in windows.items():
            m = (t >= tw0) & (t <= tw1)
            if int(np.sum(m)) >= 5:
                ox_interp = np.interp(t[m], odom_t, odom_x)
                dist_m = np.abs(ox_interp - ox_interp[0]) / 1000.0
                segments[name] = _leg_metrics(t[m], y[m], yaw[m], dist_m=dist_m)

    # Diagnostic note comparing back vs front skew if available
    note = f"Static return diff: dy={y_end_rest - y_start_rest:+.2f} mm, dyaw={yaw_end_rest - yaw_start_rest:+.3f} deg."
    if "back" in segments and "front" in segments and segments["back"].get("valid") and segments["front"].get("valid"):
        sb = segments["back"].get("skew_mm_per_m", 0.0)
        sf = segments["front"].get("skew_mm_per_m", 0.0)
        if sb * sf > 0:
            note += f" Back ({sb:+.1f} mm/m) and Front ({sf:+.1f} mm/m) drift to the SAME side -> steering-zero bias or wheel-diameter mismatch."
        else:
            note += f" Back ({sb:+.1f} mm/m) and Front ({sf:+.1f} mm/m) drift to OPPOSITE sides -> initial tape alignment angle offset."

    summary = {
        "tape_csv": str(tape_csv),
        "total_frames": len(rows),
        "detected_frames": len(det_rows),
        "detect_rate_pct": round(100.0 * len(det_rows) / max(len(rows), 1), 2),
        "return_dy_mm": round(y_end_rest - y_start_rest, 3),
        "return_dyaw_deg": round(yaw_end_rest - yaw_start_rest, 3),
        "diagnosis_note": note,
        "segments": segments,
    }

    (out_dir / "straightness_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    odom_y_rel = (odom_y - odom_y[0]) if odom_y is not None else None
    odom_yaw_rel = (odom_yaw - odom_yaw[0]) if odom_yaw is not None else None
    html = _render_html(summary, t, y - y_start_rest, yaw - yaw_start_rest, odom_t, odom_y_rel, odom_yaw_rel)
    (out_dir / "straightness_report.html").write_text(html, encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_rec = sub.add_parser("record", help="continuously record pink tape baseline from AK-Camera")
    p_rec.add_argument("--out", required=True)
    p_rec.add_argument("--device", type=int, default=0)
    p_rec.add_argument("--width", type=int, default=2688)
    p_rec.add_argument("--height", type=int, default=1520)
    p_rec.add_argument("--fps", type=int, default=30)
    p_rec.add_argument("--tape-width-mm", type=float, default=15.0)
    p_rec.add_argument("--lens-h-mm", type=float, default=None)
    p_rec.add_argument("--a-thresh", type=float, default=16.0)
    p_rec.add_argument("--save-every-s", type=float, default=2.0)
    p_rec.add_argument("--duration-s", type=float, default=None)

    p_ana = sub.add_parser("analyze", help="analyze tape_baseline.csv and optional RC log")
    p_ana.add_argument("--tape", required=True)
    p_ana.add_argument("--rc-log", default=None)
    p_ana.add_argument("--out", required=True)

    args = ap.parse_args()
    if args.cmd == "record":
        return cmd_record(args)
    return cmd_analyze(args)


if __name__ == "__main__":
    raise SystemExit(main())
