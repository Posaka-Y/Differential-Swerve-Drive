#!/usr/bin/env python3
"""3-stage system identification & closed-loop validation for upper-body Z/R axes.

Z and legacy captures use separate physics and actuator fits.
Stage 1 (Physics Plant):  meas_effort -> pos, vel
    Identifies effective_mass_kg, gravity_n (Z), coulomb_friction_n, static_friction_n,
    viscous_drag_n_s_m, upper_end_drag, posture_coulomb_per_m (Z vs R), and basket payload.
Stage 2 (Actuator Model): cmd_out, vel, v_bus -> meas_effort
    Identifies DM3519 MIT damping + lag (Z) and M2006+C610 lag + back-EMF bus limit (R).
R SysID jointly fits stages 1 and 2 from commands and motion. The nominal N/A
sets the force scale. Feedback current is diagnostic only.
Stage 3 (Closed-Loop):    target -> shared firmware/upper_body/axis_servo.c -> Stage 2 -> Stage 1
    Replays exact MCU control parameters against real traces and unseen hold-out maneuvers.
"""

import argparse
import csv
import ctypes
import hashlib
import html
import json
import math
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import least_squares, minimize_scalar
from scipy.signal import lfilter

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CORE_C = REPO / "firmware/upper_body/axis_servo.c"

Z_TRAVEL_M_PER_RAD = 32.0 * 0.003 / math.tau  # 0.0152788745 m/rad
Z_EFFICIENCY = 0.90
R_TRAVEL_M_PER_RAD = 36.0 * math.pi * 0.001 / math.tau  # 0.018 m/rad
R_EFFICIENCY = 0.90
R_KT_NM_PER_A = 0.18
R_MM_S_PER_ROTOR_RPM = 0.0523598776
R_N_PER_A = R_KT_NM_PER_A * R_EFFICIENCY / R_TRAVEL_M_PER_RAD
G_ACCEL = 9.80665
TRAIN_KINDS = {"static_hold", "micro_vel", "const_vel", "accel_sweep", "legacy_vel"}
HOLDOUT_KINDS = {"position_step", "holdout"}
R_MODEL = "command_equivalent"

# Legacy 12/16 validation baseline parameters (upper_z_drive d7b26c80 / upper_r_drive 1b92d742)
LEGACY_PARAMS = {
    "z": {
        "dt_s": 0.004, "out_max": 2600.0, "slew_per_s": 4000.0, "ff_const": 500.0,
        "kp_pos": 3.0, "kp_vel": 25.0, "ki_vel": 150.0, "vmax_mm_s": 440.0,
        "accel_mm_s2": 0.0, "coulomb": 0.0, "coulomb_band_mm_s": 1.0, "ka": 0.0,
        "coulomb_min_mm_s": 0.0, "deadband_mm": 0.0, "deadband_vel_mm_s": 0.0,
        "deadband_decay": 1.0, "limit_hold": 0.0, "limit_clamp": 0, "kd_code": 262,
    },
    "r": {
        "dt_s": 0.001, "out_max": 3200.0, "slew_per_s": 15000.0, "ff_const": 0.0,
        "kp_pos": 4.0, "kp_vel": 15.0, "ki_vel": 80.0, "vmax_mm_s": 500.0,
        "accel_mm_s2": 0.0, "coulomb": 0.0, "coulomb_band_mm_s": 1.0, "ka": 0.0,
        "coulomb_min_mm_s": 0.0, "deadband_mm": 0.0, "deadband_vel_mm_s": 0.0,
        "deadband_decay": 1.0, "limit_hold": 0.0, "limit_clamp": 0, "kd_code": 0,
    },
}


class CServoCore:
    class Params(ctypes.Structure):
        _fields_ = (
            [(n, ctypes.c_float) for n in (
                "dt_s", "out_max", "slew_per_s", "ff_const", "kp_pos", "kp_vel", "ki_vel", "vmax_mm_s",
                "accel_mm_s2", "coulomb", "coulomb_band_mm_s", "ka", "coulomb_min_mm_s", "deadband_mm",
                "deadband_vel_mm_s", "deadband_decay", "limit_hold",
            )]
            + [("limit_clamp", ctypes.c_int32)]
            + [(n, ctypes.c_float) for n in ("min_mm", "max_mm")]
        )

    class State(ctypes.Structure):
        _fields_ = (
            [(n, ctypes.c_float) for n in ("integral", "cmd", "ref_mm", "ref_vel", "ref_acc", "v_ref")]
            + [("flags", ctypes.c_uint32)]
        )

    def __init__(self, build_dir: Path):
        build_dir.mkdir(parents=True, exist_ok=True)
        lib = build_dir / "axis_servo.so"
        subprocess.run(
            ["gcc", "-O2", "-std=c11", "-shared", "-fPIC", "-ffp-contract=off", "-o", str(lib), str(CORE_C), "-lm"],
            check=True,
        )
        self.lib = ctypes.CDLL(str(lib))
        self.lib.axis_servo_step.restype = ctypes.c_float
        self.lib.axis_servo_step.argtypes = [
            ctypes.POINTER(self.Params), ctypes.POINTER(self.State),
            ctypes.c_int32, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_uint32,
        ]
        self.sha = hashlib.sha256(CORE_C.read_bytes() + CORE_C.with_suffix(".h").read_bytes()).hexdigest()[:12]

    def make(self, gains: Dict[str, Any], min_mm: float = -400.0, max_mm: float = 400.0):
        names = {n for n, _ in self.Params._fields_}
        values = {k: (int(v) if k == "limit_clamp" else float(v)) for k, v in gains.items() if k in names}
        values["min_mm"] = float(min_mm)
        values["max_mm"] = float(max_mm)
        return self.Params(**values)

    def reset(self, state, pos_mm: float) -> None:
        self.lib.axis_servo_reset(ctypes.byref(state), ctypes.c_float(pos_mm))

    def step(self, params, state, mode: int, target: float, pos_mm: float, vel_mm_s: float, lim: int) -> float:
        return self.lib.axis_servo_step(ctypes.byref(params), ctypes.byref(state), mode, target, pos_mm, vel_mm_s, lim)


@dataclass
class TraceSegment:
    name: str
    axis: str  # "z" | "r"
    kind: str  # static_hold | micro_vel | const_vel | accel_sweep | reversal | position_step | holdout | legacy_vel
    payload: str  # empty | basket
    posture_z_mm: float
    posture_r_mm: float
    stroke_mm: float
    t: np.ndarray
    pos_mm: np.ndarray
    vel_mm_s: np.ndarray
    aux_vel_si: np.ndarray  # Z: dm_vel rad/s (+down), R: rotor rpm (+extend)
    cmd_out: np.ndarray     # +up mNm (Z), +extend mA (R)
    meas_effort_si: np.ndarray  # +up Nm (Z), +extend A (R)
    target: np.ndarray
    v_ref_mm_s: np.ndarray
    integral: np.ndarray
    ref_pos_mm: np.ndarray
    v_bus_v: np.ndarray
    mode: np.ndarray
    lim: np.ndarray
    params: Dict[str, Any] = field(default_factory=dict)
    is_legacy: bool = False
    origin_mm: float = 0.0
    capture_id: Optional[str] = None


def _z_params_from_mcu_dict(d: Dict[str, int]) -> Dict[str, Any]:
    return {
        "dt_s": 0.004,
        "out_max": float(d.get("max_torque", 2000)),
        "slew_per_s": float(d.get("slew", 12000)),
        "ff_const": float(d.get("ff_up", 340)),
        "kp_pos": d.get("kp_pos", 40) * 0.1,
        "kp_vel": float(d.get("kp_vel", 18)),
        "ki_vel": float(d.get("ki_vel", 60)),
        "vmax_mm_s": d.get("max_vel", 3500) * 0.1,
        "accel_mm_s2": float(d.get("accel", 1400)),
        "coulomb": float(d.get("coulomb", 200)),
        "coulomb_band_mm_s": d.get("coulomb_band", 0) * 0.1,
        "ka": d.get("ka", 0) * 0.01,
        "coulomb_min_mm_s": d.get("coulomb_min", 20) * 0.1,
        "deadband_mm": d.get("deadband_mm", 25) * 0.01,
        "deadband_vel_mm_s": d.get("deadband_vel", 50) * 0.1,
        "deadband_decay": d.get("deadband_decay", 980) * 0.001,
        "limit_hold": float(d.get("ff_up", 340)),
        "limit_clamp": 1,
        "min_mm": d.get("min_pos", -4000) * 0.1,
        "max_mm": d.get("max_pos", 4000) * 0.1,
        "kd_code": int(d.get("kd", 200)),
    }


def _r_params_from_mcu_dict(d: Dict[str, int]) -> Dict[str, Any]:
    return {
        "dt_s": 0.001,
        "out_max": float(d.get("imax", 3000)),
        "slew_per_s": float(d.get("slew", 20000)),
        "ff_const": float(d.get("ff", 0)),
        "kp_pos": d.get("kp_pos", 50) * 0.1,
        "kp_vel": d.get("kp_vel", 100) * 0.1,
        "ki_vel": float(d.get("ki_vel", 25)),
        "vmax_mm_s": d.get("vmax", 3500) * 0.1,
        "accel_mm_s2": float(d.get("accel", 1500)),
        "coulomb": float(d.get("coulomb", 380)),
        "coulomb_band_mm_s": d.get("coulomb_band", 0) * 0.1,
        "ka": d.get("ka", 0) * 0.01,
        "coulomb_min_mm_s": d.get("coulomb_min", 20) * 0.1,
        "deadband_mm": d.get("deadband_mm", 25) * 0.01,
        "deadband_vel_mm_s": d.get("deadband_vel", 60) * 0.1,
        "deadband_decay": d.get("deadband_decay", 950) * 0.001,
        "limit_hold": 0.0,
        "limit_clamp": 1,
        "min_mm": d.get("min_pos", -4000) * 0.1,
        "max_mm": d.get("max_pos", 4000) * 0.1,
        "dir_sign": int(d.get("dir_sign", -1)),
        "kd_code": 0,
    }


