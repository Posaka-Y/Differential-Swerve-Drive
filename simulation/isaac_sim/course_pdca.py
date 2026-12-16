"""Configure the nightly experiment cycle for the 3 m straight-course controller."""

from dataclasses import replace
from datetime import datetime
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError

from course_evidence import advise, drift_point, noise_floors, repeatability
from night_optuna import OptunaSearch
from night_pdca import TaskSpec, advance, record_failure
from night_plan import REPO
from night_resources import save
from night_review_api import ask
from simulation_process import run_simulation
from straight_course_night import (COURSE_GAINS, COURSE_PROBE_BATCH_TIMEOUT, COURSE_PROBE_TIMEOUT, PARAMETER_SPACE,
                                   build_scenarios, simulation_inputs)

INITIAL_GAINS = (25., 25.)
CONTRACT = {
    "exploration_rounds": 30,
    "paired_cases": 12,
    "min_peak_lateral_improvement_m": 0.001,
    "aa_noise_multiplier": 2.0,
    "plateau_rounds": 2,
    "diagnose_after_validation_failures": 2,
    "max_worst_delta": {
        "peak_lateral_m": 0.005,
        "stop_error_m": 0.005,
        "stop_time_s": 0.05,
        "peak_yaw_deg": 0.5,
        "peak_wheel_rpm": 3.,
    },
}
NIGHT_FOLDER = re.compile(r"straight-f405-lab-\d{8}-night")


def prepare_night(plan, store, directory, seed):
    config, hashes = simulation_inputs()
    version = plan["model_ver"]
    fw_ver = plan["fw_ver"]
    parameters = {}
    if version not in (None, "nominal"):
        sys.path.insert(0, str(REPO / "simulation/workbench"))
        try:
            from motion_model import artifact_hashes, physical_parameters, read_model, resolve
        finally:
            sys.path.pop(0)
        if version == "current":
            profile = plan["model_profile"]
            if (not isinstance(profile, dict) or set(profile) != {"scope", "body", "condition"}
                    or not isinstance(profile["scope"], dict) or not isinstance(profile["condition"], dict)
                    or not isinstance(profile["body"], str) or not profile["body"]):
                raise ValueError("Current model requires a SimSync scope, body and condition")
            model = resolve(store, profile["condition"], profile["body"], profile["scope"])
        else:
            model = read_model(store, version)
        if not model or not model.get("accepted"):
            raise ValueError("Selected SimSync model has no accepted calibration")
        version = model["version"]
        artifacts = artifact_hashes(model)
        for artifact in ("usd", "library", "f405_library"):
            if artifact == "f405_library" and artifact not in artifacts:
                continue
            if artifacts.get(artifact) != hashes[config[artifact]]:
                raise ValueError(f"Accepted model {version} does not match the Lab {artifact} SHA-256")
        calibrated_fw = model.get("fw_ver") or model.get("scope", {}).get("drive_tag")
        if fw_ver is not None and calibrated_fw is not None and fw_ver != calibrated_fw:
            raise ValueError("Firmware version differs from the accepted physical model")
        fw_ver = fw_ver or calibrated_fw
        parameters = physical_parameters(model)
        if model.get("steer_offset_deg") and "steer_bias_deg" not in parameters:
            raise ValueError("PhysX wheel offset needs a calibrated Lab steer_bias_deg distribution")
    version = version or "nominal"
    gains = reference_gains(directory, model_ver=version, fw_ver=fw_ver, hashes=hashes)
    control = {"reference_gains": gains, "library": hashes[config["library"]],
               "f405_library": hashes[config["f405_library"]],
               "control_sources": {Path(path).name: digest for path, digest in hashes.items()
                                   if Path(path).name in ("straight_lateral_control.py", "straight_speed_ramp.py")}}
    ctrl_ver = sha256(json.dumps(control, sort_keys=True).encode()).hexdigest()[:12]
    return dict(model_ver=version, fw_ver=fw_ver, ctrl_ver=ctrl_ver, reference_gains=gains, rpm=120,
                parameters=parameters, applied_parameters=sorted(set(parameters) & {"friction", "steer_bias_deg"}),
                config=config, sha256=hashes, contract=CONTRACT, parameter_space=PARAMETER_SPACE,
                scenarios=COURSE_TASK.scenario_builder(parameters, seed))


def previous_cycles(directory):
    if NIGHT_FOLDER.fullmatch(directory.name):
        for path in sorted(directory.parent.glob("straight-f405-lab-*-night"), reverse=True):
            state = path / "pdca.json"
            if (path.name < directory.name and NIGHT_FOLDER.fullmatch(path.name)
                    and state.is_file()):
                yield path, json.loads(state.read_text())


