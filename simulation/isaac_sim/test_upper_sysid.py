#!/usr/bin/env python3
"""Synthetic recovery & 3-stage validation tests for simulation/isaac_sim/upper_sysid.py."""

import csv
from dataclasses import replace
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import upper_sysid as sysid
from upper_actuator import Actuators


TRACE_HEADER = [
    "sample_idx", "mcu_t_s", "dt_us", "seg_id", "axis", "mode", "lim",
    "sat", "slew", "hold", "limit_clamp", "fb_fresh",
    "pos_counts", "raw_pos_mm", "pos_mm", "target", "v_ref_mm_s",
    "vel_mm_s", "aux_vel", "cmd_out", "meas_out", "integral", "ref_pos_mm",
]

Z_COUNTS_PER_MM = 1201154.0 / 358.75
R_MM_PER_COUNT = 0.00038352431

TRUE_Z_PLANT = {
    "effective_mass_kg": 18.5,
    "gravity_n": 21.0,
    "coulomb_friction_n": 12.0,
    "static_friction_n": 16.0,
    "viscous_drag_n_s_m": 55.0,
    "stiction_velocity_m_s": 0.005,
    "extra_coulomb_n": 0.0,
    "extra_up_n": 0.0,
    "posture_coulomb_per_m": 18.0,
    "basket_mass_kg": 1.8,
}
TRUE_Z_ACT = {"delay_ticks": 1, "kd_low": 0.25, "kd_knee_rad_s": 0.60, "kd_high": 0.04, "tau_lag_s": 0.004}

TRUE_R_PLANT = {
    "effective_mass_kg": 6.2,
    "gravity_n": 0.0,
    "coulomb_friction_n": 4.0,
    "static_friction_n": 5.5,
    "viscous_drag_n_s_m": 8.0,
    "stiction_velocity_m_s": 0.005,
    "extra_coulomb_n": 0.0,
    "extra_up_n": 0.0,
    "posture_coulomb_per_m": 0.0,
    "basket_mass_kg": 1.8,
}
TRUE_R_ACT = {"delay_ticks": 1, "k_e_v_per_krpm": 2.2, "r_eff_ohm": 1.2, "tau_lag_s": 0.003, "i_hard_max_a": 10.0}

BASE_Z_MCU = {
    "mode": 4, "max_torque": 2500, "max_speed": 28000, "max_vel": 3500, "ff_up": 340,
    "kp_vel": 18, "ki_vel": 60, "kp_pos": 40, "kd": 200, "min_pos": -4000, "max_pos": 4000,
    "watchdog": 600, "limit_policy": 1, "slew": 14000, "coulomb": 200,
    "accel": 1400, "coulomb_band": 0, "ka": 0, "coulomb_min": 20,
    "deadband_mm": 0, "deadband_vel": 0, "deadband_decay": 980,
}
BASE_R_MCU = {
    "mode": 4, "imax": 3500, "max_rpm": 11000, "vmax": 4800, "ff": 0,
    "kp_vel": 100, "ki_vel": 25, "kp_pos": 50, "min_pos": -4000, "max_pos": 4000,
    "watchdog": 600, "limit_policy": 1, "slew": 22000, "dir_sign": -1, "limit_swap": 0, "coulomb": 380,
    "accel": 1500, "coulomb_band": 0, "ka": 0, "coulomb_min": 20,
    "deadband_mm": 0, "deadband_vel": 0, "deadband_decay": 950,
}


