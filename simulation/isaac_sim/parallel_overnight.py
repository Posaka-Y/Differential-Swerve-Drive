"""Run independent paired F405 campaigns and publish one pooled review snapshot."""
import argparse
from contextlib import ExitStack
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

from night_resources import capacity, measure, save

HERE = Path(__file__).resolve().parent
TOKYO = ZoneInfo("Asia/Tokyo")


def publish(directory, workers, status):
    pooled = {}
    groups = blocks = optuna_groups = optuna_runs = 0
    counts = {}
    for path in workers:
        snapshot = path / "summary.json"
        if not snapshot.exists():
            counts[path.name] = 0
            continue
        data = json.loads(snapshot.read_text())
        counts[path.name] = data["completed_runs"]
        groups += data["completed_groups"]
        blocks += data["full_blocks"]
        optuna_groups += data.get("optuna_paired_groups", 0)
        optuna_runs += data.get("optuna_extra_runs", 0)
        for row in data["by_direction_rpm"]:
            key = row["profile"], row["direction"], row["rpm"]
            if key not in pooled:
                pooled[key] = row.copy()
                continue
            result = pooled[key]
            n, m = result["runs"], row["runs"]
            for field in ("mean_peak_lateral_cm", "mean_peak_yaw_deg"):
                result[field] = (result[field] * n + row[field] * m) / (n + m)
            for field in ("worst_lateral_cm", "worst_yaw_deg", "peak_measured_rpm"):
                result[field] = max(result[field], row[field])
            result["min_distance_m"] = min(result["min_distance_m"], row["min_distance_m"])
            result["runs"] += m
    summary = dict(status=status, completed_groups=groups, completed_runs=sum(counts.values()),
                   full_blocks=blocks, runs_by_worker=counts, by_direction_rpm=list(pooled.values()))
    optuna_summary = directory / "rolling-optuna" / "summary.json"
    if optuna_summary.exists():
        summary["high_rpm_optuna"] = dict(json.loads(optuna_summary.read_text()),
                                         paired_groups=optuna_groups, extra_runs=optuna_runs)
    elif (previous := directory / "paired-optuna" / "summary.json").exists():
        summary["high_rpm_optuna"] = json.loads(previous.read_text())
    manifest = directory / "parallel.json"
    if manifest.exists():
        elapsed = max(time.time() - manifest.stat().st_mtime, 0.001)
        summary["elapsed_seconds"] = round(elapsed, 1)
        summary["runs_per_hour"] = round(summary["completed_runs"] * 3600 / elapsed)
        summary["database_mib"] = round(sum(db.stat().st_size for db in directory.glob("worker-*/runs.sqlite3")) / 1024**2, 1)
    temp = directory / "summary.tmp"
    temp.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    temp.replace(directory / "summary.json")


def run(directory, deadline, workers, seed, group_cap, cpu_threads, maximum=None):
    directory.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        lock = stack.enter_context((directory / "parallel.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = dict(workers=workers, cpu_threads=cpu_threads, seed=seed,
                      until=deadline.isoformat(), group_cap=group_cap)
        if maximum is not None and group_cap is None:
            config["max_workers"] = maximum
        manifest = directory / "parallel.json"
        if manifest.exists() and config != json.loads(manifest.read_text()):
            raise ValueError("Campaign configuration changed; choose a new directory")
        if not manifest.exists():
            tmp = directory / "parallel.tmp"
            tmp.write_text(json.dumps(config, indent=2))
            tmp.replace(manifest)
        adaptive = maximum is not None and group_cap is None
        slots = maximum if adaptive else workers
        paths = [directory / f"worker-{i+1:02}" for i in range(slots)]
        processes = {}
        finished = set()
        decision = directory / "resource-decision.json"
        try:
            while time.time() < deadline.timestamp():
                for i, process in list(processes.items()):
                    code = process.poll()
                    if code is None:
                        continue
                    if code:
                        raise RuntimeError(f"Worker {i+1} failed: {code}")
                    if json.loads((paths[i] / "summary.json").read_text())["status"] != "drained":
                        finished.add(i)
                    del processes[i]
                if len(finished) == slots:
                    break
                target = workers
                if adaptive:
                    stats = measure(directory)
                    limit = capacity(stats, len(processes), slots, cpu_threads or 1,
                                     (deadline.timestamp() - time.time()) / 3600)
                    request = json.loads(decision.read_text()) if decision.exists() else {}
                    target = min(limit, request.get("workers", workers))
                    save(directory / "resources.json", dict(stats, active=len(processes),
                         requested=request.get("workers", workers), target=target, maximum=slots,
                         capacity=limit, sampled_at=time.time()))
                for i, path in enumerate(paths):
                    drain = path / "drain"
                    if i >= target:
                        if i in processes:
                            drain.touch()
                        continue
                    if i in finished:
                        continue
                    path.mkdir(exist_ok=True)
                    drain.unlink(missing_ok=True)
                    if i in processes:
                        continue
                    command = [sys.executable, str(HERE / "overnight_straight_trials.py"),
                               "--output", str(path), "--until", deadline.isoformat(),
                               "--seed", str(seed + i * 1000000)]
                    if cpu_threads is not None:
                        command += ["--cpu-threads", str(cpu_threads)]
                    if group_cap is not None:
                        command += ["--groups", str(group_cap)]
                    else:
                        command += ["--rolling-optuna", str(directory / "rolling-optuna")]
                    with (path / "simulation.log").open("ab") as log:
                        processes[i] = subprocess.Popen(command, cwd=HERE.parents[1], stdout=log, stderr=subprocess.STDOUT)
                publish(directory, paths, "running")
                time.sleep(5)
            for i, process in processes.items():
                if process.wait():
                    raise RuntimeError(f"Worker {i+1} failed during shutdown")
            publish(directory, paths, "group_cap_reached" if group_cap and len(finished) == slots
                    and time.time() < deadline.timestamp() else "deadline_reached")
        except BaseException:
            for process in processes.values():
                if process.poll() is None:
                    process.terminate()
            for process in processes.values():
                process.wait()
            publish(directory, paths, "failed")
            raise


# Date is the local morning on which the overnight timer fires.
DECEMBER_PLAN = {"2026-12-02": "departure", "2026-12-03": "observe", "2026-12-04": "feedback"}


def run_ground_launch(directory):
    path = directory / "ground-launch"
    path.mkdir(parents=True, exist_ok=True)
    result = path / "result.json"
    if not result.exists() or json.loads(result.read_text())["status"] != "completed":
        subprocess.run([sys.executable, str(HERE / "ground_launch_night.py"), str(path)],
                       cwd=HERE.parents[1], env=dict(os.environ, OPENBLAS_NUM_THREADS="1"), check=True)


def run_planned_stage(stage, directory, deadline=None):
    root = HERE.parents[1]
    env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y")
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(root), env.get("PYTHONPATH"))))
    directory.mkdir(parents=True, exist_ok=True)
    if stage == "departure":
        path = directory / "matched-departure"
        if (path / "comparison.json").is_file():
            return
        for backend, interpreter in (("sim", sys.executable), ("lab", env["DSD_LAB_PYTHON"])):
            subprocess.run([interpreter, str(HERE / "matched_departure.py"), backend, str(path)],
                           env=env, cwd=root, check=True)
        if not (path / "comparison.json").is_file():
            raise RuntimeError("Departure comparison missing")
    else:
        summary = directory / "summary.json"
        if summary.exists() and json.loads(summary.read_text())["status"] == "completed":
            return
        command = [sys.executable, str(HERE / "lateral_nights.py"), stage, str(directory)]
        if stage == "feedback":
            env["OPENBLAS_NUM_THREADS"] = "1"
            command[0] = env["DSD_LAB_PYTHON"]
            if deadline is not None:
                command += ["--capacity-until", str(deadline.timestamp()-20*60)]
            command += ["--lab", "--sweep", "--observation", str(directory.parent / "straight-f405-20261203-night/summary.json")]
        subprocess.run(command, cwd=root, env=env, check=True)
        if json.loads(summary.read_text())["status"] != "completed":
            raise RuntimeError("Lateral trial did not finish")


