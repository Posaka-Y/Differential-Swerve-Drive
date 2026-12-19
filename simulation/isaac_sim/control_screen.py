"""Compare controller changes on a frozen distribution of chassis conditions.

The real recordings supply the route, neutral pre-roll and host clock. After
launch each lane computes its own feedback. This never controls the robot.
"""

import argparse
import fcntl
import hashlib
import json
import signal
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import optuna
from control_cases import (
    PHYSICS,
    PLAN_SHA256,
    REFERENCE,
    SEEDS,
    SPACE,
    controller_spec,
    layout,
    model,
    training_cases,
    validation_cases,
)
from control_metrics import CRITERIA, metrics, paired, summarize
from field_alignment import DATA, LIBRARIES, digest, load_field
from field_lab import COLUMNS, PRE
from lab_translation_odometry import gyro_stride
from field_night import (
    HERE,
    BudgetReached,
    Campaign,
    interrupted,
    prepare_inputs,
    read,
    save,
    verified_sources,
)

SEARCH_FRACTION = 0.64
TRIALS_PER_GROUP = 6
MAX_GROUPS = 80
HORIZON_S = 21.2
MAX_PANELS = 24
UPPER_JOINTS = ("theta_deg", "z_mm", "r_mm", "gripper_mm")


def fixed_upper(manifest):
    """Optional pose [theta deg, Z mm, R mm, gripper mm] held rigid for the whole night."""
    pose = manifest.get("fixed_upper_deg_mm")
    if pose is None:
        return None
    if not isinstance(pose, list) or len(pose) != 4 or any(type(v) not in (int, float) for v in pose):
        raise ValueError("fixed_upper_deg_mm needs theta, Z, R and gripper")
    return [float(v) for v in pose]


def source():
    entries = read(DATA / "index.json")["recordings"]
    (row,) = [r for r in entries if Path(r["directory"]).name == "cross20"]
    folder = (DATA / row["directory"]).resolve()
    if not folder.is_relative_to(DATA.resolve()) or row["start_requests"] != 1:
        raise ValueError("ambiguous field source")
    expected = {k: v for v, k in (s.split("  ", 1) for s in (DATA / "SHA256SUMS").read_text().splitlines())}
    for name in ("plan.json", "manual.jsonl", "lidar-raw.jsonl"):
        if expected.get(str((folder / name).relative_to(DATA.resolve()))) != digest(folder / name):
            raise ValueError("source checksum mismatch")
    if digest(folder / "plan.json") != PLAN_SHA256:
        raise ValueError("requires the fixed 2 m/s route")
    return folder


def locked_contract(out, manifest, smoke):
    folder = source()
    files, model_hashes = verified_sources()
    files.extend([HERE / name for name in ("control_cases.py", "control_metrics.py", "control_screen.py")])
    files.append(PHYSICS)
    upper = fixed_upper(manifest)
    gyro_hz = manifest.get("gyro_hz", 50)
    gyro_stride(gyro_hz)
    if upper is not None:
        from drive import DEFAULT_URDF

        files.extend([HERE / "upper_motion.py", HERE / "upper_limits_2026-11-28.json", DEFAULT_URDF])
    fingerprints = {file: digest(file) for file in files}
    seed = manifest["seed"]
    params = {
        "schema": 1,
        "task": "control_screen",
        "seed": seed,
        "started_at": manifest["started_at"],
        "deadline": manifest["deadline"],
        "smoke": smoke,
        "inputs": {name: digest(folder / name) for name in ("plan.json", "manual.jsonl", "lidar-raw.jsonl")},
        "sources": {p.name: k for p, k in fingerprints.items()},
        "usd": model_hashes,
        "libraries": LIBRARIES,
        "model": model(),
        "rig": "stowed_rollers" if upper is not None else "rollers",
        "fixed_upper_deg_mm": upper,
        "columns": COLUMNS,
        "reference": REFERENCE,
        "criteria": CRITERIA,
        "space": SPACE,
        "seeds": SEEDS,
        "training": training_cases(),
        "search_fraction": SEARCH_FRACTION,
        "dt_s": 0.001,
        "gyro_hz": gyro_hz,
        "pose_hz": 100,
        "gyro_source": "ideal body yaw rate, known zero bias, causal hold",
        "holdout_panels": MAX_PANELS,
        "holdout_sha256": hashlib.sha256(
            json.dumps([validation_cases(seed, i) for i in range(MAX_PANELS)], sort_keys=True).encode()
        ).hexdigest(),
        "decision": "Simulation screening only. Never auto-deploy or fit physics to controller results.",
    }
    path = out / "control-contract.json"
    if path.exists():
        if read(path) != json.loads(json.dumps(params)):
            raise ValueError("refusing to mix control experiments after an input change")
    else:
        save(path, params)
    return folder, fingerprints, digest(path)


