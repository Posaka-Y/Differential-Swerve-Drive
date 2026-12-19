"""Run the Dec 13 field-alignment experiment on an existing Isaac Lab night."""

import argparse
import fcntl
import json
import math
import os
import signal
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import optuna
from drive import DEFAULT_ASSET, REPO
from field_alignment import (
    CHECK,
    EIGHTS,
    GATES,
    LIBRARIES,
    REVIEW,
    TRAIN,
    audit_axes,
    digest,
    load_field,
    paired_tracking,
    paths,
    reproduction_gate,
    score,
    wheel_alignment_hypothesis,
)
from field_lab import BASE, COLUMNS, PRE, verify_libraries
from night_resources import measure, save
from night_review_api import DIAGNOSTIC_MODEL, REVIEW_MODEL
from simulation_process import run_simulation

HERE = Path(__file__).resolve().parent
# (minimum, maximum, step). Include the exact unmodified reference in both studies.
DRIVE = {
    "friction": (0.25, 0.65, 0.025),
    "drag_nm": (0.0, 0.12, 0.005),
    "torque_scale": (0.8, 1.15, 0.025),
    "lag_ms": (0, 5, 1),
    "delay_ms": (0, 15, 1),
    "steer_armature": (0.002, 0.004, 0.0001),
    "wheel_armature": (0.0005, 0.0015, 0.00005),
    "radius_m": (0.0325, 0.034, 0.0001),
}
CONTACT = {
    "roller_mu": (0.10, 0.60, 0.025),
    "lateral_mu": (0.0, 0.10, 0.005),
    "bearing_nm": (0.0, 0.004, 0.0002),
    "spring_scale": (0.65, 1.35, 0.05),
    "suspension_damping": (2.0, 10.0, 0.5),
}
TOE = {"toe1": (-2.0, 2.0, 0.1), "toe2": (-2.0, 2.0, 0.1), "toe3": (-1.0, 4.5, 0.1)}
DRIVE.update(TOE)
SPACES = {"drive": DRIVE, "encoder": CONTACT, "residual": DRIVE | CONTACT}
# These are latest completion times, not delays between phases.
ENDS = {"axes": 1 / 6, "drive": 2 / 6, "encoder": 4 / 6, "validation": 5 / 6, "extra": 1.0}
GROUP = 5
PLATEAU = 3
MIN_GAIN = 0.01
LIMIT = 240


def read(p):
    return json.loads(p.read_text())


def verified_sources():
    """Validate the common Lab rig and identify sources used by a batch."""
    verify_libraries()
    files = [
        HERE / (name + ".py")
        for name in (
            "field_alignment",
            "field_lab",
            "field_follow",
            "field_night",
            "curve_drive_replay",
            "curve_validation",
            "lab_batch",
            "drive",
            "steer_tune",
            "ground_physx_replay",
            "lab_translation_odometry",
            "odom_roller_contact",
            "simulation_process",
            "night_review_api",
        )
    ]
    files.extend(
        REPO / "tools/linux" / (name + ".py")
        for name in ("trajectory_follower", "path_planner", "figure_eight_steer", "runlog")
    )
    files.extend(
        REPO / "tools/localization" / (name + ".py")
        for name in ("f405_field_drift", "outer_frame_map", "outer_cycle_score", "scan_map")
    )
    files.extend(REVIEW / name for name in ("map.json", "crossing-score.json", "figure-eight-score.json"))
    model = read(HERE / "curve_validation_model.json")["usd_sha256"]
    if any(digest(DEFAULT_ASSET.parent / p) != h for p, h in model.items()):
        raise ValueError("USD model differs from the pinned geometry")
    return files, model


