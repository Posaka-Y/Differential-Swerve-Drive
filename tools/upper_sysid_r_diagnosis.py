"""CPU-only R-axis diagnosis. Run with python -m tools.upper_sysid_r_diagnosis.

Fit command-equivalent inverse dynamics, then replay targets through the shared
1 kHz C controller. The nominal 9 N/A fixes the otherwise arbitrary force
scale. Neither the mass nor drag separates motor losses from mechanical ones.
The stage-2 current channel is diagnostic only, never a closed-loop input to
the candidate. No actuator configuration or capture files are written.
"""
import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import tempfile

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import minimize_scalar
from scipy.signal import lfilter

from simulation.isaac_sim import upper_sysid as sysid

DATA = sysid.REPO / ".local/firmware/tests/2026-12-17_upper-sysid/r_basic"
TRAIN = {"static_hold", "micro_vel", "const_vel", "accel_sweep", "legacy_vel"}
HOLDOUT = {"position_step", "holdout"}
N_PER_A = sysid.R_KT_NM_PER_A * sysid.R_EFFICIENCY / sysid.R_TRAVEL_M_PER_RAD
RPM_UNIT = sysid.R_MM_S_PER_ROTOR_RPM
# Frozen R section of tmp/upper-sysid-real-20261217/identified_model.json.
# Keep the comparator reproducible even when that untracked report is absent.
BASE_PLANT = dict(effective_mass_kg=6.059905887016564, gravity_n=0.,
                  coulomb_friction_n=3.690933100727315, static_friction_n=3.745747886657392,
                  viscous_drag_n_s_m=9.270547798386398e-08, stiction_velocity_m_s=.005,
                  extra_coulomb_n=1.8266091022832354, extra_up_n=-1.0173280584687132)
BASE_ACT = dict(delay_s=0., k_e_v_per_krpm=4.325377425431181,
                r_eff_ohm=4.999999999999999, tau_lag_s=.03999999999991026, i_hard_max_a=10.)


def split(segments):
    """Follow stages 1/2 and 3. Reversal is diagnostic only."""
    train = [s for s in segments if s.kind in TRAIN]
    unseen = [s for s in segments if s.kind in HOLDOUT]
    if not train or not unseen or any(s.axis != "r" or s.payload != "empty" for s in segments):
        raise ValueError("Expected empty R training and position_step/holdout traces")
    # load_sysid_dataset prefixes names with capture_index, then payload.
    def capture(s):
        return s.name.split("_empty_", 1)[0]
    if {capture(s) for s in train} & {capture(s) for s in unseen}:
        raise ValueError("Mixed training and holdout in a single capture")
    return train, unseen


@dataclass(frozen=True)
class Model:
    effective_mass_kg: float
    coulomb_n: float
    bias_n: float
    extend_drag_n_s_m: float
    retract_drag_n_s_m: float
    tau_s: float
    travel_per_rpm_distance: float


def _motion(s):
    """Symmetric 12 ms smoothing within one trace, on a uniform MCU time grid."""
    t = np.linspace(0., s.t[-1], len(s.t))
    dt = t[1]
    def smooth(y):
        return gaussian_filter1d(np.interp(t, s.t, y), .012 / dt)
    q = smooth(s.pos_mm)
    v = smooth(s.vel_mm_s)
    a = np.gradient(v, dt)
    # Exclude stops, end contact, and filter edges from the moving-load fit.
    keep = ((t > .05) & (t < t[-1] - .05) & (q > 10.) & (q < s.stroke_mm - 10.)
            & (np.abs(v) > 6.) & (np.interp(t, s.t, s.lim) == 0))
    return dt, keep, np.vstack((v, a, np.gradient(q, dt), smooth(s.cmd_out),
                                smooth(s.meas_effort_si) * 1000., q))


