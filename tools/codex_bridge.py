#!/usr/bin/env python3
"""File-queue bridge between sandboxed sessions and host-side Codex CLI.

Host side (run once in a host terminal):
    python3 tools/codex_bridge.py worker --concurrency 4

Client side (from Antigravity / Neon or any script):
    python3 tools/codex_bridge.py submit --spec .ai/spec-foo.md --wait
    python3 tools/codex_bridge.py submit --resume <session_id> --prompt "..." --wait
    python3 tools/codex_bridge.py status
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time
import uuid

DEFAULT_BRIDGE_DIR = Path(".ai/bridge")
ALLOWED_SANDBOXES = ("read-only", "workspace-write")
ALLOWED_MODES = ("exec", "resume")
SESSION_ID_RE = re.compile(r"(?im)^session id:\s*([0-9a-zA-Z_-]+)\s*$")
JOB_ID_RE = re.compile(r"^[0-9a-zA-Z][0-9a-zA-Z._-]{0,79}$")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_dirs(bridge_dir: Path) -> dict[str, Path]:
    dirs = {
        "root": bridge_dir,
        "queue": bridge_dir / "queue",
        "running": bridge_dir / "running",
        "done": bridge_dir / "done",
        "logs": bridge_dir / "logs",
    }
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)
    return dirs


def atomic_write_json(path: Path, payload: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def default_prompt_for_spec(spec: str) -> str:
    return (
        f"`{spec}` に従って実装してください。\n\n"
        "ルール:\n"
        "- 「スコープ外」に記載された領域や、仕様にないリファクタリングは行わないこと。\n"
        "- 仕様に矛盾や重大な不明点を見つけた場合は、推測で進めず作業を止めて報告すること。\n"
        "- 実装後、「完了条件」に記載されたコマンドをすべて実行し、結果を報告すること。\n"
    )


def validate_job(job: dict) -> dict:
    if not isinstance(job, dict):
        raise ValueError("job must be a JSON object")
    job_id = job.get("job_id")
    if not isinstance(job_id, str) or not JOB_ID_RE.match(job_id):
        raise ValueError(f"invalid job_id: {job_id!r}")
    mode = job.get("mode", "exec")
    if mode not in ALLOWED_MODES:
        raise ValueError(f"invalid mode: {mode!r}")
    sandbox = job.get("sandbox", "workspace-write")
    if sandbox not in ALLOWED_SANDBOXES:
        raise ValueError(f"invalid sandbox: {sandbox!r}")
    spec = job.get("spec")
    prompt = job.get("prompt")
    session_id = job.get("session_id")
    if mode == "exec":
        if not prompt:
            if not isinstance(spec, str) or not spec.strip():
                raise ValueError("exec job requires spec or prompt")
            prompt = default_prompt_for_spec(spec.strip())
    elif mode == "resume":
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("resume job requires session_id")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("resume job requires prompt")
    model = job.get("model")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise ValueError("model must be a non-empty string or null")
    return {
        "job_id": job_id,
        "mode": mode,
        "spec": spec,
        "prompt": prompt,
        "sandbox": sandbox,
        "session_id": session_id.strip() if isinstance(session_id, str) else None,
        "model": model.strip() if isinstance(model, str) else None,
        "created_utc": job.get("created_utc") or utc_now_iso(),
    }


def extract_session_id(log_text: str) -> str | None:
    match = SESSION_ID_RE.search(log_text)
    return match.group(1) if match else None


def build_codex_command(job: dict, last_message_path: Path, codex_bin: str = "codex") -> list[str]:
    if job["mode"] == "exec":
        cmd = [codex_bin, "exec", "-s", job["sandbox"], "-o", str(last_message_path)]
        if job.get("model"):
            cmd.extend(["-m", job["model"]])
        cmd.append(job["prompt"])
        return cmd
    cmd = [codex_bin, "exec", "resume", job["session_id"], "-o", str(last_message_path)]
    if job.get("model"):
        cmd.extend(["-m", job["model"]])
    cmd.append(job["prompt"])
    return cmd


def execute_job(
    job_path: Path,
    dirs: dict[str, Path],
    workdir: Path,
    codex_bin: str = "codex",
) -> dict:
    raw = json.loads(job_path.read_text(encoding="utf-8"))
    job = validate_job(raw)
    job_id = job["job_id"]
    log_path = dirs["logs"] / f"{job_id}.log"
    last_path = dirs["logs"] / f"{job_id}.last.md"
    running_path = dirs["running"] / f"{job_id}.json"
    done_path = dirs["done"] / f"{job_id}.json"

    started_utc = utc_now_iso()
    started_mono = time.monotonic()
    cmd = build_codex_command(job, last_path, codex_bin=codex_bin)

    running_record = {
        **job,
        "status": "running",
        "started_utc": started_utc,
        "worker_pid": os.getpid(),
        "log_path": str(log_path),
        "last_message_path": str(last_path),
    }
    atomic_write_json(running_path, running_record)

    exit_code = -1
    error_message = None
    try:
        with log_path.open("w", encoding="utf-8") as log_file:
            proc = subprocess.run(
                cmd,
                cwd=str(workdir),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            exit_code = proc.returncode
    except Exception as exc:
        error_message = f"{type(exc).__name__}: {exc}"
        log_path.write_text(error_message + "\n", encoding="utf-8")

    duration_s = round(time.monotonic() - started_mono, 2)
    log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    detected_session = extract_session_id(log_text) or job.get("session_id")
    last_message = last_path.read_text(encoding="utf-8", errors="replace") if last_path.is_file() else ""

    result = {
        **job,
        "status": "ok" if exit_code == 0 and error_message is None else "error",
        "exit_code": exit_code,
        "error": error_message,
        "session_id": detected_session,
        "started_utc": started_utc,
        "finished_utc": utc_now_iso(),
        "duration_s": duration_s,
        "log_path": str(log_path),
        "last_message_path": str(last_path),
        "last_message_preview": last_message[:1200],
    }
    atomic_write_json(done_path, result)
    if running_path.exists():
        running_path.unlink()
    if job_path.exists():
        job_path.unlink()
    return result


def claim_next_jobs(dirs: dict[str, Path], limit: int) -> list[Path]:
    claimed: list[Path] = []
    for candidate in sorted(dirs["queue"].glob("*.json")):
        if len(claimed) >= limit:
            break
        if candidate.name.startswith("."):
            continue
        target = dirs["running"] / f".claimed-{candidate.name}"
        try:
            os.replace(candidate, target)
            claimed.append(target)
        except FileNotFoundError:
            continue
    return claimed


def run_worker(
    bridge_dir: Path,
    workdir: Path,
    concurrency: int = 4,
    poll_interval: float = 0.5,
    codex_bin: str = "codex",
    once: bool = False,
) -> int:
    dirs = ensure_dirs(bridge_dir)
    heartbeat_path = dirs["root"] / "worker-heartbeat.json"
    stop_event = threading.Event()

    def handle_signal(signum, _frame):
        print(f"[codex-bridge] received signal {signum}, draining...", flush=True)
        stop_event.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)

    stale = [p.name for p in dirs["running"].glob("*.json")]
    if stale:
        print(f"[codex-bridge] warning: stale running records found: {stale}", flush=True)

    print(
        f"[codex-bridge] worker started pid={os.getpid()} concurrency={concurrency} "
        f"dir={bridge_dir} workdir={workdir}",
        flush=True,
    )
    active: dict = {}
    last_heartbeat = 0.0

    def write_heartbeat(status: str = "alive") -> None:
        atomic_write_json(
            heartbeat_path,
            {
                "status": status,
                "pid": os.getpid(),
                "concurrency": concurrency,
                "active_jobs": len(active),
                "updated_utc": utc_now_iso(),
                "updated_epoch": time.time(),
            },
        )

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        write_heartbeat("alive")
        while not stop_event.is_set():
            finished = [fut for fut in list(active) if fut.done()]
            for fut in finished:
                job_file = active.pop(fut)
                try:
                    res = fut.result()
                    print(
                        f"[codex-bridge] done job={res['job_id']} status={res['status']} "
                        f"exit={res['exit_code']} session={res['session_id']} "
                        f"duration={res['duration_s']}s",
                        flush=True,
                    )
                except Exception as exc:
                    print(f"[codex-bridge] worker error on {job_file.name}: {exc}", flush=True)

            slots = max(0, concurrency - len(active))
            if slots > 0:
                for claimed in claim_next_jobs(dirs, slots):
                    print(f"[codex-bridge] dispatch {claimed.name}", flush=True)
                    fut = pool.submit(execute_job, claimed, dirs, workdir, codex_bin)
                    active[fut] = claimed

            now = time.time()
            if now - last_heartbeat >= 2.0:
                write_heartbeat("alive")
                last_heartbeat = now

            if once and not active and not list(dirs["queue"].glob("*.json")):
                break
            time.sleep(poll_interval)

        for fut in list(active):
            fut.result()
        write_heartbeat("stopped")
    print("[codex-bridge] worker stopped", flush=True)
    return 0


def worker_alive_info(bridge_dir: Path, max_age_s: float = 10.0) -> dict:
    hb = bridge_dir / "worker-heartbeat.json"
    if not hb.is_file():
        return {"alive": False, "reason": "no_heartbeat"}
    try:
        data = json.loads(hb.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"alive": False, "reason": f"invalid_heartbeat: {exc}"}
    age = time.time() - float(data.get("updated_epoch", 0))
    alive = data.get("status") == "alive" and age <= max_age_s
    return {"alive": alive, "age_s": round(age, 1), **data}


def cmd_submit(args: argparse.Namespace) -> int:
    dirs = ensure_dirs(args.bridge_dir)
    job_id = args.id
    if not job_id:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        slug = Path(args.spec).stem if args.spec else ("resume" if args.resume else "task")
        slug = re.sub(r"[^0-9a-zA-Z_-]+", "-", slug).strip("-")[:32] or "task"
        job_id = f"{stamp}-{slug}-{uuid.uuid4().hex[:4]}"

    prompt = args.prompt
    if args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8")

    job = validate_job(
        {
            "job_id": job_id,
            "mode": "resume" if args.resume else "exec",
            "spec": args.spec,
            "prompt": prompt,
            "sandbox": args.sandbox,
            "session_id": args.resume,
            "model": args.model,
            "created_utc": utc_now_iso(),
        }
    )
    atomic_write_json(dirs["queue"] / f"{job_id}.json", job)
    hb = worker_alive_info(args.bridge_dir)
    print(
        json.dumps(
            {
                "queued": job_id,
                "mode": job["mode"],
                "worker_alive": hb["alive"],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    if not args.wait:
        return 0
    return wait_for_jobs(args.bridge_dir, [job_id], timeout_s=args.timeout, poll_interval=args.poll)


def wait_for_jobs(
    bridge_dir: Path,
    job_ids: list[str],
    timeout_s: float | None = None,
    poll_interval: float = 1.0,
) -> int:
    dirs = ensure_dirs(bridge_dir)
    deadline = None if timeout_s is None else time.monotonic() + timeout_s
    pending = set(job_ids)
    results = {}
    while pending:
        for job_id in list(pending):
            done_path = dirs["done"] / f"{job_id}.json"
            if done_path.is_file():
                results[job_id] = json.loads(done_path.read_text(encoding="utf-8"))
                pending.remove(job_id)
        if not pending:
            break
        if deadline is not None and time.monotonic() >= deadline:
            print(
                json.dumps({"timeout": sorted(pending), "completed": results}, ensure_ascii=False, indent=2),
                flush=True,
            )
            return 124
        time.sleep(poll_interval)

    print(json.dumps(results, ensure_ascii=False, indent=2), flush=True)
    return 0 if all(r.get("status") == "ok" for r in results.values()) else 1


def cmd_status(args: argparse.Namespace) -> int:
    dirs = ensure_dirs(args.bridge_dir)
    summary = {
        "worker": worker_alive_info(args.bridge_dir),
        "queue": sorted(p.stem for p in dirs["queue"].glob("*.json")),
        "running": sorted(p.stem for p in dirs["running"].glob("*.json") if not p.name.startswith(".")),
        "done": sorted(p.stem for p in dirs["done"].glob("*.json"))[-10:],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="File-queue bridge for host-side Codex CLI.")
    parser.add_argument("--bridge-dir", type=Path, default=DEFAULT_BRIDGE_DIR)
    sub = parser.add_subparsers(dest="command", required=True)

    p_worker = sub.add_parser("worker", help="Run host-side Codex worker loop.")
    p_worker.add_argument("--workdir", type=Path, default=Path.cwd())
    p_worker.add_argument("--concurrency", type=int, default=4)
    p_worker.add_argument("--poll", type=float, default=0.5)
    p_worker.add_argument("--codex-bin", default="codex")
    p_worker.add_argument("--once", action="store_true", help="Drain current queue and exit.")

    p_submit = sub.add_parser("submit", help="Queue a Codex job (and optionally wait).")
    p_submit.add_argument("--id", help="Explicit job_id")
    p_submit.add_argument("--spec", help="Spec file path (for exec mode)")
    p_submit.add_argument("--prompt", help="Explicit prompt text")
    p_submit.add_argument("--prompt-file", help="File containing prompt text")
    p_submit.add_argument("--resume", help="Existing Codex session_id to resume")
    p_submit.add_argument("--sandbox", choices=ALLOWED_SANDBOXES, default="workspace-write")
    p_submit.add_argument("--model", help="Optional Codex model override")
    p_submit.add_argument("--wait", action="store_true", help="Block until job finishes")
    p_submit.add_argument("--timeout", type=float, default=None)
    p_submit.add_argument("--poll", type=float, default=1.0)

    p_wait = sub.add_parser("wait", help="Wait for one or more queued job IDs.")
    p_wait.add_argument("job_ids", nargs="+")
    p_wait.add_argument("--timeout", type=float, default=None)
    p_wait.add_argument("--poll", type=float, default=1.0)

    sub.add_parser("status", help="Show worker heartbeat and queue state.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.command == "worker":
        return run_worker(
            args.bridge_dir,
            workdir=args.workdir.resolve(),
            concurrency=args.concurrency,
            poll_interval=args.poll,
            codex_bin=args.codex_bin,
            once=args.once,
        )
    if args.command == "submit":
        return cmd_submit(args)
    if args.command == "wait":
        return wait_for_jobs(args.bridge_dir, args.job_ids, timeout_s=args.timeout, poll_interval=args.poll)
    if args.command == "status":
        return cmd_status(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
