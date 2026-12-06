"""Fill the remaining overnight window with reproducible, disjoint Lab domain batches."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

from lateral_sweep import run_randomized
from night_resources import measure, save

FIRST_SEED = 2026120400
DOMAINS = 256
WIDTH = 128


def shard(directory, api, metrics, update, rank, workers, deadline, width):
    seeds = range(FIRST_SEED+rank, FIRST_SEED+DOMAINS, workers)
    run_randomized(directory, api, metrics, update, seeds=seeds, width=width, deadline=deadline)


def combine(parts):
    out = dict(planned_runs=0, completed_runs=0, skipped_runs=0, improved=0, worsened=0, equal=0)
    for key in out:
        out[key] = sum(p[key] for p in parts)
    out["by_gain"] = {}
    for p in parts:
        for key, candidate in p["by_gain"].items():
            group = out["by_gain"].setdefault(key, dict(pairs=0, worsened=0, mean_change_mm=0.,
                                                       max_change_mm=candidate["max_change_mm"]))
            n = candidate["pairs"]
            group["pairs"] += n
            group["worsened"] += candidate["worsened"]
            group["mean_change_mm"] += (candidate["mean_change_mm"]-group["mean_change_mm"])*n/group["pairs"]
            group["max_change_mm"] = max(group["max_change_mm"], candidate["max_change_mm"])
        for key, choose in (("minimum_change", min), ("maximum_change", max)):
            if key in p:
                out[key] = choose(p[key], out.get(key, p[key]), key=lambda r:r["delta_mm"])
    out["time_limited"] = any(p.get("time_limited") for p in parts)
    return out


def run_capacity(directory, api, metrics, update, deadline):
    directory.mkdir(exist_ok=True)
    config = directory / "capacity.json"
    if not config.exists():
        host = measure(directory)
        workers = 2 if host["available_ram_gib"] >= 12 and (host["free_vram_mib"] or 0) >= 5000 else 1
        width = WIDTH if host["available_ram_gib"] >= 8 and (host["free_vram_mib"] or 0) >= 3000 else 32
        save(config, dict(workers=workers, width=width, host=host, started_at=time.time(), stop_at=deadline))
    plan = json.loads(config.read_text())
    workers, width = plan["workers"], plan["width"]
    secondary = directory/"worker-1.json"
    primary = {}
    fallback_reason = None

    def publish():
        parts = [primary] if primary else []
        if workers == 2 and secondary.exists():
            parts.append(json.loads(secondary.read_text()))
        stats = combine(parts)
        stats.update(planned_runs=DOMAINS*width*4, workers=workers, lanes_per_worker=width)
        elapsed = time.time()-plan.get("started_at", config.stat().st_mtime)
        if elapsed > 0:
            stats["runs_per_hour"] = round(stats["completed_runs"]*3600/elapsed)
        if fallback_reason:
            stats["worker_warning"] = fallback_reason
        update(stats)
    def local_progress(stats):
        primary.update(stats)
        publish()
    proc = None
    try:
        if workers == 2 and time.time() < deadline:
            cmd = [sys.executable, __file__, str(directory), str(deadline), str(width)]
            with (directory/"worker-1.log").open("ab") as log:
                proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
        shard(directory, api, metrics, local_progress, 0, workers, deadline, width)
        if proc is not None:
            while proc.poll() is None:
                if time.time() > deadline + 90:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    break
                publish()
                time.sleep(2)
            if proc.returncode:
                fallback_reason = f"secondary exit {proc.returncode}; recovered saved measurements"
                # Replay committed batches and finish remaining work on the surviving process.
                shard(directory, api, metrics, lambda s:save(secondary,s), 1, workers, deadline, width)
        publish()
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            proc.wait()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("deadline", type=float)
    p.add_argument("width", type=int)
    args = p.parse_args()
    from lateral_nights import load_api, metrics
    from isaaclab.app import AppLauncher
    api = load_api()
    app = AppLauncher(headless=True, device="cuda:0", visualizer="none").app
    try:
        shard(args.directory, api, metrics, lambda s:save(args.directory/"worker-1.json",s),
              1, 2, args.deadline, args.width)
    except BaseException:
        import traceback
        traceback.print_exc()
        app.close(exit_code=1)
        raise
    app.close()


if __name__ == "__main__":
    main()
