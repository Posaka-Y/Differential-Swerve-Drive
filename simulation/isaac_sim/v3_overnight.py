"""Stage 3 cross20 screening on the stowed chassis. Run with the Isaac Lab Python."""

import argparse
import fcntl
import itertools
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import control_screen
import field_alignment
import numpy as np
from control_cases import (
    PHYSICS_SHA256,
    PLAN_SHA256,
    REFERENCE,
    controller_spec,
    layout,
    training_cases,
    validation_cases,
)
from control_metrics import CRITERIA, lane_loss, metrics, summarize
from drive import HERE, REPO
from field_lab import PRE
from field_night import interrupted, prepare_inputs, save
from simulation_process import run_simulation
from v3_field_lab import LIB, START_US, data_root
import v3_macro_review as macro_review

sys.path.insert(0, str(REPO))
from tools.constants.control_gains import GAINS

SEED = 20261219
UPPER = [-180, -156, -65, 0]
LEGACY = {
    "legacy_baseline": REFERENCE,
    "legacy_t282": {
        "kp_xy": 4.75,
        "kp_yaw": 3.5,
        "lead_time_s": 0.06,
        "kv_accel_ff_s": 0.035,
        "kd_end_s": 0.12,
    },
}
DEFAULT = dict(GAINS, drive_accel_ff_gain=2.0)
DEFAULT["max_corr_v"] = DEFAULT.pop("max_corr_v_mps")
DEFAULT["max_corr_omega"] = DEFAULT.pop("max_corr_omega_rad_s")


def grid():
    choices = {"v3_default": DEFAULT}
    for i, (xy, yaw, v, ff) in enumerate(
        itertools.product([7.0, 4.0, 10.0], [6.0, 4.0], [0.4, 0.7], [2.0, 1.0, 3.0])
    ):
        choices[f"v3_{i:02d}"] = DEFAULT | {
            "kp_xy": xy, "kp_yaw": yaw, "max_corr_v": v, "drive_accel_ff_gain": ff
        }
    return choices


def prepare(out, root):
    with patch.object(control_screen, "DATA", root):
        rec = field_alignment.load_field("cross20", control_screen.source())
    prepare_inputs(out, {"cross20": rec})
    inputs = out / "inputs/cross20.npz"
    with np.load(inputs, allow_pickle=False) as data:
        cmd, initial = data["cmd"][:PRE], data["initial"]
    np.savez(inputs, cmd=cmd, initial=initial)
    return rec.spec


