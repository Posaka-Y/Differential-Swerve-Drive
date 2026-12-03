"""Adapt a single distance-based round trip to the supervised mini PC runner."""
import fcntl
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import uuid


MIN_RPM = 5.0
MAX_RPM = 200.0
MIN_DISTANCE_M = 0.30
MAX_DISTANCE_M = 5.50
RESULT_PREFIX = "SIMSYNC_DISTANCE_RESULT "
DRIVE_LOGS = ("roundtrip.jsonl", "straight-drive.jsonl",
              "roundtrip.jsonl.gz", "straight-drive.jsonl.gz")
LIDAR_LOGS = ("lidar.jsonl", "straight-lidar.jsonl",
              "lidar.jsonl.gz", "straight-lidar.jsonl.gz")


def _number(request, key, lower, upper):
    value = request.get(key)
    if type(value) not in (int, float) or not lower <= value <= upper or not math.isfinite(value):
        raise ValueError(f"{key} must be a finite number in [{lower:g}, {upper:g}]")
    return float(value)


def validate_distance(request):
    """Validate operator inputs and return the normalized motion fields."""
    for key, expected in (("motion", "translate"), ("direction", "forward"), ("mode", "distance")):
        if request.get(key) != expected:
            raise ValueError(f"distance session requires {key}={expected}")
    return {
        "motion": "translate",
        "direction": "forward",
        "mode": "distance",
        "rpm": _number(request, "rpm", MIN_RPM, MAX_RPM),
        "distance_m": _number(request, "distance_m", MIN_DISTANCE_M, MAX_DISTANCE_M),
    }


