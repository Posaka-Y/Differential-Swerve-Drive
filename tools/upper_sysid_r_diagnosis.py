"""CPU-only R-axis diagnosis. Run with python -m tools.upper_sysid_r_diagnosis.

Fit command-equivalent inverse dynamics, then replay targets through the shared
1 kHz C controller. The nominal 9 N/A fixes the otherwise arbitrary force
scale. Neither the mass nor drag separates motor losses from mechanical ones.
The stage-2 current channel is diagnostic only, never a closed-loop input to
the candidate. --review writes plots/metrics, --export-candidate writes a
separate dated actuator spec. Neither changes nominal parameters or captures.
"""
import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path
import tempfile

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import minimize_scalar
from scipy.signal import lfilter

from simulation.isaac_sim import upper_sysid as sysid

CANDIDATE = sysid.HERE / "upper_actuators_candidate_20261226.json"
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


def capture(s):
    return s.capture_id if s.capture_id is not None else s.name.split("_empty_", 1)[0]


def split(segments):
    """Follow stages 1/2 and 3. Reversal is diagnostic only."""
    train = [s for s in segments if s.kind in TRAIN]
    unseen = [s for s in segments if s.kind in HOLDOUT]
    if not train or not unseen or any(s.axis != "r" or s.payload != "empty" for s in segments):
        raise ValueError("Expected empty R training and position_step/holdout traces")
    ids = {capture(s) for s in train}
    reserved = {capture(s) for s in unseen}
    reversal = {capture(s) for s in segments if s.kind == "reversal"}
    if ids & (reserved | reversal) or reserved & reversal:
        raise ValueError("Mixed training, reversal or holdout in a single capture")
    if any(s.kind not in TRAIN | HOLDOUT | {"reversal"} for s in segments):
        raise ValueError("Unrecognized R trial")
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
    delay_ms: int = 0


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


def fit(train, min_speed=6., delay_ms=0, weighting="uniform"):
    """Profile one lumped pole. Solve the linear force balance for each tau.

    F = M dv/dt + Fc sign(v) + bias + B_direction v, in the RPM velocity
    coordinate. A separate encoder/RPM distance ratio is learned from motion.
    An optional integer command delay is fixed before fitting the pole. The
    two are confounded at this sample rate. Neither measures bus resistance.
    """
    if not train or any(s.kind not in TRAIN or s.axis != "r" or s.payload != "empty" for s in train):
        raise ValueError("Only empty R training segments may enter fit")
    data = []
    for s in train:
        dt, keep, rows = _motion(s)
        if delay_ms:
            grid = np.arange(len(s.t))
            rows[3] = np.interp(grid - delay_ms * .001 / dt, grid, rows[3])
        data.append((dt, keep & (np.abs(rows[0]) > min_speed), rows))
    v, a, dq, *_ = np.hstack([rows[:, k] for _, k, rows in data])
    design = np.column_stack((a * .001, np.sign(v), np.ones_like(v),
                              np.maximum(v, 0.) * .001, np.minimum(v, 0.) * .001))
    if len(v) < design.shape[1] or np.linalg.matrix_rank(design) < design.shape[1]:
        raise ValueError("Need both directions and varied speeds and accelerations")
    # Fit the distance scale independently of acceleration-related phase offset.
    scale = np.linalg.lstsq(np.column_stack((v, a)), dq, rcond=None)[0][0]
    weight = {"uniform": np.ones_like(v), "fast": np.sqrt(abs(v)),
              "slow": 1. + 10. / (abs(v) + 1.), "accel": 1. + np.minimum(abs(a) / 1000., 3.)}[weighting]
    design = design * weight[:, None]
    inverse = np.linalg.pinv(design)

    def solve(tau):
        force = []
        for dt, keep, rows in data:
            u = rows[3]
            alpha = dt / (tau + dt)
            lagged, _ = lfilter([alpha], [1., alpha - 1.], u, zi=[(1. - alpha) * u[0]])
            force.append(lagged[keep] * (.001 * N_PER_A))
        y = np.concatenate(force) * weight
        params = inverse @ y
        return float(np.mean((design @ params - y) ** 2)), params

    result = minimize_scalar(lambda tau: solve(tau)[0], bounds=(0., .040), method="bounded",
                             options={"xatol": 1e-7})
    _, params = solve(result.x)
    if (not result.success or not np.isfinite([*params, scale, result.x]).all()
            or min(scale, params[0], params[1] - abs(params[2]), *params[3:]) <= 0):
        raise ValueError("Nonphysical fit or lag search failure")
    return Model(*map(float, params), float(result.x), float(scale), delay_ms)