def fit(train):
    """Profile one lumped pole. Solve the linear force balance for each tau.

    F = M dv/dt + Fc sign(v) + bias + B_direction v, in the RPM velocity
    coordinate. A separate encoder/RPM distance ratio is learned from motion.
    No additional transport delay or bus resistance can be inferred this way.
    """
    if not train or any(s.kind not in TRAIN or s.axis != "r" or s.payload != "empty" for s in train):
        raise ValueError("Only empty R training segments may enter fit")
    data = [_motion(s) for s in train]
    v, a, dq, *_ = np.hstack([rows[:, k] for _, k, rows in data])
    design = np.column_stack((a * .001, np.sign(v), np.ones_like(v),
                              np.maximum(v, 0.) * .001, np.minimum(v, 0.) * .001))
    if np.linalg.matrix_rank(design) < design.shape[1]:
        raise ValueError("Need both directions and varied speeds and accelerations")
    # Fit the distance scale independently of acceleration-related phase offset.
    scale = np.linalg.lstsq(np.column_stack((v, a)), dq, rcond=None)[0][0]
    inverse = np.linalg.pinv(design)

    def solve(tau):
        force = []
        for dt, keep, rows in data:
            u = rows[3]
            alpha = dt / (tau + dt)
            lagged, _ = lfilter([alpha], [1., alpha - 1.], u, zi=[(1. - alpha) * u[0]])
            force.append(lagged[keep] * (.001 * N_PER_A))
        y = np.concatenate(force)
        params = inverse @ y
        return float(np.mean((design @ params - y) ** 2)), params

    result = minimize_scalar(lambda tau: solve(tau)[0], bounds=(0., .040), method="bounded",
                             options={"xatol": 1e-7})
    _, params = solve(result.x)
    if not result.success or min(scale, *params[[0, 1, 3, 4]]) <= 0:
        raise ValueError("Nonphysical fit or lag search failure")
    return Model(*map(float, params), float(result.x), float(scale))


def replay(core, s, p):
    """Same initialization, target hold and tick subdivision as stage 3."""
    params = core.make(s.params, s.params["min_mm"] - s.origin_mm,
                       s.params["max_mm"] - s.origin_mm)
    state = core.State()
    q, v = float(s.pos_mm[0]), float(s.vel_mm_s[0])
    core.reset(state, q)
    state.cmd, state.integral, state.ref_mm = s.cmd_out[0], s.integral[0], s.ref_pos_mm[0]
    force = state.cmd * .001 * N_PER_A
    pos, vel, cmd = np.empty((3, len(s.t)))
    pos[0], vel[0], cmd[0] = q, v, state.cmd
    for i, interval in enumerate(np.diff(s.t)):
        ticks = max(1, round(interval / .001))
        dt = float(interval / ticks)
        for _ in range(ticks):
            lim = int(q <= .3) | (2 if q >= s.stroke_mm - .3 else 0)
            u = core.step(params, state, int(s.mode[i]), float(s.target[i]), q,
                          round(v / RPM_UNIT) * RPM_UNIT, lim)
            force += dt / (p.tau_s + dt) * (.001 * N_PER_A * u - force)
            drag = p.extend_drag_n_s_m if v >= 0 else p.retract_drag_n_s_m
            resist = p.coulomb_n * math.tanh(v / 2.) + p.bias_n + drag * v * .001
            v += 1000. * dt * (force - resist) / p.effective_mass_kg
            q += dt * v * p.travel_per_rpm_distance
            if q < 0 or q > s.stroke_mm:
                q, v = min(s.stroke_mm, max(0., q)), 0.
        pos[i + 1], vel[i + 1], cmd[i + 1] = q, v, state.cmd
    return pos, vel, cmd