def batch(args, plan, label, cases, choices, rotation):
    lanes = layout(cases, choices, rotation)
    for lane in lanes:
        lane.update(arch="legacy" if lane["setting"] in LEGACY else "v3", fixed_upper_deg_mm=UPPER)
    job = {
        "rig": "stowed_rollers",
        "gyro_hz": 1000,
        "closed": True,
        "duration_s": control_screen.HORIZON_S,
        "lanes": lanes,
        "data_root": str(args.data_root),
    }
    config = args.output / f"{label}.json"
    save(config, job)
    env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y", OPENBLAS_NUM_THREADS="1")
    env.pop("OPENAI_API_KEY", None)
    print(f"{label} launching {len(lanes)} lanes", flush=True)
    with config.with_suffix(".log").open("w") as log:
        run_simulation(
            [sys.executable, str(HERE / "v3_field_lab.py"), str(config)],
            timeout=max(1, args.until - time.time() - 5),
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    with np.load(config.with_suffix(".npz"), allow_pickle=False) as data:
        traces, meta = data["trace"], json.loads(str(data["meta"]))
    rows = []
    for lane, trace, stop, invalid in zip(lanes, traces, meta["closed"], meta["failed"], strict=True):
        gains = lane["tune"] if lane["arch"] == "legacy" else REFERENCE
        spec = controller_spec(plan, gains, lane["mirrored"])["trajectory"]
        row = metrics(lane, trace, stop, invalid, spec)
        if row["finished"]:
            row.update(
                exit_lead_mm=row["truth_exit_mm"],
                lateral_rms_mm=row["truth_cross_rms_mm"],
                post_stop_mm=row["rest_shift_mm"],
                steer_rms_deg=row["steer_hp_deg"],
            )
        rows.append(
            row | {"delay_ms": lane["params"]["delay_ms"], "mirrored": lane["mirrored"], "loss": lane_loss(row)}
        )
    return rows


def publish(args, state):
    lines = [
        "# Stage 3 · cross20",
        "",
        f"Status {state['status']} · {len(state['batches'])} batches",
        "",
        "GPU PhysX · stowed rollers · 1 kHz gyro · 100 Hz pose · V3 t0 = send + 40.5 ms.",
        "Scores show medians of completed lanes. Pass counts and loss include every lane.",
        "Delay column shows the highest loss at the longest tested delay.",
        "",
    ]
    if "selected" in state:
        lines += ["Validation settings include " + ", ".join(state["selected"]), ""]
    state["summary"] = {}
    for phase in ("smoke", "training", "ablation", "holdout"):
        groups = {}
        for b in state["batches"]:
            if b["phase"] == phase:
                for row in b["rows"]:
                    groups.setdefault(row["setting"], []).append(row)
        if not groups:
            continue
        scores = state["summary"][phase] = {}
        lines += [
            f"## {phase}",
            "",
            "|Setting|Pass|Settled|Both fast|Abs exit mm|Lateral RMS mm|Return mm|Abs yaw °|Drift mm|Steer RMS °|Loss|Worst delay lane (ms, loss)|",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for name, rows in groups.items():
            score = summarize(rows)
            worst = max(rows, key=lambda r: (r["delay_ms"], r["loss"]))
            scores[name] = score | {"worst_delay": worst}
            values = [
                f"{score[k]['median']:.2f}" if k in score else "—"
                for k in (
                    "truth_exit_mm",
                    "truth_cross_rms_mm",
                    "truth_end_mm",
                    "truth_end_deg",
                    "rest_shift_mm",
                    "steer_hp_deg",
                )
            ]
            lines.append(
                f"|{name}|{score['success']}/{score['runs']}|{score['settled']}|{score['both_fast']}|"
                + "|".join(values)
                + f"|{score['loss']:.3f}|{worst['case']} ({worst['delay_ms']}, {worst['loss']:.2f})|"
            )
        lines.append("")
    if args.smoke and state["batches"]:
        lines += [
            "## Smoke lanes",
            "",
            "|Case|Setting|Delay ms|Stop|Pass|Exit mm|Lateral RMS mm|Return mm|Yaw °|Drift mm|Steer RMS °|Loss|",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in state["batches"][0]["rows"]:
            values = [
                f"{r[k]:.3f}" if k in r else "—"
                for k in (
                    "truth_exit_mm",
                    "truth_cross_rms_mm",
                    "truth_end_mm",
                    "truth_end_deg",
                    "rest_shift_mm",
                    "steer_hp_deg",
                    "loss",
                )
            ]
            lines.append(
                f"|{r['case']}|{r['setting']}|{r['delay_ms']}|{r['reason']}|{r['success']}|"
                + "|".join(values)
                + "|"
            )
    if state.get("macro_audits"):
        lines += ["", "## Macro Architecture Audits (Option A + Structured Output)", ""]
        for entry in state["macro_audits"]:
            lines.append(macro_review.format_audit_markdown(entry["audit"], entry["triggers"]))
    save(args.report / "results.json", state)
    tmp = args.report / "evidence.tmp"
    tmp.write_text("\n".join(lines))
    tmp.replace(args.report / "evidence.md")


def run(args):
    plan = prepare(args.output, args.data_root)
    candidates = grid()
    configs = LEGACY | candidates
    state = {
        "status": "running",
        "criteria": CRITERIA,
        "seed": SEED,
        "settings": configs,
        "batches": [],
        "deadline": args.deadline,
        "gyro_hz": 1000,
        "fixed_upper_deg_mm": UPPER,
        "chunk_start_us": START_US,
        "plan_sha256": PLAN_SHA256,
        "physics_sha256": PHYSICS_SHA256,
        "bridge_sha256": field_alignment.digest(LIB),
    }

    def execute(phase, i, cases, choices):
        if time.time() + 10 >= args.until:
            raise subprocess.TimeoutExpired(phase, 0)
        label = f"{phase}-{i:02d}"
        if field_alignment.digest(LIB) != state["bridge_sha256"]:
            raise ValueError("V3 bridge changed during campaign")
        rows = batch(args, plan, label, cases, choices, i)
        state["batches"].append({"phase": phase, "label": label, "rows": rows})
        publish(args, state)
        print(label, {k: round(v["loss"], 3) for k, v in state["summary"][phase].items()}, flush=True)

    try:
        if args.smoke:
            cases = [r for r in training_cases() if r["case"] in ("reference", "grip35", "delay")]
            execute("smoke", 0, cases, {"legacy_t282": LEGACY["legacy_t282"], "v3_default": DEFAULT})
            if not all(r["finished"] for r in state["batches"][0]["rows"]):
                raise RuntimeError("incomplete smoke lane, see results.json")
        else:
            cases = [
                r | {"case": r["case"] + suffix, "mirrored": m}
                for r in training_cases()
                for suffix, m in (("-L", False), ("-R", True))
            ]
            names = list(configs)
            # Keep every GPU batch at <= 4 settings x 12 lanes = 48 lanes.
            n_batches = (len(names) + 3) // 4
            for i, group in enumerate(np.array_split(names, n_batches)):
                execute("training", i, cases, {str(n): configs[n] for n in group})
            scores = state["summary"]["training"]
            winners = sorted(candidates, key=lambda n: (scores[n]["hard_stops"], scores[n]["loss"], n))[:2]
            state["selected"] = winners
            # Macro architecture audit (Option A + Structured Output) after Phase 1
            best_name = winners[0]
            best_score = scores[best_name]
            search_space = {}
            for key in ("kp_xy", "kp_yaw", "max_corr_v", "drive_accel_ff_gain"):
                values = [choice[key] for choice in candidates.values()]
                search_space[key] = [min(values), max(values)]
            ctx = macro_review.build_architecture_context(
                arch_name="v3_central_rt_canonical",
                search_space=search_space,
                best_params=configs[best_name],
                frozen_assumptions={
                    "rig": "stowed_rollers",
                    "gyro_hz": 1000,
                    "pose_hz": 100,
                    "physics_sha256": PHYSICS_SHA256,
                    "plan_sha256": PLAN_SHA256,
                },
            )
            triggers = macro_review.audit_triggers(
                pegged=ctx["pegged_parameters_detected"],
                loss_history=[
                    min(s["loss"] for k, s in b_sum.items() if k.startswith("v3_"))
                    for b_sum in [state["summary"]["training"]]
                ],
                failure_rate=1.0 - (best_score["success"] / max(1, best_score["runs"])),
                phase_boundary=True,
            )
            audit_payload = {
                "phase": "training_complete",
                "triggers": triggers,
                "architecture_context": ctx,
                "legacy_t282": scores.get("legacy_t282"),
                "legacy_baseline": scores.get("legacy_baseline"),
                "best_v3": {"name": best_name, "params": configs[best_name], "score": best_score},
            }
            audit = macro_review.run_macro_audit(audit_payload)
            state.setdefault("macro_audits", []).append({"phase": "training", "triggers": triggers, "audit": audit})
            publish(args, state)
            # Option 4: Automatic structural diagnostic ablation batch
            ablation = audit.get("recommended_ablation", "none")
            if ablation != "none" or audit.get("stop_searching"):
                base_p = dict(configs[best_name])
                ab_cases = [r for r in training_cases() if r["case"] in ("reference", "grip35", "delay")]
                ab_choices = {
                    f"{best_name}_ref": base_p,
                    f"{best_name}_no_accel_ff": base_p | {"drive_accel_ff_gain": 0.0},
                    f"{best_name}_wide_corr": base_p | {"max_corr_v": 1.0},
                }
                zero_delay_cases = [c | {"case": c["case"] + "_0ms", "params": c["params"] | {"delay_ms": 0}} for c in ab_cases]
                execute("ablation", 0, ab_cases + zero_delay_cases, ab_choices)
            choices = LEGACY | {n: configs[n] for n in winners}
            for i in range(24):
                execute("holdout", i, validation_cases(SEED, i), choices)
                if (i + 1) in (6, 12, 24):
                    h_scores = state["summary"]["holdout"]
                    h_best = h_scores[best_name]
                    h_triggers = macro_review.audit_triggers(
                        pegged=ctx["pegged_parameters_detected"],
                        loss_history=[best_score["loss"], h_best["loss"]],
                        failure_rate=1.0 - (h_best["success"] / max(1, h_best["runs"])),
                        phase_boundary=True,
                    )
                    h_audit = macro_review.run_macro_audit({
                        "phase": f"holdout_panel_{i + 1}",
                        "triggers": h_triggers,
                        "architecture_context": ctx,
                        "legacy_t282": h_scores.get("legacy_t282"),
                        "legacy_baseline": h_scores.get("legacy_baseline"),
                        "best_v3": {"name": best_name, "params": configs[best_name], "score": h_best},
                    })
                    state.setdefault("macro_audits", []).append({
                        "phase": f"holdout_{i + 1}", "triggers": h_triggers, "audit": h_audit
                    })
                    publish(args, state)
        state["status"] = "completed"
    except subprocess.TimeoutExpired:
        state["status"] = "deadline"
        if args.smoke:
            raise
    except BaseException:
        state["status"] = "failed"
        raise
    finally:
        publish(args, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--deadline")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not args.smoke and not args.deadline:
        parser.error("--deadline required outside smoke")
    args.until = datetime.fromisoformat(args.deadline).timestamp() if args.deadline else time.time() + 1200
    if args.until <= time.time():
        parser.error("deadline has passed")
    args.data_root = data_root(args.data_root)
    for folder in (args.output, args.report):
        folder.mkdir(parents=True, exist_ok=True)
    with (args.output / "v3.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    main()
