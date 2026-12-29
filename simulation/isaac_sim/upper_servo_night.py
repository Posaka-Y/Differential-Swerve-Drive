"""Overnight Z/R servo study on the identified upper-body PhysX bench.

Stages (results in --output, a new directory):
  1. validate  Replay the 12/16 real velocity-mode logs through the shared C servo core
               (firmware/upper_body/axis_servo.c) with the logged firmware gains. Reports the
               velocity/position error against the log. Gate only, never tunes the model.
  2. baseline  MCU position mode (mode 3) with the current firmware gains, no compensation.
  3. search    Optuna over the mode-4 profile + Coulomb compensation gains on search conditions.
  4. score     Baseline and up to two candidates on unseen conditions. Never fed back to Optuna.

θ is held (failed axis, not identified). Nothing is applied to the robot automatically.
"""

import argparse
import csv
import ctypes
import hashlib
import json
import math
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CORE = REPO / "firmware/upper_body/axis_servo.c"
LOG_ROOT = REPO / ".local/firmware/tests/2026-12-15_upper-j301-dm-SlyqJ7ks"
DT = 0.001
THETA_HOLD_DEG = -200.0

# Drive conversion. Z: DM3519 output torque (Nm) through 32T x 3 mm (15.279 mm/rad).
# R: M2006 P36 0.18 Nm/A at the output, 36T x pi mm (18.0 mm/rad). Efficiency from upper_actuators.json.
R_KT_NM_PER_A = 0.18
# DM MIT Kd=262 code as seen in 12/16 logs: (cmd - measured torque) vs output rad/s.
# Steep below 0.6 rad/s, 0.035 Nm/(rad/s) above (fit of 4 live logs + zdrive_run1 4 ms trace).
# Other codes are scaled linearly from 262 (assumption, not measured).
KD_LOW, KD_KNEE, KD_HIGH, KD_CODE_FIT = 0.27, 0.6, 0.035, 262
HOLD = dict(coulomb_min_mm_s=0.0, deadband_mm=0.0, deadband_vel_mm_s=0.0, deadband_decay=1.0,
            limit_hold=0.0, limit_clamp=0)

# Gains when the validation logs were recorded: zdrive_run.py / rdrive_run.py defaults with the
# separate drives d7b26c80 / 1b92d742. Output limits are the 12/16 high-speed values seen in the logs
# (Z cmd up to 2.55 Nm, R up to 3167 mA).
LOG_GAINS = {
    "z": dict(HOLD, dt_s=0.004, out_max=2600.0, slew_per_s=4000.0, ff_const=500.0, kp_pos=3.0,
              kp_vel=25.0, ki_vel=150.0, vmax_mm_s=440.0, accel_mm_s2=0.0, coulomb=0.0,
              coulomb_band_mm_s=1.0, ka=0.0, kd_code=262),
    "r": dict(HOLD, dt_s=0.001, out_max=3200.0, slew_per_s=15000.0, ff_const=0.0, kp_pos=4.0,
              kp_vel=15.0, ki_vel=80.0, vmax_mm_s=500.0, accel_mm_s2=0.0, coulomb=0.0,
              coulomb_band_mm_s=1.0, ka=0.0, kd_code=0),
}
# Baseline: defaults of the deployed unified drive upper_rzs_drive_f405 5c09dce8 (12/16 evening,
# dsd-worktrees/can-maintenance firmware/src/upper_rzs_drive_main.c) in position mode.
FIRMWARE = {
    "z": dict(dt_s=0.004, out_max=2000.0, slew_per_s=12000.0, ff_const=340.0, kp_pos=4.0,
              kp_vel=18.0, ki_vel=60.0, vmax_mm_s=350.0, accel_mm_s2=0.0, coulomb=200.0,
              coulomb_band_mm_s=0.0, ka=0.0, coulomb_min_mm_s=2.0, deadband_mm=0.25, deadband_vel_mm_s=5.0,
              deadband_decay=0.98, limit_hold=340.0, limit_clamp=1, kd_code=200),
    "r": dict(dt_s=0.001, out_max=3000.0, slew_per_s=20000.0, ff_const=0.0, kp_pos=5.0,
              kp_vel=10.0, ki_vel=25.0, vmax_mm_s=350.0, accel_mm_s2=0.0, coulomb=380.0,
              coulomb_band_mm_s=0.0, ka=0.0, coulomb_min_mm_s=2.0, deadband_mm=0.25, deadband_vel_mm_s=6.0,
              deadband_decay=0.95, limit_hold=0.0, limit_clamp=1, kd_code=0),
}
# Real 12/16 velocity-mode logs (PC 100 ms profile).
VALIDATION_LOGS = {
    "z": ["zdrive_homing_both1", "zdrive_manual13_retension360", "zdrive_manual10_smooth280"],
    "r": ["rdrive_manual5_500_soft", "rdrive_manual4_500_crisp", "rdrive_manual1_150"],
}
# Point-to-point tasks in firmware coordinates (Z: mm from the lower switch, up +;
# R: mm from the retract switch, extend +). (target, seconds allowed). Short moves near the ends
# check the stick-slip seen 3 mm before the R ends; the Z sequence repeats the 12/16 20-340-180-15.
TASKS = {
    "z": [(20.0, 1.0), (340.0, 2.0), (180.0, 1.6), (15.0, 1.6), (18.0, 1.0), (8.0, 1.0),
          (345.0, 2.0), (348.0, 1.0), (60.0, 1.8)],
    "r": [(20.0, 1.0), (350.0, 2.0), (180.0, 1.6), (10.0, 1.6), (13.0, 1.0), (7.0, 1.0),
          (360.0, 2.0), (357.0, 1.0), (60.0, 1.8)],
}
SEARCH_CONDITIONS = [
    {"name": "nominal", "friction": 1.0, "armature": 1.0},
    {"name": "sticky_heavy", "friction": 1.25, "armature": 1.15},
    {"name": "slick_light", "friction": 0.8, "armature": 0.85},
]
SCORE_CONDITIONS = [
    {"name": "friction1.10_arm0.90", "friction": 1.10, "armature": 0.90},
    {"name": "friction0.90_arm1.10", "friction": 0.90, "armature": 1.10},
    {"name": "friction1.35_arm1.00", "friction": 1.35, "armature": 1.00},
    {"name": "friction0.70_arm1.05", "friction": 0.70, "armature": 1.05},
]
SETTLE_MM, SETTLE_MM_S, SETTLE_HOLD_S = 0.5, 5.0, 0.1
# Declared 2026-12-16 before the first night: an axis passes when every replayed log keeps the
# moving-window velocity RMSE within 1.5x the open-loop identification RMSE (model_id.json: Z 48.0,
# R 57.4 mm/s). Candidates for an axis that fails are diagnostics only, not proposals for the robot.
GATE_VEL_RMSE_MM_S = {"z": 1.5 * 48.0, "r": 1.5 * 57.4}