def verify_config(folder, folders, manifest, smoke):
    """Freeze inputs including the exact executable code and raw log hashes, without uploading them."""
    files, model = verified_sources()
    contract = {
        "schema": 1,
        "smoke": smoke,
        "started_at": manifest["started_at"],
        "deadline": manifest["deadline"],
        "seed": manifest["seed"],
        "models": [REVIEW_MODEL, DIAGNOSTIC_MODEL],
        "train": TRAIN,
        "checks": CHECK,
        "holdout": EIGHTS,
        "limits": GATES,
        "upper_bound_fractions": ENDS,
        "nominal": BASE,
        "spaces": SPACES,
        "group": GROUP,
        "library_sha256": LIBRARIES,
        "input_sha256": {
            n: {p: digest(d / p) for p in ("manual.jsonl", "plan.json", "lidar-raw.jsonl")}
            for n, d in folders.items()
        },
        "code_and_reference_sha256": {p.name: digest(p) for p in files},
        "usd_sha256": model,
        "columns": COLUMNS,
        "control": "cbc11e52 / 1 ms",
        "gyro_hz": 50,
        "rest_window_s": [0.65, 2.55],
        "policy": "Equal elapsed time, do not tune on holdouts, never deploy. 3 batches below 1% -> diagnose.",
    }
    pinned = folder / "field-contract.json"
    if pinned.exists():
        if read(pinned) != json.loads(json.dumps(contract)):
            raise ValueError("Night inputs changed. Mixing revisions is forbidden.")
    else:
        save(pinned, contract)
    return digest(pinned)


def prepare_inputs(out, runs):
    """Keep all machine-specific material outside the repository's review directory."""
    root = out / "inputs"
    root.mkdir(exist_ok=True)
    for name, r in runs.items():
        initial = []
        for s in r.states:
            j = np.searchsorted(s[:, 0], -PRE / 1000, side="right") - 1
            if j < 0 or -0.001 * PRE - s[j, 0] > 0.060:
                raise ValueError("missing initial wheel state")
            initial.append(s[j, 1:3])
        t = np.arange(-PRE, int(r.end_s * 1000) + 1) / 1000
        np.savez(root / (name + ".npz"), cmd=r.command(t), initial=initial)
        save(root / (name + ".json"), r.spec)
        clock = np.rint(1000 * r.time[r.time >= 0]).astype(int)
        if clock[0] != 0 or np.min(np.diff(clock)) < 1 or np.max(np.diff(clock)) > 30:
            raise ValueError("invalid command clock " + name)
        np.save(root / (name + "-ticks.npy"), clock)


def compact(rows):
    valid = [r for r in rows if r["valid"]]
    summary = {"complete": len(valid), "total": len(rows)}
    if valid:
        summary.update(
            steer_rms_deg=statistics.mean(r["wheel_rms_deg_rpm"][0] for r in valid),
            speed_rms_rpm=statistics.mean(r["wheel_rms_deg_rpm"][1] for r in valid),
            yaw_rms_deg=statistics.mean(r["yaw_rms_deg"] for r in valid),
            encoder_rms_mm=np.mean([r["encoder_rms_mm"] for r in valid], axis=0).tolist(),
            drive_loss=statistics.mean(r["drive_loss"] for r in valid),
            odom_loss=statistics.mean(r["odom_loss"] for r in valid),
        )
    return summary


def loss(rows, stage, drive_limit):
    if sorted(r["trial"] for r in rows) != sorted(TRAIN) or not all(r["valid"] and r["full"] for r in rows):
        return 1e4
    m = compact(rows)
    if stage == "drive":
        return m["drive_loss"] + 0.08 * m["yaw_rms_deg"]
    if m["drive_loss"] > drive_limit:
        return 1e4
    return m["odom_loss"] + 0.1 * max(r["odom_loss"] for r in rows)


def candidate(study, base, stage):
    trial = study.ask()
    p = base.copy()
    for key, (lo, hi, step) in SPACES[stage].items():
        fn = trial.suggest_int if isinstance(lo, int) else trial.suggest_float
        p[key] = fn(key, lo, hi, step=step)
    return {"number": trial.number, "params": p}


def seed_study(study, base, stage, alignment):
    """First measure the starting point, then change one parameter per trial."""
    bounds = SPACES[stage]
    initial = {k: base[k] for k in bounds}
    study.enqueue_trial(initial)
    if stage == "drive":
        study.enqueue_trial(initial | alignment)
        # Symmetric pair from the six-recording preflight. Neither uses a figure eight.
        drivetrain = initial | {"radius_m": 0.0333, "drag_nm": 0.04, "delay_ms": 6, "lag_ms": 2}
        study.enqueue_trial(drivetrain)
        study.enqueue_trial(drivetrain | alignment)
    for key, (low, high, _) in bounds.items():
        for v in (low, high):
            if not math.isclose(initial[key], v):
                study.enqueue_trial(initial | {key: v})


