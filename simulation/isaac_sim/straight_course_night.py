"""Compare 3 m course control variants in the same Isaac Lab lanes."""

import argparse
from datetime import datetime
import hashlib
from itertools import product
import json
from pathlib import Path
import random
from statistics import mean
import subprocess

from lab_batch import DEFAULT_ASSET, DEFAULT_F405_LIBRARY, DEFAULT_LIBRARY, REPO

ARMS = {"current": (False, 0.0), "fixed_course": (True, 0.0), "cross_track": (True, 25.0)}
PARAMETER_SPACE = {
    "direction": {"type": "choice", "values": ("forward", "reverse"), "initial": "forward"},
    "lateral_gain_deg_per_m": {"type": "integer", "min": 0, "max": 50, "step": 1, "initial": 25},
}
GAIN_FIELD = PARAMETER_SPACE["lateral_gain_deg_per_m"]
COURSE_GAINS = range(GAIN_FIELD["min"], GAIN_FIELD["max"] + 1, GAIN_FIELD["step"])
COURSE_PROBES = tuple(f"{direction}/{gain}" for direction in PARAMETER_SPACE["direction"]["values"]
                      for gain in COURSE_GAINS)
COURSE_PROBE_BATCH_TIMEOUT = 360
COURSE_PROBE_TIMEOUT = 2 * COURSE_PROBE_BATCH_TIMEOUT + 30
METRICS = ("peak_lateral_m", "cross_track_rms_m", "peak_yaw_deg", "stop_error_m",
           "stop_time_s", "peak_wheel_rpm", "estimate_peak_error_m", "peak_correction_deg")