def _load_supply_series(dataset_dir: Path) -> Tuple[np.ndarray, np.ndarray]:
    sp = dataset_dir / "supply.csv"
    if not sp.exists():
        return np.array([0.0]), np.array([24.0])
    with sp.open() as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return np.array([0.0]), np.array([24.0])
    t = np.array([float(r["host_t_s"]) for r in rows], dtype=float)
    v = np.array([
        max(float(r["v0_mv"]), float(r["v1_mv"])) * 1e-3
        if min(float(r["v0_mv"]), float(r["v1_mv"])) < 18000
        else min(float(r["v0_mv"]), float(r["v1_mv"])) * 1e-3
        for r in rows
    ], dtype=float)
    return t, v


def load_sysid_dataset(dataset_dir: Path, ds_tag: str = "") -> List[TraceSegment]:
    manifest = json.loads((dataset_dir / "run_manifest.json").read_text())
    homing = manifest.get("homing", {})
    z_stroke = float(homing.get("z_stroke_mm", 358.0))
    r_stroke = float(homing.get("r_stroke_mm", 374.0))
    z_origin = float(homing.get("z_min_mcu", 0.0))
    r_origin = float(homing.get("r_min_mcu", 0.0))
    sup_t, sup_v = _load_supply_series(dataset_dir)
    live_rows = []
    if (dataset_dir / "live.csv").exists():
        with (dataset_dir / "live.csv").open() as lf:
            live_rows = list(csv.DictReader(lf))
    v_median = float(np.median(sup_v)) if len(sup_v) else 24.0

    segments: List[TraceSegment] = []
    for cap in manifest.get("segments", []):
        trace_path = dataset_dir / cap["trace_file"]
        if not trace_path.exists() or trace_path.stat().st_size == 0:
            continue
        with trace_path.open() as tf:
            rows = list(csv.DictReader(tf))
        if len(rows) < 5:
            continue
        axis = cap["axis"]
        stroke = z_stroke if axis == "z" else r_stroke
        origin = z_origin if axis == "z" else r_origin
        sub_meta = {s["seg_id"]: s for s in cap.get("sub_segments", [])}

        # Group contiguous samples by seg_id
        seg_ids = np.array([int(r["seg_id"]) for r in rows], dtype=int)
        split_idx = [0] + [i for i in range(1, len(rows)) if seg_ids[i] != seg_ids[i - 1]] + [len(rows)]
        for a, b in zip(split_idx[:-1], split_idx[1:]):
            if b - a < 5:
                continue
            sid = int(seg_ids[a])
            meta = sub_meta.get(sid, {"name": f"{cap['name']}_s{sid}", "kind": "unknown", "params_readback": {}})
            kind = meta["kind"]
            if kind == "setup":
                continue
            sub = rows[a:b]
            t = np.array([float(r["mcu_t_s"]) for r in sub], dtype=float)
            t = t - t[0]
            pos = np.array([float(r["pos_mm"]) for r in sub], dtype=float)
            vel = np.array([float(r["vel_mm_s"]) for r in sub], dtype=float)
            aux = np.array([float(r["aux_vel"]) for r in sub], dtype=float)
            cmd = np.array([float(r["cmd_out"]) for r in sub], dtype=float)
            meas = np.array([float(r["meas_out"]) for r in sub], dtype=float)
            tgt = np.array([float(r["target"]) for r in sub], dtype=float)
            vref = np.array([float(r["v_ref_mm_s"]) for r in sub], dtype=float)
            integ = np.array([float(r["integral"]) for r in sub], dtype=float)
            ref_pos = np.array([float(r["ref_pos_mm"]) for r in sub], dtype=float)
            mode = np.array([int(r["mode"]) for r in sub], dtype=int)
            lim = np.array([int(r["lim"]) for r in sub], dtype=int)

            rb = meta.get("params_readback") or (manifest.get("initial_z_params" if axis == "z" else "initial_r_params", {}))
            params = _z_params_from_mcu_dict(rb) if axis == "z" else _r_params_from_mcu_dict(rb)
            dir_sign = int(params.get("dir_sign", -1))

            if axis == "z":
                aux_si = aux * 0.001  # dm_vel rad/s (+down)
                meas_si = -meas * 0.001  # upward torque Nm
            else:
                aux_si = dir_sign * aux  # rotor rpm (+extend)
                meas_si = (dir_sign * meas) * 0.001  # extend current A

            # Map supply voltage using live.csv host timestamps if available
            v_bus = np.full(len(sub), v_median, dtype=float)
            if len(sup_t) > 1 and "host_t_start_s" in meta and "host_t_end_s" in meta:
                t_off = float(manifest.get("session_t_start_monotonic", sup_t[0]))
                t_query = np.linspace(t_off + float(meta["host_t_start_s"]), t_off + float(meta["host_t_end_s"]), len(sub))
                v_bus = np.interp(t_query, sup_t, sup_v)

            seg_name = f"{ds_tag}{cap['capture_index']:02d}_{cap.get('payload', 'empty')}_{meta['name']}"
            segments.append(TraceSegment(
                name=seg_name,
                axis=axis,
                kind=kind,
                payload=cap.get("payload", "empty"),
                posture_z_mm=float(cap.get("posture_z_mm", 330.0)),
                posture_r_mm=float(cap.get("posture_r_mm", 20.0)),
                stroke_mm=stroke,
                t=t,
                pos_mm=pos,
                vel_mm_s=vel,
                aux_vel_si=aux_si,
                cmd_out=cmd,
                meas_effort_si=meas_si,
                target=tgt,
                v_ref_mm_s=vref,
                integral=integ,
                ref_pos_mm=ref_pos,
                v_bus_v=v_bus,
                mode=mode,
                lim=lim,
                params=params,
                is_legacy=False,
                origin_mm=origin,
                capture_id=f"{ds_tag}{cap['capture_index']:02d}",
            ))
    return segments


def load_legacy_dataset(legacy_root: Path) -> List[TraceSegment]:
    """Load 12/16 real logs (100 ms live.csv + supply.json) for baseline diagnostic."""
    z_names = ["zdrive_homing_both1", "zdrive_manual10_smooth280", "zdrive_manual13_retension360"]
    r_names = ["rdrive_manual1_150", "rdrive_manual4_500_crisp", "rdrive_manual5_500_soft"]
    segments: List[TraceSegment] = []

    for axis, names in (("z", z_names), ("r", r_names)):
        for name in names:
            p = legacy_root / name / "live.csv"
            if not p.exists():
                continue
            with p.open() as pf:
                rows = list(csv.DictReader(pf))
            if len(rows) < 5:
                continue
            t = np.array([float(r["t_s"]) for r in rows], dtype=float)
            t = t - t[0]
            tgt = np.array([float(r["target"]) for r in rows], dtype=float)
            mode = np.array([int(r["mode"]) for r in rows], dtype=int)
            lim = np.array([int(r["limits"]) for r in rows], dtype=int)

            # Supply voltage
            sp = legacy_root / name / "supply.json"
            v_nom = 22.1 if axis == "z" else 24.5
            if sp.exists():
                srows = json.loads(sp.read_text())
                vs = [
                    max(s["v0"], s["v1"]) * 1e-3 if min(s["v0"], s["v1"]) < 18000 else min(s["v0"], s["v1"]) * 1e-3
                    for s in srows
                ]
                if vs:
                    v_bus = np.interp(np.linspace(0, 1, len(rows)), np.linspace(0, 1, len(vs)), vs)
                else:
                    v_bus = np.full(len(rows), v_nom)
            else:
                v_bus = np.full(len(rows), v_nom)

            gains = dict(LEGACY_PARAMS[axis])
            # Observed slews in 12/16 real logs vs upper_servo_night.py defaults
            if "smooth280" in name:
                gains["slew_per_s"] = 12000.0
            elif "retension360" in name:
                gains["slew_per_s"] = 18000.0
            elif "rdrive_manual4" in name or "rdrive_manual5" in name:
                gains["slew_per_s"] = 22000.0

            if axis == "z":
                pos = np.array([float(r["z_mm"]) for r in rows], dtype=float)
                vel = np.array([float(r["est_vel_mm_s"]) for r in rows], dtype=float)
                aux_si = np.array([float(r["dm_vel_rad_s"]) for r in rows], dtype=float)
                cmd = np.array([float(r["cmd_trq_Nm"]) * 1000.0 for r in rows], dtype=float)
                meas_si = -np.array([float(r["dm_trq_Nm"]) for r in rows], dtype=float)
                stroke = 357.254
            else:
                raw_pos = np.array([float(r["r_mm"]) for r in rows], dtype=float)
                # Center un-homed R span cleanly inside 374 mm stroke
                offset = -raw_pos.min() + 1.0 if (raw_pos.max() - raw_pos.min()) > 370 else (374.0 - (raw_pos.max() + raw_pos.min())) / 2.0
                pos = raw_pos + offset
                vel = np.array([float(r["vel_mm_s"]) for r in rows], dtype=float)
                aux_si = -np.array([float(r["rotor_rpm"]) for r in rows], dtype=float)  # dir_sign=-1 -> +extend
                cmd = np.array([float(r["cmd_ma"]) for r in rows], dtype=float)
                meas_si = -np.array([float(r["cur_ma"]) * 0.001 for r in rows], dtype=float)
                stroke = 374.043

            segments.append(TraceSegment(
                name=name,
                axis=axis,
                kind="legacy_vel",
                payload="empty",
                posture_z_mm=330.0 if axis == "r" else 150.0,
                posture_r_mm=20.0 if axis == "z" else 150.0,
                stroke_mm=stroke,
                t=t,
                pos_mm=pos,
                vel_mm_s=vel,
                aux_vel_si=aux_si,
                cmd_out=cmd,
                meas_effort_si=meas_si,
                target=tgt,
                v_ref_mm_s=tgt.copy(),
                integral=np.zeros(len(rows)),
                ref_pos_mm=pos.copy(),
                v_bus_v=v_bus,
                mode=mode,
                lim=lim,
                params=gains,
                is_legacy=True,
                origin_mm=0.0,
            ))
    return segments