def replay(core, s, p):
    """Same initialization, target hold and tick subdivision as stage 3."""
    plant = dict(effective_mass_kg=p.effective_mass_kg, coulomb_friction_n=p.coulomb_n,
                 bias_n=p.bias_n, viscous_drag_extend_n_s_m=p.extend_drag_n_s_m,
                 viscous_drag_retract_n_s_m=p.retract_drag_n_s_m,
                 travel_per_rpm_distance=p.travel_per_rpm_distance)
    act = dict(model_type=sysid.R_MODEL, tau_lag_s=p.tau_s, delay_s=p.delay_ms * .001)
    r = sysid.simulate_stage3_closed_loop(core, s, plant, act)
    return r["pos_mm"], r["vel_mm_s"], r["cmd_out"]


def select_model(core, train):
    """Four folds by acquisition, never splitting adjacent segments of one run."""
    if not train or any(s.kind not in TRAIN for s in train):
        raise ValueError("Training captures only")
    folds = [int(capture(s)) % 4 for s in train]
    if len(set(folds)) != 4:
        raise ValueError("Need training data in all four capture folds")
    trials = []
    settings = [(v, d, "uniform") for v in (6, 12, 25, 40) for d in range(4)]
    settings += [(6, 0, w) for w in ("fast", "slow", "accel")]
    for speed, delay, weight in settings:
        errors = []
        for k in range(4):
            p = fit([s for s, f in zip(train, folds) if f != k], speed, delay, weight)
            for s, f in zip(train, folds):
                if f == k:
                    q, v, _ = replay(core, s, p)
                    errors.append(np.sqrt(np.mean(np.square([q - s.pos_mm, v - s.vel_mm_s]), axis=1)))
        pos, vel = np.mean(errors, axis=0)
        trials.append(dict(min_speed=speed, delay_ms=delay, weighting=weight,
                           pos_rmse_mm=float(pos), vel_rmse_mm_s=float(vel),
                           loss=float(pos / 6 + vel / 35)))
    best = min(trials, key=lambda r: r["loss"])
    return fit(train, best["min_speed"], best["delay_ms"], best["weighting"]), trials


def candidate_spec(p):
    """Full nominal spec with an isolated R replacement, including replay-only fields."""
    spec = json.loads((sysid.HERE / "upper_actuators.json").read_text())
    r = spec["r"]
    # The identified Coulomb term already incorporates the mean cable load.
    r.pop("upper_end_drag", None)
    r.update(model_type=sysid.R_MODEL, armature=max(0., p.effective_mass_kg - 1.998070),
             effective_mass_kg=p.effective_mass_kg, bias_n=p.bias_n,
             viscous_drag=(p.extend_drag_n_s_m + p.retract_drag_n_s_m) / 2,
             viscous_drag_extend=p.extend_drag_n_s_m, viscous_drag_retract=p.retract_drag_n_s_m,
             coulomb_friction_n=p.coulomb_n, static_friction_n=p.coulomb_n,
             travel_per_rpm_distance=p.travel_per_rpm_distance, tau_lag_s=p.tau_s,
             delay_s=p.delay_ms / 1000.)
    return spec


def from_spec(spec):
    r = spec["r"]
    return Model(r["effective_mass_kg"], r["coulomb_friction_n"], r["bias_n"],
                 r["viscous_drag_extend"], r["viscous_drag_retract"], r["tau_lag_s"],
                 r["travel_per_rpm_distance"], round(r["delay_s"] * 1000))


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