def simulation_inputs():
    here = Path(__file__).resolve().parent
    config = dict(device="cuda:0", usd=str(DEFAULT_ASSET), library=str(DEFAULT_LIBRARY),
                  f405_library=str(DEFAULT_F405_LIBRARY), duration_s=20.0, stop_s=2.0)
    paths = [here / name for name in ("straight_course_night.py", "course_pdca.py", "night_pdca.py",
                                     "drive.py", "lab_batch.py", "lab_translation_odometry.py",
                                     "campaign.py", "simulation_process.py", "night_optuna.py", "course_evidence.py")]
    paths += [REPO / "tools/linux" / name for name in ("straight_lateral_control.py", "straight_speed_ramp.py")]
    paths += [DEFAULT_ASSET, DEFAULT_LIBRARY, DEFAULT_F405_LIBRARY]
    return config, {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def build_scenarios(parameters, seed):
    scenarios = {}
    for phase, phase_seed in (("explore", seed), ("validate", seed + 1_000_000),
                              ("fixed_holdout", 9147)):
        rng = random.Random(phase_seed)

        def locations(name, unit, bounds, nominal):
            if name not in parameters:
                return nominal
            item = parameters[name]
            low, high = item["center"] - item["half_width"], item["center"] + item["half_width"]
            if item["unit"] != unit or low < bounds[0] or high > bounds[1]:
                raise ValueError(f"Unsupported course distribution: {name}")
            return tuple(low + (high - low) * (
                i + (0.5 if phase == "explore" else rng.uniform(0.1, 0.9))) / len(nominal)
                         for i in range(len(nominal)))

        frictions = (0.35, 0.45, 0.65, 0.80)
        biases = (-0.75, 0., 0.75)
        if phase != "explore":
            frictions = tuple(rng.uniform(low, high) for low, high in
                              ((0.36, 0.44), (0.46, 0.54), (0.57, 0.64), (0.69, 0.79)))
            biases = (rng.uniform(-0.70, -0.40), rng.uniform(-0.20, 0.20), rng.uniform(0.40, 0.70))
        frictions = locations("friction", "1", (0, float("inf")), frictions)
        biases = locations("steer_bias_deg", "deg", (-2, 2), biases)
        conditions = list(product(frictions, (1, -1), biases))
        rng.shuffle(conditions)
        scenarios[phase] = {"seed": phase_seed, "conditions": conditions}
    return scenarios


def run(directory, rpm, seed, smoke, probe=None, validation=False, reference_gains=(25., 25.), *,
        managed_group=False, run_manifest=None, fixed_holdout=False):
    from campaign import run_batch, write_json
    from straight_speed_ramp import METRES_PER_DEMAND_RPM_SECOND, RAMP_RATE_RPM_S

    directory.mkdir(parents=True, exist_ok=True)
    config, hashes = simulation_inputs()
    scenarios = build_scenarios({}, seed - 1_000_000 if validation else seed) if run_manifest is None else run_manifest["scenarios"]
    versions = {}
    deadline = None
    if run_manifest is not None:
        if run_manifest["sha256"] != hashes or run_manifest["config"] != config:
            raise ValueError("Simulation inputs differ from the scheduled run manifest")
        versions = {key: run_manifest[key] for key in ("fw_ver", "model_ver", "ctrl_ver")}
        deadline = datetime.fromisoformat(run_manifest["deadline"])
        reference_gains = run_manifest["reference_gains"]
    phase = "fixed_holdout" if fixed_holdout else "validate" if validation else "explore"
    scenario = scenarios[phase]
    seed, conditions = scenario["seed"], scenario["conditions"]
    indexed = [(f"{phase}/{index}", case) for index, case in enumerate(conditions)]
    if smoke and run_manifest is None:
        conditions = [(0.65, direction, 0.75) for direction in (1, -1)]
    elif smoke:
        conditions = [next(case for case in conditions if case[1] == direction) for direction in (1, -1)]
    if smoke:
        indexed = [(f"{phase}/{index}", case) for index, case in enumerate(conditions)]
    arms = ARMS
    comparisons = [("current", "fixed_course"), ("fixed_course", "cross_track")]
    if probe:
        direction, gain = probe.split("/")
        if versions:
            reference = versions["ctrl_ver"]
            candidate = {"reference_ctrl_ver": reference, "direction": direction, "lateral_gain_deg_per_m": float(gain)}
            versions.update(reference_ctrl_ver=reference,
                            ctrl_ver=hashlib.sha256(json.dumps(candidate, sort_keys=True).encode()).hexdigest()[:12])
        indexed = [(identifier, case) for identifier, case in indexed
                   if case[1] == {"forward": 1, "reverse": -1}[direction]]
        arms = {"fixed_course": ARMS["fixed_course"], "cross_track": ARMS["cross_track"],
                "probe": (True, float(gain))}
        comparisons = [("fixed_course", "cross_track"), ("fixed_course", "probe"),
                       ("cross_track", "probe")]
        if fixed_holdout:
            arms = {"initial": ARMS["cross_track"], "probe": arms["probe"]}
            comparisons = [("initial", "probe")]
    conditions = [case for _, case in indexed]
    design = dict(rpm=rpm, distance_m=3.0, conditions=conditions, arms=arms, seed=seed,
                  reference_gains=reference_gains, probe=probe, validation=validation, smoke=smoke,
                  config=config, sha256=hashes, phase=phase, **versions)
    manifest = directory / "course-plan.json"
    if manifest.exists() and json.loads(manifest.read_text()) != json.loads(json.dumps(design)):
        raise ValueError("Course comparison plan changed")
    write_json(manifest, design)
    summary_path = directory / "summary.json"
    if not summary_path.exists():
        write_json(summary_path, dict(status="running", backend="Isaac Lab CUDA", rpm=rpm,
                   distance_m=3.0, completed_runs=0, planned_runs=len(conditions)*len(arms), **versions))
    cases = [dict(scenario_id=identifier, axis="forward", setpoint=direction * rpm * METRES_PER_DEMAND_RPM_SECOND,
                  friction=friction, torque_scale=1.0, distance_m=3.0, cruise_rpm=rpm,
                  accel_rpm_s=RAMP_RATE_RPM_S, brake_rpm_s=RAMP_RATE_RPM_S,
                  travel_angle_deg=0.0, test_steer_bias_deg=bias)
             for identifier, (friction, direction, bias) in indexed]
    results = {}
    reference = dict(zip((1, -1), reference_gains))
    batches = {name: [dict(case, course_yaw_compensation=course, lateral_gain_deg_per_m=(
        reference[direction] if name == "cross_track" else gain))
        for case, (_, direction, _) in zip(cases, conditions)] for name, (course, gain) in arms.items()}

    def measure(name, batch):
        saved = directory / f"{name}-sim.json"
        if saved.exists():
            return json.loads(saved.read_text())["cases"]
        timeout = COURSE_PROBE_BATCH_TIMEOUT if probe else 1800
        if deadline is not None:
            timeout = min(timeout, (deadline - datetime.now(deadline.tzinfo)).total_seconds())
            if timeout <= 0:
                raise subprocess.TimeoutExpired(["course-batch", name], timeout)
        return run_batch(directory, name, batch, config, timeout=timeout, managed_group=managed_group)

    if probe:
        # Adjacent environments use the same logical lane conditions. Rotate role placement
        # across groups so any physical grid offset is shared among the arms.
        names = list(arms)
        batch = [dict(batches[name][index], course_arm=name) for index in range(len(cases))
                 for name in names[index % len(names):] + names[:index % len(names)]]
        combined = measure("probe-batch", batch)
        raw = directory / "probe-batch-sim.json"
        metadata = json.loads(raw.read_text()) if raw.exists() else {}
        for name in names:
            by_id = {row["scenario_id"]: row for row in combined if row["course_arm"] == name}
            if len(by_id) != len(cases):
                raise ValueError(f"Missing or duplicate logical lanes for {name}")
            results[name] = [by_id[case["scenario_id"]] for case in cases]
            write_json(directory / f"{name}-sim.json", {**metadata, "cases": results[name],
                       "num_envs": len(results[name]), "batch_num_envs": len(combined)})
    for name in (("probe",) if probe else arms):
        if not probe:
            results[name] = measure(name, batches[name])
        summary = {}
        for label, rows in results.items():
            summary[label] = {}
            for direction in ("forward", "reverse"):
                selected = [r for r in rows if (r["setpoint"] > 0) == (direction == "forward")]
                valid = [r for r in selected if not r["failed"]]
                summary[label][direction] = dict(runs=len(selected), failures=len(selected)-len(valid),
                    mean={key: mean(r[key] for r in valid) for key in METRICS} if valid else {},
                    worst={key: max(r[key] for r in valid) for key in METRICS} if valid else {})
        matched = [dict(scenario_id=identifier, friction=f, direction=d, injected_steer_deg=b,
                        measurements={label: {"environment": rows[i].get("environment"),
                                              **{key: rows[i][key] for key in ("failed", *METRICS)}}
                                      for label, rows in results.items()})
                   for i, (identifier, (f, d, b)) in enumerate(indexed)]
        changes = {}
        for base, candidate in comparisons:
            if candidate not in results:
                continue
            for direction in (1, -1):
                pairs = [(row["measurements"][base], row["measurements"][candidate])
                         for row in matched if row["direction"] == direction]
                if not pairs:
                    continue
                valid = [(a, b) for a, b in pairs if not a["failed"] and not b["failed"]]
                deltas = {key: [b[key] - a[key] for a, b in valid] for key in METRICS}
                changes[f"{base}/{candidate}/{direction:+d}"] = dict(
                    valid_pairs=len(valid), total_pairs=len(pairs),
                    improved_peak=sum(b["peak_lateral_m"] < a["peak_lateral_m"] for a, b in valid),
                    improved_rms=sum(b["cross_track_rms_m"] < a["cross_track_rms_m"] for a, b in valid),
                    mean_delta={key: mean(values) for key, values in deltas.items()} if valid else {},
                    worst_delta={key: max(values) for key, values in deltas.items()} if valid else {})
        write_json(summary_path, dict(backend="Isaac Lab CUDA", rpm=rpm, distance_m=3.0,
                   status="completed" if len(results) == len(arms) else "running",
                   completed_runs=sum(map(len, results.values())), planned_runs=len(cases)*len(arms),
                   smoke=smoke, probe=probe, validation=validation, reference_gains=reference_gains, phase=phase,
                   course_comparison=summary,
                   paired_conditions=matched, paired_changes=changes, **versions))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--rpm", type=int, choices=(120, 200), default=120)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--probe", choices=COURSE_PROBES)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--fixed-holdout", action="store_true")
    parser.add_argument("--run-manifest", type=Path)
    parser.add_argument("--managed-process-group", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--reference-gains", nargs=2, type=float, default=(25., 25.),
                        choices=COURSE_GAINS, metavar=("FORWARD", "REVERSE"))
    args = parser.parse_args()
    if args.validation and (not args.probe or args.smoke):
        parser.error("--validation requires a probe and full conditions")
    if args.fixed_holdout and (not args.probe or args.smoke or args.validation):
        parser.error("--fixed-holdout requires a probe and full conditions")
    run(args.directory, args.rpm, args.seed, args.smoke, args.probe, args.validation,
        args.reference_gains, managed_group=args.managed_process_group,
        run_manifest=json.loads(args.run_manifest.read_text()) if args.run_manifest else None,
        fixed_holdout=args.fixed_holdout)