def _effort_to_force_n(axis: str, effort_si: np.ndarray) -> np.ndarray:
    if axis == "z":
        return effort_si * (Z_EFFICIENCY / Z_TRAVEL_M_PER_RAD)
    return effort_si * (R_KT_NM_PER_A * R_EFFICIENCY / R_TRAVEL_M_PER_RAD)


def _end_drag_forces(axis: str, q_m: np.ndarray, stroke_m: float, extra_coul: float, extra_up: float) -> Tuple[np.ndarray, np.ndarray]:
    if axis == "z":
        c_start = max(0.0, stroke_m - 0.075)
        u_start = max(0.0, stroke_m - 0.030)
        ec = extra_coul * np.clip((q_m - c_start) / 0.075, 0.0, 1.0)
        eu = extra_up * np.clip((q_m - u_start) / 0.030, 0.0, 1.0)
        return ec, eu
    # R: retract-side cable reaction in inner 140 mm (q_m from 0..0.140 m)
    frac = np.clip((0.140 - q_m) / 0.140, 0.0, 1.0)
    return extra_coul * frac, extra_up * frac


def _resist_force(
    axis: str,
    q_m: float,
    v_m_s: float,
    stroke_m: float,
    posture_r_m: float,
    p: Dict[str, float],
) -> float:
    if axis == "r" and "viscous_drag_extend_n_s_m" in p:
        drag = p["viscous_drag_extend_n_s_m"] if v_m_s >= 0 else p["viscous_drag_retract_n_s_m"]
        return p["coulomb_friction_n"] * math.tanh(v_m_s / 0.002) + p["bias_n"] + drag * v_m_s
    extra_c = extra_u = 0.0
    if axis == "z":
        c_start = max(0.0, stroke_m - 0.075)
        u_start = max(0.0, stroke_m - 0.030)
        extra_c = p["extra_coulomb_n"] * min(1.0, max(0.0, (q_m - c_start) / 0.075))
        extra_u = p["extra_up_n"] * min(1.0, max(0.0, (q_m - u_start) / 0.030))
    else:
        frac = min(1.0, max(0.0, (0.140 - q_m) / 0.140))
        extra_c = p["extra_coulomb_n"] * frac
        extra_u = p["extra_up_n"] * frac
    fc = p["coulomb_friction_n"] + extra_c + p.get("posture_coulomb_per_m", 0.0) * posture_r_m
    fs = max(fc, p["static_friction_n"] + extra_c + p.get("posture_coulomb_per_m", 0.0) * posture_r_m)
    vs = max(1e-4, p.get("stiction_velocity_m_s", 0.005))
    x = v_m_s / vs
    stribeck = fc + (fs - fc) * math.exp(-x * x)
    return p["viscous_drag_n_s_m"] * v_m_s + stribeck * math.tanh(v_m_s / 0.002) + extra_u


def simulate_open_loop_plant(
    seg: TraceSegment,
    plant: Dict[str, float],
    *,
    q0_mm: float,
    v0_mm_s: float,
    effort_si: np.ndarray,
    sub_dt: float = 0.001,
) -> Tuple[np.ndarray, np.ndarray]:
    """Open-loop 1 ms semi-implicit integration of Stage 1 joint-space plant."""
    n = len(seg.t)
    pos_out = np.empty(n, dtype=float)
    vel_out = np.empty(n, dtype=float)
    q = q0_mm * 0.001
    v = v0_mm_s * 0.001
    stroke_m = seg.stroke_mm * 0.001
    travel_scale = plant.get("travel_per_rpm_distance", 1.0)
    m_eff = max(0.5, plant["effective_mass_kg"] + (plant.get("basket_mass_kg", 0.0) if seg.payload == "basket" else 0.0))
    g_n = plant.get("gravity_n", 0.0) + (plant.get("basket_mass_kg", 0.0) * G_ACCEL if (seg.axis == "z" and seg.payload == "basket") else 0.0)
    posture_r_m = (seg.posture_r_mm * 0.001) if seg.axis == "z" else 0.0
    f_act_arr = _effort_to_force_n(seg.axis, effort_si)

    pos_out[0] = q * 1000.0
    vel_out[0] = v * 1000.0
    for i in range(n - 1):
        dt_span = float(seg.t[i + 1] - seg.t[i])
        if dt_span <= 0:
            pos_out[i + 1] = q * 1000.0
            vel_out[i + 1] = v * 1000.0
            continue
        steps = max(1, int(round(dt_span / sub_dt)))
        dt = dt_span / steps
        f_act = float(f_act_arr[i])
        for _ in range(steps):
            f_res = _resist_force(seg.axis, q, v, stroke_m, posture_r_m, plant)
            acc = (f_act - g_n - f_res) / m_eff
            v_next = v + acc * dt
            # Clamp end stops softly to match hard mechanical switches
            q_next = q + v_next * dt * travel_scale
            if q_next < 0.0:
                q_next = 0.0
                if v_next < 0.0:
                    v_next = 0.0
            elif q_next > stroke_m:
                q_next = stroke_m
                if v_next > 0.0:
                    v_next = 0.0
            q, v = q_next, v_next
        pos_out[i + 1] = q * 1000.0
        vel_out[i + 1] = v * 1000.0
    return pos_out, vel_out


def _slice_windows(seg: TraceSegment, win_s: float = 1.6) -> List[TraceSegment]:
    n = len(seg.t)
    if n < 8:
        return []
    total = float(seg.t[-1] - seg.t[0])
    if total <= win_s * 1.25:
        return [seg]
    edges: List[int] = [0]
    next_t = float(seg.t[0]) + win_s
    for i in range(1, n):
        if float(seg.t[i]) >= next_t:
            edges.append(i)
            next_t = float(seg.t[i]) + win_s
    if edges[-1] != n:
        if (float(seg.t[-1] - seg.t[edges[-1]]) < 0.5 * win_s or n - edges[-1] < 6) and len(edges) >= 2:
            edges[-1] = n
        else:
            edges.append(n)
    out: List[TraceSegment] = []
    for a, b in zip(edges[:-1], edges[1:]):
        if b - a < 6:
            continue
        out.append(TraceSegment(
            name=f"{seg.name}_w{len(out)}", axis=seg.axis, kind=seg.kind, payload=seg.payload,
            posture_z_mm=seg.posture_z_mm, posture_r_mm=seg.posture_r_mm, stroke_mm=seg.stroke_mm,
            t=seg.t[a:b] - seg.t[a], pos_mm=seg.pos_mm[a:b], vel_mm_s=seg.vel_mm_s[a:b],
            aux_vel_si=seg.aux_vel_si[a:b], cmd_out=seg.cmd_out[a:b], meas_effort_si=seg.meas_effort_si[a:b],
            target=seg.target[a:b], v_ref_mm_s=seg.v_ref_mm_s[a:b], integral=seg.integral[a:b],
            ref_pos_mm=seg.ref_pos_mm[a:b], v_bus_v=seg.v_bus_v[a:b], mode=seg.mode[a:b],
            lim=seg.lim[a:b], params=seg.params, is_legacy=seg.is_legacy, origin_mm=seg.origin_mm,
        ))
    return out


def _r_motion(s: TraceSegment):
    """Smooth on each trace's own MCU grid. Exclude edges, stops and end contact."""
    t = np.linspace(0., s.t[-1], len(s.t))
    dt = t[1]

    def smooth(y):
        return gaussian_filter1d(np.interp(t, s.t, y), .012 / dt)

    q = smooth(s.pos_mm)
    v = smooth(s.vel_mm_s)
    keep = ((t > .05) & (t < t[-1] - .05) & (q > 10.) & (q < s.stroke_mm - 10.)
            & (np.abs(v) > 6.) & (np.interp(t, s.t, s.lim) == 0))
    motion = np.vstack((v, np.gradient(v, dt), np.gradient(q, dt)))
    return dt, keep, smooth(s.cmd_out), motion[:, keep]


def _r_force(data, tau):
    forces = []
    for dt, keep, cmd, _ in data:
        alpha = dt / (tau + dt)
        lagged, _ = lfilter([alpha], [1., alpha - 1.], cmd, zi=[(1. - alpha) * cmd[0]])
        forces.append(lagged[keep] * (.001 * R_N_PER_A))
    return np.concatenate(forces)


def _r_design(data):
    v, a, dq = np.hstack([motion for _, _, _, motion in data])
    design = np.column_stack((a * .001, np.sign(v), np.ones_like(v),
                              np.maximum(v, 0.) * .001, np.minimum(v, 0.) * .001))
    return design, v, a, dq


def fit_r_command_equivalent(train: List[TraceSegment]):
    """Profile one lumped lag against inverse dynamics in the RPM velocity coordinate.

    The nominal force scale folds motor and mechanical losses together. Only
    moving samples identify friction, so use Fc for static friction as well.
    """
    if not train or any(s.axis != "r" or s.kind not in TRAIN_KINDS or s.payload not in {"empty", "basket"}
                        for s in train):
        raise ValueError("Expected only R training segments")
    data = [_r_motion(s) for s in train if s.payload == "empty"]
    if not data:
        raise ValueError("No empty R training segments")
    design, v, a, dq = _r_design(data)
    if len(v) < design.shape[1] or np.linalg.matrix_rank(design) < design.shape[1]:
        raise ValueError("R fit requires both directions and varied speeds and accelerations")
    # Regress out phase offset when comparing encoder travel with RPM distance.
    scale = float(np.linalg.lstsq(np.column_stack((v, a)), dq, rcond=None)[0][0])
    inverse = np.linalg.pinv(design)

    def solve(tau):
        force = _r_force(data, tau)
        params = inverse @ force
        return float(np.mean((design @ params - force) ** 2)), params

    max_tau = .040
    result = minimize_scalar(lambda tau: solve(tau)[0], bounds=(0., max_tau), method="bounded",
                             options={"xatol": 1e-7})
    tau = float(result.x)
    _, params = solve(tau)
    mass, coulomb, bias, extend, retract = map(float, params)
    if (not result.success or not np.isfinite([*params, scale, tau]).all()
            or min(mass, coulomb, extend, retract, scale) <= 0):
        raise ValueError("Nonphysical R fit or lag search failure")

    # Freeze empty dynamics before estimating additional inertia on loaded trials.
    bounds = [] if 1e-6 < tau < max_tau - 1e-6 else ["tau_lag_s"]
    basket_mass = 0.
    loaded = [_r_motion(s) for s in train if s.payload == "basket"]
    if loaded:
        loaded_design, *_ = _r_design(loaded)
        residual = _r_force(loaded, tau) - loaded_design @ params
        accel = loaded_design[:, 0]
        if accel @ accel > 1e-6:
            basket_mass = max(0., float((accel @ residual) / (accel @ accel)))
            if basket_mass == 0.:
                bounds.append("basket_mass_kg")

    plant = dict(effective_mass_kg=mass, coulomb_friction_n=coulomb, static_friction_n=coulomb,
                 bias_n=bias, viscous_drag_extend_n_s_m=extend, viscous_drag_retract_n_s_m=retract,
                 viscous_drag_n_s_m=(extend + retract) / 2., travel_per_rpm_distance=scale,
                 basket_mass_kg=basket_mass, gravity_n=0.)
    act = dict(model_type=R_MODEL, tau_lag_s=tau)
    return plant, act, bounds


