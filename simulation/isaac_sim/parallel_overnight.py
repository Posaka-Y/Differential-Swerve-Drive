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
from night_plan import STORE, freeze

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


def run_ground_launch(directory):
    path = directory / "ground-launch"
    path.mkdir(parents=True, exist_ok=True)
    result = path / "result.json"
    if not result.exists() or json.loads(result.read_text())["status"] != "completed":
        subprocess.run([sys.executable, str(HERE / "ground_launch_night.py"), str(path)],
                       cwd=HERE.parents[1], env=dict(os.environ, OPENBLAS_NUM_THREADS="1"), check=True)


def run_planned_stage(stage, directory, deadline=None, observation=None):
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
            command += ["--lab", "--sweep", "--observation", str(observation)]
        subprocess.run(command, cwd=root, env=env, check=True)
        if json.loads(summary.read_text())["status"] != "completed":
            raise RuntimeError("Lateral trial did not finish")


def run_straight_course_night(directory, manifest, manifest_path, env):
    """Run the scheduled 3 m baseline, continuous Optuna PDCA loop, and any follow-up tasks until deadline."""
    lab_python = env["DSD_LAB_PYTHON"]
    deadline = datetime.fromisoformat(manifest["deadline"])
    root = HERE.parents[1]
    subprocess.run(
        [lab_python, str(HERE / "straight_course_night.py"), str(directory),
         "--rpm", str(manifest["rpm"]), "--run-manifest", str(manifest_path)],
        env=env, cwd=root, check=True,
    )
    if manifest.get("search_engine") == "optuna" and time.time() < deadline.timestamp():
        subprocess.run(
            [lab_python, str(HERE / "course_pdca.py"), str(directory), "--deadline", manifest["deadline"]],
            env=env, cwd=root, check=True,
        )
    for task_id in manifest.get("follow_up_tasks", ()):
        if deadline.timestamp() - time.time() < 300:
            break
        if task_id == "high_rpm_f405":
            follow_dir = directory / "follow-up" / task_id
            follow_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [lab_python, str(HERE / "lab_overnight.py"), "--output", str(follow_dir),
                 "--until", manifest["deadline"], "--device", "cuda:0", "--visualizer", "none"],
                env=env, cwd=root, check=True,
            )
        elif task_id == "curve_tracking":
            follow_dir = directory / "follow-up" / task_id
            follow_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [lab_python, str(HERE / "lab_curve_night.py"), "--output", str(follow_dir),
                 "--until", manifest["deadline"], "--device", "cuda:0"],
                env=env, cwd=root, check=True,
            )


