"""Run persistent Isaac Lab search, prepare daytime tests, and fit real-to-sim parameters."""

import argparse
import fcntl
import hashlib
from itertools import product
import json
import math
import os
from pathlib import Path
from shutil import which
import statistics
import subprocess
import sys
import time
from types import SimpleNamespace

import optuna

from codex_loop import read_json
from night_review_api import DIAGNOSTIC_MODEL, REVIEW_MODEL, ask
from lab_batch import (
    COMMAND_SCALE_RANGE, DEFAULT_F405_LIBRARY, DEFAULT_FRICTION_RANGE, DEFAULT_LIBRARY, DEFAULT_TORQUE_SCALE_RANGE,
    METRES_PER_DEMAND_RPM_SECOND, RAMP_RATES, REPO, TRANSLATION_GAIN_LIMIT, build_cases,

)
from rl_optuna import DEFAULT_ASSET, write_json
from simulation_process import run_simulation
from straight_speed_ramp import RAMP_RATE_RPM_S

HERE = Path(__file__).resolve().parent
METRICS = ("tracking_rms", "stop_rms", "post_release_distance_m")
TRANSLATION_ANGLES = (0, 90, 180, -90, 45, 135, -135, -45)
TRANSLATION_INITIAL_GAINS = (5.0, 10.0, 15.0, 25.0, 50.0, 100.0)
RAMP_INITIAL_PAIRS = ((90.0, 70.0), (85.0, 72.0))
INFEASIBLE_PENALTY = 1e3
CONSTRAINT_EPS = 1e-9
MONITOR_SCHEMA = {
    "type": "object",
    "properties": {"status": {"type": "string", "enum": ["continue", "inspect", "plateau", "control_change"]},
                   "summary": {"type": "string"},
                   "hypothesis": {"type": "string"}},
    "required": ["status", "summary", "hypothesis"],
    "additionalProperties": False,
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs(asset, library):
    from pxr import UsdUtils

    layers, assets, unresolved = UsdUtils.ComputeAllDependencies(str(asset))
    if unresolved:
        raise ValueError(f"Unresolved USD dependencies: {unresolved}")
    paths = {Path(layer.realPath) for layer in layers} | set(map(Path, assets))
    paths.update((asset, library, HERE / "drive.py", HERE / "lab_batch.py", Path(__file__),
                  REPO / "tools/linux/straight_speed_ramp.py", REPO / "tools/linux/straight_lateral_control.py"))
    return {str(path): digest(path) for path in sorted(paths)}


def _is_signal_crash(returncode):
    return returncode < 0 or returncode >= 128


def run_batch(directory, label, cases, config, timeout=240, *, managed_group=False, retries=2):
    plan = directory / f"{label}-plan.json"
    output = directory / f"{label}-sim.json"
    log_path = directory / f"{label}.log"
    write_json(plan, cases)
    command = [
        sys.executable, "-u", str(HERE / "lab_batch.py"), "--visualizer", "none",
        "--device", config["device"], "--usd", config["usd"], "--library", config["library"],
        "--duration", str(config["duration_s"]), "--stop", str(config["stop_s"]),
        "--cases", str(plan), "--output", str(output),
    ] + (["--f405-library", config["f405_library"]] if "f405_library" in config else [])
    deadline = time.monotonic() + timeout
    for attempt in range(retries + 1):
        remaining = max(1.0, deadline - time.monotonic())
        try:
            with log_path.open("w") as log:
                run_simulation(
                    command,
                    stdout=log, stderr=subprocess.STDOUT, timeout=remaining, managed_group=managed_group,
                )
            break
        except subprocess.CalledProcessError as error:
            if attempt >= retries or not _is_signal_crash(error.returncode) or time.monotonic() + 5.0 >= deadline:
                raise
            # Preserve crashed startup log (e.g. transient Kit SIGSEGV 139) before retrying.
            if log_path.exists():
                log_path.replace(directory / f"{label}.attempt{attempt + 1}.log")
            time.sleep(2.0)
    result = read_json(output)["cases"]
    if len(result) != len(cases):
        raise ValueError(f"{label}: expected {len(cases)} simulation results")
    return result


def aggregate(cases):
    scores = sorted(case["score"] for case in cases)
    tail = scores[-max(1, math.ceil(len(scores) / 4)):]
    return {
        "score": (statistics.mean(scores) + statistics.mean(tail)) / 2,
        "mean": statistics.mean(scores),
        "worst": scores[-1],
        "failures": sum(case["failed"] for case in cases),
    }


def randomized(config, seed):
    return build_cases(SimpleNamespace(
        randomize=True, seed=seed, num_envs=config["envs"], forward_only=False,
        friction_range=config["friction_range"], torque_scale_range=config["torque_scale_range"],
    ))


def with_scale(cases, scale):
    return [{**case, "command_scale": scale} for case in cases]


def ramp_cases(config, seed, params):
    cases = randomized(config, seed)
    speed = config["cruise_rpm"] * METRES_PER_DEMAND_RPM_SECOND
    if config["objective"] == "translation":
        return [{**case, "axis": "forward", "setpoint": speed,
                 "distance_m": config["distance_m"], "cruise_rpm": config["cruise_rpm"],
                 "accel_rpm_s": RAMP_RATE_RPM_S, "brake_rpm_s": RAMP_RATE_RPM_S,
                 "travel_angle_deg": TRANSLATION_ANGLES[index % len(TRANSLATION_ANGLES)], **params}
                for index, case in enumerate(cases)]
    return [{**case, "axis": "forward", "setpoint": -speed if index % 2 else speed,
             "distance_m": config["distance_m"], "cruise_rpm": config["cruise_rpm"], **params}
            for index, case in enumerate(cases)]


def ramp_tolerances(objective):
    metrics = {
        "stop_time_s": 0.05, "stop_error_m": 0.005, "peak_lateral_m": 0.005,
        "peak_yaw_deg": 0.5, "wheel_rpm_p99": 3.0,
    }
    if objective == "translation":
        metrics["cross_track_rms_m"] = 0.003
        metrics["estimate_peak_error_m"] = 0.005
    return metrics


def _metric_value(case, key):
    value = case.get(key)
    if value is None and key == "wheel_rpm_p99":
        value = case.get("peak_wheel_rpm")
    return value


def _compact_lane(case, keys):
    out = {"failed": bool(case.get("failed", False))}
    for key in keys:
        value = _metric_value(case, key)
        if value is not None:
            out[key] = value
    return out


def paired_constraints(baseline, candidate, objective):
    tolerances = ramp_tolerances(objective)
    failures = float(sum(bool(case.get("failed", False)) for case in candidate))
    baseline_failed = any(bool(case.get("failed", False)) for case in baseline)
    values = [failures]
    if failures > 0.0 or baseline_failed or len(baseline) != len(candidate):
        values.extend(INFEASIBLE_PENALTY for _ in tolerances)
        return values
    pairs = list(zip(baseline, candidate))
    for key, tolerance in tolerances.items():
        deltas = []
        valid = True
        for before, after in pairs:
            bval = _metric_value(before, key)
            aval = _metric_value(after, key)
            if (not isinstance(bval, (int, float)) or not isinstance(aval, (int, float))
                    or not math.isfinite(bval) or not math.isfinite(aval)):
                valid = False
                break
            deltas.append(float(aval) - float(bval))
        if valid and deltas:
            excess = max(deltas) - tolerance
            values.append(0.0 if 0.0 < excess <= CONSTRAINT_EPS else excess)
        else:
            values.append(INFEASIBLE_PENALTY)
    return values


def trial_constraints(trial):
    constraints = trial.user_attrs.get("constraints")
    if constraints is None:
        return ()
    return tuple(float(value) for value in constraints)


def is_feasible_trial(trial):
    constraints = trial.user_attrs.get("constraints")
    if constraints is None:
        return True
    return all(float(value) <= CONSTRAINT_EPS for value in constraints)


def _normalized_violation(trial, objective):
    constraints = trial.user_attrs.get("constraints")
    if not constraints:
        return 0.0
    scales = (1.0, *ramp_tolerances(objective).values())
    total = 0.0
    for value, scale in zip(constraints, scales):
        excess = max(0.0, float(value))
        if excess > 0.0:
            total += excess / scale
    return total


def select_best_trial(completed, *, ramps=False, objective="distance-ramp"):
    if not completed:
        raise ValueError("No completed trials available")
    if not ramps:
        return min(completed, key=lambda t: (t.value, t.number))
    feasible = [trial for trial in completed if is_feasible_trial(trial)]
    if feasible:
        return min(feasible, key=lambda t: (t.value, t.number))
    return min(completed, key=lambda t: (_normalized_violation(t, objective), t.value, t.number))


def ramp_packet(config, trial, baseline, candidate, baseline_params=None):
    # Require all lanes to settle, and bound the worst paired regression
    # before proposing a faster ramp for real-world validation.
    objective = config.get("objective", "distance-ramp")
    metrics = ramp_tolerances(objective)
    translation = objective == "translation"
    summary = {"baseline": aggregate(baseline), "candidate": aggregate(candidate)}
    complete = not (summary["baseline"]["failures"] or summary["candidate"]["failures"])
    pairs = list(zip(baseline, candidate))
    worst_delta = {key: max(_metric_value(after, key) - _metric_value(before, key) for before, after in pairs)
                   for key in metrics} if complete else {}
    worst_conditions = {}
    if complete:
        for key in metrics:
            before, after = max(pairs, key=lambda pair: _metric_value(pair[1], key) - _metric_value(pair[0], key))
            worst_conditions[key] = {
                **{field: before[field] for field in ("travel_angle_deg", "setpoint", "friction", "torque_scale")
                   if field in before},
                "baseline": _metric_value(before, key), "candidate": _metric_value(after, key),
            }
    eligible = (complete and summary["candidate"]["score"] < summary["baseline"]["score"]
                and all(worst_delta[key] <= tolerance + CONSTRAINT_EPS for key, tolerance in metrics.items()))
    angles = TRANSLATION_ANGLES if translation else (0, 180)
    tests = [{"travel_angle_deg": angle, "profile": profile}
             for angle in angles for profile in ("baseline", "candidate")] if eligible else []
    return {
        "campaign_id": config["campaign_id"], "trial": trial.number,
        "objective": config.get("objective", "distance-ramp"),
        "cruise_rpm": config["cruise_rpm"], "distance_m": config["distance_m"],
        "baseline": baseline_params or dict.fromkeys(trial.params, RAMP_RATE_RPM_S), "candidate": trial.params,
        "simulation_holdout": {**summary, "improved": eligible,
                               "worst_paired_delta": worst_delta, "worst_conditions": worst_conditions,
                               "paired_lanes": len(pairs), "allowed_regression": metrics},
        "test_cases": tests,
    }


def monitor(directory, name, summary, *, plateau=False):
    model = DIAGNOSTIC_MODEL if plateau else REVIEW_MODEL
    key = os.getenv("OPENAI_API_KEY")
    if key:
        try:
            instructions = (
                "Isaac Labの夜間制御改善を日本語でレビューする。以下の集計だけを根拠に、"
                "比較した条件・単位・組数、改善した指標、最も悪化した条件、失敗・欠測を示す。"
                "パラメータを続けるか、同定か、制御の変更が必要かを分け、仮説と反証条件を述べる。"
                "シム結果から実機反映を決めない。"
            )
            reply = json.loads(ask(key, instructions, summary, MONITOR_SCHEMA, model=model))
            if (not isinstance(reply, dict) or set(reply) != set(MONITOR_SCHEMA["required"])
                    or reply["status"] not in ("continue", "inspect", "plateau", "control_change")
                    or not all(isinstance(reply[k], str) for k in ("summary", "hypothesis"))):
                raise ValueError("invalid Codex status response")
        except (OSError, ValueError, TimeoutError) as error:
            reply = {"status": "unavailable", "error_type": type(error).__name__}
    else:
        reply = {"status": "unavailable", "error_type": "missing_key"}
    write_json(directory / f"monitor-{name}.json", {**summary, "review_model": model, "codex": reply})


def day_packet(config, best, baseline, candidate):
    conditions = (("forward", 0.16), ("lateral", 0.14), ("yaw", 0.44), ("forward", -0.16))
    test_cases = [{"case_id": f"baseline-{i + 1}", "axis": axis, "setpoint": speed,
                   "role": "fit" if i < 3 else "check", "command_scale": 1.0}
                  for i, (axis, speed) in enumerate(conditions)]
    eligible = candidate["score"] < baseline["score"] and candidate["failures"] <= baseline["failures"]
    if eligible:
        test_cases += [{**case, "case_id": case["case_id"].replace("baseline", "candidate"),
                        "role": "candidate_check", "command_scale": best.params["command_scale"]}
                       for case in test_cases]
    return {
        "campaign_id": config["campaign_id"], "trial": best.number, "command_scale": best.params["command_scale"],
        "simulation_holdout": {"baseline": baseline, "candidate": candidate, "improved": eligible},
        "duration_s": config["duration_s"], "stop_s": config["stop_s"],
        "sampling_s": 0.05, "test_cases": test_cases,
    }


def measurement_template(packet):
    return {
        "campaign_id": packet["campaign_id"], "trial": packet["trial"],
        "floor": "", "hardware_config": "",
        "cases": [{"case_id": c["case_id"], **dict.fromkeys(METRICS)} for c in packet["test_cases"]],
    }


def night(args):
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.wait_for_gpu:
            wait_for_gpu(directory, args.wait_for_gpu)
        run_night(args)


def wait_for_gpu(directory, timeout_hours):
    if not which("nvidia-smi"):
        raise RuntimeError("nvidia-smi is required to wait for the GPU")
    sys.path.insert(0, str(HERE.parent / "workbench"))
    from motion_nightly import resources_available

    deadline = time.monotonic() + timeout_hours * 3600
    write_json(directory / "queue.json", {"phase": "waiting_for_gpu"})
    available_since = None
    while time.monotonic() < deadline:
        now = time.monotonic()
        if resources_available():
            available_since = now if available_since is None else available_since
            if now - available_since >= 10:
                write_json(directory / "queue.json", {"phase": "started"})
                return
        else:
            available_since = None
        time.sleep(min(10, max(0, deadline - time.monotonic())))
    write_json(directory / "queue.json", {"phase": "gpu_wait_expired"})
    raise TimeoutError("No idle GPU before the wait deadline")


def run_night(args):
    directory = args.directory
    calibration = read_json(args.calibration) if args.calibration else None
    if calibration and not calibration.get("accepted"):
        raise ValueError("The calibration did not improve the independent check")
    asset, library = args.usd.resolve(strict=True), args.library.resolve(strict=True)
    config = {
        "campaign_id": directory.name, "device": args.device, "usd": str(asset), "library": str(library),
        "duration_s": args.duration, "stop_s": args.stop, "seed": args.seed, "envs": args.envs,
        "batch_size": args.batch_size,
        "friction_range": list(calibration["friction_range"]) if calibration else list(DEFAULT_FRICTION_RANGE),
        "torque_scale_range": list(calibration["torque_scale_range"]) if calibration else list(DEFAULT_TORQUE_SCALE_RANGE),
        "calibration_sha256": digest(args.calibration) if calibration else None,
        "sha256": inputs(asset, library),
    }
    ramps = args.objective != "command-scale"
    translation = args.objective == "translation"
    s_curve_max = float(getattr(args, "s_curve_max", 0.0))
    baseline_rates = dict.fromkeys(("accel_rpm_s", "brake_rpm_s"), RAMP_RATE_RPM_S)
    if ramps:
        config.update(objective=args.objective, cruise_rpm=args.cruise_rpm, distance_m=args.distance_m)
        if not translation and s_curve_max > 0.0:
            config["s_curve_max"] = s_curve_max
            baseline_rates["s_curve_s"] = 0.0
    if translation:
        f405_library = args.f405_library.resolve(strict=True)
        config["f405_library"] = str(f405_library)
        config["baseline_lateral_gain"] = args.baseline_lateral_gain
        config["sha256"].update({str(path): digest(path) for path in (
            f405_library, HERE / "lab_translation_odometry.py", HERE / "odom_roller_contact.py")})
        baseline_rates = {"lateral_gain_deg_per_m": args.baseline_lateral_gain}
    config_path = directory / "campaign.json"
    if config_path.exists() and read_json(config_path) != config:
        raise ValueError("Use a new directory when changing campaign configuration or code")
    write_json(config_path, config)
    study = optuna.create_study(
        direction="minimize", study_name="night", storage=f"sqlite:///{directory / 'study.sqlite3'}",
        load_if_exists=True,
    )
    # Only one coordinator can own this directory. An interrupted wave can be discarded safely.
    for trial in study.get_trials(states=(optuna.trial.TrialState.RUNNING,)):
        study.tell(trial.number, state=optuna.trial.TrialState.FAIL)
    if ramps and not study.trials:
        study.enqueue_trial(baseline_rates)
        if translation:
            for gain in TRANSLATION_INITIAL_GAINS:
                if gain != args.baseline_lateral_gain:
                    study.enqueue_trial({"lateral_gain_deg_per_m": gain})
        else:
            for name in ("accel_rpm_s", "brake_rpm_s"):
                for rate in RAMP_RATES:
                    study.enqueue_trial({**baseline_rates, name: rate})
            for accel, brake in RAMP_INITIAL_PAIRS:
                study.enqueue_trial({**baseline_rates, "accel_rpm_s": accel, "brake_rpm_s": brake})
            if s_curve_max > 0.0:
                for accel, brake, s_curve in (
                    (95.0, 82.0, min(0.08, s_curve_max)),
                    (100.0, 80.0, min(0.12, s_curve_max)),
                    (95.0, 76.0, min(0.15, s_curve_max)),
                    (90.0, 75.0, min(0.20, s_curve_max)),
                ):
                    study.enqueue_trial({"accel_rpm_s": accel, "brake_rpm_s": brake, "s_curve_s": s_curve})
    training = randomized(config, args.seed)
    baseline_lanes = None
    if ramps:
        for prior in study.get_trials(states=(optuna.trial.TrialState.COMPLETE,)):
            if prior.number == 0 and "baseline_lanes" in prior.user_attrs:
                baseline_lanes = prior.user_attrs["baseline_lanes"]
                break
        if baseline_lanes is None and (directory / "trial-00000-sim.json").exists():
            tolerances = ramp_tolerances(args.objective)
            baseline_lanes = [_compact_lane(c, tolerances) for c in read_json(directory / "trial-00000-sim.json")["cases"]]
    deadline = time.monotonic() + args.hours * 3600
    reviewed_count = len(study.get_trials(states=(optuna.trial.TrialState.COMPLETE,)))
    review_time = time.monotonic()
    plateau_reviewed = False
    errors = 0
    while time.monotonic() < deadline:
        completed = study.get_trials(states=(optuna.trial.TrialState.COMPLETE,))
        # Keeping each ramp candidate in the same physical lanes makes the comparison paired.
        count = min(1 if ramps else args.batch_size, args.trials - len(completed))
        if count <= 0:
            break
        # Seed each wave from its persisted trial history, including interrupted trials.
        sampler_kwargs = {"seed": (args.seed + len(study.trials)) % (2**32)}
        if ramps:
            sampler_kwargs["constraints_func"] = trial_constraints
        study.sampler = optuna.samplers.TPESampler(**sampler_kwargs)
        trials = [study.ask() for _ in range(count)]
        if ramps:
            rates = {}
            for key in baseline_rates:
                if key == "s_curve_s":
                    bounds = (0.0, s_curve_max)
                else:
                    bounds = (0.0, TRANSLATION_GAIN_LIMIT) if translation else RAMP_RATES
                rates[key] = trials[0].suggest_float(key, *bounds)
            cases = ramp_cases(config, args.seed, rates)
        else:
            scales = [trial.suggest_float("command_scale", *COMMAND_SCALE_RANGE) for trial in trials]
            cases = [case for scale in scales for case in with_scale(training, scale)]
        label = f"trial-{trials[0].number:05d}"
        try:
            results = run_batch(directory, label, cases, config, timeout=max(1, min(240, deadline - time.monotonic())))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            for trial in trials:
                study.tell(trial, state=optuna.trial.TrialState.FAIL)
            errors += 1
            status = {"phase": "search_error", "last_wave": label, "error": type(error).__name__}
            write_json(directory / "status.json", status)
            if args.monitor_every or args.monitor_minutes:
                monitor(directory, label, status)
            if errors >= 2:
                break
            continue
        errors = 0
        for index, trial in enumerate(trials):
            lane_results = results[index * args.envs:(index + 1) * args.envs]
            result = aggregate(lane_results)
            trial.set_user_attr("metrics", result)
            if ramps:
                tolerances = ramp_tolerances(args.objective)
                compact = [_compact_lane(c, tolerances) for c in lane_results]
                if baseline_lanes is None and (trial.number == 0 or trial.params == baseline_rates):
                    baseline_lanes = compact
                    trial.set_user_attr("baseline_lanes", baseline_lanes)
                if baseline_lanes is not None:
                    constraints = paired_constraints(baseline_lanes, compact, args.objective)
                    trial.set_user_attr("constraints", constraints)
                    trial.set_user_attr("feasible", all(value <= 0.0 for value in constraints))
            study.tell(trial, result["score"])
        completed = study.get_trials(states=(optuna.trial.TrialState.COMPLETE,))
        best_selected = select_best_trial(completed, ramps=ramps, objective=args.objective)
        tail = completed[-args.plateau_window:]
        older = completed[:-args.plateau_window]
        if ramps:
            older_feasible = [t for t in older if is_feasible_trial(t)]
            plateau = bool(older_feasible and is_feasible_trial(best_selected)
                           and min(t.value for t in older_feasible) - best_selected.value < args.plateau_delta)
        else:
            plateau = bool(older and min(t.value for t in older) - study.best_value < args.plateau_delta)
        status = {
            "phase": "search", "objective": args.objective, "last_wave": label,
            "completed": len(completed), "budget_trials": args.trials, "lanes": args.envs,
            "best_score": best_selected.value,
            "best_params": best_selected.params,
            "best_trial": best_selected.number,
            "plateau_suspected": plateau,
            "recent_trials": [
                {
                    "trial": t.number, **t.params, **t.user_attrs["metrics"],
                    **({"feasible": is_feasible_trial(t), "constraints": t.user_attrs.get("constraints")}
                       if ramps else {}),
                }
                for t in tail[-12:]
            ],
        }
        if ramps:
            status["feasible_trials"] = sum(1 for t in completed if is_feasible_trial(t))
            status["best_feasible"] = is_feasible_trial(best_selected)
        write_json(directory / "status.json", status)
        now = time.monotonic()
        trial_due = args.monitor_every > 0 and len(completed) - reviewed_count >= args.monitor_every
        time_due = args.monitor_minutes > 0 and now - review_time >= args.monitor_minutes * 60
        if trial_due or time_due:
            monitor(directory, label, status)
            reviewed_count, review_time = len(completed), now
        if plateau and not plateau_reviewed and (args.monitor_every or args.monitor_minutes):
            monitor(directory, f"{label}-plateau", status, plateau=True)
        plateau_reviewed = plateau

    completed = study.get_trials(states=(optuna.trial.TrialState.COMPLETE,))
    if not completed:
        raise RuntimeError("No successful search wave. Check the campaign status and simulator logs")
    trial = select_best_trial(completed, ramps=ramps, objective=args.objective)
    if ramps:
        baseline = run_batch(directory, "holdout-baseline",
                             ramp_cases(config, args.seed + 1, baseline_rates), config)
        candidate = run_batch(directory, f"holdout-{trial.number}",
                              ramp_cases(config, args.seed + 1, trial.params), config)
        packet = ramp_packet(config, trial, baseline, candidate, baseline_rates)
    else:
        holdout = randomized(config, args.seed + 1)
        baseline = aggregate(run_batch(directory, "holdout-baseline", with_scale(holdout, 1.0), config))
        candidate = aggregate(run_batch(directory, f"holdout-{trial.number}", with_scale(
            holdout, trial.params["command_scale"]), config))
        packet = day_packet(config, trial, baseline, candidate)
        write_json(directory / "day-measured-template.json", measurement_template(packet))
    write_json(directory / "day-tests.json", packet)
    status = {"phase": "day_validation_ready", "completed": len(completed),
              "best_trial": trial.number, "objective": args.objective, "best_params": trial.params,
              **packet["simulation_holdout"]}
    write_json(directory / "status.json", status)
    if args.monitor_every or args.monitor_minutes:
        monitor(directory, "final", status)
    print(json.dumps(status), flush=True)


def loss(sim, measured):
    if sim["failed"]:
        return 25.0
    weights = (1.0, 1.0, 10.0)
    return sum((weight * (sim[key] - measured[key])) ** 2 for key, weight in zip(METRICS, weights))


def grid_values(low, high, steps):
    return [low + (high - low) * i / (steps - 1) for i in range(steps)]


def daytime_comparison(targets, measurements):
    pairs = []
    for case_id, case in targets.items():
        if case["role"] != "candidate_check" or case_id not in measurements:
            continue
        base_id = case_id.replace("candidate", "baseline")
        pairs.append({
            "axis": case["axis"], "setpoint": case["setpoint"],
            "baseline": {key: measurements[base_id][key] for key in METRICS},
            "candidate": {key: measurements[case_id][key] for key in METRICS},
        })
    return pairs


def calibrate(args):
    directory = args.directory
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fit_real(args)


def fit_real(args):
    directory = args.directory
    config = read_json(directory / "campaign.json")
    packet = read_json(directory / "day-tests.json")
    for filename, expected in config["sha256"].items():
        if digest(Path(filename)) != expected:
            raise ValueError(f"Campaign input has changed: {filename}")
    data = read_json(args.measured)
    if (data["campaign_id"] != packet["campaign_id"] or data["trial"] != packet["trial"]
            or not data["floor"].strip() or not data["hardware_config"].strip()):
        raise ValueError("Measurements must match the campaign and identify the floor and hardware")
    targets = {case["case_id"]: case for case in packet["test_cases"]}
    measured = {}
    for row in data["cases"]:
        key = row["case_id"]
        if key not in targets or key in measured or not all(
            type(row[metric]) in (float, int) and math.isfinite(row[metric]) and row[metric] >= 0 for metric in METRICS
        ):
            raise ValueError(f"Invalid or duplicate measurement {key}")
        measured[key] = row
    baseline_cases = [case for case in targets.values() if case["role"] in ("fit", "check")]
    if any(case["case_id"] not in measured for case in baseline_cases):
        raise ValueError("Measurements must include all baseline fit and independent check conditions")
    frictions = grid_values(*config["friction_range"], args.grid)
    torques = grid_values(*config["torque_scale_range"], args.grid)
    old = (statistics.mean(config["friction_range"]), statistics.mean(config["torque_scale_range"]))
    pairs = list(dict.fromkeys([old, *product(frictions, torques)]))
    plan = [{**case, "friction": friction, "torque_scale": torque}
            for friction, torque in pairs for case in baseline_cases]
    fitting_dir = directory / f"fit-{digest(args.measured)[:12]}-{args.grid}"
    fitting_dir.mkdir(exist_ok=True)
    sims = run_batch(fitting_dir, "fit", plan, config)
    grouped = {}
    for sim in sims:
        errors = grouped.setdefault((sim["friction"], sim["torque_scale"]), {"fit": [], "check": []})
        errors[sim["role"]].append(loss(sim, measured[sim["case_id"]]))
    best = min(grouped, key=lambda key: statistics.mean(grouped[key]["fit"]))
    # Recheck the fitted/old models in identical lane positions, independently of the fit grid.
    checks = [case for case in baseline_cases if case["role"] == "check"]
    check_loss = []
    for label, (friction, torque) in (("check-old", old), ("check-fit", best)):
        replay = [{**case, "friction": friction, "torque_scale": torque} for case in checks]
        result = run_batch(fitting_dir, label, replay, config)
        check_loss.append(statistics.mean(loss(sim, measured[sim["case_id"]]) for sim in result))
    improved = check_loss[1] < check_loss[0]
    ranges = []
    for center, existing in zip(best, (config["friction_range"], config["torque_scale_range"])):
        # Keep neighboring points; the fitted grid point has limited resolution.
        step = (existing[1] - existing[0]) / (args.grid - 1)
        ranges.append([max(existing[0], center - step), min(existing[1], center + step)])
    result = {
        "campaign_id": config["campaign_id"], "trial": packet["trial"], "floor": data["floor"],
        "hardware_config": data["hardware_config"], "measured_sha256": digest(args.measured),
        "accepted": improved, "best_friction": best[0], "best_torque_scale": best[1],
        "fit_loss": statistics.mean(grouped[best]["fit"]),
        "check_loss": {"old": check_loss[0], "fitted": check_loss[1]},
        "daytime_comparisons": daytime_comparison(targets, measured),
        "friction_range": ranges[0] if improved else config["friction_range"],
        "torque_scale_range": ranges[1] if improved else config["torque_scale_range"],
    }
    write_json(fitting_dir / "calibration.json", result)
    print(fitting_dir / "calibration.json", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    search = commands.add_parser("night")
    search.add_argument("directory", type=Path)
    search.add_argument("--hours", type=float, default=8)
    search.add_argument("--objective", choices=("command-scale", "distance-ramp", "translation"), default="command-scale")
    search.add_argument("--cruise-rpm", type=float, default=120)
    search.add_argument("--distance-m", type=float, default=3)
    search.add_argument("--trials", type=int, help="total completed trials, including resumed trials")
    search.add_argument("--envs", type=int, default=24)
    search.add_argument("--batch-size", type=int, default=2)
    search.add_argument("--seed", type=int, default=42)
    search.add_argument("--device", choices=("cpu", "cuda:0"), default="cpu")
    search.add_argument("--wait-for-gpu", type=float, metavar="HOURS",
                        help="wait for the shared SimSync GPU to go idle before launching Lab")
    search.add_argument("--duration", type=float)
    search.add_argument("--stop", type=float)
    search.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    search.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    search.add_argument("--calibration", type=Path)
    search.add_argument("--f405-library", type=Path, default=DEFAULT_F405_LIBRARY)
    search.add_argument("--baseline-lateral-gain", type=float, default=0.0)
    search.add_argument("--s-curve-max", type=float, default=0.0,
                        help="max S-curve jerk transition time [s] for distance-ramp search (0 disables)")
    search.add_argument("--monitor-every", type=int, default=10, help="completed trials between Codex checks (0 disables)")
    search.add_argument("--monitor-minutes", type=float, default=10, help="minutes between Codex checks (0 disables)")
    search.add_argument("--plateau-window", type=int, default=20)
    search.add_argument("--plateau-delta", type=float, default=0.003)
    real = commands.add_parser("real-to-sim")
    real.add_argument("directory", type=Path)
    real.add_argument("--measured", required=True, type=Path)
    real.add_argument("--grid", type=int, choices=range(3, 6), default=3)
    args = parser.parse_args()
    args.directory = args.directory.resolve()
    if args.command == "night":
        ramps = args.objective != "command-scale"
        if args.wait_for_gpu is not None and (args.device != "cuda:0" or not math.isfinite(args.wait_for_gpu)
                                              or args.wait_for_gpu <= 0):
            parser.error("--wait-for-gpu requires cuda:0 and a positive number of hours")
        if ramps and not (100 <= args.cruise_rpm <= 200 and 0.5 <= args.distance_m <= 3.0):
            parser.error("distance objectives require 100–200 rpm and a leg of 0.5–3 m")
        if args.objective == "translation" and (args.envs < len(TRANSLATION_ANGLES)
                                                 or not 0 <= args.baseline_lateral_gain <= TRANSLATION_GAIN_LIMIT):
            parser.error("translation requires at least eight lanes and a baseline gain in [0, 100] deg/m")
        if args.trials is None:
            args.trials = 12 if ramps else 1000
        if args.duration is None:
            args.duration = (args.distance_m / (args.cruise_rpm * METRES_PER_DEMAND_RPM_SECOND)
                             + args.cruise_rpm / RAMP_RATES[0] + 4) if ramps else 1.2
        if args.stop is None:
            args.stop = 1.0 if ramps else 0.5
        if (not all(math.isfinite(v) and v > 0 for v in (args.hours, args.plateau_delta))
                or not all(math.isfinite(v) and v >= 0.05 for v in (args.duration, args.stop))
                or min(args.trials, args.batch_size, args.plateau_window) < 1
                or args.envs < 6 or args.seed < 0 or args.monitor_every < 0
                or not math.isfinite(args.s_curve_max) or not (0.0 <= args.s_curve_max <= 1.0)
                or not math.isfinite(args.monitor_minutes) or args.monitor_minutes < 0):
            parser.error("invalid search budget, episode length, seed, or monitoring interval")
        night(args)
    else:
        calibrate(args)


if __name__ == "__main__":
    main()