def _synth_capture(
    core: sysid.CServoCore,
    axis: str,
    plant: Dict[str, float],
    act: Dict[str, float],
    mcu_base: Dict[str, int],
    *,
    q0_mm: float,
    posture_z_mm: float,
    posture_r_mm: float,
    payload: str,
    stroke_mm: float,
    v_bus_v: float,
    schedule: List[Tuple[int, str, str, int, Dict[str, int], List[Tuple[float, float]]]],
) -> Tuple[List[List[Any]], List[Dict[str, Any]]]:
    """Simulate a synthetic MCU capture at 1 ms using shared axis_servo.c + planted dynamics."""
    ctrl_period_ms = 4 if axis == "z" else 1
    q = q0_mm * 0.001
    v = 0.0
    m_eff = plant["effective_mass_kg"] + (plant["basket_mass_kg"] if payload == "basket" else 0.0)
    g_n = plant["gravity_n"] + (plant["basket_mass_kg"] * sysid.G_ACCEL if (axis == "z" and payload == "basket") else 0.0)
    post_r_m = posture_r_mm * 0.001 if axis == "z" else 0.0
    stroke_m = stroke_mm * 0.001

    state = sysid.CServoCore.State()
    core.reset(state, q0_mm)
    eff_cur = (g_n * sysid.Z_TRAVEL_M_PER_RAD / sysid.Z_EFFICIENCY) if axis == "z" else 0.0
    cmd_hist = [eff_cur * 1000.0]
    state.cmd = eff_cur * 1000.0
    z_prev_mm = q0_mm
    z_vel_est = 0.0

    delay = int(act["delay_ticks"])
    tau_s = act["tau_lag_s"]
    kd_scale = float(mcu_base.get("kd", 200)) / 262.0

    rows: List[List[Any]] = []
    sub_meta: List[Dict[str, Any]] = []
    ms_tick = 0
    sample_idx = 0
    prev_sample_t = 0.0

    for seg_id, seg_name, kind, mode, overrides, phases in schedule:
        rb = dict(mcu_base)
        rb.update(overrides)
        rb["mode"] = mode
        gdict = sysid._z_params_from_mcu_dict(rb) if axis == "z" else sysid._r_params_from_mcu_dict(rb)
        params = core.make(gdict, gdict["min_mm"], gdict["max_mm"])
        seg_t0 = ms_tick * 0.001
        for tgt_val, dur_s in phases:
            n_ms = int(round(dur_s * 1000))
            for _ in range(n_ms):
                pos_mm = q * 1000.0
                vel_mm_s = v * 1000.0
                lim_i = (1 if pos_mm <= 0.3 else 0) | (2 if pos_mm >= stroke_mm - 0.3 else 0)

                if axis == "z":
                    if ms_tick % 4 == 0:
                        if ms_tick > 0:
                            z_vel_est += 0.4 * ((pos_mm - z_prev_mm) / 0.004 - z_vel_est)
                        z_prev_mm = pos_mm
                        cmd_val = core.step(params, state, mode, tgt_val, pos_mm, z_vel_est, lim_i)
                        cmd_hist.append(float(cmd_val))
                        vel_obs = z_vel_est
                        is_sample = True
                    else:
                        vel_obs = z_vel_est
                        is_sample = False
                else:
                    vel_q = round(vel_mm_s / sysid.R_MM_S_PER_ROTOR_RPM) * sysid.R_MM_S_PER_ROTOR_RPM
                    cmd_val = core.step(params, state, mode, tgt_val, pos_mm, vel_q, lim_i)
                    cmd_hist.append(float(cmd_val))
                    vel_obs = vel_q
                    is_sample = True

                if is_sample:
                    t_s = ms_tick * 0.001
                    dt_us = 0 if sample_idx == 0 else int(round((t_s - prev_sample_t) * 1e6))
                    prev_sample_t = t_s
                    cnt = int(round(pos_mm * (Z_COUNTS_PER_MM if axis == "z" else 1.0 / R_MM_PER_COUNT)))
                    if axis == "z":
                        w_dm = -v / sysid.Z_TRAVEL_M_PER_RAD
                        aux_csv = int(round(w_dm * 1000.0))
                        meas_csv = int(round(-eff_cur * 1000.0))
                    else:
                        rpm_ext = vel_mm_s / sysid.R_MM_S_PER_ROTOR_RPM
                        aux_csv = int(round(-rpm_ext))
                        meas_csv = int(round(-eff_cur * 1000.0))
                    rows.append([
                        sample_idx, f"{t_s:.6f}", dt_us, seg_id, axis, mode, lim_i,
                        (state.flags >> 0) & 1, (state.flags >> 1) & 1,
                        (state.flags >> 2) & 1, (state.flags >> 3) & 1, 1,
                        cnt, f"{pos_mm:.4f}", f"{pos_mm:.4f}", f"{tgt_val:.2f}",
                        f"{state.v_ref:.1f}", f"{vel_obs:.1f}", aux_csv,
                        int(round(state.cmd)), meas_csv, int(round(state.integral)), f"{state.ref_mm:.2f}",
                    ])
                    sample_idx += 1

                # Advance actuator + Stage 1 physics by 1 ms
                dt = 0.001
                cmd_del = cmd_hist[max(0, len(cmd_hist) - 1 - delay)]
                if axis == "z":
                    w_dm = -v / sysid.Z_TRAVEL_M_PER_RAD
                    aw = abs(w_dm)
                    drag_nm = kd_scale * (
                        act["kd_low"] * min(aw, act["kd_knee_rad_s"])
                        + act["kd_high"] * max(aw - act["kd_knee_rad_s"], 0.0)
                    )
                    tau_ss = max(-7.8, min(7.8, cmd_del * 0.001 + (drag_nm if w_dm > 0.0 else (-drag_nm if w_dm < 0.0 else 0.0))))
                    eff_cur += (dt / (tau_s + dt)) * (tau_ss - eff_cur)
                    f_act = eff_cur * (sysid.Z_EFFICIENCY / sysid.Z_TRAVEL_M_PER_RAD)
                else:
                    rpm_ext = vel_mm_s / sysid.R_MM_S_PER_ROTOR_RPM
                    i_des = cmd_del * 0.001
                    if i_des * rpm_ext > 0.0:
                        i_cap = min(act["i_hard_max_a"], max(0.0, (v_bus_v - act["k_e_v_per_krpm"] * abs(rpm_ext) / 1000.0) / act["r_eff_ohm"]))
                        i_ss = max(-i_cap, min(i_cap, i_des))
                    else:
                        i_ss = max(-act["i_hard_max_a"], min(act["i_hard_max_a"], i_des))
                    eff_cur += (dt / (tau_s + dt)) * (i_ss - eff_cur)
                    f_act = eff_cur * (sysid.R_KT_NM_PER_A * sysid.R_EFFICIENCY / sysid.R_TRAVEL_M_PER_RAD)

                f_res = sysid._resist_force(axis, q, v, stroke_m, post_r_m, plant)
                acc = (f_act - g_n - f_res) / m_eff
                v_next = v + acc * dt
                q_next = q + v_next * dt
                if q_next < 0.0:
                    q_next = 0.0
                    v_next = max(0.0, v_next)
                elif q_next > stroke_m:
                    q_next = stroke_m
                    v_next = min(0.0, v_next)
                q, v = q_next, v_next
                ms_tick += 1

        sub_meta.append({
            "seg_id": seg_id,
            "name": seg_name,
            "kind": kind,
            "mode": mode,
            "host_t_start_s": seg_t0,
            "host_t_end_s": ms_tick * 0.001,
            "params_readback": rb,
        })
    return rows, sub_meta