def timing(segments, residuals):
    """Onset of sustained directed motion and worst error after a target reversal."""
    events, peaks, early = [], [], []
    for s, err in zip(segments, residuals):
        steps = np.flatnonzero(np.diff(s.target)) + 1
        if s.kind == "reversal":
            for before, i, end in zip(steps, steps[1:], [*steps[2:], len(s.t)]):
                if (s.target[i] - s.target[i-1]) * (s.target[before] - s.target[before-1]) >= 0.:
                    continue
                stop = min(end, np.searchsorted(s.t, s.t[i] + .250))
                early.append(float(np.max(np.abs(err[i:stop, 0]))))
                peaks.append(float(np.max(np.abs(err[i:end, 0]))))
        if s.kind not in HOLDOUT:
            continue
        for i, end in zip(steps, [*steps[1:], len(s.t)]):
            direction = np.sign(s.target[i] - s.target[i-1])

            def onset(v):
                active = direction * v[i:end] >= 5.
                starts = np.flatnonzero(active & ~np.r_[False, active[:-1]])
                stops = np.flatnonzero(active & ~np.r_[active[1:], False])
                for a, b in zip(starts, stops):
                    if s.t[i+b] - s.t[i+a] >= .005:
                        return float(1000. * (s.t[i+a] - s.t[i]))
                return None

            events.append(dict(trial=s.name, step_mm=float(s.target[i] - s.target[i-1]),
                               measured_ms=onset(s.vel_mm_s), predicted_ms=onset(s.vel_mm_s + err[:, 1])))
    matched = [(e["measured_ms"], e["predicted_ms"]) for e in events
               if e["measured_ms"] is not None and e["predicted_ms"] is not None]
    return dict(onsets=events, missed=len(events)-len(matched),
                measured_onset_ms=float(np.mean([a for a, _ in matched])) if matched else None,
                predicted_onset_ms=float(np.mean([b for _, b in matched])) if matched else None,
                onset_mae_ms=float(np.mean([abs(a-b) for a, b in matched])) if matched else None,
                reversal_first_250ms_peaks_mm=early,
                reversal_peaks_mm=peaks, reversal_peak_mm=max(peaks, default=None))


def force_checks(train, p):
    """Nested inverse-force fits at a fixed lag, on moving training samples only."""
    blocks = []
    for s in train:
        dt, k, rows = _motion(s)
        v, a, _, u, _, q = rows
        alpha = dt / (p.tau_s + dt)
        lagged, _ = lfilter([alpha], [1., alpha-1.], u, zi=[(1.-alpha)*u[0]])
        blocks.append(np.vstack((v, a, q, lagged * .001 * N_PER_A))[:, k])
    v, a, q, force = np.hstack(blocks)
    sign = np.sign(v)
    basic = [a * .001, sign, np.ones_like(v), v * .001]
    directional = basic + [abs(v) * .001]
    checks = {}
    for name, columns in (
        ("symmetric_drag", basic), ("directional", directional),
        ("stribeck_20mm_s", directional + [sign * np.exp(-(v / 20.)**2)]),
        ("inner_140mm", directional + [sign * np.clip(1. - q / 140., 0., 1.)]),
    ):
        matrix = np.column_stack(columns)
        params = np.linalg.lstsq(matrix, force, rcond=None)[0]
        checks[name] = dict(rmse_n=float(np.sqrt(np.mean((matrix @ params - force)**2))),
                            last_coefficient=float(params[-1]))
    return checks


def plot_review(out, segments, residuals):
    from matplotlib.figure import Figure
    fig = Figure(figsize=(12, 6.2), layout="constrained")
    axes = fig.subplots(2, 2)
    fig.suptitle("R axis   /   17 Dec 2026     •     1 kHz closed-loop replay", weight="bold")
    panels = [(i, s) for i, s in enumerate(segments) if s.kind in HOLDOUT | {"reversal"}]
    for ax, (i, s) in zip(axes.flat, panels):
        name = s.name.split("_empty_r_")[-1].replace("_", " ").replace("3 10", "3 / 10")
        ax.set_title(name.capitalize() + (" mm" if name.startswith("step") else " (diagnostic)"), loc="left")
        for (key, errors), color in zip(residuals.items(), ("#b85123", "#7786ac", "#00736a")):
            ax.plot(s.t, errors[i][:, 0], label=key, color=color, linewidth=1.35)
        ax.grid(alpha=.2)
        ax.set(xlabel="MCU time (s)", ylabel="Position error (mm)")
    axes[0, 0].legend(ncol=3, fontsize=8)
    fig.savefig(out / "r_holdout.png", dpi=150)


