#!/usr/bin/env python3
"""System identification of drive velocity lag, transport delay, and coasting from manual.jsonl logs.

Uses commanded velocity (`float_step` + `pose_fb.cmd_rpm`) and F405 body velocity
(`odom_rec` 0x304 `vx_mps`, `vy_mps`, `x_mm`, `y_mm`) to identify:
  - Transport delay T_d [s], first-order time constant tau_v [s], and DC gain k_v
  - Post-stop coasting distance vs stopping velocity
  - Per-speed-band tracking delay and residual summary
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import statistics
import sys
from typing import Any, Sequence
import logio

WHEEL_RADIUS_M = 0.0325
V_PER_RPM = 2.0 * math.pi * WHEEL_RADIUS_M / 60.0
XY_VALID = 0x03

DEFAULT_LOG_ROOT = Path(
    '/home/posaka/Desktop/Differential-Swerve-Drive/.local/sim-real-lab/u-frame-20261207/pose-fb-ab'
)
DEFAULT_RUN_NAMES = (
    'r03-on',
    'r04-on-75rpm',
    'r05-on-100rpm',
    'r06-on-150rpm',
    'r07-on-150rpm-hold',
    'r08-on-200rpm',
    'r09-on-250rpm',
    'r10-on-300rpm',
)
DEFAULT_SPEED_BANDS = (
    ('0-60 rpm', 0.0, 60.0),
    ('60-120 rpm', 60.0, 120.0),
    ('120-180 rpm', 120.0, 180.0),
    ('180-240 rpm', 180.0, 240.0),
    ('240-320 rpm', 240.0, 320.0),
)


@dataclass(frozen=True)
class DriveStepInfo:
    index: int
    t_start: float
    t_end: float
    t_next: float
    rpm: float
    deg: float
    ramp_rpm_s: float | None


@dataclass(frozen=True)
class RunTrace:
    name: str
    cmd_t: tuple[float, ...]
    cmd_vx: tuple[float, ...]
    cmd_vy: tuple[float, ...]
    odom_t: tuple[float, ...]
    odom_x_m: tuple[float, ...]
    odom_y_m: tuple[float, ...]
    odom_vx: tuple[float, ...]
    odom_vy: tuple[float, ...]
    drive_steps: tuple[DriveStepInfo, ...]
    active_windows: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class PlantFitResult:
    td_s: float
    tau_v_s: float
    kv: float
    rmse_mps: float
    rmse_unity_mps: float
    td_unity_s: float
    tau_v_unity_s: float
    effective_lag_s: float
    samples: int


@dataclass(frozen=True)
class CoastSample:
    run_name: str
    step_index: int
    peak_cmd_rpm: float
    v_stop_mps: float
    real_coast_mm: float
    sim_coast_mm: float


@dataclass(frozen=True)
class CoastSummary:
    samples: tuple[CoastSample, ...]
    slope_s: float
    intercept_mm: float
    r2: float
    sim_slope_s: float
    sim_rmse_mm: float
    mean_real_300rpm_mm: float | None
    mean_sim_300rpm_mm: float | None


@dataclass(frozen=True)
class BandSummary:
    band_label: str
    rpm_min: float
    rpm_max: float
    run_names: tuple[str, ...]
    steps_count: int
    samples: int
    mean_gain_ratio: float | None
    td_s: float
    tau_v_s: float
    kv: float
    rmse_mps: float
    rmse_unity_mps: float
    mean_real_coast_mm: float | None
    mean_sim_coast_mm: float | None


def _resolve_log_path(path_like: str | Path) -> Path:
    p = Path(path_like)
    if p.is_dir():
        candidate = logio.resolve(p / 'manual.jsonl')
        if candidate.is_file():
            return candidate
    return p


def _step_trapezoid_rpm(step: dict[str, Any], elapsed_s: float) -> float:
    rpm = float(step.get('rpm', 0.0))
    ramp = step.get('ramp_rpm_s')
    if not ramp:
        return rpm
    dur = float(step.get('seconds', 0.0))
    mag = min(abs(rpm), float(ramp) * max(0.0, elapsed_s), float(ramp) * max(0.0, dur - elapsed_s))
    return math.copysign(mag, rpm)


def _interp_series(ts: Sequence[float], vs: Sequence[float], t: float, default: float = 0.0) -> float:
    if not ts:
        return default
    if t <= ts[0]:
        return vs[0]
    if t >= ts[-1]:
        return vs[-1]
    i = bisect_right(ts, t) - 1
    i = max(0, min(len(ts) - 2, i))
    t0, t1 = ts[i], ts[i + 1]
    if t1 <= t0 + 1e-12:
        return vs[i + 1]
    u = (t - t0) / (t1 - t0)
    return vs[i] + u * (vs[i + 1] - vs[i])


def _interp_pair(
    ts: Sequence[float],
    xs: Sequence[float],
    ys: Sequence[float],
    t: float,
    outside: float = 0.0,
) -> tuple[float, float]:
    if not ts:
        return outside, outside
    if t <= ts[0] or t >= ts[-1]:
        return outside, outside
    i = bisect_right(ts, t) - 1
    i = max(0, min(len(ts) - 2, i))
    t0, t1 = ts[i], ts[i + 1]
    if t1 <= t0 + 1e-12:
        return xs[i + 1], ys[i + 1]
    u = (t - t0) / (t1 - t0)
    return xs[i] + u * (xs[i + 1] - xs[i]), ys[i] + u * (ys[i + 1] - ys[i])


def _build_command_series(
    steps: list[dict[str, Any]],
    pose_fbs: list[dict[str, Any]],
    end_fallback_t: float,
) -> tuple[list[float], list[float], list[float], list[DriveStepInfo]]:
    cmd_t: list[float] = []
    cmd_vx: list[float] = []
    cmd_vy: list[float] = []
    drive_steps: list[DriveStepInfo] = []

    pfs_by_step: dict[int, list[dict[str, Any]]] = {}
    for pf in pose_fbs:
        idx = int(pf.get('step', -1))
        pfs_by_step.setdefault(idx, []).append(pf)

    for idx, st in enumerate(steps):
        t0 = float(st['t'])
        t1 = float(steps[idx + 1]['t']) if idx + 1 < len(steps) else end_fallback_t
        t_next = float(steps[idx + 2]['t']) if idx + 2 < len(steps) else t1 + 0.5
        if st.get('kind') != 'drive':
            cmd_t.append(t0)
            cmd_vx.append(0.0)
            cmd_vy.append(0.0)
            if t1 - 1e-4 > t0:
                cmd_t.append(t1 - 1e-4)
                cmd_vx.append(0.0)
                cmd_vy.append(0.0)
            continue

        rpm_target = float(st.get('rpm', 0.0))
        deg = float(st.get('deg', 0.0))
        ramp = st.get('ramp_rpm_s')
        drive_steps.append(
            DriveStepInfo(
                index=int(st.get('index', idx)),
                t_start=t0,
                t_end=t1,
                t_next=t_next,
                rpm=rpm_target,
                deg=deg,
                ramp_rpm_s=float(ramp) if ramp is not None else None,
            )
        )

        cmd_t.append(t0 - 1e-5)
        cmd_vx.append(0.0)
        cmd_vy.append(0.0)

        pfs_s = sorted(pfs_by_step.get(idx, []), key=lambda item: float(item['t']))
        if pfs_s:
            for pf in pfs_s:
                v = float(pf['cmd_rpm']) * V_PER_RPM
                rad = math.radians(float(pf.get('travel_deg', deg)))
                cmd_t.append(float(pf['t']))
                cmd_vx.append(v * math.cos(rad))
                cmd_vy.append(v * math.sin(rad))
            if pfs_s[-1]['t'] < t1 - 1e-4:
                rpm_end = float(pfs_s[-1]['cmd_rpm'])
                if len(pfs_s) >= 2:
                    dt_pf = float(pfs_s[-1]['t']) - float(pfs_s[-2]['t'])
                    if dt_pf > 1e-4:
                        slope = (float(pfs_s[-1]['cmd_rpm']) - float(pfs_s[-2]['cmd_rpm'])) / dt_pf
                        rpm_extrap = rpm_end + slope * (t1 - float(pfs_s[-1]['t']))
                        if rpm_extrap * rpm_end < 0.0:
                            rpm_extrap = 0.0
                        if abs(rpm_extrap) > abs(rpm_target):
                            rpm_extrap = math.copysign(abs(rpm_target), rpm_target)
                        rpm_end = rpm_extrap
                v_end = rpm_end * V_PER_RPM
                rad_end = math.radians(float(pfs_s[-1].get('travel_deg', deg)))
                cmd_t.append(t1 - 1e-4)
                cmd_vx.append(v_end * math.cos(rad_end))
                cmd_vy.append(v_end * math.sin(rad_end))
        else:
            # Fallback if pose_fb logging is absent (e.g. mode='off' or synthetic profile)
            n_sub = max(2, int(math.ceil((t1 - t0) / 0.01)))
            rad = math.radians(deg)
            c, s = math.cos(rad), math.sin(rad)
            for k in range(n_sub + 1):
                elapsed = (t1 - t0) * (k / n_sub)
                v = _step_trapezoid_rpm(st, elapsed) * V_PER_RPM
                t_sample = min(t1 - 1e-4, t0 + elapsed) if k == n_sub else t0 + elapsed
                cmd_t.append(t_sample)
                cmd_vx.append(v * c)
                cmd_vy.append(v * s)

        cmd_t.append(t1)
        cmd_vx.append(0.0)
        cmd_vy.append(0.0)

    return cmd_t, cmd_vx, cmd_vy, drive_steps


def load_run_trace(path: str | Path, *, pre_pad_s: float = 0.10, post_pad_s: float = 0.40) -> RunTrace:
    """Load one manual.jsonl run into aligned command & odom velocity series."""
    log_path = _resolve_log_path(path)
    run_name = log_path.parent.name if logio.logical_name(log_path) == 'manual.jsonl' else log_path.stem

    steps: list[dict[str, Any]] = []
    pose_fbs: list[dict[str, Any]] = []
    odom_t: list[float] = []
    odom_x_m: list[float] = []
    odom_y_m: list[float] = []
    odom_vx: list[float] = []
    odom_vy: list[float] = []
    last_t: float | None = None

    with logio.open_text(log_path) as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            t_val = rec.get('t')
            if isinstance(t_val, (int, float)) and math.isfinite(t_val):
                last_t = float(t_val)
            ev = rec.get('event')
            if ev == 'float_step':
                steps.append(rec)
            elif ev == 'pose_fb':
                pose_fbs.append(rec)
            elif 'odom_rec' in rec:
                od = rec['odom_rec']
                if od.get('id') != '0x304':
                    continue
                val = od.get('value') or {}
                if int(val.get('validity', 0)) & XY_VALID != XY_VALID:
                    continue
                ts = od.get('received_monotonic_s', last_t)
                if not isinstance(ts, (int, float)) or not math.isfinite(ts):
                    continue
                x_mm = val.get('x_mm')
                y_mm = val.get('y_mm')
                vx = val.get('vx_mps')
                vy = val.get('vy_mps')
                if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x_mm, y_mm, vx, vy)):
                    continue
                odom_t.append(float(ts))
                odom_x_m.append(float(x_mm) / 1000.0)
                odom_y_m.append(float(y_mm) / 1000.0)
                odom_vx.append(float(vx))
                odom_vy.append(float(vy))

    if not odom_t:
        raise ValueError(f'{log_path}: no valid odom_rec 0x304 records found')
    if not steps:
        raise ValueError(f'{log_path}: no float_step events found')

    # Ensure monotonic ordering of odom_t
    if any(odom_t[i + 1] < odom_t[i] for i in range(len(odom_t) - 1)):
        order = sorted(range(len(odom_t)), key=lambda i: odom_t[i])
        odom_t = [odom_t[i] for i in order]
        odom_x_m = [odom_x_m[i] for i in order]
        odom_y_m = [odom_y_m[i] for i in order]
        odom_vx = [odom_vx[i] for i in order]
        odom_vy = [odom_vy[i] for i in order]

    cmd_t, cmd_vx, cmd_vy, drive_steps = _build_command_series(steps, pose_fbs, odom_t[-1])

    # Identify active drive + settling sample index spans [i0, i1)
    windows: list[tuple[int, int]] = []
    for ds in drive_steps:
        a = ds.t_start - pre_pad_s
        b = min(ds.t_end + post_pad_s, ds.t_next - 0.005)
        i0 = bisect_right(odom_t, a)
        i1 = bisect_right(odom_t, b)
        if i1 > i0 + 2:
            windows.append((i0, i1))

    return RunTrace(
        name=run_name,
        cmd_t=tuple(cmd_t),
        cmd_vx=tuple(cmd_vx),
        cmd_vy=tuple(cmd_vy),
        odom_t=tuple(odom_t),
        odom_x_m=tuple(odom_x_m),
        odom_y_m=tuple(odom_y_m),
        odom_vx=tuple(odom_vx),
        odom_vy=tuple(odom_vy),
        drive_steps=tuple(drive_steps),
        active_windows=tuple(windows),
    )


def simulate_first_order_delay(
    cmd_t: Sequence[float],
    cmd_vx: Sequence[float],
    cmd_vy: Sequence[float],
    eval_t: Sequence[float],
    td_s: float,
    tau_v_s: float,
    kv: float = 1.0,
    *,
    init_vx: float = 0.0,
    init_vy: float = 0.0,
) -> tuple[list[float], list[float]]:
    """Simulate v_out = LPF(tau_v_s)(kv * v_cmd(t - td_s)) at timestamps eval_t."""
    n = len(eval_t)
    out_vx = [0.0] * n
    out_vy = [0.0] * n
    vx = float(init_vx)
    vy = float(init_vy)
    m_cmd = len(cmd_t)
    ptr = 0
    for k in range(n):
        t = eval_t[k]
        dt = (t - eval_t[k - 1]) if k > 0 else 0.01
        if dt < 0.001:
            dt = 0.001
        elif dt > 0.05:
            dt = 0.05
        tc = t - td_s
        if m_cmd == 0 or tc <= cmd_t[0] or tc >= cmd_t[-1]:
            cx = cy = 0.0
        else:
            # Advance monotonic pointer or bisect
            if ptr >= m_cmd - 1 or cmd_t[ptr] > tc:
                ptr = bisect_right(cmd_t, tc) - 1
            else:
                while ptr + 1 < m_cmd and cmd_t[ptr + 1] <= tc:
                    ptr += 1
            ptr = max(0, min(m_cmd - 2, ptr))
            t0, t1 = cmd_t[ptr], cmd_t[ptr + 1]
            if t1 <= t0 + 1e-12:
                cx, cy = cmd_vx[ptr + 1], cmd_vy[ptr + 1]
            else:
                u = (tc - t0) / (t1 - t0)
                cx = cmd_vx[ptr] + u * (cmd_vx[ptr + 1] - cmd_vx[ptr])
                cy = cmd_vy[ptr] + u * (cmd_vy[ptr + 1] - cmd_vy[ptr])
        alpha = dt / (tau_v_s + dt) if tau_v_s > 1e-9 else 1.0
        vx += alpha * (kv * cx - vx)
        vy += alpha * (kv * cy - vy)
        out_vx[k] = vx
        out_vy[k] = vy
    return out_vx, out_vy


def _precompute_window_commands(
    runs: Sequence[RunTrace],
    td_s: float,
    step_filter: dict[str, set[int]] | None = None,
) -> list[tuple[list[float], list[float], list[float], list[float], list[float]]]:
    """Pre-interpolate shifted command inputs on each selected active window."""
    windows: list[tuple[list[float], list[float], list[float], list[float], list[float]]] = []
    for run in runs:
        allowed = step_filter.get(run.name) if step_filter is not None else None
        for ds_idx, (i0, i1) in enumerate(run.active_windows):
            if allowed is not None and ds_idx not in allowed:
                continue
            eval_t = run.odom_t[i0:i1]
            n = len(eval_t)
            dts = [0.01] * n
            cxs = [0.0] * n
            cys = [0.0] * n
            cmd_t = run.cmd_t
            cmd_vx = run.cmd_vx
            cmd_vy = run.cmd_vy
            m_cmd = len(cmd_t)
            ptr = 0
            for k in range(n):
                t = eval_t[k]
                if k > 0:
                    dt = t - eval_t[k - 1]
                    dts[k] = 0.001 if dt < 0.001 else (0.05 if dt > 0.05 else dt)
                tc = t - td_s
                if m_cmd == 0 or tc <= cmd_t[0] or tc >= cmd_t[-1]:
                    continue
                if ptr >= m_cmd - 1 or cmd_t[ptr] > tc:
                    ptr = bisect_right(cmd_t, tc) - 1
                else:
                    while ptr + 1 < m_cmd and cmd_t[ptr + 1] <= tc:
                        ptr += 1
                ptr = max(0, min(m_cmd - 2, ptr))
                t0, t1 = cmd_t[ptr], cmd_t[ptr + 1]
                if t1 <= t0 + 1e-12:
                    cxs[k] = cmd_vx[ptr + 1]
                    cys[k] = cmd_vy[ptr + 1]
                else:
                    u = (tc - t0) / (t1 - t0)
                    cxs[k] = cmd_vx[ptr] + u * (cmd_vx[ptr + 1] - cmd_vx[ptr])
                    cys[k] = cmd_vy[ptr] + u * (cmd_vy[ptr + 1] - cmd_vy[ptr])
            windows.append((dts, cxs, cys, list(run.odom_vx[i0:i1]), list(run.odom_vy[i0:i1])))
    return windows


def _eval_tau_on_windows(
    windows: Sequence[tuple[list[float], list[float], list[float], list[float], list[float]]],
    tau_v_s: float,
    *,
    fit_gain: bool = True,
) -> tuple[float, float, float, int]:
    """Return (rmse_fit, rmse_unity, kv_opt, total_samples) for fixed Td (baked into windows) and tau_v_s."""
    num = 0.0
    den = 0.0
    sq_unity = 0.0
    n_tot = 0
    sim_x_all: list[float] = []
    sim_y_all: list[float] = []
    obs_x_all: list[float] = []
    obs_y_all: list[float] = []

    for dts, cxs, cys, vox, voy in windows:
        vx = 0.0
        vy = 0.0
        for k in range(len(dts)):
            dt = dts[k]
            a = dt / (tau_v_s + dt) if tau_v_s > 1e-9 else 1.0
            vx += a * (cxs[k] - vx)
            vy += a * (cys[k] - vy)
            ox = vox[k]
            oy = voy[k]
            num += vx * ox + vy * oy
            den += vx * vx + vy * vy
            dx = vx - ox
            dy = vy - oy
            sq_unity += dx * dx + dy * dy
            n_tot += 1
            if fit_gain:
                sim_x_all.append(vx)
                sim_y_all.append(vy)
                obs_x_all.append(ox)
                obs_y_all.append(oy)

    if n_tot == 0:
        raise ValueError('no active drive samples available for identification')
    rmse_unity = math.sqrt(sq_unity / n_tot)
    if not fit_gain or den <= 1e-12:
        return rmse_unity, rmse_unity, 1.0, n_tot
    kv = max(0.2, min(3.0, num / den))
    sq_fit = 0.0
    for k in range(n_tot):
        dx = kv * sim_x_all[k] - obs_x_all[k]
        dy = kv * sim_y_all[k] - obs_y_all[k]
        sq_fit += dx * dx + dy * dy
    rmse_fit = math.sqrt(sq_fit / n_tot)
    return rmse_fit, rmse_unity, kv, n_tot


def _frange(start: float, stop: float, step: float) -> list[float]:
    n = int(round((stop - start) / step))
    return [round(start + k * step, 6) for k in range(n + 1) if start + k * step <= stop + 1e-9]


def identify_first_order_delay(
    runs: Sequence[RunTrace],
    *,
    td_range: tuple[float, float] = (0.0, 0.15),
    tau_range: tuple[float, float] = (0.005, 0.15),
    coarse_step: float = 0.005,
    fine_step: float = 0.001,
    fit_gain: bool = True,
    step_filter: dict[str, set[int]] | None = None,
) -> PlantFitResult:
    """Grid-search (T_d, tau_v) minimizing velocity RMSE across active drive windows."""
    tds_coarse = _frange(td_range[0], td_range[1], coarse_step)
    taus_coarse = _frange(max(0.001, tau_range[0]), tau_range[1], coarse_step)

    best_fit: tuple[float, float, float, float, float, int] | None = None
    best_unity: tuple[float, float, float] | None = None

    for td in tds_coarse:
        windows = _precompute_window_commands(runs, td, step_filter=step_filter)
        for tau in taus_coarse:
            rmse_fit, rmse_u, kv, n_tot = _eval_tau_on_windows(windows, tau, fit_gain=fit_gain)
            if best_fit is None or rmse_fit < best_fit[0]:
                best_fit = (rmse_fit, rmse_u, td, tau, kv, n_tot)
            if best_unity is None or rmse_u < best_unity[0]:
                best_unity = (rmse_u, td, tau)

    assert best_fit is not None and best_unity is not None
    if fine_step > 0.0 and fine_step < coarse_step:
        td_c, tau_c = best_fit[2], best_fit[3]
        tds_fine = _frange(max(td_range[0], td_c - coarse_step), min(td_range[1], td_c + coarse_step), fine_step)
        taus_fine = _frange(max(0.001, tau_c - coarse_step), min(tau_range[1], tau_c + coarse_step), fine_step)
        for td in tds_fine:
            windows = _precompute_window_commands(runs, td, step_filter=step_filter)
            for tau in taus_fine:
                rmse_fit, rmse_u, kv, n_tot = _eval_tau_on_windows(windows, tau, fit_gain=fit_gain)
                if rmse_fit < best_fit[0]:
                    best_fit = (rmse_fit, rmse_u, td, tau, kv, n_tot)
                if rmse_u < best_unity[0]:
                    best_unity = (rmse_u, td, tau)

    rmse_fit, _, td_opt, tau_opt, kv_opt, n_tot = best_fit
    rmse_u_opt, td_u_opt, tau_u_opt = best_unity
    return PlantFitResult(
        td_s=round(td_opt, 6),
        tau_v_s=round(tau_opt, 6),
        kv=round(kv_opt, 6),
        rmse_mps=round(rmse_fit, 6),
        rmse_unity_mps=round(rmse_u_opt, 6),
        td_unity_s=round(td_u_opt, 6),
        tau_v_unity_s=round(tau_u_opt, 6),
        effective_lag_s=round(td_opt + tau_opt, 6),
        samples=n_tot,
    )


def analyze_coasting(runs: Sequence[RunTrace], plant: PlantFitResult) -> CoastSummary:
    """Measure post-stop coasting distance vs stopping speed and compare against the identified plant."""
    samples: list[CoastSample] = []
    dt_sim = 0.005

    for run in runs:
        if not run.drive_steps:
            continue
        t_start_all = run.odom_t[0]
        t_end_all = run.odom_t[-1]
        n_sim = int(math.ceil((t_end_all - t_start_all) / dt_sim)) + 1
        sim_t = [t_start_all + k * dt_sim for k in range(n_sim)]
        svx, svy = simulate_first_order_delay(
            run.cmd_t, run.cmd_vx, run.cmd_vy, sim_t, plant.td_s, plant.tau_v_s, plant.kv
        )
        # Integrate body-frame velocity in each step segment to get simulated displacement during coasting
        sx_m = [0.0] * n_sim
        sy_m = [0.0] * n_sim
        for k in range(1, n_sim):
            sx_m[k] = sx_m[k - 1] + svx[k] * dt_sim
            sy_m[k] = sy_m[k - 1] + svy[k] * dt_sim

        for ds in run.drive_steps:
            t_stop = ds.t_end
            t_settle = min(t_stop + 0.25, ds.t_next - 0.005)
            if t_settle <= t_stop + 0.02:
                continue

            x0 = _interp_series(run.odom_t, run.odom_x_m, t_stop)
            y0 = _interp_series(run.odom_t, run.odom_y_m, t_stop)
            x1 = _interp_series(run.odom_t, run.odom_x_m, t_settle)
            y1 = _interp_series(run.odom_t, run.odom_y_m, t_settle)
            real_coast_mm = math.hypot(x1 - x0, y1 - y0) * 1000.0

            vx0 = _interp_series(run.odom_t, run.odom_vx, t_stop)
            vy0 = _interp_series(run.odom_t, run.odom_vy, t_stop)
            v_stop = math.hypot(vx0, vy0)

            sx0 = _interp_series(sim_t, sx_m, t_stop)
            sy0 = _interp_series(sim_t, sy_m, t_stop)
            sx1 = _interp_series(sim_t, sx_m, t_settle)
            sy1 = _interp_series(sim_t, sy_m, t_settle)
            sim_coast_mm = math.hypot(sx1 - sx0, sy1 - sy0) * 1000.0

            samples.append(
                CoastSample(
                    run_name=run.name,
                    step_index=ds.index,
                    peak_cmd_rpm=abs(ds.rpm),
                    v_stop_mps=round(v_stop, 4),
                    real_coast_mm=round(real_coast_mm, 2),
                    sim_coast_mm=round(sim_coast_mm, 2),
                )
            )

    if not samples:
        return CoastSummary(
            samples=(),
            slope_s=0.0,
            intercept_mm=0.0,
            r2=0.0,
            sim_slope_s=0.0,
            sim_rmse_mm=0.0,
            mean_real_300rpm_mm=None,
            mean_sim_300rpm_mm=None,
        )

    vs = [s.v_stop_mps for s in samples]
    ys_real = [s.real_coast_mm for s in samples]
    ys_sim = [s.sim_coast_mm for s in samples]
    v_mean = statistics.mean(vs)
    y_mean = statistics.mean(ys_real)
    sxx = sum((v - v_mean) ** 2 for v in vs)
    if sxx > 1e-9:
        slope_mm_per_mps = sum((v - v_mean) * (y - y_mean) for v, y in zip(vs, ys_real)) / sxx
        intercept_mm = y_mean - slope_mm_per_mps * v_mean
        ss_res = sum((y - (slope_mm_per_mps * v + intercept_mm)) ** 2 for v, y in zip(vs, ys_real))
        ss_tot = sum((y - y_mean) ** 2 for y in ys_real)
        r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-9 else 0.0
    else:
        slope_mm_per_mps = 0.0
        intercept_mm = y_mean
        r2 = 0.0

    den_zero = sum(v * v for v in vs)
    sim_slope_mm_per_mps = sum(v * y for v, y in zip(vs, ys_sim)) / den_zero if den_zero > 1e-9 else 0.0
    sim_rmse_mm = math.sqrt(sum((r - s) ** 2 for r, s in zip(ys_real, ys_sim)) / len(samples))

    s300 = [s for s in samples if abs(s.peak_cmd_rpm - 300.0) <= 5.0]
    return CoastSummary(
        samples=tuple(samples),
        slope_s=round(slope_mm_per_mps / 1000.0, 5),
        intercept_mm=round(intercept_mm, 2),
        r2=round(r2, 4),
        sim_slope_s=round(sim_slope_mm_per_mps / 1000.0, 5),
        sim_rmse_mm=round(sim_rmse_mm, 2),
        mean_real_300rpm_mm=round(statistics.mean(s.real_coast_mm for s in s300), 2) if s300 else None,
        mean_sim_300rpm_mm=round(statistics.mean(s.sim_coast_mm for s in s300), 2) if s300 else None,
    )


def summarize_speed_bands(
    runs: Sequence[RunTrace],
    plant: PlantFitResult,
    coast_summary: CoastSummary,
    *,
    bands: Sequence[tuple[str, float, float]] = DEFAULT_SPEED_BANDS,
    fit_gain: bool = True,
) -> list[BandSummary]:
    """Identify per-speed-band delay/lag, gain ratio, velocity RMSE, and coasting."""
    coast_by_key = {(c.run_name, c.step_index): c for c in coast_summary.samples}
    out: list[BandSummary] = []

    for label, rpm_lo, rpm_hi in bands:
        step_filter: dict[str, set[int]] = {}
        run_names: list[str] = []
        steps_count = 0
        gain_ratios: list[float] = []
        real_coasts: list[float] = []
        sim_coasts: list[float] = []

        for run in runs:
            matched_indices: set[int] = set()
            for ds_idx, ds in enumerate(run.drive_steps):
                mag_rpm = abs(ds.rpm)
                if rpm_lo < mag_rpm <= rpm_hi or (rpm_lo == 0.0 and mag_rpm <= rpm_hi):
                    matched_indices.add(ds_idx)
                    steps_count += 1
                    c_item = coast_by_key.get((run.name, ds.index))
                    if c_item is not None:
                        real_coasts.append(c_item.real_coast_mm)
                        sim_coasts.append(c_item.sim_coast_mm)
                    # Steady-state / active middle window ratio |v_meas| / |v_cmd(t - td)|
                    dur = ds.t_end - ds.t_start
                    if dur >= 0.4:
                        ta = ds.t_start + 0.40 * dur
                        tb = ds.t_start + 0.70 * dur
                        ratios: list[float] = []
                        for k, t in enumerate(run.odom_t):
                            if ta <= t <= tb:
                                cx, cy = _interp_pair(run.cmd_t, run.cmd_vx, run.cmd_vy, t - plant.td_s)
                                c_mag = math.hypot(cx, cy)
                                if c_mag > 0.08:
                                    ratios.append(math.hypot(run.odom_vx[k], run.odom_vy[k]) / c_mag)
                        if ratios:
                            gain_ratios.append(statistics.mean(ratios))
            if matched_indices:
                step_filter[run.name] = matched_indices
                run_names.append(run.name)

        if not step_filter:
            continue

        band_runs = [r for r in runs if r.name in step_filter]
        fit = identify_first_order_delay(
            band_runs,
            coarse_step=0.005,
            fine_step=0.002,
            fit_gain=fit_gain,
            step_filter=step_filter,
        )
        out.append(
            BandSummary(
                band_label=label,
                rpm_min=rpm_lo,
                rpm_max=rpm_hi,
                run_names=tuple(run_names),
                steps_count=steps_count,
                samples=fit.samples,
                mean_gain_ratio=round(statistics.mean(gain_ratios), 4) if gain_ratios else None,
                td_s=fit.td_s,
                tau_v_s=fit.tau_v_s,
                kv=fit.kv,
                rmse_mps=fit.rmse_mps,
                rmse_unity_mps=fit.rmse_unity_mps,
                mean_real_coast_mm=round(statistics.mean(real_coasts), 2) if real_coasts else None,
                mean_sim_coast_mm=round(statistics.mean(sim_coasts), 2) if sim_coasts else None,
            )
        )
    return out


def analyze_logs(
    paths: Sequence[str | Path],
    *,
    fit_gain: bool = True,
    coarse_step: float = 0.005,
    fine_step: float = 0.001,
) -> dict[str, Any]:
    """Run full system identification, coasting fit, and per-band summary on log paths."""
    runs = [load_run_trace(p) for p in paths]
    plant = identify_first_order_delay(
        runs,
        coarse_step=coarse_step,
        fine_step=fine_step,
        fit_gain=fit_gain,
    )
    coast = analyze_coasting(runs, plant)
    bands = summarize_speed_bands(runs, plant, coast, fit_gain=fit_gain)
    return {
        'runs': [r.name for r in runs],
        'plant': asdict(plant),
        'coasting': asdict(coast),
        'speed_bands': [asdict(b) for b in bands],
    }


def _default_lab_paths() -> list[Path]:
    paths = [DEFAULT_LOG_ROOT / name / 'manual.jsonl' for name in DEFAULT_RUN_NAMES]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise FileNotFoundError(f'Default lab logs not found: {missing[0]}')
    return paths


def _format_report(result: dict[str, Any]) -> str:
    p = result['plant']
    c = result['coasting']
    lines = [
        f"Runs ({len(result['runs'])}): {', '.join(result['runs'])}",
        (
            f"Identified plant (gain-fitted): Td={p['td_s']:.3f} s, tau_v={p['tau_v_s']:.3f} s, "
            f"kv={p['kv']:.4f}, effective_lag={p['effective_lag_s']:.3f} s, "
            f"RMSE={p['rmse_mps']:.4f} m/s (N={p['samples']})"
        ),
        (
            f"Identified plant (unity gain):  Td={p['td_unity_s']:.3f} s, tau_v={p['tau_v_unity_s']:.3f} s, "
            f"RMSE={p['rmse_unity_mps']:.4f} m/s"
        ),
        (
            f"Coasting fit: slope={c['slope_s'] * 1000:.1f} mm/(m/s), intercept={c['intercept_mm']:.2f} mm, "
            f"R^2={c['r2']:.3f}; model sim slope={c['sim_slope_s'] * 1000:.1f} mm/(m/s), "
            f"sim_RMSE={c['sim_rmse_mm']:.2f} mm"
        ),
    ]
    if c['mean_real_300rpm_mm'] is not None:
        lines.append(
            f"300 rpm coasting: real mean={c['mean_real_300rpm_mm']:.2f} mm, "
            f"identified model={c['mean_sim_300rpm_mm']:.2f} mm"
        )
    lines.append('')
    lines.append('Speed Band Summary:')
    lines.append(
        '  Band         | Steps | Gain  |  Td [s] | tau [s] | RMSE [m/s] | Coast Real/Sim [mm]'
    )
    for b in result['speed_bands']:
        gain_s = f"{b['mean_gain_ratio']:.3f}" if b['mean_gain_ratio'] is not None else '  -  '
        rc = f"{b['mean_real_coast_mm']:5.1f}" if b['mean_real_coast_mm'] is not None else '  -  '
        sc = f"{b['mean_sim_coast_mm']:5.1f}" if b['mean_sim_coast_mm'] is not None else '  -  '
        lines.append(
            f"  {b['band_label']:12s} | {b['steps_count']:5d} | {gain_s} | "
            f"{b['td_s']:7.3f} | {b['tau_v_s']:7.3f} | {b['rmse_mps']:10.4f} | {rc} / {sc}"
        )
    return '\n'.join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='System identification from Differential Swerve Drive logs.')
    parser.add_argument('paths', nargs='*', help='manual.jsonl files or run directories (omit to use default r03..r10 lab logs)')
    parser.add_argument('--no-gain-fit', action='store_true', help='Fix DC velocity gain kv=1.0 during search')
    parser.add_argument('--coarse-step', type=float, default=0.005, help='Coarse grid step [s] (default 0.005)')
    parser.add_argument('--fine-step', type=float, default=0.001, help='Fine grid step [s] (default 0.001)')
    parser.add_argument('--json', dest='json_out', help='Write full JSON result to this path')
    args = parser.parse_args(list(argv) if argv is not None else None)

    paths = [Path(p) for p in args.paths] if args.paths else _default_lab_paths()
    result = analyze_logs(
        paths,
        fit_gain=not args.no_gain_fit,
        coarse_step=args.coarse_step,
        fine_step=args.fine_step,
    )
    print(_format_report(result))
    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
