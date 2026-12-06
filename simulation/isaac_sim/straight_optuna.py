"""Tune steering in the same high-rpm F405 bench used by the nightly reference."""

import argparse
from contextlib import closing
import ctypes
from datetime import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import statistics
import tempfile
import time

import optuna
from optuna.trial import TrialState

from drive import DEFAULT_ASSET, DEFAULT_LIBRARY, start_app
from heading_hold_trials import LIDAR_FORWARD_DEG, trial
from straight_f405_drive_trials import F405Yaw, GAIN_NAMES, IMU, STEER, load_f405, write_json


ANCHORS = (0., 1., .25, .5, .75)
RPMS = (300, 600, 900, 1200)
F405_LIBRARY = DEFAULT_LIBRARY.with_name("libdsd_sim_f405.so")


def cases(holdout, smoke):
    frictions = (.45, .80) if holdout else (.35, .65)
    offsets = (-10., 10.) if holdout else (0.,)
    rpms = (300, 1200) if smoke else RPMS
    return [dict(rpm=rpm, direction=direction, friction=frictions[(i + j) % 2],
                 offset_deg=offset, seed=(20000 if holdout else 10000) + 10*i + 2*j + k)
            for i, rpm in enumerate(rpms) for j, direction in enumerate((1, -1))
            for k, offset in enumerate(offsets)]


def steer_blend(firmware, blend):
    if blend == 0.:
        return
    lib, handle = firmware.library, firmware.handle
    get, set_ = lib.dsd_sim_get_steer_tuning, lib.dsd_sim_set_steer_tuning
    gain_type = ctypes.c_float * len(GAIN_NAMES)
    get.argtypes = set_.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)]
    get.restype, set_.restype = None, ctypes.c_bool
    gains = gain_type()
    get(handle, gains)
    for index, name in enumerate(GAIN_NAMES):
        gains[index] += blend * (STEER.get(name, gains[index]) - gains[index])
    if not set_(handle, gains):
        raise ValueError("Rejected steering gains")


class DeadlineReached(Exception):
    pass


def evaluate(args, api, label, blend, conditions, trace):
    path = args.output / f"{label}.json"
    if path.exists():
        progress = json.loads(path.read_text())
        if progress["blend"] != blend:
            raise ValueError(f"Cached result has a different blend: {path}")
        rows = progress["rows"]
    else:
        rows = []
        write_json(path, {"blend": blend, "rows": rows})
    for case in conditions[len(rows):]:
        if time.time() >= args.until.timestamp():
            raise DeadlineReached

        def setup(driver, resources):
            steer_blend(driver.bench.plant.firmware, blend)
            observer = F405Yaw(api, driver, IMU["50hz"], case["seed"], resources)
            driver.heading_hold.observe = observer.observe
            return observer.sample

        result = trial(args, "current", (case["rpm"], case["direction"], case["friction"]),
                       trace, setup, initial_steer_deg=LIDAR_FORWARD_DEG + case["offset_deg"])
        rows.append({**case, **result})
        write_json(path, {"blend": blend, "rows": rows})
    return rows


def assess(rows, baseline):
    costs = [100*r["peak_left_m"] + r["peak_yaw_deg"] for r in rows]
    regressions = []
    for row, base in zip(rows, baseline, strict=True):
        violations = {
            "distance_loss_m": .90*base["distance_m"] - row["distance_m"],
            "command_excess_rpm": row["peak_target_rpm"] - row["rpm"] - .001,
            "measured_rpm_increase": row["peak_measured_rpm"] - base["peak_measured_rpm"]
                                     - max(25., .05*row["rpm"]),
            "lateral_increase_m": row["peak_left_m"] - base["peak_left_m"] - .020,
            "yaw_increase_deg": row["peak_yaw_deg"] - base["peak_yaw_deg"] - 1.,
        }
        exceeded = {key: value for key, value in violations.items() if value > 0}
        if exceeded:
            regressions.append(dict(rpm=row["rpm"], direction=row["direction"], friction=row["friction"],
                                    offset_deg=row["offset_deg"], exceeded=exceeded))
    score = .5*(statistics.mean(costs) + max(costs))
    return dict(score=score, regressions=regressions)