def identify_r_command_equivalent(segs: List[TraceSegment]):
    train = [s for s in segs if s.kind in TRAIN_KINDS]
    excluded = {s.capture_id for s in segs if s.kind in HOLDOUT_KINDS | {"reversal"} and s.capture_id is not None}
    if any(s.capture_id in excluded for s in train):
        raise ValueError("Mixed R training and evaluation in one capture")
    plant, act, bounds = fit_r_command_equivalent(train)
    s1 = _plant_diagnostics(segs, plant, act=act)
    s1["active_bounds"] = [name for name in bounds if name in plant]
    s2 = _actuator_diagnostics("r", segs, act)
    s2.update(active_bounds=[name for name in bounds if name in act],
              comparison="equivalent_command_vs_feedback_only")
    return plant, act, s1, s2


def identify_stage1_physics(axis: str, segs: List[TraceSegment]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Stage-wise identification of joint-space physical plant from measured effort."""
    empty_segs = [s for s in segs if s.payload == "empty"]
    basket_segs = [s for s in segs if s.payload == "basket"]
    train_segs = [s for s in empty_segs if s.kind in TRAIN_KINDS]
    if not train_segs:
        raise ValueError(f"No training segments available for Stage 1 {axis} identification")

    # --- 1a. Static equilibrium -> gravity_n & end bias ---
    grav_init = 19.5 if axis == "z" else 0.0
    extra_up_init = 0.0
    static_segs = [s for s in train_segs if s.kind == "static_hold"]
    mid_forces, top_forces = [], []
    for s in static_segs:
        # Use second half of each hold segment after settling
        m = (s.t >= 0.4 * s.t[-1]) & (np.abs(s.vel_mm_s) < 3.0)
        if not np.any(m):
            continue
        f_act = _effort_to_force_n(axis, s.meas_effort_si[m])
        q_med = float(np.median(s.pos_mm[m]))
        if axis == "z":
            if 20.0 <= q_med <= s.stroke_mm - 60.0:
                mid_forces.extend(f_act.tolist())
            elif q_med > s.stroke_mm - 20.0:
                top_forces.extend(f_act.tolist())
        else:
            if q_med < 80.0:
                top_forces.extend((-f_act).tolist())  # bias pulling outward near retract
    if axis == "z" and mid_forces:
        grav_init = float(np.median(mid_forces))
        if top_forces:
            extra_up_init = max(0.0, float(np.median(top_forces)) - grav_init)

    # --- 1b. Steady-state velocity regression -> coulomb, viscous, posture slope ---
    A_rows, y_rows = [], []
    pos_res, neg_res = [], []
    for s in train_segs:
        if s.kind not in {"micro_vel", "const_vel", "accel_sweep", "legacy_vel"} or len(s.t) < 6:
            continue
        v_ms = s.vel_mm_s * 0.001
        dt = np.gradient(s.t)
        acc = np.gradient(v_ms) / np.maximum(dt, 1e-3)
        q_m = s.pos_mm * 0.001
        mask = (np.abs(v_ms) > 0.003) & (np.abs(acc) < 0.08) & (q_m > 0.04) & (q_m < s.stroke_mm * 0.001 - 0.05)
        if axis == "r":
            mask &= (q_m > 0.145)
        if not np.any(mask):
            continue
        f_net = _effort_to_force_n(axis, s.meas_effort_si[mask]) - grav_init
        r_m = (s.posture_r_mm * 0.001) if axis == "z" else 0.0
        for fi, vi in zip(f_net, v_ms[mask]):
            sgn = 1.0 if vi > 0 else -1.0
            A_rows.append([sgn, vi, sgn * r_m])
            y_rows.append(fi)
            if vi > 0.015 and vi < 0.10:
                pos_res.append(fi)
            elif vi < -0.015 and vi > -0.10:
                neg_res.append(-fi)

    coul_init = 15.5 if axis == "z" else 3.5
    visc_init = 90.0 if axis == "z" else 3.0
    posture_init = 0.0
    has_posture = len({round(s.posture_r_mm, -1) for s in train_segs}) >= 2 and axis == "z"
    if len(A_rows) >= 10:
        A = np.array(A_rows, dtype=float)
        y = np.array(y_rows, dtype=float)
        if not has_posture:
            A = A[:, :2]
        coef, *_ = np.linalg.lstsq(A, y, rcond=None)
        coul_init = max(0.2, float(coef[0]))
        visc_init = max(0.0, float(coef[1]))
        if has_posture:
            posture_init = float(coef[2])

    # --- 1c. Breakaway peak -> static friction ---
    static_peaks = []
    for s in train_segs:
        if s.kind != "micro_vel" or len(s.t) < 6:
            continue
        v_abs = np.abs(s.vel_mm_s)
        f_abs = np.abs(_effort_to_force_n(axis, s.meas_effort_si) - grav_init)
        low = v_abs < 4.0
        if np.any(low):
            static_peaks.append(float(np.percentile(f_abs[low], 90)))
    stat_init = max(coul_init, float(np.median(static_peaks)) if static_peaks else coul_init * 1.35)

    # --- 1d. Effective mass from acceleration transients ---
    acc_x, acc_y = [], []
    for s in train_segs:
        if s.kind not in {"accel_sweep", "const_vel", "legacy_vel"} or len(s.t) < 8:
            continue
        v_ms = s.vel_mm_s * 0.001
        dt = np.gradient(s.t)
        acc = np.gradient(v_ms) / np.maximum(dt, 1e-3)
        q_m = s.pos_mm * 0.001
        mask = (np.abs(acc) > 0.25) & (q_m > 0.025) & (q_m < s.stroke_mm * 0.001 - 0.03)
        if not np.any(mask):
            continue
        f_act = _effort_to_force_n(axis, s.meas_effort_si[mask])
        for fa, vi, ai in zip(f_act, v_ms[mask], acc[mask]):
            f_fr = visc_init * vi + coul_init * math.tanh(vi / 0.002)
            acc_x.append(ai)
            acc_y.append(fa - grav_init - f_fr)
    mass_init = 22.0 if axis == "z" else 6.5
    if len(acc_x) >= 10:
        ax_arr = np.array(acc_x, dtype=float)
        ay_arr = np.array(acc_y, dtype=float)
        denom = float(np.dot(ax_arr, ax_arr))
        if denom > 1e-3:
            m_est = float(np.dot(ax_arr, ay_arr) / denom)
            if 1.0 <= m_est <= 60.0:
                mass_init = m_est

    # --- 1e. Open-loop nonlinear refinement across training windows ---
    win_segs: List[TraceSegment] = []
    for s in train_segs:
        win_segs.extend(_slice_windows(s, win_s=1.5))

    has_end = any(
        (float(np.max(s.pos_mm)) > s.stroke_mm - 50.0 if axis == "z" else float(np.min(s.pos_mm)) < 120.0)
        for s in train_segs
    )
    extra_coul_init = 2.0 if has_end else 0.0

    # Parameter vector: [mass, gravity(if Z), coulomb, static_delta, viscous, extra_coul, extra_up, posture_slope]
    if axis == "z":
        x0 = np.array([mass_init, grav_init, coul_init, max(0.0, stat_init - coul_init), visc_init,
                       extra_coul_init, extra_up_init, posture_init], dtype=float)
        lo = np.array([2.0, 0.0, 0.1, 0.0, 0.0, 0.0, 0.0, -50.0], dtype=float)
        hi = np.array([60.0, 80.0, 80.0, 40.0, 300.0, 30.0, 40.0, 50.0], dtype=float)
    else:
        x0 = np.array([mass_init, 0.0, coul_init, max(0.0, stat_init - coul_init), visc_init,
                       extra_coul_init, 0.0, 0.0], dtype=float)
        lo = np.array([1.0, -1e-4, 0.1, 0.0, 0.0, 0.0, -15.0, -1e-4], dtype=float)
        hi = np.array([30.0, 1e-4, 40.0, 30.0, 150.0, 15.0, 15.0, 1e-4], dtype=float)
    if not has_posture:
        lo[7], hi[7], x0[7] = -1e-6, 1e-6, 0.0
    if not has_end:
        lo[5], hi[5], x0[5] = -1e-6, 1e-6, 0.0
        lo[6], hi[6], x0[6] = -1e-6, 1e-6, 0.0
    x0 = np.clip(x0, lo + 1e-7, hi - 1e-7)

    def unpack(x: np.ndarray) -> Dict[str, float]:
        return {
            "effective_mass_kg": float(x[0]),
            "gravity_n": float(x[1]) if axis == "z" else 0.0,
            "coulomb_friction_n": float(x[2]),
            "static_friction_n": float(x[2] + x[3]),
            "viscous_drag_n_s_m": float(x[4]),
            "stiction_velocity_m_s": 0.005,
            "extra_coulomb_n": float(x[5]),
            "extra_up_n": float(x[6]),
            "posture_coulomb_per_m": float(x[7]) if axis == "z" else 0.0,
            "basket_mass_kg": 0.0,
        }

    def residuals(x: np.ndarray) -> np.ndarray:
        p = unpack(x)
        res = []
        for ws in win_segs:
            p_sim, v_sim = simulate_open_loop_plant(
                ws, p, q0_mm=float(ws.pos_mm[0]), v0_mm_s=float(ws.vel_mm_s[0]), effort_si=ws.meas_effort_si
            )
            res.append((v_sim - ws.vel_mm_s) * 0.001)       # m/s
            res.append((p_sim - ws.pos_mm) * 0.005)         # 5 * m
        return np.concatenate(res) if res else np.zeros(1)

    if win_segs:
        sol = least_squares(residuals, x0, bounds=(lo, hi), loss="soft_l1", f_scale=0.02, max_nfev=45)
        plant = unpack(sol.x)
    else:
        plant = unpack(x0)

    # --- 1f. Basket payload identification (fixed empty-arm dynamics) ---
    basket_fit_segs = [s for s in basket_segs if s.kind in TRAIN_KINDS or s.kind == "basket"]
    if basket_fit_segs:
        basket_wins = [w for s in basket_fit_segs for w in _slice_windows(s, 1.5)]

        def basket_res(xb: np.ndarray) -> np.ndarray:
            pb = dict(plant, basket_mass_kg=float(xb[0]))
            res = []
            for ws in basket_wins:
                p_sim, v_sim = simulate_open_loop_plant(
                    ws, pb, q0_mm=float(ws.pos_mm[0]), v0_mm_s=float(ws.vel_mm_s[0]), effort_si=ws.meas_effort_si
                )
                res.append((v_sim - ws.vel_mm_s) * 0.001)
                res.append((p_sim - ws.pos_mm) * 0.005)
            return np.concatenate(res)

        if basket_wins:
            bsol = least_squares(basket_res, np.array([1.2]), bounds=(np.array([0.0]), np.array([10.0])), loss="soft_l1", f_scale=0.02, max_nfev=25)
            plant["basket_mass_kg"] = float(bsol.x[0])

    diag = _plant_diagnostics(segs, plant, pos_res, neg_res)
    if win_segs:
        names = ("effective_mass_kg", "gravity_n", "coulomb_friction_n", "static_delta_n",
                 "viscous_drag_n_s_m", "extra_coulomb_n", "extra_up_n", "posture_coulomb_per_m")
        diag["active_bounds"] = [name for name, active, span in zip(names, sol.active_mask, hi - lo)
                                 if active and span > 1e-5]
        if basket_fit_segs and basket_wins and bsol.active_mask[0]:
            diag["active_bounds"].append("basket_mass_kg")
    return plant, diag


def _plant_diagnostics(segs, plant, pos_res=(), neg_res=(), act=None):
    def replay(s):
        effort = simulate_stage2_actuator(s, act) if act is not None else s.meas_effort_si
        return simulate_open_loop_plant(
            s, plant, q0_mm=float(s.pos_mm[0]), v0_mm_s=float(s.vel_mm_s[0]), effort_si=effort
        )

    # --- 1g. Reversal backlash diagnostic ---
    backlash_diag = {"measured": False}
    rev_segs = [s for s in segs if s.payload == "empty" and s.kind == "reversal"]
    if rev_segs:
        lags = []
        for rs in rev_segs:
            p_sim, _ = replay(rs)
            lags.append(float(np.percentile(np.abs(p_sim - rs.pos_mm), 95)))
        backlash_diag = {"measured": True, "p95_reversal_pos_err_mm": float(np.median(lags))}

    # --- 1h. Open-loop validation across segments ---
    per_seg = {}
    for s in segs:
        wins = _slice_windows(s, 2.0)
        ve, pe = [], []
        for ws in wins:
            p_sim, v_sim = replay(ws)
            ve.append((v_sim - ws.vel_mm_s) ** 2)
            pe.append((p_sim - ws.pos_mm) ** 2)
        if ve:
            per_seg[s.name] = {
                "kind": s.kind,
                "payload": s.payload,
                "vel_rmse_mm_s": float(math.sqrt(float(np.mean(np.concatenate(ve))))),
                "pos_rmse_mm": float(math.sqrt(float(np.mean(np.concatenate(pe))))),
            }

    seen_vals = [v for v in per_seg.values() if v["kind"] in TRAIN_KINDS]
    unseen_vals = [v for v in per_seg.values() if v["kind"] in HOLDOUT_KINDS]
    diag = {
        "directional_coulomb_diag_n": {
            "pos_med": float(np.median(pos_res)) if pos_res else None,
            "neg_med": float(np.median(neg_res)) if neg_res else None,
        },
        "backlash_diag": backlash_diag,
        "train_vel_rmse_mm_s": float(np.mean([v["vel_rmse_mm_s"] for v in seen_vals])) if seen_vals else None,
        "train_pos_rmse_mm": float(np.mean([v["pos_rmse_mm"] for v in seen_vals])) if seen_vals else None,
        "unseen_vel_rmse_mm_s": float(np.mean([v["vel_rmse_mm_s"] for v in unseen_vals])) if unseen_vals else None,
        "unseen_pos_rmse_mm": float(np.mean([v["pos_rmse_mm"] for v in unseen_vals])) if unseen_vals else None,
        "per_segment": per_seg,
    }
    return diag


def simulate_stage2_actuator(
    seg: TraceSegment,
    act: Dict[str, Any],
    *,
    vel_override_mm_s: Optional[np.ndarray] = None,
    aux_vel_override_si: Optional[np.ndarray] = None,
    cmd_override: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Return Z torque or R current in SI. Direct R uses command-equivalent A."""
    cmd = seg.cmd_out if cmd_override is None else cmd_override
    n = len(cmd)
    out = np.empty(n, dtype=float)
    default_dt = 0.004 if seg.axis == "z" else 0.001
    delay_s = float(act.get("delay_s", act.get("delay_ticks", 0) * default_dt))
    cmd_del_arr = np.interp(seg.t - delay_s, seg.t, cmd) if delay_s > 0.0 else cmd
    tau_s = max(1e-4, act.get("tau_lag_s", 0.002))

    if seg.axis == "z":
        w = seg.aux_vel_si if aux_vel_override_si is None else aux_vel_override_si
        kd_scale = float(seg.params.get("kd_code", 262)) / 262.0
        kd_low = act.get("kd_low", 0.27)
        kd_knee = act.get("kd_knee_rad_s", 0.6)
        kd_high = act.get("kd_high", 0.035)
        cur = float(cmd_del_arr[0]) * 0.001
        out[0] = cur
        for i in range(n):
            cmd_nm = float(cmd_del_arr[i]) * 0.001
            # w is DM velocity (+down). Upward motion has w < 0, damping resists upward motion (-up = +w_up).
            wi = float(w[i])
            aw = abs(wi)
            drag_nm = kd_scale * (kd_low * min(aw, kd_knee) + kd_high * max(aw - kd_knee, 0.0))
            # If w < 0 (moving up), upward torque drops -> subtract drag_nm; if w > 0 (moving down), add drag_nm.
            tau_ss = cmd_nm + (drag_nm if wi > 0.0 else (-drag_nm if wi < 0.0 else 0.0))
            tau_ss = max(-7.8, min(7.8, tau_ss))
            if i > 0:
                dt = max(1e-4, float(seg.t[i] - seg.t[i - 1]))
                alpha = dt / (tau_s + dt)
                cur = cur + alpha * (tau_ss - cur)
            else:
                cur = tau_ss
            out[i] = cur
        return out

    if act.get("model_type") == R_MODEL:
        # Equivalent command in A, not a prediction of the current sensor.
        out[0] = cmd[0] * 0.001
        for i, dt in enumerate(np.diff(seg.t), 1):
            out[i] = out[i - 1] + dt / (act["tau_lag_s"] + dt) * (cmd[i] * 0.001 - out[i - 1])
        return out

    # R axis: M2006 + C610 with bus-voltage back-EMF motoring ceiling
    rpm = seg.aux_vel_si if aux_vel_override_si is None else aux_vel_override_si
    k_e = act.get("k_e_v_per_krpm", 1.8)
    r_eff = max(0.05, act.get("r_eff_ohm", 0.7))
    i_hard = act.get("i_hard_max_a", 10.0)
    cur = 0.0
    for i in range(n):
        i_des = float(cmd_del_arr[i]) * 0.001
        rpm_i = float(rpm[i])
        if i_des * rpm_i > 0.0:  # motoring
            v_b = float(seg.v_bus_v[i]) if i < len(seg.v_bus_v) else 24.0
            i_cap = min(i_hard, max(0.0, (v_b - k_e * abs(rpm_i) / 1000.0) / r_eff))
            i_ss = max(-i_cap, min(i_cap, i_des))
        else:  # braking / plugging
            i_ss = max(-i_hard, min(i_hard, i_des))
        if i > 0:
            dt = max(1e-4, float(seg.t[i] - seg.t[i - 1]))
            alpha = dt / (tau_s + dt)
            cur = cur + alpha * (i_ss - cur)
        else:
            cur = i_ss
        out[i] = cur
    return out


def identify_stage2_actuator(axis: str, segs: List[TraceSegment]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    train_segs = [s for s in segs if s.kind in TRAIN_KINDS]
    if not train_segs:
        raise ValueError(f"No training segments available for Stage 2 {axis} identification")

    best_act: Dict[str, float] = {}
    best_cost = float("inf")
    if axis == "z":
        for delay_s in (0.0, 0.004):
            x0 = np.array([0.27, 0.60, 0.035, 0.003], dtype=float)
            lo = np.array([0.0, 0.1, 0.0, 0.0002], dtype=float)
            hi = np.array([2.0, 5.0, 0.5, 0.050], dtype=float)

            def res_z(x: np.ndarray) -> np.ndarray:
                act = {"delay_s": delay_s, "kd_low": float(x[0]), "kd_knee_rad_s": float(x[1]),
                       "kd_high": float(x[2]), "tau_lag_s": float(x[3])}
                return np.concatenate([
                    simulate_stage2_actuator(s, act) - s.meas_effort_si for s in train_segs
                ])

            sol = least_squares(res_z, x0, bounds=(lo, hi), loss="soft_l1", f_scale=0.05, max_nfev=40)
            cost = float(np.mean(res_z(sol.x) ** 2))
            if cost < best_cost:
                best_cost = cost
                names = ("kd_low", "kd_knee_rad_s", "kd_high", "tau_lag_s")
                active_bounds = [name for name, active in zip(names, sol.active_mask) if active]
                best_act = {
                    "delay_s": delay_s, "kd_low": float(sol.x[0]),
                    "kd_knee_rad_s": float(sol.x[1]), "kd_high": float(sol.x[2]),
                    "tau_lag_s": float(sol.x[3]),
                }
    else:
        lo = np.array([0.1, 0.08, 0.0002], dtype=float)
        hi = np.array([4.5, 5.0, 0.040], dtype=float)
        seeds = [
            np.array([2.15, 1.15, 0.003], dtype=float),
            np.array([1.7, 0.7, 0.002], dtype=float),
            np.array([2.5, 1.6, 0.003], dtype=float),
        ]
        # Estimate initial (k_e, r_eff) from motoring samples where current falls below cmd
        rows_b, rhs_b = [], []
        for s in train_segs:
            i_des = s.cmd_out * 0.001
            sat_m = (i_des * s.aux_vel_si > 0.0) & (np.abs(s.aux_vel_si) > 2500.0) & (np.abs(s.meas_effort_si) < 0.85 * np.abs(i_des))
            for k in np.nonzero(sat_m)[0]:
                rows_b.append([abs(float(s.aux_vel_si[k])) / 1000.0, abs(float(s.meas_effort_si[k]))])
                rhs_b.append(float(s.v_bus_v[k]) if k < len(s.v_bus_v) else 24.0)
        if len(rows_b) >= 4:
            coef, *_ = np.linalg.lstsq(np.array(rows_b), np.array(rhs_b), rcond=None)
            seed_est = np.clip(np.array([float(coef[0]), float(coef[1]), 0.003], dtype=float), lo + 1e-4, hi - 1e-4)
            seeds.insert(0, seed_est)

        for delay_s in (0.0, 0.001):
            def res_r(x: np.ndarray) -> np.ndarray:
                act = {"delay_s": delay_s, "k_e_v_per_krpm": float(x[0]),
                       "r_eff_ohm": float(x[1]), "tau_lag_s": float(x[2]), "i_hard_max_a": 10.0}
                return np.concatenate([
                    simulate_stage2_actuator(s, act) - s.meas_effort_si for s in train_segs
                ])

            for x0 in seeds:
                sol = least_squares(res_r, x0, bounds=(lo, hi), loss="soft_l1", f_scale=0.10, max_nfev=40)
                cost = float(np.mean(res_r(sol.x) ** 2))
                if cost < best_cost:
                    best_cost = cost
                    best_act = {
                        "delay_s": delay_s, "k_e_v_per_krpm": float(sol.x[0]),
                        "r_eff_ohm": float(sol.x[1]), "tau_lag_s": float(sol.x[2]),
                        "i_hard_max_a": 10.0,
                    }

    diag = _actuator_diagnostics(axis, segs, best_act)
    if axis == "z":
        diag["active_bounds"] = active_bounds
    return best_act, diag


def _actuator_diagnostics(axis, segs, best_act):
    per_seg = {}
    scale_unit = 1000.0  # report in mNm / mA
    for s in segs:
        pred = simulate_stage2_actuator(s, best_act)
        err = (pred - s.meas_effort_si) * scale_unit
        per_seg[s.name] = {
            "kind": s.kind,
            "effort_rmse": float(math.sqrt(float(np.mean(err ** 2)))),
            "peak_abs_err": float(np.max(np.abs(err))),
        }
    seen_vals = [v["effort_rmse"] for v in per_seg.values() if v["kind"] in TRAIN_KINDS]
    unseen_vals = [v["effort_rmse"] for v in per_seg.values() if v["kind"] in HOLDOUT_KINDS]
    diag = {
        "unit": "mNm" if axis == "z" else "mA",
        "train_effort_rmse": float(np.mean(seen_vals)) if seen_vals else None,
        "unseen_effort_rmse": float(np.mean(unseen_vals)) if unseen_vals else None,
        "per_segment": per_seg,
    }
    return diag


def simulate_stage3_closed_loop(
    core: CServoCore,
    seg: TraceSegment,
    plant: Dict[str, float],
    act: Dict[str, Any],
) -> Dict[str, np.ndarray]:
    """Stage 3: Run shared axis_servo.c closed-loop with Stage 2 actuator + Stage 1 plant at 1 ms."""
    n = len(seg.t)
    dt_sim = 0.001
    ctrl_period_ms = 4 if seg.axis == "z" else 1
    params = core.make(
        seg.params,
        seg.params.get("min_mm", -400.0) - seg.origin_mm,
        seg.params.get("max_mm", 400.0) - seg.origin_mm,
    )
    state = CServoCore.State()
    pos_init = float(seg.pos_mm[0])
    vel_init = float(seg.vel_mm_s[0])
    core.reset(state, pos_init)
    if not seg.is_legacy:
        state.cmd = float(seg.cmd_out[0])
        state.integral = float(seg.integral[0])
        state.ref_mm = float(seg.ref_pos_mm[0])

    q = pos_init * 0.001
    v = vel_init * 0.001
    stroke_m = seg.stroke_mm * 0.001
    travel_scale = plant.get("travel_per_rpm_distance", 1.0)
    m_eff = max(0.5, plant["effective_mass_kg"] + (plant.get("basket_mass_kg", 0.0) if seg.payload == "basket" else 0.0))
    g_n = plant.get("gravity_n", 0.0) + (plant.get("basket_mass_kg", 0.0) * G_ACCEL if (seg.axis == "z" and seg.payload == "basket") else 0.0)
    posture_r_m = (seg.posture_r_mm * 0.001) if seg.axis == "z" else 0.0

    z_prev_mm = pos_init
    z_vel_est = vel_init
    cmd_hist = [float(state.cmd)]
    command_equivalent = seg.axis == "r" and act.get("model_type") == R_MODEL
    eff_cur = state.cmd * 0.001 if command_equivalent else float(seg.meas_effort_si[0])
    ctrl_dt_s = ctrl_period_ms * 0.001
    delay_s = float(act.get("delay_s", act.get("delay_ticks", 0) * ctrl_dt_s))
    delay = int(round(delay_s / ctrl_dt_s))
    tau_s = act["tau_lag_s"] if command_equivalent else max(1e-4, act.get("tau_lag_s", 0.002))
    kd_scale = float(seg.params.get("kd_code", 262)) / 262.0

    sim_pos = np.empty(n, dtype=float)
    sim_vel = np.empty(n, dtype=float)
    sim_cmd = np.empty(n, dtype=float)
    sim_meas = np.empty(n, dtype=float)
    sim_vref = np.empty(n, dtype=float)
    sim_integ = np.empty(n, dtype=float)

    sim_pos[0] = pos_init
    sim_vel[0] = vel_init
    sim_cmd[0] = float(state.cmd)
    sim_meas[0] = eff_cur
    sim_vref[0] = float(state.v_ref)
    sim_integ[0] = float(state.integral)

    ms_tick = 0
    for i in range(1, n):
        t_start = float(seg.t[i - 1])
        t_end = float(seg.t[i])
        n_ms = max(1, int(round((t_end - t_start) / dt_sim)))
        dt = (t_end - t_start) / n_ms if t_end > t_start else dt_sim

        # Zero-order hold of host target / mode from sample i-1 (or sample i)
        idx_h = i - 1
        mode_i = int(seg.mode[idx_h])
        tgt_i = float(seg.target[idx_h])
        if seg.axis == "r" and not command_equivalent:
            vbus_i = float(seg.v_bus_v[idx_h])

        for _ in range(n_ms):
            pos_mm = q * 1000.0
            vel_mm_s = v * 1000.0
            lim_i = (1 if pos_mm <= 0.3 else 0) | (2 if pos_mm >= seg.stroke_mm - 0.3 else 0)

            if seg.axis == "z":
                if ms_tick % ctrl_period_ms == 0:
                    if ms_tick > 0:
                        z_vel_est += 0.4 * ((pos_mm - z_prev_mm) / 0.004 - z_vel_est)
                    z_prev_mm = pos_mm
                    cmd_val = core.step(params, state, mode_i, tgt_i, pos_mm, z_vel_est, lim_i)
                    cmd_hist.append(float(cmd_val))
            else:
                vel_q = round(vel_mm_s / R_MM_S_PER_ROTOR_RPM) * R_MM_S_PER_ROTOR_RPM
                cmd_val = core.step(params, state, mode_i, tgt_i, pos_mm, vel_q, lim_i)
                cmd_hist.append(float(cmd_val))

            delayed_idx = max(0, len(cmd_hist) - 1 - delay)
            cmd_del = cmd_hist[delayed_idx]
            if seg.axis == "z":
                w_dm = -v / Z_TRAVEL_M_PER_RAD
                aw = abs(w_dm)
                drag_nm = kd_scale * (
                    act.get("kd_low", 0.27) * min(aw, act.get("kd_knee_rad_s", 0.6))
                    + act.get("kd_high", 0.035) * max(aw - act.get("kd_knee_rad_s", 0.6), 0.0)
                )
                tau_ss = cmd_del * 0.001 + (drag_nm if w_dm > 0.0 else (-drag_nm if w_dm < 0.0 else 0.0))
                tau_ss = max(-7.8, min(7.8, tau_ss))
                eff_cur += (dt / (tau_s + dt)) * (tau_ss - eff_cur)
                f_act = eff_cur * (Z_EFFICIENCY / Z_TRAVEL_M_PER_RAD)
            elif command_equivalent:
                eff_cur += dt / (tau_s + dt) * (cmd_del * 0.001 - eff_cur)
                f_act = eff_cur * R_N_PER_A
            else:
                rpm_ext = vel_mm_s / R_MM_S_PER_ROTOR_RPM
                i_des = cmd_del * 0.001
                i_hard = act.get("i_hard_max_a", 10.0)
                if i_des * rpm_ext > 0.0:
                    i_cap = min(i_hard, max(0.0, (vbus_i - act.get("k_e_v_per_krpm", 1.7) * abs(rpm_ext) / 1000.0) / max(0.05, act.get("r_eff_ohm", 0.7))))
                    i_ss = max(-i_cap, min(i_cap, i_des))
                else:
                    i_ss = max(-i_hard, min(i_hard, i_des))
                eff_cur += (dt / (tau_s + dt)) * (i_ss - eff_cur)
                f_act = eff_cur * (R_KT_NM_PER_A * R_EFFICIENCY / R_TRAVEL_M_PER_RAD)

            f_res = _resist_force(seg.axis, q, v, stroke_m, posture_r_m, plant)
            acc = (f_act - g_n - f_res) / m_eff
            v_next = v + acc * dt
            q_next = q + v_next * dt * travel_scale
            if q_next < 0.0:
                q_next = 0.0
                if v_next < 0.0:
                    v_next = 0.0
            elif q_next > stroke_m:
                q_next = stroke_m
                if v_next > 0.0:
                    v_next = 0.0
            q, v = q_next, v_next
            ms_tick += 1

        sim_pos[i] = q * 1000.0
        sim_vel[i] = v * 1000.0
        sim_cmd[i] = float(state.cmd)
        sim_meas[i] = eff_cur
        sim_vref[i] = float(state.v_ref)
        sim_integ[i] = float(state.integral)

    return {
        "pos_mm": sim_pos,
        "vel_mm_s": sim_vel,
        "cmd_out": sim_cmd,
        "meas_effort_si": sim_meas,
        "v_ref_mm_s": sim_vref,
        "integral": sim_integ,
    }


def evaluate_stage3(
    core: CServoCore,
    axis: str,
    segs: List[TraceSegment],
    plant: Dict[str, float],
    act: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, np.ndarray]]]:
    per_seg = {}
    traces: Dict[str, Dict[str, np.ndarray]] = {}
    for s in segs:
        sim = simulate_stage3_closed_loop(core, s, plant, act)
        traces[s.name] = sim
        per_seg[s.name] = {
            "kind": s.kind,
            "payload": s.payload,
            "pos_rmse_mm": float(math.sqrt(float(np.mean((sim["pos_mm"] - s.pos_mm) ** 2)))),
            "vel_rmse_mm_s": float(math.sqrt(float(np.mean((sim["vel_mm_s"] - s.vel_mm_s) ** 2)))),
            "v_ref_rmse_mm_s": float(math.sqrt(float(np.mean((sim["v_ref_mm_s"] - s.v_ref_mm_s) ** 2)))),
            "cmd_rmse": float(math.sqrt(float(np.mean((sim["cmd_out"] - s.cmd_out) ** 2)))),
            "meas_rmse": float(math.sqrt(float(np.mean(((sim["meas_effort_si"] - s.meas_effort_si) * 1000.0) ** 2)))),
            "integral_rmse": float(math.sqrt(float(np.mean((sim["integral"] - s.integral) ** 2)))),
        }
    all_vals = list(per_seg.values())
    unseen_vals = [v for v in all_vals if v["kind"] in HOLDOUT_KINDS]
    is_legacy = any(s.is_legacy for s in segs)
    unseen_evaluated = bool(unseen_vals)
    vel_thresh = 75.0 if is_legacy else 35.0
    pos_thresh = 25.0 if is_legacy else 6.0
    mean_vel = float(np.mean([v["vel_rmse_mm_s"] for v in all_vals])) if all_vals else 0.0
    mean_pos = float(np.mean([v["pos_rmse_mm"] for v in all_vals])) if all_vals else 0.0
    unseen_vel = float(np.mean([v["vel_rmse_mm_s"] for v in unseen_vals])) if unseen_evaluated else None
    unseen_pos = float(np.mean([v["pos_rmse_mm"] for v in unseen_vals])) if unseen_evaluated else None
    if unseen_evaluated:
        gate_pass = bool(unseen_vel <= vel_thresh and unseen_pos <= pos_thresh)
    elif is_legacy:
        gate_pass = bool(mean_vel <= vel_thresh and mean_pos <= pos_thresh)
    else:
        gate_pass = False
    summary = {
        "gate_pass": gate_pass,
        "unseen_evaluated": unseen_evaluated,
        "vel_thresh_mm_s": vel_thresh,
        "pos_thresh_mm": pos_thresh,
        "mean_vel_rmse_mm_s": mean_vel,
        "mean_pos_rmse_mm": mean_pos,
        "unseen_vel_rmse_mm_s": unseen_vel,
        "unseen_pos_rmse_mm": unseen_pos,
        "per_segment": per_seg,
    }
    return summary, traces