def diagnose(data_dir=DATA, review=None):
    data_dir = Path(data_dir)
    captures = json.loads((data_dir / "run_manifest.json").read_text())["segments"]
    segments = sysid.load_sysid_dataset(data_dir)
    # The shared loader skips absent/short files. Check both metadata and content
    # so duplicating a file under a different capture index cannot cross folds.
    expected = [f"{cap['capture_index']:02d}_{cap.get('payload', 'empty')}_{sub['name']}"
                for cap in captures for sub in cap["sub_segments"] if sub["kind"] != "setup"]
    if sorted(expected) != sorted(s.name for s in segments) or len(set(expected)) != len(expected):
        raise ValueError("Missing, duplicated or unexpected trace segment")
    digests = [hashlib.sha256((data_dir / c["trace_file"]).read_bytes()).digest() for c in captures]
    if len(set(digests)) != len(captures) or len({c["capture_index"] for c in captures}) != len(captures):
        raise ValueError("Duplicate capture")
    if any(not np.isfinite(s.t).all() or np.any(np.diff(s.t) <= 0) for s in segments):
        raise ValueError("Invalid MCU clock")
    overflow = [c["capture_index"] for c in captures if c.get("clock_sync", {}).get("overflow")]
    train, unseen = split(segments)
    residuals = dict(baseline=[], current=[], candidate=[])
    with tempfile.TemporaryDirectory() as tmp:
        core = sysid.CServoCore(Path(tmp))
        current = fit(train)
        selected, cv = select_model(core, train)
        # Score the same parameters a consumer gets from the serialized file.
        candidate = from_spec(json.loads(json.dumps(candidate_spec(selected), allow_nan=False)))
        for s in segments:
            b = sysid.simulate_stage3_closed_loop(core, s, BASE_PLANT, BASE_ACT)
            residuals["baseline"].append(np.column_stack((b["pos_mm"] - s.pos_mm, b["vel_mm_s"] - s.vel_mm_s)))
            for key, p in (("current", current), ("candidate", candidate)):
                pos, vel, _ = replay(core, s, p)
                residuals[key].append(np.column_stack((pos - s.pos_mm, vel - s.vel_mm_s)))
    report = dict(core_sha256_12=core.sha, overflow_captures=overflow,
                  captures=len(captures), trace_set_sha256=hashlib.sha256(b"".join(digests)).hexdigest(),
                  train=[s.name for s in train], holdout=[s.name for s in unseen],
                  reversal=[s.name for s in segments if s.kind == "reversal"],
                  training_evidence=evidence(train), force_checks=force_checks(train, current),
                  cross_validation=cv, selected_cv=min(cv, key=lambda r: r["loss"]))
    for name, errors in residuals.items():
        report[name] = dict(**score(segments, errors), **timing(segments, errors))
    report["baseline"].update(plant=BASE_PLANT, actuator=BASE_ACT,
                              bounds=["viscous_drag_n_s_m", "r_eff_ohm", "tau_lag_s"],
                              delay_grid_s=[0., .001])
    for key, p in (("current", current), ("candidate", candidate)):
        report[key].update(parameters=asdict(p),
                           bounds=[] if 1e-6 < p.tau_s < .040 - 1e-6 else ["tau_s"],
                           omitted=["r_eff_ohm", "k_e_v_per_krpm"])
    if review:
        review.mkdir(parents=True, exist_ok=True)
        (review / "r_metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        plot_review(review, segments, residuals)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--review", type=Path)
    parser.add_argument("--export-candidate", action="store_true")
    args = parser.parse_args()
    report = diagnose(args.data_dir, args.review)
    if args.export_candidate:
        spec = candidate_spec(Model(**report["candidate"]["parameters"]))
        CANDIDATE.write_text(json.dumps(spec, indent=2, allow_nan=False) + "\n")
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
        return
    b, c = report["baseline"], report["candidate"]
    print(f"R closed loop | core {report['core_sha256_12']} | {len(report['train'])} train | "
          f"{len(report['holdout'])} unseen | mean trial RMSE")
    print("model          mm    mm/s   gate   active bounds")
    for label, r in (("baseline", b), ("current", report["current"]), ("candidate", c)):
        print(f"{label:10} {r['pos_rmse_mm']:6.3f} {r['vel_rmse_mm_s']:7.3f}   "
              f"{'PASS' if r['gate_pass'] else 'FAIL'}   {', '.join(r['bounds']) or 'none'}")
    print("Onset and peak position error after reversal")
    for label in ("baseline", "current", "candidate"):
        record = report[label]
        print(f"{label:10} mean onset {record['predicted_onset_ms']} ms, "
              f"MAE {record['onset_mae_ms']} ms, reversal {record['reversal_peak_mm']} mm")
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
    print("Baseline delay 0 of {0, 1} ms. Candidate profiles integer delay and omits bus clipping.")
    print("Speed-dependent losses and feedback filtering are hypotheses. No independent load sensor.")
    if report["overflow_captures"]:
        print("Manifest overflow flags (recorded samples retained):", report["overflow_captures"])


if __name__ == "__main__":
    main()
