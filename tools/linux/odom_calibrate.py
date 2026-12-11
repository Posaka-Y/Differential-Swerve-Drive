#!/usr/bin/env python3
"""Offline F405 odometry error diagnosis, drift compensation, and static LiDAR PoseAnchor.

Analyzes U-frame real-run logs (``u_frame_score.json`` + ``manual.jsonl``) or
synthetic runs to:
  1. Extract per-run trajectory features (total X/Y travel, +/- signed travel,
     total/net spin angle, +-45 deg diagonal travel, peak speed) and
     ``lidar_minus_f405`` residuals at return and far stops.
  2. Quantitatively diagnose drift drivers (spin-coupled translation drift on
     ``spin_translate``, diagonal roller scrub/cross-coupling on ``zigzag``).
  3. Fit and cross-validate (Leave-One-Out CV) ``OdomDriftCompensator`` with
     ``(scale_x, scale_y)``, ``(spin_cx_mm_per_rad, spin_cy_mm_per_rad)``, and
     ``(diag_cx_mm_per_m, diag_cy_mm_per_m)``.
  4. Provide ``PoseAnchor`` (SE(2) static-stop LiDAR anchor with immediate or
     smooth blending and 1-face unobservable-axis protection) and simulate its
     impact on the continuous ``r01..r10`` session.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict
import json
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Sequence
import logio

XY_VALID = 0x03
YAW_VALID = 0x04
DEFAULT_LOG_ROOT = Path(
    "/home/posaka/Desktop/Differential-Swerve-Drive/.local/sim-real-lab/u-frame-20261207"
)
DEFAULT_REAL_RIDGE = (1e5, 1e5, 2.0, 2.0, 2.0, 2.0)


def wrap_deg(angle_deg: float) -> float:
    """Wrap angle in degrees to [-180, 180)."""
    return (angle_deg + 180.0) % 360.0 - 180.0


def unwrap_near_deg(target_deg: float, reference_deg: float) -> float:
    """Return ``target_deg`` shifted by multiples of 360 to lie nearest ``reference_deg``."""
    return reference_deg + wrap_deg(target_deg - reference_deg)


def compose_pose(
    base: tuple[float, float, float], local: tuple[float, float, float]
) -> tuple[float, float, float]:
    """Compose two SE(2) poses (x_mm, y_mm, yaw_deg) -> base o local."""
    bx, by, byaw = base
    lx, ly, lyaw = local
    rad = math.radians(byaw)
    c, s = math.cos(rad), math.sin(rad)
    return (
        bx + c * lx - s * ly,
        by + s * lx + c * ly,
        byaw + lyaw,
    )


def inverse_pose(pose: tuple[float, float, float]) -> tuple[float, float, float]:
    """Return the SE(2) inverse of ``(x_mm, y_mm, yaw_deg)``."""
    px, py, pyaw = pose
    rad = math.radians(-pyaw)
    c, s = math.cos(rad), math.sin(rad)
    return (
        -(c * px - s * py),
        -(s * px + c * py),
        -pyaw,
    )


def relative_pose(
    base: tuple[float, float, float], target: tuple[float, float, float]
) -> tuple[float, float, float]:
    """Express ``target`` in the frame of ``base``: inverse(base) o target."""
    return compose_pose(inverse_pose(base), target)


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        raise ValueError("median of empty sequence")
    mid = n // 2
    return ordered[mid] if n % 2 else 0.5 * (ordered[mid - 1] + ordered[mid])


def _rms(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return math.sqrt(sum(v * v for v in values) / len(values))


def _pearson_r(xs: Sequence[float], ys: Sequence[float]) -> float:
    if len(xs) != len(ys) or len(xs) < 2:
        return 0.0
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den > 1e-12 else 0.0


def _solve_ridge_lstsq(
    rows: Sequence[Sequence[float]],
    targets: Sequence[float],
    ridges: Sequence[float],
) -> list[float]:
    """Solve (A^T A + diag(ridges)) x = A^T b using Gauss-Jordan elimination."""
    if not rows:
        return [0.0] * len(ridges)
    n_cols = len(rows[0])
    mat = [[0.0] * n_cols for _ in range(n_cols)]
    rhs = [0.0] * n_cols
    for row, b_val in zip(rows, targets):
        for j in range(n_cols):
            rhs[j] += row[j] * b_val
            rj = row[j]
            for k in range(n_cols):
                mat[j][k] += rj * row[k]
    for j in range(n_cols):
        mat[j][j] += ridges[j]

    aug = [mat[j][:] + [rhs[j]] for j in range(n_cols)]
    for col in range(n_cols):
        piv = max(range(col, n_cols), key=lambda r: abs(aug[r][col]))
        aug[col], aug[piv] = aug[piv], aug[col]
        if abs(aug[col][col]) < 1e-15:
            continue
        inv = 1.0 / aug[col][col]
        for k in range(col, n_cols + 1):
            aug[col][k] *= inv
        for r in range(n_cols):
            if r != col and aug[r][col] != 0.0:
                factor = aug[r][col]
                for k in range(col, n_cols + 1):
                    aug[r][k] -= factor * aug[col][k]
    return [aug[j][n_cols] for j in range(n_cols)]


@dataclass(frozen=True)
class PoseRecord:
    """Single F405 0x304 pose sample used for offline analysis."""

    capture_s: float
    mono_s: float
    x_mm: float
    y_mm: float
    yaw_deg: float
    yaw_degps: float = 0.0
    vx_mps: float = 0.0
    vy_mps: float = 0.0
    validity: int = XY_VALID | YAW_VALID


@dataclass(frozen=True)
class StopObservation:
    """Static-stop comparison between F405 and LiDAR from ``u_frame_score.json``."""

    step: int
    is_final: bool
    f405_mm_deg: tuple[float, float, float]
    lidar_mm_deg: tuple[float | None, float | None, float | None]
    observable: tuple[bool, bool, bool]
    lidar_minus_f405: tuple[float | None, float | None, float | None]
    lidar_in_ref_mm_deg: tuple[float | None, float | None, float | None] | None = None


@dataclass(frozen=True)
class PathFeatures:
    """Path-integrated kinematic features and regression basis vectors."""

    total_x_mm: float
    total_y_mm: float
    dep_total_x_mm: float
    dep_total_y_mm: float
    pos_x_mm: float
    neg_x_mm: float
    pos_y_mm: float
    neg_y_mm: float
    total_spin_rad: float
    net_spin_rad: float
    diag_45_mm: float
    diag_weight_m: float
    max_speed_mps: float
    # Departure-frame regression basis integrals (body increment -> departure frame)
    bx_x: float
    bx_y: float
    by_x: float
    by_y: float
    sc_cos: float
    sc_sin: float
    dg_x: float
    dg_y: float


@dataclass(frozen=True)
class RunData:
    """Loaded run combining trajectory poses, step boundaries, and LiDAR stops."""

    name: str
    group: str
    poses: tuple[PoseRecord, ...]
    step_times: dict[int, float]
    origin_f405: tuple[float, float, float]
    stops: tuple[StopObservation, ...]
    start_in_ref_mm_deg: tuple[float, float, float] | None = None
    closure_xy_mm: float | None = None
    far_stop_diff_x_mm: float | None = None
    far_stop_scale: float | None = None


def _opt_axis(val: Any, ok: bool) -> float | None:
    if not ok or val is None:
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def load_run(run_dir: Path, group: str = "") -> RunData:
    """Load one U-frame run directory containing ``u_frame_score.json`` and ``manual.jsonl``."""
    score = json.loads((run_dir / "u_frame_score.json").read_text())
    poses: list[PoseRecord] = []
    step_times: dict[int, float] = {}
    with logio.open_text(run_dir / "manual.jsonl") as stream:
        for line in stream:
            if not line.strip():
                continue
            rec = json.loads(line)
            if "odom_rec" in rec and rec["odom_rec"].get("id") == "0x304":
                o = rec["odom_rec"]
                v = o["value"]
                poses.append(
                    PoseRecord(
                        capture_s=o["capture_us"] / 1e6,
                        mono_s=o["received_monotonic_s"],
                        x_mm=float(v["x_mm"]),
                        y_mm=float(v["y_mm"]),
                        yaw_deg=float(v["yaw_deg"]),
                        yaw_degps=float(v.get("yaw_degps", 0.0)),
                        vx_mps=float(v.get("vx_mps", 0.0)),
                        vy_mps=float(v.get("vy_mps", 0.0)),
                        validity=int(v.get("validity", XY_VALID | YAW_VALID)),
                    )
                )
            elif rec.get("event") == "float_step":
                step_times[int(rec["index"])] = float(rec["t"])

    if not poses:
        raise ValueError(f"{run_dir}: no 0x304 pose records found in manual.jsonl")
    # Sort strictly by F405 hardware capture_us to avoid USB batch tie scrambling.
    poses.sort(key=lambda p: p.capture_s)

    t0 = step_times.get(0, poses[0].mono_s)
    t1 = step_times.get(1, t0 + 3.0)
    static0 = [p for p in poses if t0 + 0.65 <= p.mono_s <= min(t0 + 2.55, t1 - 0.1)]
    if not static0:
        static0 = [p for p in poses if p.mono_s >= t0][:10] or [poses[0]]
    origin_f405 = (
        _median([p.x_mm for p in static0]),
        _median([p.y_mm for p in static0]),
        _median([p.yaw_deg for p in static0]),
    )
    run_poses = tuple(p for p in poses if p.mono_s >= t0) or tuple(poses)

    raw_stops = score.get("stops", [])
    last_step = raw_stops[-1]["step"] if raw_stops else -1
    stops: list[StopObservation] = []
    for st in raw_stops:
        obs_raw = st.get("observable", [True, True, True])
        obs = (bool(obs_raw[0]), bool(obs_raw[1]), bool(obs_raw[2]))
        f405 = tuple(float(x) for x in st["f405_mm_deg"])
        lidar_raw = st.get("lidar_mm_deg", [None, None, None])
        diff_raw = st.get("lidar_minus_f405", [None, None, None])
        ref_raw = st.get("lidar_in_reference_mm_deg")
        stops.append(
            StopObservation(
                step=int(st["step"]),
                is_final=(int(st["step"]) == last_step),
                f405_mm_deg=(f405[0], f405[1], f405[2]),
                lidar_mm_deg=(
                    _opt_axis(lidar_raw[0], obs[0]),
                    _opt_axis(lidar_raw[1], obs[1]),
                    _opt_axis(lidar_raw[2], obs[2]),
                ),
                observable=obs,
                lidar_minus_f405=(
                    _opt_axis(diff_raw[0], obs[0]),
                    _opt_axis(diff_raw[1], obs[1]),
                    _opt_axis(diff_raw[2], obs[2]),
                ),
                lidar_in_ref_mm_deg=(
                    (
                        _opt_axis(ref_raw[0], obs[0]),
                        _opt_axis(ref_raw[1], obs[1]),
                        _opt_axis(ref_raw[2], obs[2]),
                    )
                    if ref_raw is not None
                    else None
                ),
            )
        )

    s_ref = score.get("start_in_reference_mm_deg")
    far = score.get("far_stop")
    far_diff_x = None
    far_scale = None
    if far is not None:
        far_diff_x = float(far["lidar_x_mm"]) - float(far["f405_x_mm"])
        far_scale = float(far["scale"])

    return RunData(
        name=run_dir.name,
        group=group,
        poses=run_poses,
        step_times=step_times,
        origin_f405=origin_f405,
        stops=tuple(stops),
        start_in_ref_mm_deg=tuple(float(v) for v in s_ref) if s_ref is not None else None,
        closure_xy_mm=float(score["closure_xy_mm"]) if score.get("closure_xy_mm") is not None else None,
        far_stop_diff_x_mm=far_diff_x,
        far_stop_scale=far_scale,
    )


def load_campaign_runs(root: Path = DEFAULT_LOG_ROOT) -> list[RunData]:
    """Load the 15 real runs under ``pose-fb-ab/r01..r10`` and ``routes/``."""
    runs: list[RunData] = []
    ab_dir = root / "pose-fb-ab"
    routes_dir = root / "routes"
    if ab_dir.is_dir():
        for r in sorted(ab_dir.glob("r*")):
            if r.is_dir() and (r / "u_frame_score.json").exists():
                runs.append(load_run(r, group="pose-fb-ab"))
    if routes_dir.is_dir():
        for r in sorted(routes_dir.glob("*")):
            if r.is_dir() and (r / "u_frame_score.json").exists():
                runs.append(load_run(r, group="routes"))
    return runs


def extract_path_features(
    run: RunData, until_mono_s: float | None = None
) -> PathFeatures:
    """Integrate body-frame and departure-frame path features up to ``until_mono_s``."""
    oyaw = run.origin_f405[2]
    c0, s0 = math.cos(math.radians(oyaw)), math.sin(math.radians(oyaw))
    poses = (
        [p for p in run.poses if p.mono_s <= until_mono_s]
        if until_mono_s is not None
        else list(run.poses)
    )
    total_x = total_y = dep_total_x = dep_total_y = 0.0
    pos_x = neg_x = pos_y = neg_y = 0.0
    total_spin = net_spin = diag_45 = diag_weight_m = max_v = 0.0
    bx_x = bx_y = by_x = by_y = sc_cos = sc_sin = dg_x = dg_y = 0.0

    for a, b in zip(poses, poses[1:]):
        dx_w = b.x_mm - a.x_mm
        dy_w = b.y_mm - a.y_mm
        dx_d = c0 * dx_w + s0 * dy_w
        dy_d = -s0 * dx_w + c0 * dy_w
        dyaw_rad = math.radians(b.yaw_deg - a.yaw_deg)

        mid_yaw_w = math.radians(0.5 * (a.yaw_deg + b.yaw_deg))
        cm, sm = math.cos(mid_yaw_w), math.sin(mid_yaw_w)
        dx_b = cm * dx_w + sm * dy_w
        dy_b = -sm * dx_w + cm * dy_w

        yaw_rel = math.radians(wrap_deg(0.5 * (a.yaw_deg + b.yaw_deg) - oyaw))
        cr, sr = math.cos(yaw_rel), math.sin(yaw_rel)

        total_x += abs(dx_b)
        total_y += abs(dy_b)
        dep_total_x += abs(dx_d)
        dep_total_y += abs(dy_d)
        if dx_b >= 0.0:
            pos_x += dx_b
        else:
            neg_x += -dx_b
        if dy_b >= 0.0:
            pos_y += dy_b
        else:
            neg_y += -dy_b

        total_spin += abs(dyaw_rad)
        net_spin += dyaw_rad

        ds = math.hypot(dx_b, dy_b)
        dt = max(1e-4, b.capture_s - a.capture_s)
        v = (ds / 1000.0) / dt
        if v > max_v:
            max_v = v

        w_diag_m = 0.0
        if ds > 1e-6:
            w_diag_m = (2.0 * abs(dx_b * dy_b) / ds) / 1000.0
            if ds > 0.05:
                ang = math.atan2(dy_b, dx_b)
                if abs(math.sin(2.0 * ang)) > 0.7:
                    diag_45 += ds

        bx_x += cr * dx_b
        bx_y += sr * dx_b
        by_x += -sr * dy_b
        by_y += cr * dy_b
        sc_cos += cr * abs(dyaw_rad)
        sc_sin += sr * abs(dyaw_rad)
        dg_x += cr * w_diag_m
        dg_y += sr * w_diag_m
        diag_weight_m += w_diag_m

    return PathFeatures(
        total_x_mm=total_x,
        total_y_mm=total_y,
        dep_total_x_mm=dep_total_x,
        dep_total_y_mm=dep_total_y,
        pos_x_mm=pos_x,
        neg_x_mm=neg_x,
        pos_y_mm=pos_y,
        neg_y_mm=neg_y,
        total_spin_rad=total_spin,
        net_spin_rad=net_spin,
        diag_45_mm=diag_45,
        diag_weight_m=diag_weight_m,
        max_speed_mps=max_v,
        bx_x=bx_x,
        bx_y=bx_y,
        by_x=by_x,
        by_y=by_y,
        sc_cos=sc_cos,
        sc_sin=sc_sin,
        dg_x=dg_x,
        dg_y=dg_y,
    )


def _stop_cutoff_mono_s(run: RunData, step: int, is_final: bool) -> float | None:
    if is_final or step not in run.step_times:
        return None
    ordered = sorted(run.step_times)
    pos = ordered.index(step)
    t_next = run.step_times[ordered[pos + 1]] if pos + 1 < len(ordered) else math.inf
    return min(t_next, run.step_times[step] + 1.6)


@dataclass(frozen=True)
class CalibrationParams:
    """Fitted odometry compensation parameters."""

    scale_x: float = 1.0
    scale_y: float = 1.0
    spin_cx_mm_per_rad: float = 0.0
    spin_cy_mm_per_rad: float = 0.0
    diag_cx_mm_per_m: float = 0.0
    diag_cy_mm_per_m: float = 0.0


@dataclass(frozen=True)
class EvaluationResult:
    """Error comparison before/after applying ``OdomDriftCompensator``."""

    raw_rms_x_mm: float
    raw_rms_y_mm: float
    raw_rms_2d_mm: float
    comp_rms_x_mm: float
    comp_rms_y_mm: float
    comp_rms_2d_mm: float
    per_run: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class LOOCVReport:
    """Leave-One-Out cross-validation report for overfitting verification."""

    params: CalibrationParams
    fit_eval: EvaluationResult
    loo_rms_x_mm: float
    loo_rms_y_mm: float
    loo_rms_2d_mm: float
    overfit_ratio_2d: float
    per_run_loo: tuple[dict[str, Any], ...]


def _design_rows_for_stop(
    feat: PathFeatures, stop: StopObservation
) -> tuple[list[tuple[list[float], float, str]], tuple[float | None, float | None]]:
    rows: list[tuple[list[float], float, str]] = []
    ex, ey, _ = stop.lidar_minus_f405
    if stop.observable[0] and ex is not None:
        rows.append(
            (
                [feat.bx_x, feat.by_x, feat.sc_cos, -feat.sc_sin, feat.dg_x, -feat.dg_y],
                ex,
                "x",
            )
        )
    if stop.observable[1] and ey is not None:
        rows.append(
            (
                [feat.bx_y, feat.by_y, feat.sc_sin, feat.sc_cos, feat.dg_y, feat.dg_x],
                ey,
                "y",
            )
        )
    return rows, (ex if stop.observable[0] else None, ey if stop.observable[1] else None)


class OdomDriftCompensator:
    """Offline compensator for F405 scale, spin-coupling, and diagonal-scrub drift."""

    def __init__(self, params: CalibrationParams | None = None) -> None:
        self.params = params or CalibrationParams()

    @staticmethod
    def _to_theta(params: CalibrationParams) -> tuple[float, ...]:
        return (
            params.scale_x - 1.0,
            params.scale_y - 1.0,
            params.spin_cx_mm_per_rad,
            params.spin_cy_mm_per_rad,
            params.diag_cx_mm_per_m,
            params.diag_cy_mm_per_m,
        )

    @staticmethod
    def _from_theta(theta: Sequence[float]) -> CalibrationParams:
        return CalibrationParams(
            scale_x=1.0 + float(theta[0]),
            scale_y=1.0 + float(theta[1]),
            spin_cx_mm_per_rad=float(theta[2]),
            spin_cy_mm_per_rad=float(theta[3]),
            diag_cx_mm_per_m=float(theta[4]),
            diag_cy_mm_per_m=float(theta[5]),
        )

    @classmethod
    def fit(
        cls,
        runs: Sequence[RunData],
        *,
        include_intermediate: bool = True,
        ridge: Sequence[float] | float = DEFAULT_REAL_RIDGE,
    ) -> "OdomDriftCompensator":
        """Fit drift parameters from observable LiDAR vs F405 stops."""
        ridges = [float(ridge)] * 6 if isinstance(ridge, (int, float)) else [float(v) for v in ridge]
        if len(ridges) != 6:
            raise ValueError("ridge must be scalar or 6-element sequence")

        A: list[list[float]] = []
        b: list[float] = []
        for run in runs:
            for st in run.stops:
                if st.step == 0:
                    continue
                if not include_intermediate and not st.is_final:
                    continue
                cutoff = _stop_cutoff_mono_s(run, st.step, st.is_final)
                feat = extract_path_features(run, until_mono_s=cutoff)
                rows, _ = _design_rows_for_stop(feat, st)
                for row, target, _ in rows:
                    A.append(row)
                    b.append(target)

        theta = _solve_ridge_lstsq(A, b, ridges)
        return cls(cls._from_theta(theta))

    def compensate_trajectory(
        self, run: RunData
    ) -> list[tuple[float, float, float, float]]:
        """Apply calibrated compensation to ``run.poses`` in the departure frame.

        Returns list of ``(capture_s, x_mm, y_mm, yaw_deg)``.
        """
        ox, oy, oyaw = run.origin_f405
        c0, s0 = math.cos(math.radians(oyaw)), math.sin(math.radians(oyaw))
        dsx = self.params.scale_x - 1.0
        dsy = self.params.scale_y - 1.0
        scx = self.params.spin_cx_mm_per_rad
        scy = self.params.spin_cy_mm_per_rad
        dcx = self.params.diag_cx_mm_per_m
        dcy = self.params.diag_cy_mm_per_m

        first = run.poses[0]
        dx0 = first.x_mm - ox
        dy0 = first.y_mm - oy
        x_d = c0 * dx0 + s0 * dy0
        y_d = -s0 * dx0 + c0 * dy0
        out = [(first.capture_s, x_d, y_d, wrap_deg(first.yaw_deg - oyaw))]

        for a, b in zip(run.poses, run.poses[1:]):
            dx_w = b.x_mm - a.x_mm
            dy_w = b.y_mm - a.y_mm
            dx_d = c0 * dx_w + s0 * dy_w
            dy_d = -s0 * dx_w + c0 * dy_w
            dyaw_rad = math.radians(b.yaw_deg - a.yaw_deg)

            mid_yaw_w = math.radians(0.5 * (a.yaw_deg + b.yaw_deg))
            cm, sm = math.cos(mid_yaw_w), math.sin(mid_yaw_w)
            dx_b = cm * dx_w + sm * dy_w
            dy_b = -sm * dx_w + cm * dy_w

            yaw_rel = math.radians(wrap_deg(0.5 * (a.yaw_deg + b.yaw_deg) - oyaw))
            cr, sr = math.cos(yaw_rel), math.sin(yaw_rel)

            ds = math.hypot(dx_b, dy_b)
            w_diag_m = (2.0 * abs(dx_b * dy_b) / ds) / 1000.0 if ds > 1e-6 else 0.0

            corr_bx = dsx * dx_b + scx * abs(dyaw_rad) + dcx * w_diag_m
            corr_by = dsy * dy_b + scy * abs(dyaw_rad) + dcy * w_diag_m

            x_d += dx_d + cr * corr_bx - sr * corr_by
            y_d += dy_d + sr * corr_bx + cr * corr_by
            out.append((b.capture_s, x_d, y_d, wrap_deg(b.yaw_deg - oyaw)))
        return out

    def predict_correction(self, feat: PathFeatures) -> tuple[float, float]:
        """Predict departure-frame correction ``(delta_x_mm, delta_y_mm)``."""
        p = self.params
        dsx = p.scale_x - 1.0
        dsy = p.scale_y - 1.0
        dx = (
            dsx * feat.bx_x
            + dsy * feat.by_x
            + p.spin_cx_mm_per_rad * feat.sc_cos
            - p.spin_cy_mm_per_rad * feat.sc_sin
            + p.diag_cx_mm_per_m * feat.dg_x
            - p.diag_cy_mm_per_m * feat.dg_y
        )
        dy = (
            dsx * feat.bx_y
            + dsy * feat.by_y
            + p.spin_cx_mm_per_rad * feat.sc_sin
            + p.spin_cy_mm_per_rad * feat.sc_cos
            + p.diag_cx_mm_per_m * feat.dg_y
            + p.diag_cy_mm_per_m * feat.dg_x
        )
        return dx, dy

    def evaluate(self, runs: Sequence[RunData]) -> EvaluationResult:
        """Evaluate raw vs compensated final-stop ``lidar_minus_f405`` RMS."""
        raw_x: list[float] = []
        raw_y: list[float] = []
        comp_x: list[float] = []
        comp_y: list[float] = []
        per_run: list[dict[str, Any]] = []

        for run in runs:
            fin = next((s for s in reversed(run.stops) if s.is_final), run.stops[-1])
            feat = extract_path_features(run)
            cx, cy = self.predict_correction(feat)
            ex, ey, _ = fin.lidar_minus_f405
            rx = ex if fin.observable[0] and ex is not None else 0.0
            ry = ey if fin.observable[1] and ey is not None else 0.0
            res_x = rx - cx
            res_y = ry - cy
            raw_x.append(rx)
            raw_y.append(ry)
            comp_x.append(res_x)
            comp_y.append(res_y)
            per_run.append(
                {
                    "run": run.name,
                    "raw_err_x_mm": round(rx, 3),
                    "raw_err_y_mm": round(ry, 3),
                    "corr_x_mm": round(cx, 3),
                    "corr_y_mm": round(cy, 3),
                    "comp_err_x_mm": round(res_x, 3),
                    "comp_err_y_mm": round(res_y, 3),
                }
            )

        raw_rx = _rms(raw_x)
        raw_ry = _rms(raw_y)
        comp_rx = _rms(comp_x)
        comp_ry = _rms(comp_y)
        return EvaluationResult(
            raw_rms_x_mm=raw_rx,
            raw_rms_y_mm=raw_ry,
            raw_rms_2d_mm=math.hypot(raw_rx, raw_ry),
            comp_rms_x_mm=comp_rx,
            comp_rms_y_mm=comp_ry,
            comp_rms_2d_mm=math.hypot(comp_rx, comp_ry),
            per_run=tuple(per_run),
        )

    @classmethod
    def leave_one_out_cv(
        cls,
        runs: Sequence[RunData],
        *,
        include_intermediate: bool = True,
        ridge: Sequence[float] | float = DEFAULT_REAL_RIDGE,
    ) -> LOOCVReport:
        """Fit full model and run Leave-One-Out CV across ``runs``."""
        full_model = cls.fit(runs, include_intermediate=include_intermediate, ridge=ridge)
        fit_eval = full_model.evaluate(runs)
        loo_x: list[float] = []
        loo_y: list[float] = []
        per_run_loo: list[dict[str, Any]] = []

        for i, test_run in enumerate(runs):
            train_runs = [runs[j] for j in range(len(runs)) if j != i]
            fold = cls.fit(train_runs, include_intermediate=include_intermediate, ridge=ridge)
            fin = next((s for s in reversed(test_run.stops) if s.is_final), test_run.stops[-1])
            feat = extract_path_features(test_run)
            cx, cy = fold.predict_correction(feat)
            ex, ey, _ = fin.lidar_minus_f405
            rx = ex if fin.observable[0] and ex is not None else 0.0
            ry = ey if fin.observable[1] and ey is not None else 0.0
            res_x = rx - cx
            res_y = ry - cy
            loo_x.append(res_x)
            loo_y.append(res_y)
            per_run_loo.append(
                {
                    "run": test_run.name,
                    "raw_err_x_mm": round(rx, 3),
                    "raw_err_y_mm": round(ry, 3),
                    "loo_err_x_mm": round(res_x, 3),
                    "loo_err_y_mm": round(res_y, 3),
                }
            )

        loo_rx = _rms(loo_x)
        loo_ry = _rms(loo_y)
        loo_r2d = math.hypot(loo_rx, loo_ry)
        overfit_ratio = loo_r2d / max(fit_eval.comp_rms_2d_mm, 1e-9)
        return LOOCVReport(
            params=full_model.params,
            fit_eval=fit_eval,
            loo_rms_x_mm=loo_rx,
            loo_rms_y_mm=loo_ry,
            loo_rms_2d_mm=loo_r2d,
            overfit_ratio_2d=overfit_ratio,
            per_run_loo=tuple(per_run_loo),
        )


def diagnose_runs(
    runs: Sequence[RunData],
    *,
    ridge: Sequence[float] | float = DEFAULT_REAL_RIDGE,
) -> dict[str, Any]:
    """Aggregate path features across runs and diagnose spin/zigzag/high-speed errors."""
    rows: list[dict[str, Any]] = []
    for run in runs:
        feat = extract_path_features(run)
        fin = next((s for s in reversed(run.stops) if s.is_final), run.stops[-1])
        ex, ey, eyaw = fin.lidar_minus_f405
        rows.append(
            {
                "run": run.name,
                "group": run.group,
                "total_x_mm": round(feat.total_x_mm, 1),
                "total_y_mm": round(feat.total_y_mm, 1),
                "pos_x_mm": round(feat.pos_x_mm, 1),
                "neg_x_mm": round(feat.neg_x_mm, 1),
                "pos_y_mm": round(feat.pos_y_mm, 1),
                "neg_y_mm": round(feat.neg_y_mm, 1),
                "total_spin_rad": round(feat.total_spin_rad, 3),
                "total_spin_deg": round(math.degrees(feat.total_spin_rad), 1),
                "net_spin_deg": round(math.degrees(feat.net_spin_rad), 2),
                "diag_45_mm": round(feat.diag_45_mm, 1),
                "diag_weight_m": round(feat.diag_weight_m, 3),
                "max_speed_mps": round(feat.max_speed_mps, 2),
                "err_x_mm": ex,
                "err_y_mm": ey,
                "err_yaw_deg": eyaw,
                "far_diff_x_mm": run.far_stop_diff_x_mm,
                "far_scale": run.far_stop_scale,
                "sc_cos_rad": round(feat.sc_cos, 3),
            }
        )

    ex_vals = [float(r["err_x_mm"] or 0.0) for r in rows]
    ey_vals = [float(r["err_y_mm"] or 0.0) for r in rows]
    corr_x = {
        "total_spin_rad": round(_pearson_r([r["total_spin_rad"] for r in rows], ex_vals), 4),
        "sc_cos_rad": round(_pearson_r([r["sc_cos_rad"] for r in rows], ex_vals), 4),
        "pos_minus_neg_x_mm": round(
            _pearson_r([r["pos_x_mm"] - r["neg_x_mm"] for r in rows], ex_vals), 4
        ),
        "max_speed_mps": round(_pearson_r([r["max_speed_mps"] for r in rows], ex_vals), 4),
    }
    corr_y = {
        "diag_45_mm": round(_pearson_r([r["diag_45_mm"] for r in rows], ey_vals), 4),
        "diag_weight_m": round(_pearson_r([r["diag_weight_m"] for r in rows], ey_vals), 4),
        "max_speed_mps": round(_pearson_r([r["max_speed_mps"] for r in rows], ey_vals), 4),
        "total_y_mm": round(_pearson_r([r["total_y_mm"] for r in rows], ey_vals), 4),
    }

    ols_report = OdomDriftCompensator.leave_one_out_cv(runs, ridge=1e-9)
    ridge_report = OdomDriftCompensator.leave_one_out_cv(runs, ridge=ridge)

    spin_row = next((r for r in rows if "spin_translate" in r["run"]), None)
    zigzag_row = next((r for r in rows if "zigzag" in r["run"]), None)
    r10_row = next((r for r in rows if "r10" in r["run"]), None)
    far_scales = [r["far_scale"] for r in rows if r["far_scale"] is not None]

    findings: list[str] = []
    if spin_row is not None:
        findings.append(
            f"spin_translate (X={spin_row['err_x_mm']:.2f} mm, Y={spin_row['err_y_mm']:.2f} mm): "
            f"total_spin={spin_row['total_spin_deg']:.1f} deg ({spin_row['total_spin_rad']:.2f} rad), "
            f"body-frame int cos(psi)|dpsi|={spin_row['sc_cos_rad']:.2f} rad -> "
            f"spin_cx={ridge_report.params.spin_cx_mm_per_rad:+.2f} mm/rad explains non-cancelling "
            f"scrub/slip during L90-R180-L90 even though net_spin={spin_row['net_spin_deg']:.2f} deg."
        )
    if zigzag_row is not None:
        findings.append(
            f"zigzag (X={zigzag_row['err_x_mm']:.2f} mm, Y={zigzag_row['err_y_mm']:.2f} mm): "
            f"diag_45={zigzag_row['diag_45_mm']:.0f} mm (vs <50 mm in other runs) -> "
            f"diag_cy={ridge_report.params.diag_cy_mm_per_m:+.2f} mm/m captures lateral omni-roller "
            f"cross-scrub on +-45 deg legs (pure Y loop3 had only -3.57 mm despite 1936 mm Y travel)."
        )
    if r10_row is not None:
        findings.append(
            f"r10-on-300rpm (X={r10_row['err_x_mm']:.2f} mm): peak speed {r10_row['max_speed_mps']:.2f} m/s "
            "braking slip/coast residual outside the low-speed affine/spin model."
        )
    if far_scales:
        findings.append(
            f"far_stop scale mean across {len(far_scales)} runs: "
            f"{sum(far_scales) / len(far_scales):.5f} (fitted scale_x={ridge_report.params.scale_x:.5f})."
        )

    return {
        "n_runs": len(runs),
        "runs": rows,
        "correlations_err_x": corr_x,
        "correlations_err_y": corr_y,
        "ols_cv": {
            "params": asdict(ols_report.params),
            "raw_rms_2d_mm": round(ols_report.fit_eval.raw_rms_2d_mm, 3),
            "fit_rms_2d_mm": round(ols_report.fit_eval.comp_rms_2d_mm, 3),
            "loo_rms_2d_mm": round(ols_report.loo_rms_2d_mm, 3),
            "overfit_ratio_2d": round(ols_report.overfit_ratio_2d, 2),
        },
        "ridge_cv": {
            "params": asdict(ridge_report.params),
            "raw_rms_x_mm": round(ridge_report.fit_eval.raw_rms_x_mm, 3),
            "raw_rms_y_mm": round(ridge_report.fit_eval.raw_rms_y_mm, 3),
            "raw_rms_2d_mm": round(ridge_report.fit_eval.raw_rms_2d_mm, 3),
            "fit_rms_x_mm": round(ridge_report.fit_eval.comp_rms_x_mm, 3),
            "fit_rms_y_mm": round(ridge_report.fit_eval.comp_rms_y_mm, 3),
            "fit_rms_2d_mm": round(ridge_report.fit_eval.comp_rms_2d_mm, 3),
            "loo_rms_x_mm": round(ridge_report.loo_rms_x_mm, 3),
            "loo_rms_y_mm": round(ridge_report.loo_rms_y_mm, 3),
            "loo_rms_2d_mm": round(ridge_report.loo_rms_2d_mm, 3),
            "overfit_ratio_2d": round(ridge_report.overfit_ratio_2d, 2),
        },
        "findings": findings,
    }


def _pose_tuple(pose: Any) -> tuple[float, float, float]:
    if isinstance(pose, (tuple, list)):
        return float(pose[0]), float(pose[1]), float(pose[2])
    return float(pose.x_mm), float(pose.y_mm), float(pose.yaw_deg)


class PoseAnchor:
    """SE(2) anchor translating raw F405 odometry into a LiDAR-anchored reference frame.

    Designed as a lightweight drop-in filter before ``PoseFeedback`` or
    ``TrajectoryFollower`` (``canable_rc.py`` / ``trajectory_follower.py``):
      * ``apply(odom_pose, dt_s=...)`` returns a pose object with the same
        ``x_mm, y_mm, yaw_deg, validity`` interface.
      * ``observe(odom_pose, lidar_pose, observable=(True, True, True))``
        updates the anchor at static stops via exact SE(2) composition
        ``T_anchor = T_target o inv(T_odom)``.
      * Unobservable axes (``observable[i] is False`` or ``None``/``NaN``) keep
        their current anchored estimate (e.g. Y stays untouched during 1-face
        back-wall matching).
      * Supports immediate snapping (``smooth_tau_s=0.0, blend_alpha=1.0``) or
        smooth exponential / alpha blending toward the updated anchor.
    """

    def __init__(
        self,
        *,
        smooth_tau_s: float = 0.0,
        blend_alpha: float = 1.0,
        max_jump_mm: float | None = None,
        max_jump_deg: float | None = None,
    ) -> None:
        if smooth_tau_s < 0.0:
            raise ValueError("smooth_tau_s must be >= 0")
        if not 0.0 < blend_alpha <= 1.0:
            raise ValueError("blend_alpha must be in (0, 1]")
        self.smooth_tau_s = float(smooth_tau_s)
        self.blend_alpha = float(blend_alpha)
        self.max_jump_mm = max_jump_mm
        self.max_jump_deg = max_jump_deg

        self.anchor: tuple[float, float, float] = (0.0, 0.0, 0.0)
        self.target_anchor: tuple[float, float, float] = (0.0, 0.0, 0.0)
        self.anchored: bool = False
        self.last_generation: tuple[Any, ...] | None = None
        self.updates: int = 0

    def reset(self) -> None:
        self.anchor = (0.0, 0.0, 0.0)
        self.target_anchor = (0.0, 0.0, 0.0)
        self.anchored = False
        self.last_generation = None
        self.updates = 0

    def _current_anchored(
        self, odom_pose: Any, *, use_target: bool = False
    ) -> tuple[float, float, float]:
        base = self.target_anchor if use_target else self.anchor
        return compose_pose(base, _pose_tuple(odom_pose))

    def observe(
        self,
        odom_pose: Any,
        lidar_pose: Sequence[float | None] | Any,
        observable: Sequence[bool] = (True, True, True),
        *,
        immediate: bool | None = None,
    ) -> bool:
        """Update the anchor from a static LiDAR match `(x_mm, y_mm, yaw_deg)`."""
        if odom_pose is None:
            return False
        validity = getattr(odom_pose, "validity", XY_VALID | YAW_VALID)
        if validity & XY_VALID != XY_VALID:
            return False

        if isinstance(lidar_pose, (tuple, list)):
            lx_raw, ly_raw, lyaw_raw = lidar_pose[0], lidar_pose[1], lidar_pose[2]
        else:
            lx_raw = getattr(lidar_pose, "x_mm", None)
            ly_raw = getattr(lidar_pose, "y_mm", None)
            lyaw_raw = getattr(lidar_pose, "yaw_deg", None)

        obs_x = bool(observable[0]) and lx_raw is not None and math.isfinite(float(lx_raw))
        obs_y = bool(observable[1]) and ly_raw is not None and math.isfinite(float(ly_raw))
        obs_yaw = bool(observable[2]) and lyaw_raw is not None and math.isfinite(float(lyaw_raw))
        if not (obs_x or obs_y or obs_yaw):
            return False

        curr_x, curr_y, curr_yaw = self._current_anchored(odom_pose, use_target=True)
        target_x = float(lx_raw) if obs_x else curr_x
        target_y = float(ly_raw) if obs_y else curr_y
        target_yaw = unwrap_near_deg(float(lyaw_raw), curr_yaw) if obs_yaw else curr_yaw

        if self.anchored and self.max_jump_mm is not None:
            jump_xy = math.hypot(target_x - curr_x, target_y - curr_y)
            if jump_xy > self.max_jump_mm:
                return False
        if self.anchored and self.max_jump_deg is not None:
            if abs(wrap_deg(target_yaw - curr_yaw)) > self.max_jump_deg:
                return False

        odom_t = _pose_tuple(odom_pose)
        new_target = compose_pose((target_x, target_y, target_yaw), inverse_pose(odom_t))
        self.target_anchor = new_target

        snap = immediate if immediate is not None else (self.smooth_tau_s <= 0.0 and self.blend_alpha >= 1.0)
        if snap or not self.anchored:
            self.anchor = new_target

        self.anchored = True
        self.last_generation = getattr(odom_pose, "generation", None)
        self.updates += 1
        return True

    def step(self, dt_s: float | None = None) -> tuple[float, float, float]:
        """Advance smooth blending from ``anchor`` toward ``target_anchor``."""
        if self.anchor == self.target_anchor:
            return self.anchor
        if self.smooth_tau_s > 0.0 and dt_s is not None and dt_s > 0.0:
            alpha = 1.0 - math.exp(-dt_s / self.smooth_tau_s)
        elif self.smooth_tau_s <= 0.0:
            alpha = self.blend_alpha
        else:
            alpha = 0.0
        alpha = max(0.0, min(1.0, alpha))
        if alpha <= 0.0:
            return self.anchor
        ax, ay, ayaw = self.anchor
        tx, ty, tyaw = self.target_anchor
        dyaw = wrap_deg(tyaw - ayaw)
        self.anchor = (
            ax + alpha * (tx - ax),
            ay + alpha * (ty - ay),
            ayaw + alpha * dyaw,
        )
        return self.anchor

    def apply(self, odom_pose: Any, dt_s: float | None = None) -> Any:
        """Transform ``odom_pose`` into the anchored frame, preserving attributes."""
        if odom_pose is None:
            return None
        if dt_s is not None or self.smooth_tau_s <= 0.0:
            self.step(dt_s)
        x_mm, y_mm, yaw_deg = compose_pose(self.anchor, _pose_tuple(odom_pose))
        if isinstance(odom_pose, (tuple, list)):
            return (x_mm, y_mm, yaw_deg)
        return SimpleNamespace(
            x_mm=x_mm,
            y_mm=y_mm,
            yaw_deg=yaw_deg,
            validity=getattr(odom_pose, "validity", XY_VALID | YAW_VALID),
            yaw_rate_degps=getattr(odom_pose, "yaw_rate_degps", 0.0),
            vx_mps=getattr(odom_pose, "vx_mps", 0.0),
            vy_mps=getattr(odom_pose, "vy_mps", 0.0),
            generation=getattr(odom_pose, "generation", None),
            received_s=getattr(odom_pose, "received_s", 0.0),
            flags=getattr(odom_pose, "flags", 0),
        )


def simulate_pose_anchor_session(
    runs: Sequence[RunData],
    compensator: OdomDriftCompensator | None = None,
) -> dict[str, Any]:
    """Compare cumulative error on ``r01..r10`` with vs without departure ``PoseAnchor`` resets."""
    ab_runs = [r for r in runs if r.group == "pose-fb-ab"] or list(runs)
    anchor = PoseAnchor()

    no_anchor_start: list[float] = []
    no_anchor_end: list[float] = []
    with_anchor_end: list[float] = []
    with_anchor_comp_end: list[float] = []
    cum_seg_err: list[float] = []
    seg_drift = [0.0, 0.0]
    per_run: list[dict[str, Any]] = []

    for idx, run in enumerate(ab_runs):
        s_ref = run.start_in_ref_mm_deg or (0.0, 0.0, 0.0)
        fin = next((s for s in reversed(run.stops) if s.is_final), run.stops[-1])
        end_ref = fin.lidar_in_ref_mm_deg or fin.lidar_mm_deg
        end_ref_x = float(end_ref[0] or 0.0)
        end_ref_y = float(end_ref[1] or 0.0)

        # Departure static F405 pose (per-run origin) and end pose in own departure frame
        dep_f405 = SimpleNamespace(x_mm=run.origin_f405[0], y_mm=run.origin_f405[1], yaw_deg=run.origin_f405[2])
        anchor.observe(dep_f405, s_ref, observable=(True, True, True), immediate=True)

        # Reconstruct world-frame F405 pose at final stop: compose(origin_f405, own_f405)
        own_end = fin.f405_mm_deg
        raw_end = compose_pose(run.origin_f405, own_end)
        anchored_end = anchor.apply(SimpleNamespace(x_mm=raw_end[0], y_mm=raw_end[1], yaw_deg=raw_end[2]))
        err_anchor = math.hypot(end_ref_x - anchored_end.x_mm, end_ref_y - anchored_end.y_mm)

        # Also check PoseAnchor + OdomDriftCompensator combined
        err_anchor_comp = err_anchor
        if compensator is not None:
            comp_traj = compensator.compensate_trajectory(run)
            comp_end_own = (comp_traj[-1][1], comp_traj[-1][2], comp_traj[-1][3])
            # Evaluate at the same final stop time as u_frame_score (using own_end + delta)
            feat = extract_path_features(run)
            dx_c, dy_c = compensator.predict_correction(feat)
            comp_end = compose_pose(s_ref, (own_end[0] + dx_c, own_end[1] + dy_c, own_end[2]))
            err_anchor_comp = math.hypot(end_ref_x - comp_end[0], end_ref_y - comp_end[1])

        start_err = math.hypot(s_ref[0], s_ref[1])
        end_no_anchor = math.hypot(end_ref_x, end_ref_y)

        # Continuous multi-run segment drift if F405 weren't re-zeroed (reset at physical gaps r06, r09)
        if idx > 0 and ("r06" in run.name or "r09" in run.name):
            seg_drift = [0.0, 0.0]
        ex, ey, _ = fin.lidar_minus_f405
        seg_drift[0] += float(ex or 0.0)
        seg_drift[1] += float(ey or 0.0)
        seg_err = math.hypot(seg_drift[0], seg_drift[1])

        no_anchor_start.append(start_err)
        no_anchor_end.append(end_no_anchor)
        with_anchor_end.append(err_anchor)
        with_anchor_comp_end.append(err_anchor_comp)
        cum_seg_err.append(seg_err)
        per_run.append(
            {
                "run": run.name,
                "no_anchor_start_err_mm": round(start_err, 2),
                "no_anchor_return_err_mm": round(end_no_anchor, 2),
                "continuous_seg_err_mm": round(seg_err, 2),
                "with_anchor_start_err_mm": 0.0,
                "with_anchor_return_err_mm": round(err_anchor, 2),
                "with_anchor_comp_err_mm": round(err_anchor_comp, 2),
            }
        )

    return {
        "n_runs": len(ab_runs),
        "no_anchor_start_rms_mm": round(_rms(no_anchor_start), 2),
        "no_anchor_start_max_mm": round(max(no_anchor_start), 2),
        "no_anchor_return_rms_mm": round(_rms(no_anchor_end), 2),
        "no_anchor_return_max_mm": round(max(no_anchor_end), 2),
        "continuous_seg_rms_mm": round(_rms(cum_seg_err), 2),
        "continuous_seg_max_mm": round(max(cum_seg_err), 2),
        "with_anchor_start_rms_mm": 0.0,
        "with_anchor_return_rms_mm": round(_rms(with_anchor_end), 2),
        "with_anchor_return_max_mm": round(max(with_anchor_end), 2),
        "with_anchor_comp_rms_mm": round(_rms(with_anchor_comp_end), 2),
        "with_anchor_comp_max_mm": round(max(with_anchor_comp_end), 2),
        "per_run": per_run,
    }


def generate_synthetic_runs(
    true_params: CalibrationParams | None = None,
    *,
    noise_std_mm: float = 0.0,
) -> list[RunData]:
    """Generate synthetic U-frame runs with known drift parameters (for offline/CI use)."""
    p = true_params or CalibrationParams(
        scale_x=1.005,
        scale_y=0.994,
        spin_cx_mm_per_rad=-4.5,
        spin_cy_mm_per_rad=2.2,
        diag_cx_mm_per_m=-1.5,
        diag_cy_mm_per_m=-9.0,
    )
    comp = OdomDriftCompensator(p)

    def build_run(
        name: str,
        group: str,
        segments: Sequence[tuple[float, float, float, int]],
        start_in_ref: tuple[float, float, float] | None = None,
        far_step_idx: int | None = None,
        far_obs: tuple[bool, bool, bool] = (True, False, True),
    ) -> RunData:
        poses: list[PoseRecord] = []
        t = 0.0
        x = y = yaw = 0.0
        step_times: dict[int, float] = {0: 0.0}
        poses.append(PoseRecord(t, t, x, y, yaw))
        t += 1.0
        poses.append(PoseRecord(t, t, x, y, yaw))
        step_idx = 1
        far_pose: tuple[int, tuple[float, float, float]] | None = None
        for dx_b, dy_b, dyaw_deg, n_steps in segments:
            step_times[step_idx] = t
            for _ in range(n_steps):
                t += 0.02
                mid_rad = math.radians(yaw + 0.5 * (dyaw_deg / n_steps))
                c, s = math.cos(mid_rad), math.sin(mid_rad)
                step_dx_b = dx_b / n_steps
                step_dy_b = dy_b / n_steps
                x += c * step_dx_b - s * step_dy_b
                y += s * step_dx_b + c * step_dy_b
                yaw += dyaw_deg / n_steps
                poses.append(PoseRecord(t, t, x, y, yaw))
            if far_step_idx == step_idx:
                far_pose = (step_idx, (x, y, yaw))
            step_idx += 1
        step_times[step_idx] = t

        dummy = RunData(
            name=name,
            group=group,
            poses=tuple(poses),
            step_times=step_times,
            origin_f405=(0.0, 0.0, 0.0),
            stops=(),
        )
        stops: list[StopObservation] = [
            StopObservation(0, False, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (True, True, True), (0.0, 0.0, 0.0))
        ]
        if far_pose is not None:
            fidx, fp = far_pose
            f_feat = extract_path_features(dummy, until_mono_s=step_times[fidx + 1] - 1e-6)
            fcx, fcy = comp.predict_correction(f_feat)
            stops.append(
                StopObservation(
                    fidx,
                    False,
                    fp,
                    (fp[0] + fcx if far_obs[0] else None, fp[1] + fcy if far_obs[1] else None, fp[2] if far_obs[2] else None),
                    far_obs,
                    (fcx if far_obs[0] else None, fcy if far_obs[1] else None, 0.0 if far_obs[2] else None),
                )
            )
        fin_feat = extract_path_features(dummy)
        cx, cy = comp.predict_correction(fin_feat)
        if noise_std_mm > 0.0:
            # Deterministic pseudo-noise from name hash to stay reproducible
            h = sum(ord(ch) for ch in name)
            cx += ((h % 7) - 3) * 0.2 * noise_std_mm
            cy += (((h // 7) % 7) - 3) * 0.2 * noise_std_mm
        lidar_fin = (x + cx, y + cy, yaw)
        lidar_ref = compose_pose(start_in_ref, lidar_fin) if start_in_ref is not None else None
        stops.append(
            StopObservation(
                step_idx,
                True,
                (x, y, yaw),
                lidar_fin,
                (True, True, True),
                (cx, cy, 0.0),
                lidar_in_ref_mm_deg=lidar_ref,
            )
        )
        return RunData(
            name=name,
            group=group,
            poses=tuple(poses),
            step_times=step_times,
            origin_f405=(0.0, 0.0, 0.0),
            stops=tuple(stops),
            start_in_ref_mm_deg=start_in_ref,
            closure_xy_mm=math.hypot(lidar_fin[0], lidar_fin[1]),
        )

    runs = [
        build_run(
            "r01-shadow",
            "pose-fb-ab",
            [(-1500.0, 0.0, 0.0, 50), (0.0, 300.0, 0.0, 20), (0.0, -300.0, 0.0, 20), (1500.0, 0.0, 0.0, 50)],
            start_in_ref=(0.0, 0.0, 0.0),
            far_step_idx=1,
        ),
        build_run(
            "r02-on",
            "pose-fb-ab",
            [(-1500.0, 0.0, 0.0, 50), (0.0, 600.0, 0.0, 25), (0.0, -600.0, 0.0, 25), (1500.0, 0.0, 0.0, 50)],
            start_in_ref=(-10.0, 25.0, 1.0),
            far_step_idx=2,
        ),
        build_run(
            "box-on-150rpm",
            "routes",
            [(-1500.0, 0.0, 0.0, 40), (0.0, 500.0, 0.0, 20), (500.0, 0.0, 0.0, 20), (0.0, -500.0, 0.0, 20), (-500.0, 0.0, 0.0, 20), (1500.0, 0.0, 0.0, 40)],
        ),
        build_run(
            "spin_translate-on-150rpm",
            "routes",
            [(-1500.0, 0.0, 0.0, 40), (0.0, 0.0, 90.0, 30), (400.0, 0.0, 0.0, 20), (0.0, 0.0, -180.0, 60), (400.0, 0.0, 0.0, 20), (0.0, 0.0, 90.0, 30), (1500.0, 0.0, 0.0, 40)],
        ),
        build_run(
            "zigzag-on-150rpm",
            "routes",
            [(-1000.0, 0.0, 0.0, 30), (-282.8, 282.8, 0.0, 20), (-282.8, -282.8, 0.0, 20), (282.8, -282.8, 0.0, 20), (282.8, 282.8, 0.0, 20), (1000.0, 0.0, 0.0, 30)],
        ),
        build_run(
            "loop3-on-150rpm",
            "routes",
            [(-1500.0, 0.0, 0.0, 40), (0.0, 900.0, 0.0, 30), (0.0, -900.0, 0.0, 30), (1500.0, 0.0, 0.0, 40)],
            far_step_idx=2,
            far_obs=(True, True, True),
        ),
    ]
    return runs


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="F405 odometry error diagnosis & PoseAnchor verification")
    parser.add_argument("--root", type=Path, default=DEFAULT_LOG_ROOT, help="u-frame log root directory")
    parser.add_argument("--synthetic", action="store_true", help="force synthetic dataset instead of reading logs")
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    args = parser.parse_args(argv)

    runs: list[RunData] = []
    source = "real"
    if not args.synthetic and args.root.is_dir():
        runs = load_campaign_runs(args.root)
    if not runs:
        source = "synthetic"
        runs = generate_synthetic_runs()

    diag = diagnose_runs(runs)
    ridge_comp = OdomDriftCompensator.fit(runs, ridge=DEFAULT_REAL_RIDGE)
    anchor_sim = simulate_pose_anchor_session(runs, compensator=ridge_comp)
    report = {"source": source, "diagnosis": diag, "pose_anchor_session": anchor_sim}

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print(f"=== F405 Odometry Calibration & Diagnosis ({source}, {len(runs)} runs) ===")
    for r in diag["runs"]:
        print(
            f"  {r['run']:26s} | X={r['total_x_mm']:6.0f} Y={r['total_y_mm']:5.0f} "
            f"spin={r['total_spin_deg']:5.1f}deg diag45={r['diag_45_mm']:5.0f} vmax={r['max_speed_mps']:.2f} | "
            f"err=({r['err_x_mm']:+6.2f}, {r['err_y_mm']:+6.2f})"
        )
    print("\n--- Findings ---")
    for line in diag["findings"]:
        print("  *", line)

    rc = diag["ridge_cv"]
    oc = diag["ols_cv"]
    p = rc["params"]
    print("\n--- OdomDriftCompensator ---")
    print(
        f"  Params (Ridge): scale=({p['scale_x']:.5f}, {p['scale_y']:.5f}), "
        f"spin=({p['spin_cx_mm_per_rad']:+.2f}, {p['spin_cy_mm_per_rad']:+.2f}) mm/rad, "
        f"diag=({p['diag_cx_mm_per_m']:+.2f}, {p['diag_cy_mm_per_m']:+.2f}) mm/m"
    )
    print(
        f"  RMS 2D (Ridge): Raw={rc['raw_rms_2d_mm']:.2f} mm -> Fit={rc['fit_rms_2d_mm']:.2f} mm "
        f"(X {rc['raw_rms_x_mm']:.2f}->{rc['fit_rms_x_mm']:.2f}, Y {rc['raw_rms_y_mm']:.2f}->{rc['fit_rms_y_mm']:.2f}), "
        f"LOO-CV={rc['loo_rms_2d_mm']:.2f} mm (overfit ratio={rc['overfit_ratio_2d']:.2f})"
    )
    print(
        f"  RMS 2D (OLS check): Fit={oc['fit_rms_2d_mm']:.2f} mm, "
        f"LOO-CV={oc['loo_rms_2d_mm']:.2f} mm (overfit ratio={oc['overfit_ratio_2d']:.2f})"
    )

    print("\n--- PoseAnchor Session Simulation ---")
    print(
        f"  Departure err vs ref: No Anchor RMS={anchor_sim['no_anchor_start_rms_mm']:.2f} mm "
        f"(max={anchor_sim['no_anchor_start_max_mm']:.2f}) -> With Anchor=0.00 mm"
    )
    print(
        f"  Return err vs ref:    No Anchor RMS={anchor_sim['no_anchor_return_rms_mm']:.2f} mm "
        f"(max={anchor_sim['no_anchor_return_max_mm']:.2f}) -> With Anchor RMS={anchor_sim['with_anchor_return_rms_mm']:.2f} mm "
        f"(max={anchor_sim['with_anchor_return_max_mm']:.2f}) -> +Comp RMS={anchor_sim['with_anchor_comp_rms_mm']:.2f} mm"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