def changed_inputs(hashes):
    for source, digest in hashes.items():
        path = Path(source)
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
            yield source


def compatible_night(directory, model_ver, fw_ver, hashes):
    plan_file = directory / "course-plan.json"
    contract_file = directory / "pdca-contract.json"
    if not plan_file.is_file() or not contract_file.is_file():
        return False
    plan = json.loads(plan_file.read_text())
    recorded = plan.get("sha256")
    return (plan["rpm"] == 120 and not plan.get("smoke") and bool(recorded)
            and plan.get("model_ver", "nominal") == model_ver and plan.get("fw_ver") == fw_ver
            and (hashes is None or recorded == hashes)
            and json.loads(contract_file.read_text()) == CONTRACT
            and not any(changed_inputs(recorded)))


def reference_gains(directory, *, model_ver="nominal", fw_ver=None, hashes=None):
    manifest = directory / "course-plan.json"
    if manifest.is_file():
        return tuple(json.loads(manifest.read_text()).get("reference_gains", INITIAL_GAINS))
    for previous, state in previous_cycles(directory):
        if state["status"] == "validated" and compatible_night(previous, model_ver, fw_ver, hashes):
            return tuple(state["rounds"][-1]["evaluation"]["next_reference_gains"])
    return INITIAL_GAINS


def evaluate(plan, result, *, aa_noise_floor=None):
    direction_name, gain_value = plan["choice"].split("/")
    parameters = plan.get("parameters", {"direction": direction_name, "lateral_gain_deg_per_m": float(gain_value)})
    direction = "+1" if parameters["direction"] == "forward" else "-1"
    if result["probe"] != plan["choice"] or result["validation"] != (plan["action"] == "validate"):
        raise ValueError("Course results do not match the PDCA plan")
    comparisons = {label: result["paired_changes"][f"{label}/probe/{direction}"]
                   for label in ("fixed_course", "cross_track")}
    gain = parameters["lateral_gain_deg_per_m"]
    effective_floor = max(CONTRACT["min_peak_lateral_improvement_m"],
                          CONTRACT["aa_noise_multiplier"] * (aa_noise_floor or 0))
    reasons = []
    for label, pair in comparisons.items():
        if pair["valid_pairs"] != CONTRACT["paired_cases"] or pair["total_pairs"] != CONTRACT["paired_cases"]:
            reasons.append(f"{label}: incomplete_pairs")
            continue
        if label == "fixed_course" and gain == 0:
            continue
        mean_delta, worst_delta = pair["mean_delta"], pair["worst_delta"]
        minimum = effective_floor if label == "cross_track" else 0
        if mean_delta["peak_lateral_m"] > -minimum:
            reasons.append(f"{label}: peak_lateral_m")
        if mean_delta["cross_track_rms_m"] > 0:
            reasons.append(f"{label}: cross_track_rms_m")
        for metric, limit in CONTRACT["max_worst_delta"].items():
            if worst_delta[metric] > limit:
                reasons.append(f"{label}: worst_{metric}")
    evaluation = {"passed": not reasons, "reasons": reasons, "runs": result["completed_runs"],
                  "comparisons": comparisons, "aa_noise_floor_m": aa_noise_floor,
                  "effective_min_improvement_m": effective_floor,
                  "objective": comparisons["cross_track"]["mean_delta"].get("peak_lateral_m", 1.0)
                  + (0.0 if not reasons else 1.0)}
    evaluation.update({key: result[key] for key in ("fw_ver", "model_ver", "ctrl_ver", "reference_ctrl_ver")
                       if key in result})
    if plan["action"] == "validate" and evaluation["passed"]:
        gains = list(result["reference_gains"])
        gains[int(direction == "-1")] = gain
        evaluation["next_reference_gains"] = gains
    return evaluation