def search(args, trace):
    manifest = args.output / "manifest.json"
    inputs = [args.usd, args.library, F405_LIBRARY, Path(__file__)]
    inputs.extend(Path(__file__).with_name(name) for name in
                  ("drive.py", "keyboard_drive.py", "heading_hold_trials.py", "straight_f405_drive_trials.py",
                   "steer_tune.py", "steer_tune_response_2026-11-29.json"))
    config = dict(smoke=args.smoke, trials=args.trials, seed=args.seed, train=cases(False, args.smoke),
                  holdout=cases(True, args.smoke), cpu_threads=args.cpu_threads,
                  hashes={str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs})
    if manifest.exists() and json.loads(manifest.read_text()) != config:
        raise ValueError("Optuna input version changed; use another study directory")
    write_json(manifest, config)
    api = load_f405(F405_LIBRARY)
    study = optuna.create_study(study_name="high-rpm-steering", direction="minimize",
                                storage=f"sqlite:///{args.output / 'study.sqlite3'}", load_if_exists=True)
    for interrupted in study.get_trials(states=(TrialState.RUNNING,)):
        study.tell(interrupted.number, state=TrialState.FAIL)
    study_objective = args.output / "summary.json"

    def publish(status, **extra):
        completed = study.get_trials(states=(TrialState.COMPLETE,))
        best = min(completed, key=lambda t: t.value) if completed else None
        write_json(study_objective, dict(status=status, completed_trials=len(completed), planned_trials=args.trials,
                                         best_blend=best.params["blend"] if best else None,
                                         best_objective=best.value if best else None,
                                         recent_trials=[dict(number=t.number, blend=t.params["blend"],
                                                             **t.user_attrs) for t in completed[-10:]], **extra))

    try:
        publish("running")
        baseline = evaluate(args, api, "train-stock", 0., config["train"], trace)
        while True:
            completed = study.get_trials(states=(TrialState.COMPLETE,))
            if len(completed) >= args.trials or time.time() >= args.until.timestamp() - args.holdout_reserve:
                break
            index = len(completed)
            label = f"trial-{index:03d}"
            previous = args.output / f"{label}.json"
            if not study.get_trials(states=(TrialState.WAITING,)):
                if previous.exists():
                    study.enqueue_trial({"blend": json.loads(previous.read_text())["blend"]})
                elif index < len(ANCHORS):
                    study.enqueue_trial({"blend": ANCHORS[index]})
            study.sampler = optuna.samplers.TPESampler(seed=(args.seed + index) % (2**32),
                                                       n_startup_trials=len(ANCHORS))
            candidate = study.ask()
            blend = candidate.suggest_float("blend", 0., 1.)
            try:
                rows = baseline if blend == 0. else evaluate(args, api, label, blend, config["train"], trace)
                result = assess(rows, baseline)
                for key, value in result.items():
                    candidate.set_user_attr(key, value)
                study.tell(candidate, result["score"] + 1000*len(result["regressions"]))
            except Exception:
                study.tell(candidate, state=TrialState.FAIL)
                raise
            publish("running")

        if not completed:
            publish("time_limited")
            return
        eligible = [item for item in completed if not item.user_attrs["regressions"]]
        best = min(eligible, key=lambda t: t.value) if eligible else None
        if best is None or best.params["blend"] == 0.:
            publish("completed", accepted=False, reason="no_training_improvement_over_stock")
            return
        blend = best.params["blend"]
        check_stock = evaluate(args, api, "check-stock", 0., config["holdout"], trace)
        check_candidate = evaluate(args, api, f"check-{best.number:03d}", blend, config["holdout"], trace)
        check = assess(check_candidate, check_stock)
        stock = assess(check_stock, check_stock)
        publish("completed", accepted=not check["regressions"] and check["score"] < stock["score"],
                holdout=dict(blend=blend, stock=stock, candidate=check))
    except DeadlineReached:
        publish("time_limited")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--until", type=datetime.fromisoformat, required=True)
    parser.add_argument("--trials", type=int, default=24)
    parser.add_argument("--cpu-threads", type=int, default=2)
    parser.add_argument("--seed", type=int, default=405)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.until.tzinfo is None or min(args.trials, args.cpu_threads) < 1:
        parser.error("Supply a timezone-aware deadline, positive trial count and thread limit")
    args.usd, args.library = DEFAULT_ASSET, DEFAULT_LIBRARY
    args.holdout_reserve = 30 if args.smoke else 180
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "study.lock").open("a") as lock, tempfile.TemporaryDirectory(dir=args.output) as work:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(start_app(cpu_threads=args.cpu_threads)):
            search(args, Path(work) / "trace.json")


if __name__ == "__main__":
    main()