def main():
    now = datetime.now(TOKYO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--until", type=datetime.fromisoformat, default=now.replace(hour=6, minute=0, second=0, microsecond=0))
    parser.add_argument("--workers", type=int)
    parser.add_argument("--cpu-threads", type=int)
    parser.add_argument("--max-workers", type=int, default=os.getenv("MAX_WORKERS"))
    parser.add_argument("--groups", type=int, help="optional group cap per worker")
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    lab = args.until.date().isoformat() == os.environ.get("DSD_LAB_NIGHT")
    prefix = "straight-f405-lab" if lab else "straight-f405"
    args.output = (args.output or HERE.parents[1] / "tmp" / f"{prefix}-{args.until:%Y%m%d}-night").resolve()
    stage = DECEMBER_PLAN.get(args.until.date().isoformat())
    if args.review:
        from night_report import nightly
        source = args.output / "summary.json"
        if source.exists() or (args.output / ("lab.json" if lab else "parallel.json")).exists():
            try:
                subprocess.run([sys.executable, str(HERE / "overnight_review.py"), str(args.output),
                                "--deadline", args.until.isoformat()], check=True)
            finally:
                if now >= args.until or (source.exists() and json.loads(source.read_text())["status"] != "running"):
                    nightly(args.output, cutoff=now >= args.until)
        elif now >= args.until:
            nightly(args.output, cutoff=True)
        return
    if any(value is not None and value < 1 for value in (args.groups, args.cpu_threads)):
        parser.error("Thread and group limits must be positive")
    if not args.workers or args.workers < 1 or args.until.tzinfo is None:
        parser.error("Supply a positive worker count and timezone-aware deadline")
    if args.max_workers is not None and args.max_workers < args.workers:
        parser.error("Maximum workers must cover the initial workers")
    if args.until <= now:
        return
    if args.until.date().isoformat() == "2026-12-04":
        try:
            run_ground_launch(args.output)
        except subprocess.CalledProcessError as error:
            save(args.output / "ground-launch/result.json", dict(status="failed", exit_code=error.returncode))
            print("Ground launch replay failed; continuing the feedback campaign", file=sys.stderr)
    if stage:
        run_planned_stage(stage, args.output, args.until)
        if stage != "departure":
            return
    if lab:
        command = [os.environ["DSD_LAB_PYTHON"], str(HERE / "lab_overnight.py"),
                   "--output", str(args.output), "--until", args.until.isoformat(),
                   "--device", "cuda:0", "--visualizer", "none"]
        if args.groups is not None:
            parser.error("--groups applies only to the CPU worker campaign")
        os.execve(command[0], command, dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Day run measured 127 MiB per worker-hour; allow double plus 5 GiB free for the host.
    hours = (args.until - now).total_seconds() / 3600
    required = (5 * 1024 + 254 * args.workers * hours) * 1024**2
    if shutil.disk_usage(args.output.parent).free < required:
        raise SystemExit("Insufficient free space for this campaign")
    run(args.output, args.until, args.workers, now.date().toordinal() * 100000000, args.groups, args.cpu_threads, args.max_workers)


if __name__ == "__main__":
    main()