def run_cycle(directory, snapshot, key, deadline):
    manifest_path = directory / "run-manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    if manifest is not None and json.loads(json.dumps(CONTRACT)) != manifest["contract"]:
        raise ValueError("Course PDCA assessment rules differ from the run manifest")
    if manifest is not None:
        deadline = datetime.fromisoformat(manifest["deadline"])
    contract = directory / "pdca-contract.json"
    if contract.exists() and json.loads(contract.read_text()) != CONTRACT:
        raise ValueError("Course PDCA assessment rules changed during the night")
    if not contract.exists():
        save(contract, CONTRACT)
    design = json.loads((directory / "course-plan.json").read_text())
    if manifest is not None and any(design[key] != manifest[key]
                                    for key in ("model_ver", "fw_ver", "ctrl_ver", "sha256", "reference_gains")):
        raise ValueError("Course comparison differs from the scheduled run manifest")
    gains = design["reference_gains"]
    options = {f"{direction}/{gain}": {"direction": direction, "lateral_gain_deg_per_m": gain}
               for direction, incumbent in zip(PARAMETER_SPACE["direction"]["values"], gains)
               for gain in COURSE_GAINS
               if gain != incumbent}
    compatible = [(path, state) for path, state in previous_cycles(directory)
                  if compatible_night(path, design.get("model_ver", "nominal"),
                                      design.get("fw_ver"), design["sha256"])]
    previous = next((state for path, state in compatible
                     if json.loads((path / "course-plan.json").read_text())["reference_gains"] == gains), None)
    remaining = deadline.timestamp() - time.time() if deadline is not None else None
    can_start = remaining is not None and remaining >= COURSE_PROBE_TIMEOUT + 60

    context = dict(key=key, design=design, snapshot=snapshot, previous=previous,
                   manifest=manifest_path if manifest is not None else None)
    cutoff = remaining is not None and remaining <= 0
    if manifest is None or "search_engine" not in manifest:
        return advance(directory, COURSE_TASK, options, can_start, context=context, cutoff=cutoff)

    state_file = directory / "pdca.json"
    prior = json.loads(state_file.read_text()) if state_file.exists() else {}
    rounds = prior.get("rounds", [])
    aa_floors = (previous or {}).get("aa_noise_floor_m", {}).copy()
    for direction, value in noise_floors(rounds).items():
        aa_floors[direction] = max(aa_floors.get(direction, 0), value)
    context["options"] = options
    search = None
    if manifest["search_engine"] == "optuna" and (can_start or (directory / "optuna.db").exists()):
        search = OptunaSearch(directory / "optuna.db", COURSE_TASK, manifest["scenarios"]["explore"]["seed"])

    def judge(plan, result):
        aa = repeatability(snapshot, result)
        for direction, value in noise_floors([{"evaluation": {"aa": aa}}]).items():
            aa_floors[direction] = max(aa_floors.get(direction, 0), value)
        return {**evaluate(plan, result, aa_noise_floor=aa_floors.get(plan["parameters"]["direction"])), "aa": aa}

    def accept(path, plan, result):
        holdout = path / "fixed-holdout"
        recorded = holdout / "summary.json"
        saved = json.loads(recorded.read_text()) if recorded.exists() else {}
        if saved.get("status") != "completed":
            if deadline is None or deadline.timestamp() - time.time() < COURSE_PROBE_BATCH_TIMEOUT + 20:
                return None
            execute(context, holdout, plan, fixed_holdout=True)
            saved = json.loads(recorded.read_text())
        if saved.get("status") != "completed" or saved.get("phase") != "fixed_holdout":
            raise ValueError("Incomplete fixed holdout result")
        scenario = manifest["scenarios"]["fixed_holdout"]
        return {"drift_point": drift_point(saved, plan, manifest, scenario)}

    task = replace(COURSE_TASK, proposer=search if search is not None else propose, judge=judge)
    observe = (lambda plan, evaluation: search.observe(plan, evaluation["objective"])) if search is not None else None
    pending = (previous or {}).get("pending_validation", [])
    pending = [row for row in pending if row["plan"]["choice"] in options]
    state = advance(directory, task, options, can_start, context=context, cutoff=cutoff,
                    pending=pending, observe=observe, accept=accept, continue_validation=True)
    if not state.get("rounds"):
        return state
    state["aa_noise_floor_m"] = aa_floors
    advise(state, key, CONTRACT, ask)
    save(state_file, state)
    latest = state["rounds"][-1]["evaluation"].get("drift_point")
    if latest is not None:
        history = [row["evaluation"]["drift_point"] for _, old in reversed(compatible)
                   for row in old["rounds"] if "drift_point" in row["evaluation"]
                   and row["evaluation"]["drift_point"]["holdout_id"] == latest["holdout_id"]]
        summary_path = directory / "summary.json"
        summary = json.loads(summary_path.read_text())
        series = {"schema_version": 1, "metric": "mean_peak_lateral", "unit": "m", "points": [*history, latest]}
        if summary.get("drift") != series:
            summary["drift"] = series
            save(summary_path, summary)
    return state