def resource_check(out):
    stats = measure(out)
    if stats["available_ram_gib"] < 6 or stats["free_disk_gib"] < 6 or (stats["free_vram_mib"] or 0) < 4200:
        raise RuntimeError("insufficient resources for a complete GPU batch")
    return stats


def select_retested(groups):
    controls = sorted(groups[::2], key=lambda row: row["loss"])
    tests = sorted(groups[1::2], key=lambda row: row["loss"])
    baseline, challenger = controls[1], tests[1]
    spread = max(controls[-1]["loss"] - controls[0]["loss"], tests[-1]["loss"] - tests[0]["loss"])
    minimum = max(MIN_GAIN * baseline["loss"], spread)
    improved = baseline["loss"] - challenger["loss"] > minimum and tests[-1]["loss"] < 1e4
    if controls[-1]["loss"] >= 1e4:
        # Keep diagnostics running but block progression to control evaluation.
        baseline = controls[-1]
        improved = False
    return (challenger if improved else baseline), {
        "anchor": baseline["loss"],
        "candidate": challenger["loss"],
        "minimum_gain": minimum,
        "changed": improved,
    }


def validation_summary(rows):
    return [
        {
            "trial": r["trial"],
            "valid": r["valid"],
            "full": r.get("full", False),
            "terminal": r.get("stop", {}).get("reason"),
            "misses": r.get("misses"),
            "start": r.get("truth_1s_mm_deg"),
            "end": r.get("truth_end_mm_deg"),
            "field_end": r.get("field_end_mm_deg"),
            "errors": r.get("errors"),
            "f405_peak_mps": r.get("crossing_mps"),
            "estimated_end_mm": r.get("estimated_endpoint_error_mm"),
            "estimated_end_deg": r.get("estimated_endpoint_error_deg"),
            "lateral_sensitivity_mm": r.get("wall_y_rms_at_offsets_mm"),
        }
        for r in rows
    ]


class BudgetReached(Exception):
    pass