def split_results(lanes, rows):
    if not rows or len(lanes) != len(rows):
        raise ValueError("incomplete batch")
    grouped = {}
    for lane, r in zip(lanes, rows, strict=True):
        if lane["case"] != r["case"] or lane["setting"] != r["setting"]:
            raise ValueError("wrong lane recorded")
        grouped.setdefault(r["setting"], []).append(r)
    return grouped


def shortlist(observed):
    """Freeze before using any held-out case. Always include a one-change control."""
    choices = {"base": REFERENCE, "kp3": REFERENCE | {"kp_xy": 3.0}}
    for record in sorted(observed, key=lambda a: (a["score"]["loss"], a["number"])):
        if record["gains"] in choices.values() or record["score"]["hard_stops"]:
            continue
        choices["t" + str(record["number"])] = record["gains"]
        if len(choices) == 4:
            break
    return choices


def match_panel(batches, choices):
    """Require all controllers at exactly the same case *and* physical slot."""
    if len(batches) != len(choices):
        raise ValueError("incomplete rotation")
    slots = {}
    out = {arm: [] for arm in choices}
    for lanes, rows in batches:
        if len(lanes) != len(batches[0][0]):
            raise ValueError("different panel sizes")
        for i, (lane, row) in enumerate(zip(lanes, rows, strict=True)):
            arm = lane["setting"]
            if choices[arm] != lane["tune"] or arm != row["setting"] or lane["case"] != row["case"]:
                raise ValueError("control settings do not match")
            expected = {k: v for k, v in lane.items() if k not in ("setting", "tune")}
            if slots.setdefault(i, expected) != expected:
                raise ValueError("unpaired physical conditions")
            out[arm].append(row | {"case": f"{lane['case']}/{i}"})
    for name, values in out.items():
        if len(values) != len(slots) or len({r["case"] for r in values}) != len(slots):
            raise ValueError("unbalanced slots: " + name)
    return out


def aggregate(groups):
    base = groups["base"]
    return {name: {"score": summarize(rows), "vs_base": paired(base, rows)} for name, rows in groups.items()}


def recommendation(results):
    """Describe tradeoffs, never approve field operation from a simulated score."""
    options = []
    for name, item in results.items():
        stats = item["score"]
        diff = item["vs_base"]
        if (
            name != "base"
            and stats["hard_stops"] == 0
            and stats["settled"] == stats["runs"]
            and stats["both_fast"] == stats["runs"]
            and diff["losses"] == 0
            and diff["gains"] > 0
            and diff["truth_approach_mm"]["n"] >= stats["runs"] * 0.5
            and diff["truth_approach_mm"]["median"] < 0
        ):
            options.append(name)
    return sorted(options, key=lambda n: (-results[n]["score"]["success"], results[n]["score"]["loss"]))[:2]