def build_synthetic_dataset(root: Path, build_dir: Path) -> None:
    core = sysid.CServoCore(build_dir)
    traces_dir = root / "traces"
    traces_dir.mkdir(parents=True, exist_ok=True)

    # Constant 22.8 V supply (matches nominal 6S battery under load)
    with (root / "supply.csv").open("w", newline="") as sf:
        sw = csv.writer(sf)
        sw.writerow(["host_t_s", "central_ms", "v0_mv", "i0_ma", "v1_mv", "i1_ma"])
        for t in np.linspace(0.0, 200.0, 201):
            sw.writerow([f"{t:.3f}", int(t * 1000), 22800, 1200, 22820, 1200])

    caps_spec = [
        # Z empty basic + posture R=320 + basket + holdout
        ("z_static", "z", 333.0, 20.0, "empty", 180.0, 22.8, [
            (0, "z_hold_1", "static_hold", 4, {}, [(60.0, 2.2), (180.0, 2.2), (280.0, 2.2)]),
        ]),
        ("z_micro", "z", 333.0, 20.0, "empty", 160.0, 22.8, [
            (0, "z_micro_12", "micro_vel", 2, {"mode": 2}, [(12.0, 2.5), (0.0, 0.3), (-12.0, 2.5), (0.0, 0.3)]),
            (1, "z_micro_35", "micro_vel", 2, {"mode": 2}, [(35.0, 1.5), (0.0, 0.3), (-35.0, 1.5), (0.0, 0.3)]),
        ]),
        ("z_vel_250", "z", 333.0, 20.0, "empty", 40.0, 22.8, [
            (0, "z_vel_120", "const_vel", 2, {"mode": 2}, [(120.0, 1.6), (0.0, 0.3), (-120.0, 1.6), (0.0, 0.3)]),
            (1, "z_vel_260", "const_vel", 2, {"mode": 2}, [(260.0, 1.0), (0.0, 0.3), (-260.0, 1.0), (0.0, 0.3)]),
        ]),
        ("z_acc_sweep", "z", 333.0, 20.0, "empty", 50.0, 22.8, [
            (0, "z_acc_600", "accel_sweep", 4, {"accel": 600, "max_vel": 2600}, [(290.0, 1.8), (50.0, 1.8)]),
            (1, "z_acc_2000", "accel_sweep", 4, {"accel": 2000, "max_vel": 2600}, [(290.0, 1.6), (50.0, 1.6)]),
        ]),
        ("z_posture_r320", "z", 333.0, 320.0, "empty", 150.0, 22.8, [
            (0, "z_post_r320_vel", "const_vel", 2, {"mode": 2}, [(140.0, 1.1), (0.0, 0.3), (-140.0, 1.1), (0.0, 0.3)]),
        ]),
        ("z_basket_acc", "z", 333.0, 20.0, "basket", 60.0, 22.8, [
            (0, "z_basket_hold", "static_hold", 4, {}, [(160.0, 1.8)]),
            (1, "z_basket_move", "accel_sweep", 4, {"accel": 1400, "max_vel": 2500}, [(280.0, 1.6), (60.0, 1.6)]),
        ]),
        ("z_holdout", "z", 333.0, 240.0, "basket", 140.0, 22.8, [
            (0, "z_holdout_unseen", "holdout", 4, {"accel": 1100, "max_vel": 2200}, [(300.0, 1.5), (150.0, 1.5)]),
        ]),
        # R empty basic + basket + holdout
        ("r_static", "r", 333.0, 100.0, "empty", 60.0, 22.8, [
            (0, "r_hold_1", "static_hold", 4, {}, [(120.0, 1.4), (240.0, 1.4)]),
        ]),
        ("r_micro", "r", 333.0, 180.0, "empty", 170.0, 22.8, [
            (0, "r_micro_15", "micro_vel", 2, {"mode": 2}, [(15.0, 1.4), (0.0, 0.25), (-15.0, 1.4), (0.0, 0.25)]),
        ]),
        ("r_vel_160", "r", 333.0, 40.0, "empty", 20.0, 22.8, [
            (0, "r_vel_160", "const_vel", 2, {"mode": 2}, [(160.0, 1.5), (0.0, 0.25)]),
        ]),
        ("r_vel_500", "r", 333.0, 40.0, "empty", 20.0, 22.8, [
            (0, "r_vel_500", "const_vel", 2, {"mode": 2, "imax": 5000, "vmax": 5200, "kp_vel": 220, "ki_vel": 40, "slew": 35000}, [(500.0, 0.62), (0.0, 0.22)]),
        ]),
        ("r_acc_sweep", "r", 333.0, 40.0, "empty", 40.0, 22.8, [
            (0, "r_acc_700", "accel_sweep", 4, {"accel": 700, "vmax": 2600}, [(300.0, 1.6), (40.0, 1.6)]),
            (1, "r_acc_2800", "accel_sweep", 4, {"accel": 2800, "vmax": 2600}, [(300.0, 1.5), (40.0, 1.5)]),
        ]),
        ("r_basket", "r", 333.0, 40.0, "basket", 60.0, 22.8, [
            (0, "r_basket_acc", "accel_sweep", 4, {"accel": 1500, "vmax": 2500}, [(280.0, 1.5), (60.0, 1.5)]),
        ]),
        ("r_holdout", "r", 333.0, 60.0, "basket", 60.0, 22.8, [
            (0, "r_holdout_unseen", "holdout", 4, {"accel": 1400, "vmax": 2400}, [(290.0, 1.6), (60.0, 1.6)]),
        ]),
    ]

    manifest_segs = []
    for idx, (cname, axis, pz, pr, payload, q0, vbus, sched) in enumerate(caps_spec):
        plant = TRUE_Z_PLANT if axis == "z" else TRUE_R_PLANT
        act = TRUE_Z_ACT if axis == "z" else TRUE_R_ACT
        mcu_base = BASE_Z_MCU if axis == "z" else BASE_R_MCU
        stroke = 358.0 if axis == "z" else 374.0
        rows, sub_meta = _synth_capture(
            core, axis, plant, act, mcu_base,
            q0_mm=q0, posture_z_mm=pz, posture_r_mm=pr, payload=payload,
            stroke_mm=stroke, v_bus_v=vbus, schedule=sched,
        )
        t_rel = f"traces/{idx:02d}_{cname}.csv"
        with (root / t_rel).open("w", newline="") as tf:
            tw = csv.writer(tf)
            tw.writerow(TRACE_HEADER)
            tw.writerows(rows)
        manifest_segs.append({
            "capture_index": idx,
            "name": cname,
            "axis": axis,
            "decim": 1,
            "sample_rate_hz": 250 if axis == "z" else 1000,
            "posture_z_mm": pz,
            "posture_r_mm": pr,
            "payload": payload,
            "trace_file": t_rel,
            "sub_segments": sub_meta,
        })

    manifest = {
        "schema_version": 1,
        "session_t_start_monotonic": 0.0,
        "homing": {
            "z_min_mcu": 0.0, "z_max_mcu": 358.0, "z_stroke_mm": 358.0,
            "r_min_mcu": 0.0, "r_max_mcu": 374.0, "r_stroke_mm": 374.0,
        },
        "initial_z_params": BASE_Z_MCU,
        "initial_r_params": BASE_R_MCU,
        "segments": manifest_segs,
    }
    (root / "run_manifest.json").write_text(json.dumps(manifest, indent=2))