def main():
    now = datetime.now(TOKYO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--until", type=datetime.fromisoformat, default=now.replace(hour=6, minute=0, second=0, microsecond=0))
    parser.add_argument("--workers", type=int)
    parser.add_argument("--cpu-threads", type=int)
    parser.add_argument("--max-workers", type=int, default=os.getenv("MAX_WORKERS"))
    parser.add_argument("--groups", type=int, help="optional group cap per worker")
    parser.add_argument("--backend", choices=("lab", "sim"), default="lab")
    parser.add_argument("--night-plan", type=Path, default=STORE / "night-plan.json")
    parser.add_argument("--legacy-stage", choices=("departure", "observe", "feedback"))
    parser.add_argument("--observation", type=Path, help="observation summary for the legacy feedback run")
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    if args.until.tzinfo is None:
        parser.error("Supply a timezone-aware deadline")
    lab = args.backend == "lab"
    prefix = "straight-f405-lab" if lab else "straight-f405"
    args.output = (args.output or HERE.parents[1] / "tmp" / f"{prefix}-{args.until:%Y%m%d}-night").resolve()
    stage = args.legacy_stage
    if stage and lab:
        parser.error("--legacy-stage applies only to --backend sim")
    if stage == "feedback" and args.observation is None:
        parser.error("--legacy-stage feedback requires --observation")
    manifest_path = args.output / "run-manifest.json"
    if args.review:
        from night_report import nightly
        reviewer = sys.executable
        if lab and manifest_path.exists():
            manifest = json.loads(manifest_path.read_text())
            if not manifest["enabled"]:
                return
            args.until = datetime.fromisoformat(manifest["deadline"])
            if manifest["task_id"] == "field_alignment" or manifest.get("search_engine") == "robust":
                from field_review import review
                review(args.output, cutoff=now >= args.until)
                return
            if manifest["task_id"] == "straight_course" and manifest.get("search_engine") == "optuna":
                reviewer = os.environ["DSD_LAB_PYTHON"]
        source = args.output / "summary.json"
        if source.exists() or (args.output / ("lab.json" if lab else "parallel.json")).exists():
            try:
                subprocess.run([reviewer, str(HERE / "overnight_review.py"), str(args.output),
                                "--deadline", args.until.isoformat()], check=True)
            finally:
                if now >= args.until or (source.exists() and json.loads(source.read_text())["status"] != "running"):
                    nightly(args.output, cutoff=now >= args.until)
        elif now >= args.until:
            nightly(args.output, cutoff=True)
        return
    if any(value is not None and value < 1 for value in (args.groups, args.cpu_threads)):
        parser.error("Thread and group limits must be positive")
    if not lab and (not args.workers or args.workers < 1):
        parser.error("Supply a positive worker count")
    if not lab and args.max_workers is not None and args.max_workers < args.workers:
        parser.error("Maximum workers must cover the initial workers")
    if args.until <= now:
        return
    if stage == "feedback":
        try:
            run_ground_launch(args.output)
        except subprocess.CalledProcessError as error:
            save(args.output / "ground-launch/result.json", dict(status="failed", exit_code=error.returncode))
            print("Ground launch replay failed; continuing the feedback campaign", file=sys.stderr)
    if stage:
        run_planned_stage(stage, args.output, args.until, args.observation.resolve() if args.observation else None)
        if stage != "departure":
            return
    if lab:
        if args.groups is not None:
            parser.error("--groups applies only to the CPU worker campaign")
        from course_pdca import prepare_night

        def build(plan, store, directory, seed):
            if plan["search_engine"] == "robust":
                from night_review_api import DIAGNOSTIC_MODEL, REVIEW_MODEL
                return {"seed": seed, "model_ver": "control_screen_v1", "fw_ver": "cbc11e52",
                        "gyro_hz": plan.get("gyro_hz", 50),
                        "review_model": REVIEW_MODEL, "diagnostic_model": DIAGNOSTIC_MODEL}
            if plan["task_id"] == "field_alignment":
                from night_review_api import DIAGNOSTIC_MODEL, REVIEW_MODEL
                return {"seed": seed, "review_model": REVIEW_MODEL, "diagnostic_model": DIAGNOSTIC_MODEL}
            if plan["task_id"] == "straight_course":
                return prepare_night(plan, store, directory, seed)
            return {"model_ver": "nominal"}

        try:
            manifest = freeze(args.output, args.night_plan.resolve(), now, args.until, build)
        except (ValueError, OSError) as error:
            parser.error(f"Night plan: {error}")
        if not manifest["enabled"] or datetime.fromisoformat(manifest["deadline"]) <= now:
            return
        env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y")
        if manifest["task_id"] == "straight_course":
            run_straight_course_night(args.output, manifest, manifest_path, env)
            return
        if manifest["task_id"] == "field_alignment" or manifest["search_engine"] == "robust":
            # Review credentials stay in the existing separate review service.
            env.pop("OPENAI_API_KEY", None)
            program = "control_screen.py" if manifest["search_engine"] == "robust" else "field_night.py"
            command = [os.environ["DSD_LAB_PYTHON"], str(HERE / program),
                       "--output", str(args.output)]
        elif manifest["task_id"] == "curve_tracking":
            command = [os.environ["DSD_LAB_PYTHON"], str(HERE / "lab_curve_night.py"),
                       "--output", str(args.output), "--until", manifest["deadline"],
                       "--device", "cuda:0"]
            if manifest["search_engine"] == "fixed":
                command.append("--validation")
        else:
            command = [os.environ["DSD_LAB_PYTHON"], str(HERE / "lab_overnight.py"),
                       "--output", str(args.output), "--until", manifest["deadline"],
                       "--device", "cuda:0", "--visualizer", "none"]
        os.execve(command[0], command, env)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Day run measured 127 MiB per worker-hour; allow double plus 5 GiB free for the host.
    hours = (args.until - now).total_seconds() / 3600
    required = (5 * 1024 + 254 * args.workers * hours) * 1024**2
    if shutil.disk_usage(args.output.parent).free < required:
        raise SystemExit("Insufficient free space for this campaign")
    run(args.output, args.until, args.workers, now.date().toordinal() * 100000000, args.groups, args.cpu_threads, args.max_workers)


if __name__ == "__main__":
    main()