def propose(context, actions, rounds):
    schema = {"type": "object", "properties": {
        "decision": {"type": "string", "enum": actions},
        "hypothesis": {"type": "string"}, "prediction": {"type": "string"}},
        "required": ["decision", "hypothesis", "prediction"], "additionalProperties": False}
    reply = json.loads(ask(context["key"],
        "3 m直進の実験責任者として実行する計画を一つ選ぶ。exploreは方向と横位置ゲインを変える。"
        "validateは探索で合格した候補を未使用の摩擦・斜行条件で検証する。"
        "方位補正のみと現在のシム基準を対照とし、固定判定基準と直近の実測・判定から"
        "今回の仮説と、横ずれ・停止・輪速について反証可能な予測を日本語で書く。",
        {"available": actions, "criteria": CONTRACT, "reference_gains": context["design"]["reference_gains"],
         "baseline": context["snapshot"], "rounds": rounds, "previous_cycle": context["previous"]},
        schema))
    if (not isinstance(reply, dict) or set(reply) != {"decision", "hypothesis", "prediction"}
            or reply["decision"] not in actions):
        raise ValueError("Invalid course PDCA decision")
    action, choice = reply.pop("decision").split(":", 1)
    return {**reply, "action": action, "choice": choice}


def execute(context, path, plan, *, fixed_holdout=False):
    design = context["design"]
    changed = next(changed_inputs(design["sha256"]), None)
    if changed is not None:
        raise ValueError(f"Course simulation input changed after the scheduled comparison: {changed}")
    validation = plan["action"] == "validate"
    here = Path(__file__).resolve().parent
    env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y", OPENBLAS_NUM_THREADS="1")
    env.pop("OPENAI_API_KEY", None)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(here.parents[1]), env.get("PYTHONPATH"))))
    command = [env["DSD_LAB_PYTHON"], str(here / "straight_course_night.py"), str(path),
               "--rpm", str(design["rpm"]), "--seed", str(design["seed"] + (1000000 if validation else 0)),
               "--probe", plan["choice"], "--reference-gains", *map(str, design["reference_gains"]),
               "--managed-process-group"]
    if fixed_holdout:
        command.append("--fixed-holdout")
    elif validation:
        command.append("--validation")
    if context["manifest"] is not None:
        command.extend(("--run-manifest", str(context["manifest"])))
    run_simulation(command, env=env, cwd=here.parents[1], timeout=COURSE_PROBE_BATCH_TIMEOUT + 20)


COURSE_TASK = TaskSpec("straight_course", PARAMETER_SPACE, build_scenarios, propose, execute, CONTRACT, evaluate)

TERMINAL_PDCA_STATUSES = frozenset({"validated", "rejected", "no_candidate", "deadline_reached", "failed"})


def run_pdca_loop(directory, deadline, key=None):
    """Run straight-course PDCA rounds back-to-back until terminal state or deadline."""
    directory = Path(directory)
    summary_path = directory / "summary.json"
    state_file = directory / "pdca.json"
    while True:
        if not summary_path.exists():
            return {}
        with (directory / "review.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            snapshot = json.loads(summary_path.read_text())
            if snapshot.get("status") != "completed" or snapshot.get("smoke"):
                return json.loads(state_file.read_text()) if state_file.exists() else {}
            state = json.loads(state_file.read_text()) if state_file.exists() else {}
            if state.get("status") in TERMINAL_PDCA_STATUSES:
                return state
            before_rounds = len(state.get("rounds", []))
            try:
                state = run_cycle(directory, snapshot, key, deadline)
            except (URLError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                error_type = f"http_{error.code}" if isinstance(error, HTTPError) else type(error).__name__
                message = str(error)
                if key:
                    message = message.replace(key, "[redacted]")
                prior = json.loads(state_file.read_text()) if state_file.exists() else {}
                state = record_failure(directory, prior, error_type, message[:1000])
                if state.get("status") == "failed":
                    return state
                continue
        if state.get("status") in TERMINAL_PDCA_STATUSES:
            return state
        if len(state.get("rounds", [])) <= before_rounds:
            return state
        if deadline is not None and deadline.timestamp() - time.time() < COURSE_PROBE_TIMEOUT + 60:
            return state


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--deadline", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    final_state = run_pdca_loop(args.directory, args.deadline, key=os.getenv("OPENAI_API_KEY"))
    print(f"straight_course_pdca status={final_state.get('status')} rounds={len(final_state.get('rounds', []))}")