class Core:
    class Params(ctypes.Structure):
        _fields_ = [(n, ctypes.c_float) for n in (
            "dt_s", "out_max", "slew_per_s", "ff_const", "kp_pos", "kp_vel", "ki_vel", "vmax_mm_s",
            "accel_mm_s2", "coulomb", "coulomb_band_mm_s", "ka", "coulomb_min_mm_s", "deadband_mm",
            "deadband_vel_mm_s", "deadband_decay", "limit_hold")] + [("limit_clamp", ctypes.c_int32)] + [
            (n, ctypes.c_float) for n in ("min_mm", "max_mm")]

    class State(ctypes.Structure):
        _fields_ = (
            [(n, ctypes.c_float) for n in ("integral", "cmd", "ref_mm", "ref_vel", "ref_acc", "v_ref")]
            + [("flags", ctypes.c_uint32)]
        )

    def __init__(self, build_dir):
        build_dir.mkdir(parents=True, exist_ok=True)
        lib = build_dir / "axis_servo.so"
        subprocess.run(["gcc", "-O2", "-std=c11", "-shared", "-fPIC", "-ffp-contract=off",
                        "-o", str(lib), str(CORE), "-lm"], check=True)
        self.lib = ctypes.CDLL(str(lib))
        self.lib.axis_servo_step.restype = ctypes.c_float
        self.lib.axis_servo_step.argtypes = [ctypes.POINTER(self.Params), ctypes.POINTER(self.State),
                                             ctypes.c_int32, ctypes.c_float, ctypes.c_float,
                                             ctypes.c_float, ctypes.c_uint32]
        self.sha = hashlib.sha256(CORE.read_bytes() + (CORE.with_suffix(".h")).read_bytes()).hexdigest()[:12]

    def make(self, gains, min_mm, max_mm):
        names = {n for n, _ in self.Params._fields_}
        missing = names - set(gains) - {"min_mm", "max_mm"}
        if missing:
            raise ValueError(f"missing servo parameters {missing}")
        values = {k: (int(v) if k == "limit_clamp" else float(v)) for k, v in gains.items() if k in names}
        return self.Params(**values, min_mm=min_mm, max_mm=max_mm)

    def reset(self, state, pos):
        self.lib.axis_servo_reset(ctypes.byref(state), ctypes.c_float(pos))

    def step(self, params, state, mode, target, pos, vel, limits):
        return self.lib.axis_servo_step(ctypes.byref(params), ctypes.byref(state), mode, target, pos, vel, limits)