def evidence(train):
    """Quantify current-channel discrepancies without using step or reversal data."""
    v, a, _, u, meas, q = np.hstack([rows[:, k] for dt, k, rows in map(_motion, train)])
    steady = (np.abs(a) < 100.) & (q > 140.) & (np.abs(v) > 10.)
    # Compare conditional slopes with shared intercept, Coulomb and asymmetry terms.
    design = np.column_stack((v, np.sign(v), np.ones_like(v), np.abs(v)))
    slopes = np.linalg.lstsq(design[steady], np.column_stack((u, meas))[steady], rcond=None)[0][0]
    bus = np.concatenate([s.v_bus_v for s in train])
    rpm = np.concatenate([s.aux_vel_si for s in train])
    speed = np.concatenate([s.vel_mm_s for s in train])
    cmd = np.concatenate([s.cmd_out for s in train])
    current = np.concatenate([s.meas_effort_si for s in train])
    ceiling = bus * 1000. / BASE_ACT["k_e_v_per_krpm"]
    clipped = (rpm * cmd > 0) & (np.abs(rpm) >= ceiling)
    # One-at-a-time perturbations at the frozen solution, no refitting. Pool
    # samples as in stage 2's grid selection (not the macro-averaged report).
    current_rmse = {}
    for label, change in (("baseline", {}), ("delay_1ms", {"delay_s": .001}),
                          ("tau_4ms", {"tau_lag_s": .004}), ("resistance_1ohm", {"r_eff_ohm": 1.})):
        act = {**BASE_ACT, **change}
        predicted = np.concatenate([sysid.simulate_stage2_actuator(s, act) for s in train])
        current_rmse[label] = float(1000 * np.sqrt(np.mean((predicted - current) ** 2)))
    return dict(
        stage2_pooled_rmse_ma=current_rmse,
        steady_samples=int(steady.sum()),
        steady_cmd_slope_ma_per_mm_s=float(slopes[0]),
        steady_feedback_slope_ma_per_mm_s=float(slopes[1]),
        steady_gap_slope_ma_per_mm_s=float(slopes[0] - slopes[1]),
        median_bus_v=float(np.median(bus)),
        baseline_zero_current_speed_mm_s=float(np.median(ceiling) * RPM_UNIT),
        motoring_samples_above_ceiling=int(clipped.sum()),
        median_signed_feedback_above_ceiling_a=(
            float(np.median(current[clipped] * np.sign(rpm[clipped]))) if clipped.any() else None),
        peak_abs_cmd_ma=float(np.max(np.abs(cmd))),
        command_at_limit_samples=sum(int(np.sum(abs(s.cmd_out) >= s.params["out_max"])) for s in train),
        rpm_conversion_max_abs_error_mm_s=float(np.max(np.abs(rpm * RPM_UNIT - speed))),
        encoder_mm_per_count=36. * math.pi / (8192 * 36),
        controller_hz=1000, capture_hz=sorted({int(round(1 / np.median(np.diff(s.t)), -1)) for s in train}),
    )


def rmse(err):
    return dict(samples=len(err), pos_rmse_mm=float(np.sqrt(np.mean(err[:, 0] ** 2))),
                vel_rmse_mm_s=float(np.sqrt(np.mean(err[:, 1] ** 2))))


def score(segments, residuals):
    """Macro-average trial RMSE for the gate. Pool samples only within bins."""
    per_trial = {s.name: dict(kind=s.kind, **rmse(e)) for s, e in zip(segments, residuals)}
    hold = [r for r in per_trial.values() if r["kind"] in HOLDOUT]
    result = {key: float(np.mean([r[key] for r in hold])) for key in ("pos_rmse_mm", "vel_rmse_mm_s")}
    result["gate_pass"] = result["pos_rmse_mm"] <= 6. and result["vel_rmse_mm_s"] <= 35.
    result["per_trial"] = per_trial
    for label, kinds in (("train", TRAIN), ("holdout", HOLDOUT)):
        pairs = [(s, e) for s, e in zip(segments, residuals) if s.kind in kinds]
        v = np.concatenate([s.vel_mm_s for s, _ in pairs])
        err = np.vstack([e for _, e in pairs])
        masks = {"extend": v > 2., "retract": v < -2., "rest": np.abs(v) <= 2.}
        for lo, hi in ((0, 40), (40, 100), (100, 200), (200, 300), (300, math.inf)):
            masks[f"{lo}-{hi}"] = (np.abs(v) >= lo) & (np.abs(v) < hi)
        result[label + "_bins"] = {k: rmse(err[m]) for k, m in masks.items() if m.any()}
    return result