class Campaign:
    def __init__(self, out, manifest, smoke=False):
        self.out = out
        self.smoke = smoke
        self.manifest = manifest
        self.start = datetime.fromisoformat(manifest["started_at"]).timestamp()
        self.deadline = datetime.fromisoformat(manifest["deadline"]).timestamp()
        self.seed = manifest["seed"]
        self.code_hashes = {}
        self.batches = out / "batches"
        self.batches.mkdir(exist_ok=True)
        self.summary = out / "summary.json"
        self.state = (
            read(self.summary)
            if self.summary.exists()
            else {
                "status": "running",
                "task_id": "field_alignment",
                "profile": "field_alignment",
                "smoke": smoke,
                "started_at": manifest["started_at"],
                "deadline": manifest["deadline"],
                "completed_runs": 0,
                "completed_trials": 0,
                "studies": {},
                "ablation": {},
                "validation": {},
                "triggers": [],
                "batches": [],
                "review_model": REVIEW_MODEL,
                "diagnostic_model": DIAGNOSTIC_MODEL,
            }
        )
        if self.state["smoke"] != smoke:
            raise ValueError("smoke and full experiment must be separate")
        date = datetime.fromisoformat(manifest["deadline"]).strftime("%Y%m%d")
        self.trigger_service = not smoke and out == REPO / "tmp" / f"straight-f405-lab-{date}-night"

    def publish(self, phase, *, review=False):
        self.state.update(phase=phase, updated_at=datetime.now().astimezone().isoformat())
        save(self.summary, self.state)
        if review and self.trigger_service:
            # Use the already installed service. The simulation never reads its credentials.
            try:
                subprocess.run(
                    ["systemctl", "--user", "start", "--no-block", "dsd-f405-nightly-review.service"],
                    check=True,
                    timeout=8,
                )
            except (OSError, subprocess.SubprocessError):
                print("The next periodic reviewer will collect this snapshot.", flush=True)

    def trigger(self, key):
        if key not in self.state["triggers"]:
            self.state["triggers"].append(key)

    def until(self, phase):
        return self.deadline if self.smoke else self.start + (self.deadline - self.start) * ENDS[phase]

    def admit(self, label, until, duration, closed=False):
        if (self.batches / f"{label}.result.json").exists():
            return
        # 1 ms, per-process startup and end-of-batch checkpoint. Skip ahead if the
        # previous phase ran long. No worker may run through the night deadline.
        seconds = duration + 1.5
        if self.state.get("seconds_per_sim_s"):
            seconds *= max(8.0, self.state["seconds_per_sim_s"])
        else:
            seconds *= 12.0
        if until - time.time() < seconds + 40 + (15 if closed else 0):
            raise BudgetReached(label)

    def score_lane(self, lane, trace, invalid, stop):
        r = self.runs[lane["name"]]
        outcome = score(r, trace, invalid=invalid, closed=stop)
        if stop is not None:
            if outcome["valid"] and not stop.get("rest_fault"):
                outcome["tracking"] = paired_tracking(r, trace, stop)
            stop.pop("phase", None)
        if self.smoke:
            outcome["full"] = False
        return outcome

    summarize = staticmethod(compact)

    def batch(self, label, lanes, until, rig="rollers", closed=False, duration=None):
        if any("tune" in lane for lane in lanes) and self.state["profile"] != "control_screen":
            raise ValueError("tuning is isolated from the field reproduction campaign")
        if any(lane.get("arm", "current") != "current" for lane in lanes):
            if not self.state.get("gate", {}).get("passed") or self.smoke:
                raise ValueError("controller comparison before reproduction")
            model = self.out / "frozen-model.json"
            if digest(model) != self.state["frozen_model_sha256"] or any(
                lane["params"] != read(model) for lane in lanes
            ):
                raise ValueError("controller physics must remain frozen")
        if duration is None:
            duration = 22.5 if closed else math.ceil(max(self.runs[l["name"]].end_s for l in lanes) * 100) / 100
        if self.smoke:
            duration = 1.2
        job = {
            "rig": rig,
            "closed": closed,
            "lanes": lanes,
            "duration_s": duration,
            "contract": self.state["contract"],
        }
        if self.state["profile"] == "control_screen":
            job["gyro_hz"] = self.state["gyro_hz"]
        config = self.batches / (label + ".json")
        saved = self.batches / (label + ".result.json")
        trace = config.with_suffix(".npz")
        if config.exists() and read(config) != job:
            raise ValueError("cannot reuse a different batch " + label)
        if saved.exists():
            result = read(saved)
            if result.get("gyro_hz", 50) != job.get("gyro_hz", 50):
                raise ValueError("saved gyro rate mismatch " + label)
            if digest(trace) != result["trace_sha256"]:
                raise ValueError("corrupt observation " + label)
        else:
            self.admit(label, until, duration, closed)
            save(config, job)
            resources = resource_check(self.out)
            # A new worker imports its sources afresh. Do not mix code after an edit.
            for file, expected in self.code_hashes.items():
                if digest(file) != expected:
                    raise ValueError("worker source changed during experiment")
            self.state["active_batch"] = label
            self.publish(self.state["phase"])
            started = time.monotonic()
            if not trace.exists():
                env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y", OPENBLAS_NUM_THREADS="1")
                env.pop("OPENAI_API_KEY", None)
                with config.with_suffix(".log").open("a") as log:
                    try:
                        run_simulation(
                            [sys.executable, str(HERE / "field_lab.py"), str(config)],
                            timeout=max(1.0, min(900.0, until - time.time() - 15)),
                            env=env,
                            stdout=log,
                            stderr=subprocess.STDOUT,
                        )
                    except subprocess.TimeoutExpired as exc:
                        if time.time() + 30 < until:
                            raise
                        self.state["budget_stop"] = label
                        raise BudgetReached(label) from exc
            elapsed = time.monotonic() - started
            with np.load(trace, allow_pickle=False) as data:
                traces, meta = data["trace"], json.loads(str(data["meta"]))
                if meta.get("gyro_hz", 50) != job.get("gyro_hz", 50):
                    raise ValueError("worker gyro rate mismatch " + label)
                if job.get("gyro_hz") == 1000:
                    samples = data["gyro_z_rad_s"]
                    if (samples.shape[0] != len(lanes) or samples[:, ::10].shape != traces[:, :, 22].shape
                            or not np.allclose(np.degrees(samples[:, ::10]), traces[:, :, 22], atol=1e-5)):
                        raise ValueError("1 kHz gyro trace mismatch " + label)
            rows = []
            for i, (lane, a) in enumerate(zip(lanes, traces, strict=True)):
                stop = meta["closed"][i] if closed else None
                rows.append(self.score_lane(lane, a, meta["failed"][i], stop))
            result = {
                "rows": rows,
                "resources": resources,
                "wall_s": elapsed,
                "trace_sha256": digest(trace),
                "gyro_hz": meta.get("gyro_hz", 50),
                "mass_kg": meta["mass_kg"],
                "lane_mass_kg": meta.get("lane_mass_kg"),
                "fixed_upper_mm_deg": [meta.get(k) for k in ("fixed_upper_max_mm_deg", "fixed_upper_final_mm_deg")],
                "geometry": meta["geometry"],
                "order": meta["order"],
            }
            save(saved, result)
            if elapsed > 10:
                self.state["seconds_per_sim_s"] = round(max(1.0, (elapsed - 12) / (traces[0, -1, 0] + 1.5)), 2)
        if label not in self.state["batches"]:
            self.state["completed_runs"] += len(lanes)
            self.state["batches"].append(label)
        self.state.pop("active_batch", None)
        print(f"{label} saved {len(lanes)} lanes in {result['wall_s']:.1f}s", flush=True)
        self.state["latest"] = dict(
            batch=label, wall_s=round(result["wall_s"], 1), **self.summarize(result["rows"])
        )
        self.publish(self.state["phase"])
        return result["rows"]

    def repeat_best(self, stage, base, best, drive_limit, until):
        """Recheck on rotated lanes. A tied result keeps the simpler starting point."""
        lanes = [
            {"name": name, "params": params, "number": i}
            for name in TRAIN
            for i, params in enumerate([base, best["params"]] * 3)
        ]
        label = stage + "-repeat"
        groups = []
        rows = self.batch(label, lanes, until)
        for i in range(6):
            subset = rows[i::6]
            groups.append(
                {
                    "params": lanes[i]["params"],
                    "batch": label,
                    "number": i,
                    "loss": loss(subset, stage, drive_limit),
                    "metrics": compact(subset),
                }
            )
        result, stats = select_retested(groups)
        save(self.out / stage / "retest.json", {"groups": groups, "decision": stats})
        self.state["studies"][stage]["retest"] = stats
        return result

    def study(self, stage, base, drive_limit):
        import optuna.trial as ot

        until = self.until("extra" if stage == "residual" else stage)
        folder = self.out / stage
        folder.mkdir(exist_ok=True)
        finished = folder / "winner.json"
        if finished.exists():
            saved = read(finished)
            if stage != "residual" and not self.smoke and saved.get("batch"):
                self.state["studies"][stage]["selected"] = saved
            return saved
        self.publish(stage)
        db = "sqlite:///" + str(self.out / "optuna.db")
        study = optuna.create_study(
            study_name=stage,
            storage=db,
            direction="minimize",
            load_if_exists=True,
            sampler=optuna.samplers.TPESampler(seed=self.seed + list(SPACES).index(stage), constant_liar=True),
        )
        if not study.trials:
            seed_study(study, base, stage, self.state["rolling_hypothesis"]["candidate"])
        # Jobs are committed before a worker starts. Uncommitted suggestions are never scored.
        pending = {n["number"] for path in folder.glob("ask-*.json") for n in read(path)}
        for trial in study.get_trials(states=(ot.TrialState.RUNNING,)):
            if trial.number not in pending:
                study.tell(trial.number, state=ot.TrialState.FAIL)
        size = 2 if self.smoke else GROUP
        best = None
        stalled = 0
        limit = 1 if self.smoke else (1000 if stage == "residual" else LIMIT // size)
        stages = self.state["studies"]
        retest = not self.smoke and stage != "residual"
        search_end = until - min(300.0, (self.deadline - self.start) / 24) if retest else until
        for i in range(limit):
            job_name = f"{stage}-{i:04d}"
            ask = folder / f"ask-{i:04d}.json"
            path = folder / f"round-{i:04d}.json"
            if path.exists():
                results = read(path)
            else:
                try:
                    self.admit(job_name, search_end, 1.2 if self.smoke else 12.5)
                    if not ask.exists():
                        save(ask, [candidate(study, base, stage) for _ in range(size)])
                    choices = read(ask)
                    # Rotate each condition through physical lane slots, including an A/A anchor.
                    lanes = [
                        {"name": n, "params": c["params"], "number": c["number"]}
                        for n in TRAIN
                        for c in [{"params": base, "number": -1}, *choices]
                    ]
                    shift = (i * 7) % len(lanes)
                    lanes = lanes[shift:] + lanes[:shift]
                    rows = self.batch(job_name, lanes, search_end)
                except BudgetReached:
                    break
                results = []
                for c in [{"params": base, "number": -1}, *choices]:
                    group = [r for lane, r in zip(lanes, rows, strict=True) if lane["number"] == c["number"]]
                    value = loss(group, stage, drive_limit)
                    if self.smoke:
                        # Short probes exercise study plumbing, never qualify a model.
                        value = compact(group).get("drive_loss", 1e4)
                    if not math.isfinite(value):
                        raise ValueError("non-finite loss")
                    results.append(dict(**c, loss=value, metrics=compact(group)))
                    if c["number"] >= 0:
                        study.tell(c["number"], value, skip_if_finished=True)
                save(path, results)
            old = best["loss"] if best else math.inf
            winner = min(results, key=lambda v: v["loss"])
            if best is None or winner["loss"] < old:
                best = winner | {"batch": job_name}
            stalled = stalled + 1 if best["loss"] >= old * (1 - MIN_GAIN) else 0
            if stalled >= PLATEAU:
                self.trigger("plateau_" + stage)
            previous = self.state["completed_trials"]
            stages[stage] = {
                "trials": (i + 1) * size,
                "best": best,
                "last_anchor": results[0]["metrics"],
                "plateau_batches": stalled,
            }
            self.state["completed_trials"] = sum(s["trials"] for s in stages.values())
            self.publish(
                stage, review=(previous // 10 < self.state["completed_trials"] // 10 or stalled == PLATEAU)
            )
        for trial in study.get_trials(states=(ot.TrialState.RUNNING,)):
            study.tell(trial.number, state=ot.TrialState.FAIL)
        if retest and best is not None and best["loss"] < 1e4:
            try:
                best = self.repeat_best(stage, base, best, drive_limit, until)
                if best["loss"] < 1e4:
                    stages[stage]["selected"] = best
            except BudgetReached:
                self.trigger("incomplete_retest_" + stage)
                best = None
        if best is None or best["loss"] >= 1e4:
            self.trigger("unresolved_" + stage)
            best = {"params": base, "loss": None, "metrics": {}, "batch": None}
        save(finished, best)
        self.publish(stage, review=True)
        return best

    def validation(self, chosen):
        self.publish("validation")
        selected = self.out / "frozen-model.json"
        if selected.exists() and read(selected) != chosen:
            raise ValueError("attempted to retune after holdout")
        save(selected, chosen)
        self.state["frozen_model_sha256"] = digest(selected)
        rows = {}
        for mode, names in (("checks", CHECK), ("replay", EIGHTS), ("feedback", EIGHTS)):
            lanes = [{"name": n, "params": chosen, "arm": "current"} for n in names]
            try:
                rows[mode] = self.batch(
                    "validation-" + mode, lanes, self.until("validation"), closed=mode == "feedback"
                )
            except BudgetReached:
                break
            self.state["validation"][mode] = validation_summary(rows[mode])
        gate = reproduction_gate(rows, self.state["axes"]["matched"])
        if (
            not all(
                self.state["studies"].get(k, {}).get("selected", {}).get("batch") for k in ("drive", "encoder")
            )
            or self.smoke
            or not all(r["valid"] and r["full"] for r in rows.get("checks", []))
            or len(rows.get("checks", [])) != len(CHECK)
        ):
            gate["issues"].append("incomplete study, missing independent checks or smoke run")
        for check in rows.get("checks", []):
            if (
                check.get("estimated_endpoint_error_mm", math.inf) > 40
                or check.get("estimated_endpoint_error_deg", math.inf) > 2
            ):
                gate["issues"].append(check["trial"] + ": F405 endpoint")
        gate["passed"] = not gate["issues"]
        if not gate["passed"]:
            self.trigger("reproduction_failed")
        if not gate["passed"] and (self.out / "gate.json").exists() and read(self.out / "gate.json")["passed"]:
            raise ValueError("inconsistent reproduction decision")
        self.state["gate"] = gate
        save(self.out / "gate.json", gate)
        self.publish("validation", review=True)
        return gate

    def extra(self, chosen, gate):
        if not gate["passed"]:
            # Additional research is deliberately isolated. No second look at the holdout.
            self.state["decision"] = "diagnose_only"
            self.publish("diagnosis")
            drive = self.state["studies"].get("drive", {}).get("selected", {}).get("metrics", {})
            self.study("residual", chosen, 1.15 * drive.get("drive_loss", 1e4))
            return
        self.state["decision"] = "paired_controller_simulation_only"
        self.publish("controllers")
        summaries = []
        for repeat in range(500):
            # Keep a given route in the same physical lane across all three controllers.
            # Vary the lane between repetitions, never the frozen physics.
            names = EIGHTS[repeat % len(EIGHTS) :] + EIGHTS[: repeat % len(EIGHTS)]
            arms = ("current", "176", "177")
            arms = arms[repeat % 3 :] + arms[: repeat % 3]
            if (
                time.time() + 3 * 330 > self.deadline
                and not (self.batches / f"pair-{repeat:03d}-0.json").exists()
            ):
                break
            group = {}
            try:
                for i, arm in enumerate(arms):
                    lanes = [
                        {"name": n, "arm": arm, "params": chosen, "period_ms": 13 + repeat % 3} for n in names
                    ]
                    group[arm] = self.batch(f"pair-{repeat:03d}-{i}", lanes, self.deadline, closed=True)
            except BudgetReached:
                break
            summaries.append(compare(group) | {"period_ms": 13 + repeat % 3})
            self.state["comparisons"] = summaries
            self.publish("controllers", review=True)
        if not summaries:
            self.state["decision"] = "insufficient_time_for_pair"
        # The remaining time may fit a single repeat of the current controller,
        # even when another complete three-arm comparison would not fit.
        for i in range(4):
            try:
                self.batch(
                    f"repeat-current-{i}",
                    [{"name": n, "arm": "current", "params": chosen} for n in EIGHTS[i:] + EIGHTS[:i]],
                    self.deadline,
                    closed=True,
                )
            except BudgetReached:
                break

    def run(self):
        optuna.logging.set_verbosity(optuna.logging.WARNING)
        if self.state["status"] == "completed":
            return
        self.state.pop("error", None)
        self.state["status"] = "running"
        self.publish("preparing")
        folders = paths()
        self.state["contract"] = verify_config(self.out, folders, self.manifest, self.smoke)
        for name, expected in read(self.out / "field-contract.json")["code_and_reference_sha256"].items():
            source = next(
                d / name
                for d in (HERE, REPO / "tools/linux", REPO / "tools/localization", REVIEW)
                if (d / name).is_file()
            )
            self.code_hashes[source] = expected
        self.runs = {n: load_field(n, p) for n, p in folders.items()}
        prepare_inputs(self.batches, self.runs)
        axes = audit_axes(self.runs)
        save(self.out / "axes.json", axes)
        hypothesis = wheel_alignment_hypothesis(self.runs)
        for k, v in hypothesis["candidate"].items():
            lo, hi, _ = TOE[k]
            if not lo <= v <= hi:
                raise ValueError("direction estimate outside the declared interval")
        self.state["rolling_hypothesis"] = hypothesis
        self.state["axes"] = {
            "matched": axes["matched"],
            "combinations": axes["combinations"],
            "best": axes["best"],
            "second_rms_mps": axes["second"]["rms_mps"],
        }
        if not axes["matched"]:
            self.trigger("axis_mismatch")
        self.publish("axes")
        for rig in ("stock", "chassis", "rollers"):
            lanes = [{"name": n, "params": BASE} for n in TRAIN]
            try:
                rows = self.batch("axes-" + rig, lanes, self.until("axes"), rig=rig, duration=2.0)
            except BudgetReached:
                self.trigger("incomplete_axes")
                break
            self.state["ablation"][rig] = compact(rows)
            if rig == "rollers":
                # A sign mismatch on an actual turn cannot be hidden in a scalar score.
                for r in rows:
                    if not r["valid"] or (
                        "arc" in r["trial"] and r["truth_1s_mm_deg"][2] * r["field_1s_mm_deg"][2] <= 0
                    ):
                        self.state["axes"]["matched"] = False
                        self.trigger("turn_mismatch")
        self.state["axes"]["matched"] &= len(self.state["ablation"]) == 3 and all(
            a["complete"] == len(TRAIN) for a in self.state["ablation"].values()
        )
        self.publish("axes", review=True)
        drive = self.study("drive", BASE, math.inf)
        chosen = self.study("encoder", drive["params"], drive["metrics"].get("drive_loss", 1e4) * 1.15)
        gate = self.validation(chosen["params"])
        self.extra(chosen["params"], gate)
        self.state.pop("active_batch", None)
        self.state.update(status="completed", finished_at=datetime.now().astimezone().isoformat())
        self.publish("complete", review=True)


def compare(group):
    """Only compare true tracking errors for equally completed lanes."""
    if set(group) != {"current", "176", "177"} or any(len(g) != len(EIGHTS) for g in group.values()):
        raise ValueError("unpaired controllers")
    common = []
    for triple in zip(*group.values(), strict=True):
        if len({r["trial"] for r in triple}) != 1:
            raise ValueError("different lane order")
        if all(r.get("tracking") and r["valid"] and r["full"] for r in triple):
            common.append(triple[0]["trial"])
    stats = {}
    for arm, rows in group.items():
        ok = [r for r in rows if r["trial"] in common]
        stats[arm] = {
            "reasons": [r["stop"]["reason"] for r in rows],
            "mean_cross_rms_mm": statistics.mean(r["tracking"]["truth_cross_rms_mm"] for r in ok)
            if ok
            else None,
            "peak_rpm": max(r["tracking"]["rpm_peak"] for r in ok) if ok else None,
        }
    return {"common": common, "arms": stats}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--smoke", action="store_true", help="separate short real-GPU plumbing test")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.smoke:
        if out.name.startswith("straight-f405-"):
            parser.error("do not use a production directory for a smoke test")
        from datetime import timedelta

        now = datetime.now().astimezone()
        if not (out / "run-manifest.json").exists():
            save(
                out / "run-manifest.json",
                {
                    "task_id": "field_alignment",
                    "started_at": now.isoformat(),
                    "deadline": (now + timedelta(minutes=25)).isoformat(),
                    "seed": 1214,
                    "smoke": True,
                },
            )
    manifest = read(out / "run-manifest.json")
    if (
        manifest["task_id"] != "field_alignment"
        or bool(manifest.get("smoke")) != args.smoke
        or (not args.smoke and (not manifest["enabled"] or manifest["fw_ver"] != "cbc11e52"))
    ):
        parser.error("expected a frozen field-alignment manifest")
    with (out / "field.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        campaign = Campaign(out, manifest, args.smoke)
        if time.time() >= campaign.deadline:
            return
        try:
            campaign.run()
        except Exception as exc:
            campaign.state.update(status="failed", error=type(exc).__name__)
            campaign.trigger("batch_failed")
            campaign.publish(campaign.state.get("phase", "preparing"), review=True)
            raise


def interrupted(signum, _frame):
    # Unwind run_simulation so a detached Kit worker cannot outlive its parent.
    # For an unexpected TERM the existing Restart=on-failure unit can resume the
    # same manifest. An explicit systemctl stop still stops the entire cgroup.
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    main()