def dm_kd_torque(w):
    a = np.abs(w)
    return np.sign(w) * (KD_LOW * np.minimum(a, KD_KNEE) + KD_HIGH * np.maximum(a - KD_KNEE, 0.0))


class Bench:
    """One fixed-base articulation. Axis coordinates are firmware mm; joints are CAD metres."""

    def __init__(self, model, body, view, engine, indices):
        from upper_motion import JOINT_NAMES  # noqa: F401  (import check for the CAD names)

        self.model, self.body, self.view, self.engine, self.idx = model, body, view, engine, indices
        lo, hi = body.limits[:, 0], body.limits[:, 1]
        self.z_low, self.z_high = float(lo[1]), float(hi[1])
        self.r_low, self.r_high = float(lo[2]), float(hi[2])  # R joint + = retract
        self.base_res = (model.drag.copy(), model.coulomb_friction.copy(), model.static_friction.copy(),
                         [dict(c) if c else None for c in model.upper_end_drag])
        # Match the identified joint-space plant (model_id.json 2026-12-16): Z effective mass 22.0 kg with
        # 19.5 N gravity, R effective mass 6.5 kg. The CAD links carry a different moving mass, so the
        # armature takes the remainder and a constant force removes the extra CAD weight on Z.
        ids = np.array([0], dtype=np.int32)
        arm = view.get_dof_armatures().copy()
        arm[0, indices[1]] = arm[0, indices[2]] = 0.0
        view.set_dof_armatures(arm, ids)
        diag = np.diagonal(view.get_generalized_mass_matrices()[0].reshape(arm.shape[1], arm.shape[1]))
        self.cad_mass = {"z": float(diag[indices[1]]), "r": float(diag[indices[2]])}
        self.cad_gravity_z = float(view.get_gravity_compensation_forces()[0, indices[1]])
        self.base_armature = {"z": 22.0 - self.cad_mass["z"], "r": 6.5 - self.cad_mass["r"]}
        self.z_counterforce = self.cad_gravity_z - 19.5
        if min(self.base_armature.values()) <= 0:
            raise ValueError(f"CAD moving mass exceeds identified mass: {self.cad_mass}")
        self.stroke = {"z": (self.z_high - self.z_low) * 1000, "r": (self.r_high - self.r_low) * 1000}
        self.t = 0.0

    # firmware mm <-> joint metres
    def joint(self, axis, mm):
        return self.z_low + mm / 1000 if axis == "z" else self.r_high - mm / 1000

    def axis_mm(self, q):
        return (q[1] - self.z_low) * 1000, (self.r_high - q[2]) * 1000

    def set_condition(self, cond):
        drag, coul, stat, ends = self.base_res
        f = cond["friction"]
        m = self.model
        m.drag, m.coulomb_friction, m.static_friction = drag * f, coul * f, stat * f
        m.upper_end_drag = [None if c is None else {**c, "extra_coulomb_n": c["extra_coulomb_n"] * f}
                            for c in ends]
        arm = self.view.get_dof_armatures().copy()
        arm[0, self.idx[1]] = self.base_armature["z"] * cond["armature"]
        arm[0, self.idx[2]] = self.base_armature["r"] * cond["armature"]
        self.view.set_dof_armatures(arm, np.array([0], dtype=np.int32))

    def place(self, z_mm, r_mm):
        ids = np.array([0], dtype=np.int32)
        pos = self.view.get_dof_positions().copy()
        pos[0, self.idx] = [math.radians(THETA_HOLD_DEG), self.joint("z", z_mm), self.joint("r", r_mm), 0.0]
        self.view.set_dof_positions(pos, ids)
        self.view.set_dof_velocities(np.zeros_like(pos), ids)
        self.view.set_dof_position_targets(pos, ids)
        self.parked = pos[0, self.idx].astype(float)

    def resist(self, i, q, v):
        """Scalar copy of Actuators.resistance for joint i (identified Stribeck + end drag)."""
        m = self.model
        extra_c = extra_up = 0.0
        cfg = m.upper_end_drag[i]
        if cfg is not None:
            rel = q - cfg["lower_limit_m"]
            extra_c = cfg["extra_coulomb_n"] * min(1.0, max(0.0, (rel - cfg["start_from_lower_m"]) / cfg["ramp_m"]))
            extra_up = cfg["extra_up_n"] * min(1.0, max(0.0, (rel - cfg["up_start_from_lower_m"]) / cfg["up_ramp_m"]))
        fc = m.coulomb_friction[i] + extra_c
        fs = m.static_friction[i] + extra_c
        x = v / m.stiction_velocity[i]
        return m.drag[i] * v + (fc + (fs - fc) * math.exp(-x * x)) * math.tanh(v / 0.002) + extra_up

    def run(self, core, plans, seconds, log_every=0.01):
        """plans[axis] = dict(params, mode, target(t)->float, state). Returns sampled traces."""
        ids = np.array([0], dtype=np.int32)
        effort = np.zeros_like(self.view.get_dof_positions())
        n = int(round(seconds / DT))
        every = max(1, int(round(log_every / DT)))
        out = {a: {"t": [], "pos": [], "vel": [], "cmd": [], "target": [], "v_ref": []} for a in plans}
        i0, i1, i2 = self.idx[:3]
        theta = math.radians(THETA_HOLD_DEG)
        q = self.view.get_dof_positions()[0]
        z_prev = (q[i1] - self.z_low) * 1000
        z_vel_est = 0.0
        cmds = {a: 0.0 for a in plans}
        travel_z, travel_r = float(self.model.travel[1]), float(self.model.travel[2])
        eff_z, eff_r = float(self.model.efficiency[1]), float(self.model.efficiency[2])
        g_hold = self.view.get_gravity_compensation_forces()[0]
        kd_scale = plans["z"]["kd_code"] / KD_CODE_FIT if "z" in plans else 0.0
        rpm_mm = 0.0523598776
        wall = time.perf_counter()
        physx = 0.0
        for k in range(n):
            t = k * DT
            q = self.view.get_dof_positions()[0]
            v = self.view.get_dof_velocities()[0]
            qz, qr, vz, vr = float(q[i1]), float(q[i2]), float(v[i1]), float(v[i2])
            z_mm, r_mm = (qz - self.z_low) * 1000, (self.r_high - qr) * 1000
            z_v, r_v = vz * 1000, -vr * 1000
            if k % 4 == 0:  # Z: 4 ms loop, IIR velocity estimate from encoder differences
                if k:
                    z_vel_est += 0.4 * ((z_mm - z_prev) / 0.004 - z_vel_est)
                z_prev = z_mm
            for a, plan in plans.items():
                if a == "z":
                    if k % 4:
                        continue
                    pos, vel = z_mm, z_vel_est
                else:  # R: C610 1 kHz, speed quantised to 1 rotor rpm
                    pos, vel = r_mm, round(r_v / rpm_mm) * rpm_mm
                lim = (1 if pos <= 0.3 else 0) | (2 if pos >= self.stroke[a] - 0.3 else 0)
                cmds[a] = core.step(plan["params"], plan["state"], plan["mode"], plan["target"](t), pos, vel, lim)
            effort[0, i0] = 200.0 * (theta - float(q[i0])) - 20.0 * float(v[i0])
            if "z" in plans:
                w = vz / travel_z
                aw = abs(w)
                kd = kd_scale * math.copysign(KD_LOW * min(aw, KD_KNEE) + KD_HIGH * max(aw - KD_KNEE, 0.0), w)
                torque = min(7.8, max(-7.8, cmds["z"] / 1000 - kd))
                effort[0, i1] = torque * eff_z / travel_z - self.resist(1, qz, vz) + self.z_counterforce
            else:
                effort[0, i1] = 2.0e4 * (self.parked[1] - qz) - 2.0e3 * vz + g_hold[i1]
            if "r" in plans:
                force_r = -(cmds["r"] / 1000 * R_KT_NM_PER_A * eff_r / travel_r)
                effort[0, i2] = force_r - self.resist(2, qr, vr)
            else:
                effort[0, i2] = 2.0e4 * (self.parked[2] - qr) - 2.0e3 * vr
            self.view.set_dof_actuation_forces(effort, ids)
            self.t += DT
            tp = time.perf_counter()
            self.engine.simulate(DT, self.t)
            self.engine.fetch_results()
            physx += time.perf_counter() - tp
            if k % every == 0:
                for a, plan in plans.items():
                    o = out[a]
                    o["t"].append(t)
                    o["pos"].append(z_mm if a == "z" else r_mm)
                    o["vel"].append(z_v if a == "z" else r_v)
                    o["cmd"].append(cmds[a])
                    o["target"].append(plan["target"](t))
                    o["v_ref"].append(plan["state"].v_ref)
        self.timing = {"steps": n, "wall_s": time.perf_counter() - wall, "physx_s": physx}
        return {a: {k: np.array(x) for k, x in o.items()} for a, o in out.items()}