def diagnose(data_dir=DATA, *, exclude_overflow=False):
    data_dir = Path(data_dir)
    captures = json.loads((data_dir / "run_manifest.json").read_text())["segments"]
    segments = sysid.load_sysid_dataset(data_dir)
    # The shared loader skips absent/short files. Never report a better score
    # simply because a trial was lost when copying a capture directory.
    expected = [f"{cap['capture_index']:02d}_{cap.get('payload', 'empty')}_{sub['name']}"
                for cap in captures for sub in cap["sub_segments"] if sub["kind"] != "setup"]
    if sorted(expected) != sorted(s.name for s in segments) or len(set(expected)) != len(expected):
        raise ValueError("Missing, duplicated or unexpected trace segment")
    overflow = [c["capture_index"] for c in captures if c.get("clock_sync", {}).get("overflow")]
    train, unseen = split(segments)
    if exclude_overflow:
        # Retain exactly the original scoring traces. Only change fitting inputs.
        train = [s for s in train if int(s.name.split("_", 1)[0]) not in overflow]
        if not train:
            raise ValueError("No training captures without overflow")
    p = fit(train)
    baseline, candidate = [], []
    with tempfile.TemporaryDirectory() as tmp:
        core = sysid.CServoCore(Path(tmp))
        for s in segments:
            b = sysid.simulate_stage3_closed_loop(core, s, BASE_PLANT, BASE_ACT)
            pos, vel, _ = replay(core, s, p)
            baseline.append(np.column_stack((b["pos_mm"] - s.pos_mm, b["vel_mm_s"] - s.vel_mm_s)))
            candidate.append(np.column_stack((pos - s.pos_mm, vel - s.vel_mm_s)))
    return dict(core_sha256_12=core.sha, overflow_captures=overflow,
                train=[s.name for s in train], holdout=[s.name for s in unseen],
                training_evidence=evidence(train),
                baseline=dict(**score(segments, baseline), plant=BASE_PLANT, actuator=BASE_ACT,
                              bounds=["viscous_drag_n_s_m", "r_eff_ohm", "tau_lag_s"],
                              delay_grid_s=[0., .001]),
                candidate=dict(**score(segments, candidate), parameters=asdict(p),
                               bounds=[] if 1e-6 < p.tau_s < .040 - 1e-6 else ["tau_s"],
                               omitted=["r_eff_ohm", "k_e_v_per_krpm", "delay_s"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = diagnose(args.data_dir)
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
        return
    b, c = report["baseline"], report["candidate"]
    print(f"R closed loop | core {report['core_sha256_12']} | {len(report['train'])} train | "
          f"{len(report['holdout'])} unseen | mean trial RMSE")
    print("model          mm    mm/s   gate   active bounds")
    for label, r in (("baseline", b), ("candidate", c)):
        print(f"{label:10} {r['pos_rmse_mm']:6.3f} {r['vel_rmse_mm_s']:7.3f}   "
              f"{'PASS' if r['gate_pass'] else 'FAIL'}   {', '.join(r['bounds']) or 'none'}")
    print("Unseen RMSE (mm, mm/s)           baseline       candidate")
    for k in report["holdout"] + list(b["holdout_bins"]):
        if k == "extend":
            print("Pooled by direction (rest <= 2 mm/s) and absolute measured speed (mm/s)")
        name = "per_trial" if k in report["holdout"] else "holdout_bins"
        print(f"{k:29}", *(f"{r[name][k]['pos_rmse_mm']:6.2f} {r[name][k]['vel_rmse_mm_s']:7.2f}"
                                 for r in (b, c)))
    e = report["training_evidence"]
    print(f"Train steady slopes (mA per mm/s): command {e['steady_cmd_slope_ma_per_mm_s']:.3f}, "
          f"feedback {e['steady_feedback_slope_ma_per_mm_s']:.3f}. "
          f"Command limit samples {e['command_at_limit_samples']}.")
    print(f"Baseline motoring ceiling hits zero at {e['baseline_zero_current_speed_mm_s']:.1f} mm/s. "
          f"{e['motoring_samples_above_ceiling']} training samples above it, median directional "
          f"feedback {e['median_signed_feedback_above_ceiling_a']} A.")
    print("Train current RMSE (mA), one change per run:",
          ", ".join(f"{k}={v:.2f}" for k, v in e["stage2_pooled_rmse_ma"].items()))
    print("Command-equivalent fit:", ", ".join(f"{k}={v:.6g}" for k, v in c["parameters"].items()))
    print("Baseline delay 0 of {0, 1} ms. Candidate folds delay into one pole and omits bus clipping.")
    print("Speed-dependent losses and feedback filtering are hypotheses. No independent load sensor.")
    if report["overflow_captures"]:
        print("Manifest overflow flags (recorded samples retained):", report["overflow_captures"])


if __name__ == "__main__":
    main()
