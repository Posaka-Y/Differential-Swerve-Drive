"""Index explicit ground captures from an already available local Git snapshot."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from experiment import STORE
from motion_jobs import write_state
from motion_review import _key, _records, inspect_run
from motion_trace import inspect_trace


RUN_NAME = re.compile(r"\d{8}-\d{6}-grounded-[A-Za-z0-9]+")
KNOWN_SERIES = "logs/2026-12-02-ground"
# The archive README explicitly lists these three trials as one 100 rpm sweep series.
ACCEL_100_RUNS = {
    "20261203-001441-grounded-1mHGem",
    "20261203-001642-grounded-GX71fW",
    "20261203-001800-grounded-1TJ4tA",
}
ARTIFACTS = {
    "run_config.json": "run_config.json",
    "converted/manifest.json": "manifest.json",
    "converted/events.jsonl": "events.jsonl",
    "float-report.json": "float-report.json",
    "converted/lidar_raw.jsonl.gz": "lidar_raw.jsonl.gz",
    "lidar.out": "lidar.out",
}


def _git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def _tree(repo, commit):
    entries = {}
    for entry in _git(repo, "ls-tree", "-rz", "--full-tree", commit).split(b"\0"):
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        mode, kind, blob = meta.decode().split()
        if kind == "blob" and mode in ("100644", "100755"):
            entries[os.fsdecode(path)] = blob
    return entries


def _document(path):
    if not path.is_file():
        return {}
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"Invalid archive JSON object: {path.name}")
    return value


def _profile(path):
    profile = reason = None
    completed = False
    start = False
    idle = None
    for row in _records(path):
        event = row.get("event")
        if event == "float_profile":
            profile = row
        elif event == "float_profile_start":
            start = True
        elif event == "float_profile_done":
            completed = True
        elif event == "manual_end":
            reason = row.get("reason")
        if reason and row.get("monitor") == 2 and "motor_en" in row:
            idle = row.get("port") == "idle" and row["motor_en"] == 0
    if not profile or not isinstance(profile.get("steps"), list) or not profile["steps"]:
        raise ValueError("Archive does not contain the recorded float_profile plan")
    return profile, reason, start, completed, idle


def _archive_request(series, config, profile):
    label = Path(profile.get("spec") or config.get("plan") or "float_profile").stem
    request = dict(mode="timed", motion="archived_profile", profile_label=label,
                   body=config.get("configuration"), drive_tag=config.get("drive_tag"),
                   site_id=f"archive:{series}", test_stage="archived ground capture")
    origin = config.get("drive_origin")
    if origin is None:
        note = config.get("note")
        if isinstance(note, str):
            sequence = re.search(r"\b(?:jig zero|zero) (?:re-saved \()?seq (\d+)\b", note)
            if sequence:
                origin = f"ID1 jig sequence {sequence[1]}"
    request["drive_origin"] = origin
    return request


def _outcome(reason, started, finished):
    if reason == "float profile completed" and started and finished:
        return "completed", reason
    if reason and reason != "float profile completed":
        return ("stopped" if started else "failed"), reason
    return "unknown", "Archive has no verified profile terminal event"


def _import_one(repo, commit, entries, parent, run_id, tree_path):
    if not RUN_NAME.fullmatch(run_id):
        raise ValueError(f"Invalid archived run ID: {run_id}")
    raw_name = next((name for name in ("manual.jsonl.gz", "converted/raw.jsonl.gz", "manual.jsonl")
                     if f"{tree_path}/{name}" in entries), None)
    if raw_name is None:
        raise ValueError(f"No recorded raw drive log for {run_id}")
    raw_local = "manual.jsonl.gz" if raw_name.endswith(".gz") else "manual.jsonl"
    artifacts = {k: v for k, v in ARTIFACTS.items() if f"{tree_path}/{k}" in entries}
    artifacts[raw_name] = raw_local
    blobs = {k: entries[f"{tree_path}/{k}"] for k in artifacts}
    identity = f"archive-{blobs[raw_name]}"
    destination = parent / identity
    if (destination / "session-state.json").is_file():
        existing = _document(destination / "session-state.json")
        if existing.get("archive", {}).get("files") != blobs:
            raise ValueError(f"Archive raw log was already imported with different metadata: {run_id}")
        return existing, False

    with tempfile.TemporaryDirectory(prefix=".ground-import-", dir=parent.parent) as scratch:
        staged = Path(scratch) / identity
        staged.mkdir(mode=0o700)
        for source, name in artifacts.items():
            (staged / name).write_bytes(_git(repo, "cat-file", "blob", blobs[source]))
        config = _document(staged / "run_config.json")
        manifest = _document(staged / "manifest.json")
        profile, reason, started, finished, idle = _profile(staged / raw_local)
        plan = {"steps": profile["steps"]}
        if "wheel_cap_rpm" in profile:
            plan["wheel_cap_rpm"] = profile["wheel_cap_rpm"]
        (staged / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
        series = tree_path.rsplit("/runs/", 1)[0]
        request = _archive_request(series, config, profile)
        outcome, reason = _outcome(reason, started, finished)
        if type(config.get("idle_verified")) is bool:
            idle = config["idle_verified"]
        result = dict(outcome=outcome, stop_reason=reason, idle_verified=idle,
                      idle_recorded=idle is not None, run_dir=str(destination), drive_tag=request["drive_tag"],
                      wheel_cap_rpm=profile.get("wheel_cap_rpm", config.get("wheel_cap_rpm")))
        inspection = inspect_run(staged, result, request)
        inspection["identity"]["profile_label"] = request["profile_label"]
        note = config.get("note") or ""
        limiter_mismatch = isinstance(note, str) and "high-speed limiter held" in note
        if isinstance(manifest.get("alignment"), dict) and manifest["alignment"]:
            alignment = {key: value for key, value in manifest["alignment"].items() if key != "source"}
            inspection["identity"]["alignment_hash"] = _key(alignment)
            if series == KNOWN_SERIES and run_id in ACCEL_100_RUNS and not limiter_mismatch:
                inspection["identity"]["archive_cohort"] = f"{series}/acceleration-sweep-100"
        if inspection["identity"].get("archive_cohort"):
            inspection["issues"].append(
                "Grouped within the documented 100 rpm archive cohort; host controller revision was unrecorded."
            )
        else:
            inspection["issues"].append("Host controller revision was unrecorded.")
        if idle is None:
            inspection["issues"].append("Archived profile terminal event does not verify central power-off.")
        if isinstance(note, str) and note:
            inspection["issues"].append(note)
        if limiter_mismatch:
            inspection["valid_for_repeats"] = False
        trace = inspect_trace(staged, result, request)
        paths = {name: str(destination / name) for name in (*artifacts.values(), "plan.json")}
        result["paths"] = paths
        # Run names record the mini PC's local Japanese date and time.
        stamp = datetime.strptime(run_id[:15], "%Y%m%d-%H%M%S").replace(tzinfo=timezone(timedelta(hours=9)))
        job = dict(id=identity, created=stamp.isoformat(), phase="done", archived=True, request=request,
                   message=reason, result=result, inspection=inspection, trace=trace,
                   archive=dict(run_id=run_id, commit=commit, tree_path=tree_path, files=blobs,
                                profile_label=request["profile_label"], converter_git=manifest.get("converter_git")))
        write_state(staged, job)
        try:
            staged.rename(destination)
        except OSError:
            existing = _document(destination / "session-state.json")
            if existing.get("archive", {}).get("files") == blobs:
                return existing, False
            raise
    return job, True


def import_runs(repo, ref, run_ids, store=STORE):
    """Read only explicit runs from one resolved commit, writing local GUI history."""
    commit = _git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    entries = _tree(repo, commit)
    selected = {}
    for run_id in dict.fromkeys(run_ids):
        suffix = f"/runs/{run_id}/run_config.json"
        matches = [path.rsplit("/", 1)[0] for path in entries if path.endswith(suffix)]
        if len(matches) != 1:
            raise ValueError(f"Run ID must identify one configured archive directory: {run_id}")
        selected[run_id] = matches[0]
    parent = Path(store) / "motion"
    parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    return [_import_one(repo, commit, entries, parent, run_id, path)
            for run_id, path in selected.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ref", help="Locally available Git commit or ref")
    parser.add_argument("run_ids", nargs="+", help="Explicit archived ground run IDs")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--store", type=Path, default=STORE)
    args = parser.parse_args()
    try:
        for job, created in import_runs(args.repo, args.ref, args.run_ids, args.store):
            print(job["archive"]["run_id"], job["id"], job["result"]["outcome"],
                  "imported" if created else "already imported")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