class TestUpperSysId(unittest.TestCase):
    def test_synthetic_parameter_recovery_and_stage3_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            data_dir = tpath / "data"
            out_dir = tpath / "out"
            build_dir = tpath / "core_build"
            build_synthetic_dataset(data_dir, build_dir)
            segs = sysid.load_sysid_dataset(data_dir)
            self.assertGreater(len(segs), 10)

            model, val = sysid.run_identification(segs, out_dir, build_dir=build_dir)
            self.assertTrue((out_dir / "identified_model.json").exists())
            self.assertTrue((out_dir / "validation_report.json").exists())
            self.assertTrue((out_dir / "comparison.html").exists())

            zp = model["z_axis"]["plant"]
            rp = model["r_axis"]["plant"]
            ra = model["r_axis"]["actuator"]

            self.assertAlmostEqual(zp["effective_mass_kg"], TRUE_Z_PLANT["effective_mass_kg"], delta=TRUE_Z_PLANT["effective_mass_kg"] * 0.08)
            self.assertAlmostEqual(zp["gravity_n"], TRUE_Z_PLANT["gravity_n"], delta=TRUE_Z_PLANT["gravity_n"] * 0.03)
            self.assertAlmostEqual(zp["coulomb_friction_n"], TRUE_Z_PLANT["coulomb_friction_n"], delta=TRUE_Z_PLANT["coulomb_friction_n"] * 0.12)
            self.assertAlmostEqual(zp["viscous_drag_n_s_m"], TRUE_Z_PLANT["viscous_drag_n_s_m"], delta=TRUE_Z_PLANT["viscous_drag_n_s_m"] * 0.15)
            self.assertAlmostEqual(zp["posture_coulomb_per_m"], TRUE_Z_PLANT["posture_coulomb_per_m"], delta=TRUE_Z_PLANT["posture_coulomb_per_m"] * 0.20)
            self.assertAlmostEqual(zp["basket_mass_kg"], TRUE_Z_PLANT["basket_mass_kg"], delta=TRUE_Z_PLANT["basket_mass_kg"] * 0.12)

            self.assertAlmostEqual(rp["effective_mass_kg"], TRUE_R_PLANT["effective_mass_kg"], delta=TRUE_R_PLANT["effective_mass_kg"] * 0.08)
            self.assertAlmostEqual(rp["coulomb_friction_n"], TRUE_R_PLANT["coulomb_friction_n"], delta=TRUE_R_PLANT["coulomb_friction_n"] * 0.12)
            self.assertAlmostEqual(rp["viscous_drag_n_s_m"], TRUE_R_PLANT["viscous_drag_n_s_m"], delta=TRUE_R_PLANT["viscous_drag_n_s_m"] * 0.15)
            self.assertAlmostEqual(rp["basket_mass_kg"], TRUE_R_PLANT["basket_mass_kg"], delta=TRUE_R_PLANT["basket_mass_kg"] * 0.12)

            self.assertLess(val["r"]["stage2_actuator"]["train_effort_rmse"], 80.0)
            self.assertEqual(ra["model_type"], "command_equivalent")
            self.assertNotIn("k_e_v_per_krpm", ra)
            # The separate legacy feedback fit can still recover the planted bus limit.
            legacy_act, legacy_diag = sysid.identify_stage2_actuator("r", [s for s in segs if s.axis == "r"])
            self.assertLess(legacy_diag["train_effort_rmse"], 80.0)
            self.assertLess(abs(legacy_act["k_e_v_per_krpm"] - TRUE_R_ACT["k_e_v_per_krpm"]), 0.4)
            self.assertTrue(val["z"]["stage3_closed_loop"]["unseen_evaluated"])
            self.assertTrue(val["r"]["stage3_closed_loop"]["unseen_evaluated"])
            self.assertTrue(val["z"]["stage3_closed_loop"]["gate_pass"])
            self.assertTrue(val["r"]["stage3_closed_loop"]["gate_pass"])
            # All Z segments (including same sub-names across empty/basket) preserved without overwrite
            z_segs = [s for s in segs if s.axis == "z"]
            self.assertEqual(len(val["z"]["stage3_closed_loop"]["per_segment"]), len(z_segs))
            # Holdout-only input must fail loudly instead of leaking holdout into training
            holdout_only = [s for s in z_segs if s.kind == "holdout"]
            with self.assertRaises(ValueError):
                sysid.identify_stage1_physics("z", holdout_only)
            # Non-legacy empty/train-only without unseen segments marks unseen_evaluated=False & gate_pass=False
            train_only = [s for s in z_segs if s.kind != "holdout"]
            s3_no_unseen, _ = sysid.evaluate_stage3(
                sysid.CServoCore(build_dir), "z", train_only, zp, model["z_axis"]["actuator"]
            )
            self.assertFalse(s3_no_unseen["unseen_evaluated"])
            self.assertFalse(s3_no_unseen["gate_pass"])
            self.assertIsNone(s3_no_unseen["unseen_vel_rmse_mm_s"])



    def test_r_command_recovery_and_excluded_traces(self):
        # Analytically invert the lag for two prescribed motions. The current
        # channel deliberately carries no information about the applied force.
        t = np.arange(2000) * .001
        zeros = np.zeros_like(t)
        train = []
        for sign, drag in ((1, 11.), (-1, 6.)):
            w = 2 * np.pi * 3.
            v = sign * (100. + 55. * np.sin(w * t) + 20. * np.cos(2 * w * t))
            a = sign * w * (55. * np.cos(w * t) - 40. * np.sin(2 * w * t))
            q = 180. - sign * 100. + np.cumsum(v) * .001 * 1.016
            force = 9. * .001 * a + sign * 3.5 - .2 + drag * .001 * v
            cmd = (force + .008 / .001 * np.diff(force, prepend=force[0])) * 1000. / 9.
            train.append(sysid.TraceSegment(
                name=f"motion_{sign}", capture_id=str(sign), axis="r", kind="accel_sweep",
                payload="empty", posture_z_mm=330., posture_r_mm=q[0], stroke_mm=380.,
                t=t, pos_mm=q, vel_mm_s=v, aux_vel_si=v / sysid.R_MM_S_PER_ROTOR_RPM,
                cmd_out=cmd, meas_effort_si=zeros, target=q, v_ref_mm_s=zeros, integral=zeros,
                ref_pos_mm=q, v_bus_v=zeros + 24., mode=zeros + 4, lim=zeros,
                params=sysid._r_params_from_mcu_dict({})))
        plant, act, bounds = sysid.fit_r_command_equivalent(train)
        self.assertFalse(bounds)
        for key, expected in dict(effective_mass_kg=9., coulomb_friction_n=3.5, bias_n=-.2,
                                  viscous_drag_extend_n_s_m=11., viscous_drag_retract_n_s_m=6.,
                                  travel_per_rpm_distance=1.016, tau_lag_s=.008).items():
            self.assertAlmostEqual({**plant, **act}[key], expected, delta=.03 * abs(expected), msg=key)
        self.assertAlmostEqual(plant["travel_per_rpm_distance"], 1.016, delta=.001)
        self.assertEqual(plant["viscous_drag_n_s_m"],
                         (plant["viscous_drag_extend_n_s_m"] + plant["viscous_drag_retract_n_s_m"]) / 2)
        extras = [replace(train[0], name=k, capture_id=k, kind=k, cmd_out=zeros)
                  for k in ("position_step", "holdout", "reversal")]
        for extra in extras:
            with self.assertRaises(ValueError):
                sysid.fit_r_command_equivalent(train + [extra])
        with self.assertRaises(ValueError):
            sysid.identify_r_command_equivalent(train + [replace(extras[0], capture_id=train[0].capture_id)])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model, val = sysid.run_identification(train + extras, root)
            self.assertEqual(model["r_axis"]["model_type"], "command_equivalent")
            self.assertEqual(model["r_axis"]["plant"], plant)
            self.assertEqual(model["r_axis"]["actuator"], act)
            patch = model["candidate_upper_actuators_patch"]["r"]
            self.assertEqual(patch["model_type"], "command_equivalent")
            for key in ("viscous_drag", "viscous_drag_extend", "viscous_drag_retract"):
                self.assertEqual(patch[key], round(plant[key + "_n_s_m"], 3))
            self.assertEqual(patch["tau_lag_s"], act["tau_lag_s"])
            self.assertEqual(patch["travel_per_rpm_distance"], plant["travel_per_rpm_distance"])
            self.assertEqual(json.loads((root / "identified_model.json").read_text()), model)
            self.assertEqual(json.loads((root / "validation_report.json").read_text()), val)
            self.assertIn("command_equivalent", (root / "comparison.html").read_text())
            core = sysid.CServoCore(root)
            ref = sysid.simulate_stage3_closed_loop(core, extras[0], plant, act)
            unseen = replace(extras[0], meas_effort_si=zeros + 5., v_bus_v=zeros,
                             cmd_out=np.where(t > 0, 1000., 0.))
            pred = sysid.simulate_stage3_closed_loop(core, unseen, plant, act)
            for key in ("pos_mm", "vel_mm_s", "cmd_out"):
                np.testing.assert_array_equal(pred[key], ref[key])

    def test_candidate_joint_direction_and_saturation(self):
        spec = json.loads((HERE / "upper_actuators_candidate_20261226.json").read_text())
        model = Actuators(spec, 1.)
        r = spec["r"]
        for velocity, direction in ((-.25, "extend"), (.25, "retract")):
            drag = r["viscous_drag_" + direction]
            knee = r["drag_knee_" + direction + "_m_s"]
            expected = (drag*velocity / np.hypot(1., velocity/knee)
                        + np.sign(velocity) * r["coulomb_friction_n"] - r["bias_n"])
            self.assertAlmostEqual(model.resistance(np.zeros(3), np.array([0., 0., velocity]))[2], expected)
        for key, bad in (("drag_knee_extend_m_s", -.1), ("friction_width_m_s", 0.), ("bias_n", np.nan)):
            with self.assertRaises(ValueError):
                Actuators({**spec, "r": {**r, key: bad}}, 1.)

    def test_directional_resistance(self):
        specs = json.loads((HERE / "upper_actuators.json").read_text())
        base = Actuators(specs, 1.)
        q = np.zeros(3)  # below both end-drag ramps
        for extend, retract in ((None, None), (0., None), (None, 5.), (11., 5.)):
            r = dict(specs["r"])
            if extend is not None:
                r["viscous_drag_extend"] = extend
            if retract is not None:
                r["viscous_drag_retract"] = retract
            model = Actuators({**specs, "r": r}, 1.)
            for v in (.12, 0., -.12):
                velocity = np.array([v, -v, v])
                drag = base.drag.copy()
                key = "viscous_drag_extend" if v <= 0 else "viscous_drag_retract"
                drag[2] = r.get(key, r["viscous_drag"])
                friction = base.coulomb_friction + (base.static_friction - base.coulomb_friction) * np.exp(
                    -np.square(velocity / base.stiction_velocity))
                expected = drag * velocity + friction * np.tanh(velocity / .002)
                np.testing.assert_array_equal(model.resistance(q, velocity), expected)
        velocity = np.array([.1, -.1, .2])
        before = base.resistance(q, velocity)
        base.drag = 2. * base.drag
        np.testing.assert_allclose(base.resistance(q, velocity) - before, .5 * base.drag * velocity)
        for key in ("viscous_drag_extend", "viscous_drag_retract"):
            for invalid in (-1., np.nan, np.inf):
                with self.subTest(key=key, value=invalid), self.assertRaises(ValueError):
                    Actuators({**specs, "r": {**specs["r"], key: invalid}}, 1.)