def validate_distance_installation(request):
    wall_m = _number(request, "wall_m", 0.3, 6.0)
    normal_deg = _number(request, "normal_deg", -180.0, 180.0)
    body = request.get("body")
    if not isinstance(body, str) or not body.strip() or len(body) > 120 or any(c in body for c in "\r\n\0"):
        raise ValueError("body must describe the hardware configuration in at most 120 characters")
    drive_tag = request.get("drive_tag")
    launcher_tag = request.get("launcher_drive_tag")
    launcher_digest = request.get("launcher_sha256")
    if not isinstance(drive_tag, str) or not re.fullmatch(r"[0-9a-fA-F]{8}", drive_tag):
        raise ValueError("drive_tag must be the eight-digit applied firmware tag")
    if not isinstance(launcher_tag, str) or launcher_tag.lower() != drive_tag.lower():
        raise ValueError("distance launcher drive tag does not match the selected firmware tag")
    if not isinstance(launcher_digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", launcher_digest):
        raise ValueError("launcher_sha256 must identify the reviewed mini PC distance launcher")
    return dict(wall_m=wall_m, normal_deg=normal_deg, body=body.strip(),
                drive_tag=drive_tag.lower(), launcher_drive_tag=launcher_tag.lower(),
                launcher_sha256=launcher_digest.lower())


def _plan(request):
    # Same no-profile heading hold and dwell as the supervised 20 rpm / 35 cm trial.
    plan = {"dwell_s": 3, "trials": [{
        "name": "simsync-distance",
        "wheel_rpm": request["rpm"],
        "leg_m": request["distance_m"],
        "hold": {"kp": 1.0, "ki": 0.5, "max_ratio": 0.2, "tau_s": 0.25},
    }]}
    if request["rpm"] >= 100:
        plan["trials"][0]["soft_start_stop"] = True
    return plan


def _result(outcome, reason, **details):
    return dict(outcome=outcome, stop_reason=reason, **details)


def _records(path):
    reader = gzip.open if path.suffix == ".gz" else open
    with reader(path, "rt") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                continue  # A final partial line cannot establish a terminal event.
            if isinstance(row, dict):
                yield row


def _classify(folder, exit_code, plan, drive_tag, idle):
    drive = next((folder / name for name in DRIVE_LOGS if (folder / name).is_file()), None)
    lidar = next((name for name in LIDAR_LOGS if (folder / name).is_file()), None)
    auto_plan = terminal = trial = None
    legs = set()
    done = False
    if drive:
        for row in _records(drive):
            event = row.get("event")
            if event == "auto_plan":
                auto_plan = row
            elif event == "auto_trial_start":
                trial = row
            elif event == "auto_leg_end" and row.get("leg") in ("out", "back"):
                legs.add(row["leg"])
            elif event == "auto_done" and row.get("trials") == 1:
                done = True
            elif event == "straight_end":
                terminal = row
    artifacts = [name for name in ("session.json", "restart-leave.log", "dry/dry.jsonl", "lidar.out")
                 if (folder / name).is_file()]
    artifacts += [name for name in (drive.name if drive else None, lidar) if name]
    details = dict(remote_run_dir=str(folder), artifacts=artifacts, exit_code=exit_code, idle_verified=idle)
    if auto_plan and (str(auto_plan.get("drive_tag")).lower() != drive_tag
                      or auto_plan.get("plan") != plan or auto_plan.get("outbound_only")
                      or auto_plan.get("alignment_only")):
        return _result("failed", "Runner logged a different drive tag or round-trip plan", **details)
    reason = terminal.get("reason") if terminal else None
    if not drive and exit_code == 5:
        return _result("failed", "開始位置で右壁を確認できませんでした。", **details)
    if not isinstance(reason, str) or not reason.strip():
        return _result("unknown", "Runner ended without a recorded straight_end reason", **details)
    if reason != "automatic plan completed":
        return _result("stopped", reason, **details)
    if exit_code:
        return _result("failed", f"Plan ended but the launcher exited with status {exit_code}", **details)
    if not (auto_plan and done and legs == {"out", "back"} and trial):
        return _result("unknown", "Runner completion is missing round-trip evidence", **details)
    actual = trial.get("leg_m")
    planned = plan["trials"][0]["leg_m"]
    if type(actual) not in (float, int) or not math.isfinite(actual) or actual <= 0:
        return _result("unknown", "Runner did not record a valid executed distance", **details)
    details["executed_distance_m"] = actual
    if actual + 0.00005 < planned:
        return _result("stopped", f"LiDAR clearance shortened the round trip to {actual:g} m", **details)
    if not idle:
        return _result("unknown", "Round trip ended without a central idle / motor_en=0 readback", **details)
    return _result("completed", reason, **details)


def _execute(repo, name, request, readback, idle_line):
    """Run on the mini PC, including when the UI is local to the mini PC."""
    os.umask(0o077)
    if not re.fullmatch(r"distance-[0-9a-f]{12}", name):
        raise ValueError("Invalid distance session name")
    repo = Path(repo).resolve(strict=True)
    base = repo / ".local/simsync"
    base.mkdir(parents=True, exist_ok=True)
    with (base / "hardware.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return _result("failed", "Another SimSync hardware session is active")
        launcher = base / "run.sh"
        if not launcher.is_file() or not os.access(launcher, os.X_OK):
            return _result("failed", "The mini PC distance launcher is missing or is not executable")
        if hashlib.sha256(launcher.read_bytes()).hexdigest() != request["launcher_sha256"]:
            return _result("failed", "The mini PC distance launcher differs from the reviewed launcher")

        plan = _plan(request)
        plans = base / "plans"
        plans.mkdir(exist_ok=True)
        plan_path = plans / (name + ".json")
        plan_text = json.dumps(plan, indent=2) + "\n"
        with plan_path.open("x") as file:
            file.write(plan_text)
        print("Starting the supervised distance runner. Start with Options. Stop with Circle or E-stop.", flush=True)
        command = [str(launcher), name, str(plan_path.relative_to(repo)),
                   str(request["wall_m"]), str(request["normal_deg"])]
        # The launcher inherits the lock so an interrupted client cannot release it early.
        exit_code = subprocess.run(command, cwd=repo, stdin=subprocess.DEVNULL,
                                   pass_fds=(lock.fileno(),)).returncode
        idle = False
        try:
            observed = subprocess.run([str(repo / ".venv/bin/python"), "-c", readback], cwd=repo,
                                      stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                      timeout=12)
            idle = observed.returncode == 0 and idle_line in observed.stdout.splitlines()
            print(observed.stdout or observed.stderr, end="", flush=True)
        except (OSError, subprocess.TimeoutExpired) as error:
            print(f"Central stop readback: {error}", flush=True)
        matches = [folder for folder in base.glob("*_" + name) if folder.is_dir()]
        if len(matches) != 1:
            return _result("unknown", f"Launcher exited with status {exit_code} without a unique run folder",
                           exit_code=exit_code, remote_plan=str(plan_path), idle_verified=idle)
        folder, = matches
        (folder / "session.json").write_text(json.dumps(dict(
            launcher_exit=exit_code, launcher_sha256=request["launcher_sha256"],
            drive_tag=request["drive_tag"], body=request["body"], idle_verified=idle,
            wall_m=request["wall_m"], normal_deg=request["normal_deg"],
            plan_sha256=hashlib.sha256(plan_text.encode()).hexdigest(),
        ), indent=2) + "\n")
        return _classify(folder, exit_code, plan, request["drive_tag"], idle)


def _evaluate(run_dir, paths):
    drive = next((paths[name] for name in DRIVE_LOGS if name in paths), None)
    if not drive:
        return {}
    evaluator = Path(__file__).resolve().parents[2] / "tools/linux/trajectory_evaluate.py"
    report_path = run_dir / "evaluation.json"
    cmd = [sys.executable, str(evaluator), drive, "--output", str(report_path)]
    lidar = next((paths[name] for name in LIDAR_LOGS if name in paths), None)
    if lidar:
        cmd.extend(("--lidar", lidar))
    finished = subprocess.run(cmd, capture_output=True, text=True)
    if finished.returncode:
        raise ValueError(finished.stderr.strip() or "Straight session evaluation failed")
    paths[report_path.name] = str(report_path)
    report = json.loads(report_path.read_text())
    if not report["trials"]:
        return {}
    back = report["trials"][0]["legs"].get("back", {})
    point = back.get("sources", {}).get("f405", {}).get("settled_endpoint", {})
    metrics = {key: point[field] for key, field in (
        ("final_x_mm", "along_mm"), ("final_y_mm", "lateral_mm"),
        ("final_yaw_deg", "heading_deg"),
    ) if point.get(field) is not None}
    if metrics:
        metrics["coordinate_frame"] = "start_body"
        metrics["source"] = "F405 settled return"
    return metrics


def run_distance(request, log):
    """Dispatch one site-configured distance run and collect its allowlisted artifacts."""
    from ground_session import IDLE_LINE, READBACK, collect_files, command

    motion = validate_distance(request)
    installation = validate_distance_installation(request)
    host, repo, run_dir = request["host"], request["repo"], Path(request["run_dir"])
    name = "distance-" + uuid.uuid4().hex[:12]
    parameters = json.dumps({**motion, **installation}, allow_nan=False)
    cmd = command(host, 'exec python3 -u - "$@"', repo, name, parameters, READBACK, IDLE_LINE)
    result = None
    run_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    plan_path = run_dir / "plan.json"
    with plan_path.open("x") as file:
        json.dump(_plan(motion), file, indent=2)
        file.write("\n")
    runner_log = run_dir / "runner.log"
    with Path(__file__).open() as source, runner_log.open("x") as trace:
        with subprocess.Popen(cmd, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace") as proc:
            for line in proc.stdout:
                trace.write(line)
                trace.flush()
                if line.startswith(RESULT_PREFIX):
                    try:
                        result = json.loads(line[len(RESULT_PREFIX):])
                    except ValueError:
                        continue
                else:
                    log(line.rstrip())
            exit_code = proc.wait()
    if exit_code or not isinstance(result, dict):
        result = _result("unknown", f"Mini PC transport exited with status {exit_code} without a verified result")
    result["run_dir"] = str(run_dir)
    paths = result["paths"] = {path.name: str(path) for path in (plan_path, runner_log)}
    allowed = (*DRIVE_LOGS, *LIDAR_LOGS, "session.json", "restart-leave.log", "dry/dry.jsonl", "lidar.out")
    artifacts = [name for name in result.pop("artifacts", []) if name in allowed]
    if artifacts:
        try:
            collect_files(host, repo, result["remote_run_dir"], run_dir, files=artifacts)
        except (OSError, tarfile.TarError) as error:
            log(f"Distance artifact collection failed: {error}")
            result["collection_error"] = str(error)
        paths.update({name: str(run_dir / name) for name in artifacts if (run_dir / name).is_file()})
    result["metrics"] = {}
    try:
        result["metrics"] = _evaluate(run_dir, paths)
    except (OSError, ValueError) as error:
        log(f"Distance evaluation failed: {error}")
        result["evaluation_error"] = str(error)
    return result


if __name__ == "__main__":
    try:
        repo_arg, name_arg, parameters_arg, readback_arg, idle_arg = sys.argv[1:]
        parameters = json.loads(parameters_arg)
        validate_distance(parameters)
        validate_distance_installation(parameters)
        result = _execute(repo_arg, name_arg, parameters, readback_arg, idle_arg)
    except (OSError, ValueError) as error:
        result = _result("failed", str(error))
    print(RESULT_PREFIX + json.dumps(result, allow_nan=False), flush=True)