class Screen(Campaign):
    summarize = staticmethod(summarize)

    def __init__(self, out, manifest, smoke=False):
        super().__init__(out, manifest, smoke)
        if self.summary.exists() and self.state["profile"] != "control_screen":
            raise ValueError("different study in this directory")
        self.state.update(profile="control_screen", task_id="curve_tracking")
        hz = manifest.get("gyro_hz", 50)
        gyro_stride(hz)
        if self.summary.exists() and self.state.get("gyro_hz", 50) != hz:
            raise ValueError("cannot change gyro_hz in a running study")
        self.state["gyro_hz"] = hz
        self.state.setdefault("panels", 0)
        self.state.setdefault("decision", "unverified")
        self.upper = fixed_upper(manifest)
        self.state["fixed_upper_deg_mm"] = self.upper

    def score_lane(self, lane, trace, invalid, stop):
        spec = controller_spec(self.plan, lane["tune"], lane["mirrored"])["trajectory"]
        return metrics(lane, trace, stop, invalid, spec)

    def execute(self, label, cases, choices, rotation, until):
        lanes = layout(cases, choices, rotation)
        rig = "rollers"
        if self.upper is not None:
            rig = "stowed_rollers"
            for lane in lanes:
                lane["fixed_upper_deg_mm"] = self.upper
        for gains in choices.values():
            controller_spec(self.plan, gains)
        rows = self.batch(label, lanes, until, rig=rig, closed=True, duration=HORIZON_S)
        return lanes, rows

    def search(self):
        out = self.out / "search"
        out.mkdir(exist_ok=True)
        self.publish("search")
        until = self.deadline if self.smoke else self.start + (self.deadline - self.start) * SEARCH_FRACTION
        study = optuna.create_study(
            study_name="controller",
            storage="sqlite:///" + str(self.out / "optuna.db"),
            sampler=optuna.samplers.TPESampler(seed=self.seed, constant_liar=True),
            load_if_exists=True,
        )
        if not study.trials:
            for cfg in SEEDS:
                study.enqueue_trial(REFERENCE | cfg)
        requested = {v["number"] for p in out.glob("ask-*.json") for v in read(p)}
        for t in study.get_trials(states=(optuna.trial.TrialState.RUNNING,)):
            if t.number not in requested:
                study.tell(t.number, state=optuna.trial.TrialState.FAIL)
        records = []
        best = float("inf")
        stalls = 0
        for g in range(1 if self.smoke else MAX_GROUPS):
            label = f"search-{g:03d}"
            ask = out / f"ask-{g:03d}.json"
            result = out / f"scores-{g:03d}.json"
            if result.exists():
                data = read(result)
            else:
                try:
                    self.admit(label, until, 1.2 if self.smoke else HORIZON_S, closed=True)
                    if not ask.exists():
                        proposed = []
                        for _ in range(2 if self.smoke else TRIALS_PER_GROUP):
                            trial = study.ask()
                            cfg = {
                                k: trial.suggest_float(k, lo, hi, step=step)
                                for k, (lo, hi, step) in SPACE.items()
                            }
                            proposed.append({"number": trial.number, "gains": cfg})
                        save(ask, proposed)
                    proposed = read(ask)
                    choices = {"base": REFERENCE, "repeat": REFERENCE}
                    choices.update({"t" + str(v["number"]): v["gains"] for v in proposed})
                    cases = training_cases()
                    if self.smoke:
                        cases = cases[:2] + cases[-1:]
                    lanes, rows = self.execute(label, cases, choices, g, until)
                except BudgetReached:
                    break
                grouped = split_results(lanes, rows)
                data = {
                    "reference": summarize(grouped["base"]),
                    "repeat": summarize(grouped["repeat"]),
                    "trials": [],
                }
                for candidate in proposed:
                    name = "t" + str(candidate["number"])
                    summary = summarize(grouped[name])
                    study.tell(candidate["number"], summary["loss"], skip_if_finished=True)
                    data["trials"].append(candidate | {"score": summary})
                save(result, data)
            records.extend(data["trials"])
            hit = min(records, key=lambda c: c["score"]["loss"])
            current = hit["score"]["loss"]
            stalls = stalls + 1 if current >= best * 0.99 else 0
            if stalls >= 3:
                self.trigger("plateau_control")
            best = current
            previous = self.state["completed_trials"]
            self.state.update(
                completed_trials=len(records),
                screen_best=hit,
                baseline=data["reference"],
                aa_reference=data["repeat"],
                plateau_groups=stalls,
            )
            self.publish("search", review=(len(records) // 10 > previous // 10 or stalls == 3))
        for t in study.get_trials(states=(optuna.trial.TrialState.RUNNING,)):
            study.tell(t.number, state=optuna.trial.TrialState.FAIL)
        selected = shortlist(records)
        save(self.out / "shortlist.json", selected)
        return selected

    def confirm(self, choices):
        path = self.out / "shortlist.json"
        pin = digest(path)
        if self.state.get("shortlist_sha256", pin) != pin:
            raise ValueError("tried to change a controller after selection")
        self.state.update(controllers=choices, shortlist_sha256=pin)
        self.publish("confirmation", review=True)
        tournament = {name: [] for name in choices}
        for panel in range(1 if self.smoke else MAX_PANELS):
            cases = validation_cases(self.seed, panel)
            if self.smoke:
                cases = cases[:2]
            batches = []
            prefix = f"panel-{panel:02d}"
            # Only completed rotations enter the decision. Do not leak new validation data to the study.
            seconds = max(9.0, self.state.get("seconds_per_sim_s", 12.0)) * 16 + 35
            if (
                not self.smoke
                and time.time() + len(choices) * seconds > self.deadline
                and not (self.batches / f"{prefix}-0.json").exists()
            ):
                break
            try:
                for k in range(len(choices)):
                    if digest(path) != pin:
                        raise ValueError("shortlist changed during the paired experiment")
                    batches.append(self.execute(f"{prefix}-{k}", cases, choices, k, self.deadline))
            except BudgetReached:
                self.state["incomplete_panel"] = panel
                break
            matched = match_panel(batches, choices)
            for name, group in matched.items():
                tournament[name].extend(group)
            result = aggregate(tournament)
            self.state.update(panels=panel + 1, validation=result)
            save(self.out / f"{prefix}.json", aggregate(matched))
            if not recommendation(result):
                self.trigger("no_robust_change")
            self.publish("confirmation", review=True)
        if not self.state.get("panels") or self.smoke:
            self.state.update(decision="insufficient_validation", review_candidates=[])
        else:
            names = recommendation(self.state["validation"])
            self.state.update(decision="compare_on_rig" if names else "diagnose_only", review_candidates=names)

    def run(self):
        optuna.logging.set_verbosity(optuna.logging.WARNING)
        if self.state["status"] == "completed":
            return
        self.state.pop("error", None)
        self.state.update(status="running")
        self.publish("preparing")
        folder, self.code_hashes, pin = locked_contract(self.out, self.manifest, self.smoke)
        self.state.update(contract=pin)
        rec = load_field("cross20", folder)
        self.plan = rec.spec
        prepare_inputs(self.batches, {"cross20": rec})
        # Preserve only the neutral pre-roll in the actual simulation input.
        inp = self.batches / "inputs/cross20.npz"
        with np.load(inp, allow_pickle=False) as raw:
            cmd, initial = raw["cmd"][:PRE], raw["initial"]
        np.savez(inp, cmd=cmd, initial=initial)
        selected = self.out / "shortlist.json"
        choices = read(selected) if selected.exists() else self.search()
        self.confirm(choices)
        self.state.pop("active_batch", None)
        self.state.update(status="completed", finished_at=datetime.now().astimezone().isoformat())
        self.publish("complete", review=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--gyro-hz", type=int, choices=(50, 1000), help="smoke only, default 50")
    parser.add_argument(
        "--fixed-upper",
        type=lambda t: [float(v) for v in t.split(",")],
        help="smoke only: theta_deg,z_mm,r_mm,gripper_mm held rigid",
    )
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    path = out / "run-manifest.json"
    if args.gyro_hz is not None and not args.smoke:
        parser.error("set gyro_hz in the night plan before freezing")
    if args.smoke and not path.exists():
        if out.name.startswith("straight-f405-"):
            parser.error("use a separate directory for the smoke test")
        now = datetime.now().astimezone()
        save(
            path,
            {
                "task_id": "curve_tracking",
                "search_engine": "robust",
                "enabled": True,
                "smoke": True,
                "started_at": now.isoformat(),
                "deadline": (now + timedelta(minutes=20)).isoformat(),
                "seed": 1215,
                "gyro_hz": args.gyro_hz or 50,
            }
            | ({"fixed_upper_deg_mm": args.fixed_upper} if args.fixed_upper else {}),
        )
    m = read(path)
    if args.gyro_hz is not None and args.gyro_hz != m.get("gyro_hz", 50):
        parser.error("gyro_hz differs from the frozen smoke test")
    if (
        not m["enabled"]
        or m["task_id"] != "curve_tracking"
        or m["search_engine"] != "robust"
        or bool(m.get("smoke")) != args.smoke
    ):
        parser.error("expected a frozen, enabled control screen")
    with (out / "control.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        c = Screen(out, m, args.smoke)
        if time.time() >= c.deadline:
            return
        try:
            c.run()
        except Exception as exc:
            c.state.update(status="failed", error=type(exc).__name__)
            c.trigger("batch_failed")
            c.publish(c.state.get("phase", "preparing"), review=True)
            raise


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    main()