def _svg_plot(title: str, t: np.ndarray, series: List[Tuple[str, np.ndarray, str, str]], width: int = 880, height: int = 210) -> str:
    pad_l, pad_r, pad_t, pad_b = 54, 16, 28, 24
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    t_max = max(1e-3, float(t[-1] - t[0]))
    vals = np.concatenate([y for _, y, _, _ in series if len(y)])
    y_min, y_max = float(np.min(vals)), float(np.max(vals))
    if y_max - y_min < 1e-3:
        y_min -= 1.0
        y_max += 1.0
    margin = 0.08 * (y_max - y_min)
    y_min -= margin
    y_max += margin

    step = max(1, len(t) // 250)
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" xmlns="http://www.w3.org/2000/svg">']
    parts.append(f'<text x="{pad_l}" y="18" fill="#e2e8f0" font-size="13" font-family="sans-serif">{html.escape(title)}</text>')
    for i in range(5):
        yg = pad_t + ph * i / 4.0
        yv = y_max - (y_max - y_min) * i / 4.0
        parts.append(f'<line x1="{pad_l}" y1="{yg:.1f}" x2="{width - pad_r}" y2="{yg:.1f}" stroke="#334155" stroke-width="1"/>')
        parts.append(f'<text x="4" y="{yg + 4:.1f}" fill="#94a3b8" font-size="11" font-family="sans-serif">{yv:.1f}</text>')
    lx = width - 290
    for name, y, color, dash in series:
        pts = []
        for k in range(0, len(t), step):
            xk = pad_l + pw * ((float(t[k] - t[0])) / t_max)
            yk = pad_t + ph * (1.0 - (float(y[k]) - y_min) / (y_max - y_min))
            pts.append(f"{xk:.1f},{yk:.1f}")
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        parts.append(f'<polyline fill="none" stroke="{color}" stroke-width="2"{dash_attr} points="{" ".join(pts)}"/>')
        parts.append(f'<rect x="{lx}" y="7" width="10" height="10" fill="{color}"/>')
        parts.append(f'<text x="{lx + 14}" y="16" fill="#cbd5e1" font-size="11" font-family="sans-serif">{html.escape(name)}</text>')
        lx += 98
    parts.append("</svg>")
    return "\n".join(parts)


def render_html(
    out_path: Path,
    model_report: Dict[str, Any],
    val_report: Dict[str, Any],
    segs_by_axis: Dict[str, List[TraceSegment]],
    stage3_traces: Dict[str, Dict[str, Dict[str, np.ndarray]]],
) -> None:
    cards = []
    plots = []
    rows = []
    for axis in ("z", "r"):
        if axis not in val_report:
            continue
        s1 = val_report[axis]["stage1_physics"]
        s2 = val_report[axis]["stage2_actuator"]
        s3 = val_report[axis]["stage3_closed_loop"]
        axis_model = model_report[f"{axis}_axis"]
        p, act = axis_model["plant"], axis_model["actuator"]
        direct = axis_model.get("model_type") == R_MODEL
        effort_label = "feedback gap" if direct else "eff RMSE"
        if direct:
            plots.append(
                f'<p>R command_equivalent · nominal {R_N_PER_A:g} N/A · '
                f'extend/retract drag {p["viscous_drag_extend_n_s_m"]:.3f}/{p["viscous_drag_retract_n_s_m"]:.3f} N·s/m · '
                f'lag {1000 * act["tau_lag_s"]:.3f} ms · travel/RPM distance {p["travel_per_rpm_distance"]:.6f}. '
                'Stage 1 uses lagged commands. Stage 2 shows the RMS gap to current feedback for reference only.</p>'
            )
        cards.append(
            f'<div class="card"><div class="lbl">{axis.upper()} Stage1 Plant (unseen/all vel)</div>'
            f'<div class="val">{(s1["unseen_vel_rmse_mm_s"] or s1["train_vel_rmse_mm_s"] or 0.0):.1f} mm/s</div>'
            f'<div class="sub">m_eff={p["effective_mass_kg"]:.2f} kg, Fc={p["coulomb_friction_n"]:.2f} N</div></div>'
        )
        u_vel = s3["unseen_vel_rmse_mm_s"] if s3["unseen_evaluated"] else s3["mean_vel_rmse_mm_s"]
        u_pos = s3["unseen_pos_rmse_mm"] if s3["unseen_evaluated"] else s3["mean_pos_rmse_mm"]
        lbl_tag = "unseen" if s3["unseen_evaluated"] else "all (no unseen)"
        cards.append(
            f'<div class="card"><div class="lbl">{axis.upper()} Stage2/3 Closed-Loop ({lbl_tag})</div>'
            f'<div class="val">{u_vel:.1f} mm/s | {u_pos:.2f} mm</div>'
            f'<div class="sub">{effort_label}={s2["train_effort_rmse"] or 0.0:.1f} {s2["unit"]} | gate={"PASS" if s3["gate_pass"] else "FAIL"}</div></div>'
        )
        segs = segs_by_axis.get(axis, [])
        rep_seg = next((s for s in segs if s.kind in HOLDOUT_KINDS), segs[0] if segs else None)
        if rep_seg is not None:
            eff_pred = simulate_stage2_actuator(rep_seg, act)
            _, v_ol = simulate_open_loop_plant(
                rep_seg, p, q0_mm=float(rep_seg.pos_mm[0]), v0_mm_s=float(rep_seg.vel_mm_s[0]),
                effort_si=eff_pred if direct else rep_seg.meas_effort_si
            )
            cl = stage3_traces[axis][rep_seg.name]
            plots.append('<div class="box">' + _svg_plot(f"{axis.upper()} Stage 1 Open-Loop Velocity [mm/s] ({rep_seg.name})", rep_seg.t, [
                ("Real", rep_seg.vel_mm_s, "#38bdf8", ""),
                ("Stage1 Sim", v_ol, "#34d399", "5,4"),
            ]) + "</div>")
            plots.append('<div class="box">' + _svg_plot(f"{axis.upper()} Stage 2 Effort ({rep_seg.name})", rep_seg.t, [
                ("Real Meas", rep_seg.meas_effort_si * 1000.0, "#38bdf8", ""),
                ("Equiv. cmd" if direct else "Stage2 Sim", eff_pred * 1000.0, "#f59e0b", "5,4"),
            ]) + "</div>")
            plots.append('<div class="box">' + _svg_plot(f"{axis.upper()} Stage 3 Closed-Loop Position [mm] ({rep_seg.name})", rep_seg.t, [
                ("Real Pos", rep_seg.pos_mm, "#38bdf8", ""),
                ("Stage3 Sim", cl["pos_mm"], "#a78bfa", "5,4"),
            ]) + "</div>")
        for seg_name, metrics in s3["per_segment"].items():
            s1_m = s1["per_segment"].get(seg_name, {})
            s2_m = s2["per_segment"].get(seg_name, {})
            s1_vel = f"{s1_m['vel_rmse_mm_s']:.1f}" if s1_m else "—"
            s2_eff = f"{s2_m['effort_rmse']:.1f}" if s2_m else "—"
            rows.append(
                f"<tr><td>{axis.upper()}</td><td>{html.escape(seg_name)}</td><td>{html.escape(metrics['kind'])}</td>"
                f"<td>{s1_vel}</td><td>{s2_eff}</td>"
                f"<td>{metrics['vel_rmse_mm_s']:.1f}</td>"
                f"<td>{metrics['pos_rmse_mm']:.2f}</td></tr>"
            )

    doc = f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>Upper Z/R 3-Stage SysID Report</title>
<style>
body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0; margin: 20px; max-width: 980px; }}
h1 {{ font-size: 20px; margin: 0 0 8px; }}
p {{ color: #94a3b8; font-size: 13px; margin: 0 0 16px; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; margin-bottom: 16px; }}
.card {{ background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 10px 14px; }}
.card .lbl {{ font-size: 12px; color: #94a3b8; }}
.card .val {{ font-size: 18px; font-weight: 700; color: #38bdf8; margin-top: 2px; }}
.card .sub {{ font-size: 12px; color: #34d399; margin-top: 2px; }}
.box {{ background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 12px; margin-bottom: 14px; }}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
th, td {{ border-bottom: 1px solid #334155; padding: 6px 8px; text-align: right; }}
th:first-child, td:first-child, th:nth-child(2), td:nth-child(2), th:nth-child(3), td:nth-child(3) {{ text-align: left; }}
th {{ color: #94a3b8; }}
</style></head><body>
<h1>Upper Body Z/R 3-Stage System Identification &amp; Validation</h1>
<p>Stage 1 (Physics Open-Loop) / Stage 2 (Actuator Dynamics) / Stage 3 (Shared axis_servo.c Closed-Loop)</p>
<div class="grid">{"".join(cards)}</div>
{"".join(plots)}
<div class="box"><table>
<thead><tr><th>Axis</th><th>Segment</th><th>Kind</th><th>S1 Vel RMSE</th><th>S2 RMS gap</th><th>S3 Vel RMSE</th><th>S3 Pos RMSE</th></tr></thead>
<tbody>{"".join(rows)}</tbody>
</table></div></body></html>"""
    out_path.write_text(doc)


def run_identification(segments: List[TraceSegment], out_dir: Path, build_dir: Optional[Path] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    own_tmp = None
    if build_dir is None:
        own_tmp = tempfile.TemporaryDirectory()
        build_dir = Path(own_tmp.name)
    try:
        core = CServoCore(build_dir)
        segs_by_axis = {ax: [s for s in segments if s.axis == ax] for ax in ("z", "r") if any(s.axis == ax for s in segments)}

        model_report: Dict[str, Any] = {
            "core_sha256_12": core.sha,
            "is_legacy": any(s.is_legacy for s in segments),
        }
        val_report: Dict[str, Any] = {}
        stage3_traces: Dict[str, Dict[str, Dict[str, np.ndarray]]] = {}

        for ax, ax_segs in segs_by_axis.items():
            # The sparse 12/16 legacy logs retain their measured-effort diagnostic.
            direct = ax == "r" and not all(s.is_legacy for s in ax_segs)
            if direct:
                plant, act, s1_diag, s2_diag = identify_r_command_equivalent(ax_segs)
            else:
                plant, s1_diag = identify_stage1_physics(ax, ax_segs)
                act, s2_diag = identify_stage2_actuator(ax, ax_segs)
            s3_diag, s3_tr = evaluate_stage3(core, ax, ax_segs, plant, act)
            model_report[f"{ax}_axis"] = {"plant": plant, "actuator": act}
            if direct:
                model_report["r_axis"]["model_type"] = R_MODEL
            val_report[ax] = {
                "stage1_physics": s1_diag,
                "stage2_actuator": s2_diag,
                "stage3_closed_loop": s3_diag,
            }
            stage3_traces[ax] = s3_tr

        # Candidate patch for upper_actuators.json (never overwrites automatically)
        patch: Dict[str, Any] = {}
        if "z_axis" in model_report:
            zp = model_report["z_axis"]["plant"]
            patch["z"] = {
                "armature": round(max(0.0, zp["effective_mass_kg"] - 3.751847), 3),
                "viscous_drag": round(zp["viscous_drag_n_s_m"], 3),
                "coulomb_friction_n": round(zp["coulomb_friction_n"], 3),
                "static_friction_n": round(zp["static_friction_n"], 3),
                "posture_coulomb_per_m": round(zp["posture_coulomb_per_m"], 3),
                "basket_mass_kg": round(zp["basket_mass_kg"], 3),
            }
        if "r_axis" in model_report:
            rp = model_report["r_axis"]["plant"]
            patch["r"] = {
                "armature": round(max(0.0, rp["effective_mass_kg"] - 1.998070), 3),
                "viscous_drag": round(rp["viscous_drag_n_s_m"], 3),
                "coulomb_friction_n": round(rp["coulomb_friction_n"], 3),
                "static_friction_n": round(rp["static_friction_n"], 3),
                "basket_mass_kg": round(rp["basket_mass_kg"], 3),
            }
            if model_report["r_axis"].get("model_type") == R_MODEL:
                patch["r"].update(
                    model_type=R_MODEL,
                    viscous_drag_extend=round(rp["viscous_drag_extend_n_s_m"], 3),
                    viscous_drag_retract=round(rp["viscous_drag_retract_n_s_m"], 3),
                    bias_n=rp["bias_n"],
                    tau_lag_s=model_report["r_axis"]["actuator"]["tau_lag_s"],
                    travel_per_rpm_distance=rp["travel_per_rpm_distance"],
                )
        model_report["candidate_upper_actuators_patch"] = patch

        (out_dir / "identified_model.json").write_text(json.dumps(model_report, indent=2, allow_nan=False) + "\n")
        (out_dir / "validation_report.json").write_text(json.dumps(val_report, indent=2, allow_nan=False) + "\n")
        render_html(out_dir / "comparison.html", model_report, val_report, segs_by_axis, stage3_traces)
        return model_report, val_report
    finally:
        if own_tmp is not None:
            own_tmp.cleanup()


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--input", type=Path, help="SysID dataset directory (run_manifest.json + traces/)")
    src.add_argument("--legacy-dir", type=Path, help="12/16 real logs directory for baseline diagnostic")
    ap.add_argument("--extra-input", type=Path, action="append", default=[], help="Additional dataset dirs (e.g. basket/holdout)")
    ap.add_argument("--output", required=True, type=Path)
    return ap.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    if args.input is not None:
        segments = load_sysid_dataset(args.input, ds_tag="main_")
        for idx, extra in enumerate(args.extra_input, 1):
            segments.extend(load_sysid_dataset(extra, ds_tag=f"extra{idx}_"))
    else:
        segments = load_legacy_dataset(args.legacy_dir)
    if not segments:
        raise RuntimeError("No valid segments loaded")
    model_report, val_report = run_identification(segments, args.output)
    summary = {
        ax: {
            "effective_mass_kg": round(model_report[f"{ax}_axis"]["plant"]["effective_mass_kg"], 3),
            "coulomb_n": round(model_report[f"{ax}_axis"]["plant"]["coulomb_friction_n"], 3),
            "viscous": round(model_report[f"{ax}_axis"]["plant"]["viscous_drag_n_s_m"], 3),
            "s3_unseen_vel_rmse": None if val_report[ax]["stage3_closed_loop"]["unseen_vel_rmse_mm_s"] is None else round(val_report[ax]["stage3_closed_loop"]["unseen_vel_rmse_mm_s"], 2),
            "s3_unseen_pos_rmse": None if val_report[ax]["stage3_closed_loop"]["unseen_pos_rmse_mm"] is None else round(val_report[ax]["stage3_closed_loop"]["unseen_pos_rmse_mm"], 2),
            "s3_mean_vel_rmse": round(val_report[ax]["stage3_closed_loop"]["mean_vel_rmse_mm_s"], 2),
            "unseen_evaluated": val_report[ax]["stage3_closed_loop"]["unseen_evaluated"],
            "gate_pass": val_report[ax]["stage3_closed_loop"]["gate_pass"],
        }
        for ax in ("z", "r") if ax in val_report
    }
    print(json.dumps(summary, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