REAL_DATA = Path(os.environ.get("UPPER_SYSID_CAPTURES", sysid.REPO / ".local/firmware/tests/2026-12-17_upper-sysid"))


@unittest.skipUnless(REAL_DATA.is_dir(), "local 12/17 SysID captures unavailable")
class TestRealUpperSysId(unittest.TestCase):
    def test_candidate_actuators_holdout(self):
        if str(sysid.REPO) not in sys.path:
            sys.path.insert(0, str(sysid.REPO))
        from tools import upper_sysid_r_diagnosis as diag

        spec = json.loads((HERE / "upper_actuators_candidate_20261226.json").read_text())
        model = Actuators(spec, 1.)
        parameters = diag.from_spec(spec)
        segments, _ = diag.pre_contact(sysid.load_sysid_dataset(REAL_DATA / "r_basic"))
        _, unseen = diag.split(segments)
        self.assertEqual([s.capture_id for s in unseen], ["17", "18", "19"])
        errors = []
        with tempfile.TemporaryDirectory() as tmp:
            core = sysid.CServoCore(Path(tmp))
            for s in unseen:
                q, v, _ = diag.replay(core, s, parameters, model)
                errors.append(np.sqrt(np.mean(np.square([q - s.pos_mm, v - s.vel_mm_s]), axis=1)))
        np.testing.assert_allclose(np.mean(errors, axis=0), [1.203, 10.221], atol=.005)

    def test_all_74_captures(self):
        segments = []
        for index, name in enumerate(("z_basic_5", "r_basic", "posture_z_2", "posture_z_rem", "basket_4")):
            folder = REAL_DATA / name
            tag = f"extra{index}_" if index else "main_"
            captures = json.loads((folder / "run_manifest.json").read_text())["segments"]
            expected = [f"{tag}{cap['capture_index']:02d}_{cap.get('payload', 'empty')}_{sub['name']}"
                        for cap in captures for sub in cap["sub_segments"] if sub["kind"] != "setup"]
            loaded = sysid.load_sysid_dataset(folder, tag)
            self.assertCountEqual([s.name for s in loaded], expected)
            segments.extend(loaded)
        self.assertEqual(len({s.capture_id for s in segments}), 74)
        with tempfile.TemporaryDirectory() as tmp:
            model, report = sysid.run_identification(segments, Path(tmp))
            json.dumps([model, report], allow_nan=False)
            self.assertNotIn("nan", (Path(tmp) / "comparison.html").read_text().lower())
        for axis, count, pos, vel in (("z", 2, .57, 3.89), ("r", 3, 1.39, 11.19)):
            result = report[axis]["stage3_closed_loop"]
            self.assertEqual(sum(m["kind"] in {"position_step", "holdout"}
                                 for m in result["per_segment"].values()), count)
            self.assertTrue(result["unseen_evaluated"])
            self.assertTrue(result["gate_pass"])
            self.assertEqual((result["pos_thresh_mm"], result["vel_thresh_mm_s"]), (6., 35.))
            self.assertAlmostEqual(result["unseen_pos_rmse_mm"], pos, delta=.02)
            self.assertAlmostEqual(result["unseen_vel_rmse_mm_s"], vel, delta=.05)
        self.assertEqual(report["r"]["stage2_actuator"]["active_bounds"], [])


if __name__ == "__main__":
    unittest.main()