def load_log(axis, name):
    rows = list(csv.DictReader((LOG_ROOT / name / "live.csv").open()))
    key = "z_mm" if axis == "z" else "r_mm"
    vkey = "est_vel_mm_s" if axis == "z" else "vel_mm_s"
    t = np.array([float(r["t_s"]) for r in rows])
    return {"t": t - t[0], "target": np.array([float(r["target"]) for r in rows]),
            "pos": np.array([float(r[key]) for r in rows]), "vel": np.array([float(r[vkey]) for r in rows]),
            "mode": {r["mode"] for r in rows}, "limits": np.array([int(r["limits"]) for r in rows])}


def validate(bench, core, out):
    """Closed-loop replay of the logged PC velocity commands (zero-order hold at the log times)."""
    report = {}
    for axis, names in VALIDATION_LOGS.items():
        for name in names:
            log = load_log(axis, name)
            if log["mode"] != {"2"}:
                report[name] = {"skipped": "not velocity mode"}
                continue
            # R logs start un-homed: centre the log's span in the stroke. Z logs are homed at 0.
            offset = 0.0 if axis == "z" else (bench.stroke["r"] - (log["pos"].max() + log["pos"].min())) / 2
            if axis == "r" and (log["pos"].max() - log["pos"].min()) > bench.stroke["r"] - 2:
                offset = -log["pos"].min() + 1
            start = float(log["pos"][0] + offset)
            gains = dict(LOG_GAINS[axis])
            params = core.make(gains, -10.0, bench.stroke[axis] + 10)
            state = Core.State()
            core.reset(state, start)
            bench.set_condition(SEARCH_CONDITIONS[0])
            other = "r" if axis == "z" else "z"
            bench.place(*((start, 150.0) if axis == "z" else (150.0, start)))
            lt, lv = log["t"], log["target"]

            def target(t, lt=lt, lv=lv):
                i = max(0, np.searchsorted(lt, t, side="right") - 1)
                return float(lv[i])

            plans = {axis: {"params": params, "state": state, "mode": 2, "target": target,
                            "kd_code": gains["kd_code"]}}
            trace = bench.run(core, plans, float(lt[-1]), log_every=0.002)[axis]
            sim_v = np.interp(lt, trace["t"], trace["vel"])
            sim_p = np.interp(lt, trace["t"], trace["pos"]) - offset
            moving = np.abs(log["target"]) > 1.0
            # Position drift is re-zeroed every 2 s of log so one slip does not dominate.
            seg = (lt // 2.0).astype(int)
            rel = []
            for s in np.unique(seg):
                m = seg == s
                rel.extend((sim_p[m] - sim_p[m][0]) - (log["pos"][m] - log["pos"][m][0]))
            report[name] = {
                "axis": axis, "samples": int(len(lt)), "duration_s": float(lt[-1]),
                "vel_rmse_mm_s": float(np.sqrt(np.mean((sim_v - log["vel"]) ** 2))),
                "vel_rmse_moving_mm_s": float(np.sqrt(np.mean((sim_v[moving] - log["vel"][moving]) ** 2))),
                "peak_speed_log_sim_mm_s": [float(np.abs(log["vel"]).max()), float(np.abs(sim_v).max())],
                "pos_rmse_2s_window_mm": float(np.sqrt(np.mean(np.square(rel)))),
                "final_pos_log_sim_mm": [float(log["pos"][-1]), float(sim_p[-1])],
                "start_offset_mm": offset, "timing": bench.timing,
            }
            print("validate", name, json.dumps(report[name]), flush=True)
            np.savez_compressed(out / f"validate_{name}.npz", t=lt, log_v=log["vel"], sim_v=sim_v,
                                log_p=log["pos"], sim_p=sim_p, target=log["target"])
    return report


def episode(bench, core, gains, mode, cond):
    """Both axes run their task lists at the same time. Returns per-move metrics."""
    bench.set_condition(cond)
    starts = {a: TASKS[a][0][0] for a in TASKS}
    bench.place(starts["z"], starts["r"])
    plans, schedule = {}, {}
    for a in TASKS:
        state = Core.State()
        core.reset(state, starts[a])
        plans[a] = {"params": core.make(gains[a], 0.5, bench.stroke[a] - 0.5), "state": state, "mode": mode,
                    "kd_code": gains[a]["kd_code"]}
        times = np.cumsum([0.0] + [d for _, d in TASKS[a]])
        goals = [g for g, _ in TASKS[a]]
        schedule[a] = (times, goals)
        plans[a]["target"] = (lambda t, times=times, goals=goals:
                              goals[min(len(goals) - 1, int(np.searchsorted(times, t, side="right") - 1))])
    total = max(s[0][-1] for s in schedule.values())
    trace = bench.run(core, plans, total, log_every=0.002)
    result = {}
    for a, tr in trace.items():
        times, goals = schedule[a]
        moves = []
        for i, goal in enumerate(goals):
            m = (tr["t"] >= times[i]) & (tr["t"] < times[i + 1])
            t, p, v, c = tr["t"][m] - times[i], tr["pos"][m], tr["vel"][m], tr["cmd"][m]
            prev = goals[i - 1] if i else p[0]
            direction = np.sign(goal - prev) or 1.0
            err = p - goal
            bad = (np.abs(err) > SETTLE_MM) | (np.abs(v) > SETTLE_MM_S)
            idx = np.nonzero(bad)[0]
            settle = 0.0 if len(idx) == 0 else float(t[idx[-1]] + 0.002)
            settled = settle <= t[-1] - SETTLE_HOLD_S
            tail = t >= t[-1] - 0.2
            moves.append({
                "goal_mm": goal, "distance_mm": float(abs(goal - prev)),
                "settle_s": settle if settled else None,
                "overshoot_mm": float(max(0.0, np.max(direction * err))),
                "final_err_mm": float(np.mean(np.abs(err[tail]))),
                "peak_cmd": float(np.max(np.abs(c))),
                "limit_touch": bool(np.any((p <= 0.3) | (p >= bench.stroke[a] - 0.3))),
                "allowed_s": float(times[i + 1] - times[i]),
            })
        result[a] = moves
    return result


def move_loss(m, out_max):
    if m["settle_s"] is None:
        base = 10.0 + 2.0 * m["final_err_mm"]
    else:
        base = m["settle_s"] / m["allowed_s"]
    return (base + 0.5 * m["overshoot_mm"] + 2.0 * m["final_err_mm"]
            + 5.0 * m["limit_touch"] + 0.5 * max(0.0, m["peak_cmd"] / out_max - 0.95))


def condition_loss(result, gains):
    return float(np.mean([move_loss(m, gains[a]["out_max"]) for a, ms in result.items() for m in ms]))


def summarize(results):
    flat = [m for r in results for ms in r.values() for m in ms]
    return {
        "moves": len(flat),
        "unsettled": sum(m["settle_s"] is None for m in flat),
        "limit_touch": sum(m["limit_touch"] for m in flat),
        "max_overshoot_mm": max(m["overshoot_mm"] for m in flat),
        "max_final_err_mm": max(m["final_err_mm"] for m in flat),
        "median_settle_s": float(np.median([m["settle_s"] for m in flat if m["settle_s"] is not None] or [np.nan])),
        "short_move_final_err_mm": max(m["final_err_mm"] for m in flat if m["distance_mm"] <= 10),
    }


def evaluate(bench, core, gains, mode, conditions):
    results, losses = [], []
    for cond in conditions:
        r = episode(bench, core, gains, mode, cond)
        results.append(r)
        losses.append(condition_loss(r, gains))
    return float(np.mean(losses) + 0.35 * np.max(losses)), losses, results


def suggest(trial):
    z = dict(FIRMWARE["z"], accel_mm_s2=trial.suggest_float("z_accel", 600, 3000, log=True),
             kp_pos=trial.suggest_float("z_kp_pos", 2.0, 40.0, log=True),
             kp_vel=trial.suggest_float("z_kp_vel", 8.0, 60.0, log=True),
             ki_vel=trial.suggest_float("z_ki_vel", 20.0, 600.0, log=True),
             ff_const=trial.suggest_float("z_ff", 250.0, 550.0),
             coulomb=trial.suggest_float("z_coulomb", 0.0, 500.0),
             coulomb_band_mm_s=trial.suggest_float("z_band", 1.0, 40.0, log=True),
             slew_per_s=trial.suggest_float("z_slew", 4000.0, 30000.0, log=True),
             ka=trial.suggest_float("z_ka", 0.0, 0.6))
    z["limit_hold"] = z["ff_const"]
    r = dict(FIRMWARE["r"], accel_mm_s2=trial.suggest_float("r_accel", 600, 4000, log=True),
             kp_pos=trial.suggest_float("r_kp_pos", 2.0, 40.0, log=True),
             kp_vel=trial.suggest_float("r_kp_vel", 4.0, 60.0, log=True),
             ki_vel=trial.suggest_float("r_ki_vel", 10.0, 600.0, log=True),
             coulomb=trial.suggest_float("r_coulomb", 0.0, 600.0),
             coulomb_band_mm_s=trial.suggest_float("r_band", 1.0, 40.0, log=True),
             slew_per_s=trial.suggest_float("r_slew", 5000.0, 60000.0, log=True),
             ka=trial.suggest_float("r_ka", 0.0, 1.2))
    return {"z": z, "r": r}


def gains_from(params):
    class Fixed:
        def suggest_float(self, name, *_a, **_k):
            return params[name]
    return suggest(Fixed())


def single_changes():
    """Optuna seeds, one change at a time from the deployed 5c09dce8 gains moved into mode 4."""
    # ka seeds are the identified inertia: Z 22 kg x 15.279 mm/rad / 0.9 -> 0.373 mNm per mm/s^2,
    # R 6.5 kg / 9.0 N/A -> 0.722 mA per mm/s^2.
    profile = {"z_accel": 1400, "z_kp_pos": 4, "z_kp_vel": 18, "z_ki_vel": 60, "z_ff": 340, "z_coulomb": 200,
               "z_band": 1, "z_slew": 12000, "z_ka": 0.0,
               "r_accel": 1500, "r_kp_pos": 5, "r_kp_vel": 10, "r_ki_vel": 25, "r_coulomb": 380, "r_band": 1,
               "r_slew": 20000, "r_ka": 0.0}
    yield profile
    inertia = {**profile, "z_ka": 0.373, "r_ka": 0.722}
    yield inertia
    yield {**inertia, "z_slew": 20000, "r_slew": 40000}
    yield {**inertia, "z_band": 10, "r_band": 10}
    yield {**inertia, "z_kp_pos": 8, "r_kp_pos": 8}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--minutes", type=float, default=330.0, help="wall-clock budget for all stages")
    parser.add_argument("--smoke", action="store_true", help="validation on one log per axis, 3 trials, 1 score cond")
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("choose a new output directory")
    args.output.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + args.minutes * 60
    seed = args.seed if args.seed is not None else int(time.strftime("%Y%m%d"))

    from drive import LOWERED_LIDAR_ASSET as USD, DEFAULT_URDF, RPM_PER_RAD_S, start_app

    app = start_app(cpu_threads=4)
    status = 0
    try:
        import carb

        # The tensor views read PhysX directly; writing every 1 ms step back to USD dominated the run time.
        settings = carb.settings.get_settings()
        for key in ("/physics/updateToUsd", "/physics/updateVelocitiesToUsd", "/physics/updateForceSensorsToUsd",
                    "/physics/updateResidualsToUsd"):
            settings.set_bool(key, False)
        import optuna
        from upper_actuator import Actuators, mounted_view
        from upper_motion import JOINT_NAMES, UpperBody, load_limit_profile

        motors = json.loads((HERE / "upper_actuators.json").read_text())
        model = Actuators(motors, 1.0)
        config = {"limit_profile": load_limit_profile(HERE / "upper_limits_2026-11-28.json", DEFAULT_URDF, USD)}
        body = UpperBody(DEFAULT_URDF, config)
        core = Core(args.output / "build")
        contract = {
            "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seed": seed, "smoke": args.smoke,
            "core": str(CORE.relative_to(REPO)), "core_sha256_12": core.sha,
            "motors_sha256_12": hashlib.sha256((HERE / "upper_actuators.json").read_bytes()).hexdigest()[:12],
            "script_sha256_12": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12],
            "theta_hold_deg": THETA_HOLD_DEG, "baseline_gains_5c09dce8": FIRMWARE, "log_gains": LOG_GAINS,
            "tasks": TASKS,
            "search_conditions": SEARCH_CONDITIONS, "score_conditions": SCORE_CONDITIONS,
            "dm_kd_model": {"low": KD_LOW, "knee_rad_s": KD_KNEE, "high": KD_HIGH, "fit_code": KD_CODE_FIT,
                            "other_codes": "scaled linearly (assumption)"},
            "r_kt_nm_per_a": R_KT_NM_PER_A,
            "settle": {"mm": SETTLE_MM, "mm_s": SETTLE_MM_S, "hold_s": SETTLE_HOLD_S},
            "gate_vel_rmse_mm_s": GATE_VEL_RMSE_MM_S, "validation_logs": VALIDATION_LOGS,
            "loss": "condition mean of per-move (settle/allowed or 10+2*err if unsettled) + 0.5*overshoot "
                    "+ 2*final_err + 5*limit_touch + 0.5*max(0, peak/out_max-0.95); "
                    "objective = mean + 0.35*worst condition",
        }
        (args.output / "contract.json").write_text(json.dumps(contract, indent=2) + "\n")
        with mounted_view(USD, body, model.armature, cpu=True) as (view, engine):
            names = view.shared_metatype.dof_names
            indices = [names.index(n) for n in (*JOINT_NAMES, "gripper_link")]
            limits = view.get_dof_max_velocities().copy()
            limits[0, indices[:3]] = model.noload / RPM_PER_RAD_S * model.travel * 1.5
            view.set_dof_max_velocities(limits, np.array([0], dtype=np.int32))
            print("dofs", len(names), names, flush=True)
            bench = Bench(model, body, view, engine, indices)
            bench.place(100.0, 150.0)
            info = {"stroke_mm": bench.stroke, "cad_z_gravity_n": bench.cad_gravity_z,
                    "cad_moving_mass_kg": bench.cad_mass, "armature_kg": bench.base_armature,
                    "z_counterforce_n": bench.z_counterforce}
            print("bench", info, flush=True)

            if args.smoke:
                for a in VALIDATION_LOGS:
                    VALIDATION_LOGS[a] = VALIDATION_LOGS[a][:1]
            t0 = time.monotonic()
            validation = validate(bench, core, args.output)
            gate = {a: all(v["vel_rmse_moving_mm_s"] <= GATE_VEL_RMSE_MM_S[a]
                           for v in validation.values() if v.get("axis") == a) for a in VALIDATION_LOGS}
            (args.output / "validation.json").write_text(json.dumps(
                {"bench": info, "gate_vel_rmse_mm_s": GATE_VEL_RMSE_MM_S, "gate_pass": gate, "logs": validation},
                indent=2) + "\n")
            print("gate", gate, flush=True)

            score_conds = SCORE_CONDITIONS[:1] if args.smoke else SCORE_CONDITIONS
            firmware = {a: dict(FIRMWARE[a]) for a in FIRMWARE}
            base_obj, base_losses, base_res = evaluate(bench, core, firmware, 3, SEARCH_CONDITIONS)
            baseline = {"objective": base_obj, "losses": base_losses, "summary": summarize(base_res),
                        "results": base_res}
            (args.output / "baseline.json").write_text(json.dumps(baseline, indent=2) + "\n")
            print("baseline", base_obj, json.dumps(baseline["summary"]), flush=True)
            per_trial = None

            storage = f"sqlite:///{(args.output / 'optuna.db').resolve()}"
            study = optuna.create_study(study_name="upper_servo", storage=storage, direction="minimize",
                                        sampler=optuna.samplers.TPESampler(seed=seed, multivariate=True))
            for p in single_changes():
                study.enqueue_trial(p)
            trials_log = (args.output / "trials.jsonl").open("a")
            max_trials = 3 if args.smoke else 100000
            search_end = time.monotonic() + 0.75 * (deadline - time.monotonic())
            n = 0
            while n < max_trials:
                if per_trial and time.monotonic() + per_trial > search_end:
                    break
                trial = study.ask()
                start = time.monotonic()
                gains = suggest(trial)
                try:
                    obj, losses, res = evaluate(bench, core, gains, 4, SEARCH_CONDITIONS)
                except Exception as exc:  # a diverging candidate must not stop the night
                    study.tell(trial, state=optuna.trial.TrialState.FAIL)
                    trials_log.write(json.dumps({"number": trial.number, "error": repr(exc)}) + "\n")
                    continue
                study.tell(trial, obj)
                elapsed = time.monotonic() - start
                per_trial = elapsed if per_trial is None else 0.8 * per_trial + 0.2 * elapsed
                trials_log.write(json.dumps({"number": trial.number, "objective": obj, "losses": losses,
                                             "params": trial.params, "summary": summarize(res),
                                             "elapsed_s": elapsed}) + "\n")
                trials_log.flush()
                n += 1
                if n % 10 == 0:
                    print(f"trial {n} best {study.best_value:.4f} baseline {base_obj:.4f}", flush=True)
            trials_log.close()

            # Shortlist: best two distinct trials without unsettled moves or limit touches on search conditions.
            done = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
            done.sort(key=lambda t: t.value)
            rows = {json.loads(line)["number"]: json.loads(line)
                    for line in (args.output / "trials.jsonl").read_text().splitlines() if line.strip()}
            shortlist = []
            for t in done:
                s = rows.get(t.number, {}).get("summary")
                if s and s["unsettled"] == 0 and s["limit_touch"] == 0:
                    shortlist.append(t)
                if len(shortlist) == 2:
                    break
            scored = {"conditions": score_conds}
            entries = [("deployed_5c09dce8_mode3", firmware, 3)] + [
                (f"trial_{t.number}", gains_from(t.params), 4) for t in shortlist]
            for label, gains, mode in entries:
                if time.monotonic() > deadline and mode == 4:
                    scored[label] = {"skipped": "deadline"}
                    continue
                obj, losses, res = evaluate(bench, core, gains, mode, score_conds)
                scored[label] = {"objective": obj, "losses": losses, "summary": summarize(res), "gains": gains,
                                 "mode": mode, "results": res}
                print("score", label, obj, json.dumps(scored[label]["summary"]), flush=True)
            (args.output / "score.json").write_text(json.dumps(scored, indent=2) + "\n")
            summary = {
                "finished": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "trials": len(done),
                "validation_gate_pass": gate, "baseline_search_objective": base_obj,
                "best_search_objective": done[0].value if done else None,
                "best_params": done[0].params if done else None,
                "shortlist": [t.number for t in shortlist],
                "score": {k: v["objective"] for k, v in scored.items() if isinstance(v, dict) and "objective" in v},
                "note": "Simulation only. Candidate gains are not applied to the drives automatically.",
            }
            (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
            print("done", json.dumps(summary), flush=True)
    except Exception:
        traceback.print_exc()
        status = 1
    finally:
        app.close(exit_code=status)
    return status


if __name__ == "__main__":
    sys.exit(main())
