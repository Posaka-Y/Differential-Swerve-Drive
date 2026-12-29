"""Run a straightness trial and summarize its numeric progress via the OpenAI Responses API."""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from night_review_api import DIAGNOSTIC_MODEL

TRIAL_SCRIPT = Path(__file__).with_name("straight_f405_drive_trials.py")
METRICS = ("peak_yaw_deg", "peak_left_m", "peak_estimate_error_deg",
           "peak_start_wheel_spread_rpm", "peak_target_rpm", "peak_measured_rpm")


def snapshot(run_dir, returncode, idle_seconds, stalled):
    try:
        report = json.loads((run_dir / "trials/summary.json").read_text())
    except FileNotFoundError:
        report = {}
    status = ("failed" if returncode not in (None, 0)
              else report.get("status", "starting"))
    rows = {}
    for group in ("training", "check"):
        rows[group] = {}
        for name, data in report.get(group, {}).items():
            if data:
                rows[group][name] = {
                    "cases": len(data),
                    "cases_by_rpm": {rpm: sum(r["rpm"] == rpm for r in data)
                                     for rpm in sorted({r["rpm"] for r in data})},
                    "maxima": {key: round(max(values), 4) for key in METRICS
                               if (values := [r[key] for r in data if key in r])},
                    "min_distance_m": round(min(r["distance_m"] for r in data), 4),
                    "command_cap_violations": sum(r["peak_target_rpm"] > r["rpm"] + .001 for r in data),
                    "measured_above_command_cap": sum(
                        r.get("peak_measured_rpm", 0.) > r["rpm"] + .001 for r in data),
                }
    return {
        "status": status, "exit_code": returncode, "smoke": report.get("smoke"),
        "completed": report.get("completed", 0), "planned_training": report.get("planned_training"),
        "planned_check": report.get("planned_check"), "selected": report.get("selected"),
        "check_improved": report.get("check_improved"), "seconds_since_progress": round(idle_seconds),
        "stalled": stalled, **rows,
    }


KEY_FILE = Path.home() / ".config/dsd-night-monitor/api-key"


def responses_report(data):
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key and KEY_FILE.is_file():
        key = KEY_FILE.read_text().strip()
    if not key:
        raise RuntimeError("OPENAI_API_KEY is missing")
    prompt = (
        "Isaac SimのF405方位推定・STM32駆動基板の直進試行の監視。"
        "以下のJSONだけを根拠に、進捗、異常、600/1200 rpm直動評価の要点を日本語で最大4行にまとめる。"
        "基準は50hz_stock。試行件数や条件が異なる途中経過では優劣を確定しない。"
        "smokeは予備試験、check_improvedのnullは独立条件未評価。実機効果は推定しない。"
        "車輪指令の上限違反と、観測回転数の上振れを区別する。"
        "要点がなければ進捗だけ記す。ツールは不要。\n"
        + json.dumps(data, ensure_ascii=False)
    )
    payload = {
        "model": os.environ.get("DSD_MONITOR_MODEL") or DIAGNOSTIC_MODEL,
        "instructions": "You summarize provided simulation telemetry. Use no tools. Write in Japanese.",
        "input": prompt, "store": False, "reasoning": {"effort": "low"},
    }
    request = Request("https://api.openai.com/v1/responses",
                      data=json.dumps(payload).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=120) as response:
            result = json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Responses API HTTP {error.code}") from error
    if result.get("status") != "completed":
        raise RuntimeError("Responses API did not complete the report")
    message = "\n".join(part["text"] for item in result.get("output", [])
                        if item.get("type") == "message" for part in item.get("content", [])
                        if part.get("type") == "output_text" and part.get("text")).strip()
    if not message:
        raise RuntimeError("Responses API returned no report text")
    return message


async def save_report(run_dir, data):
    entry = {"utc": datetime.now(timezone.utc).isoformat(), "snapshot": data}
    try:
        entry["report_ja"] = await asyncio.to_thread(responses_report, data)
    except (OSError, RuntimeError, TimeoutError, ValueError) as error:
        entry["monitor_error"] = str(error) or type(error).__name__
    with (run_dir / "monitor.jsonl").open("a") as logfile:
        logfile.write(json.dumps(entry, ensure_ascii=False) + "\n")
    if "report_ja" in entry:
        with tempfile.NamedTemporaryFile(dir=run_dir, mode="w", encoding="utf-8", delete=False) as pending:
            pending.write(entry["report_ja"].rstrip() + "\n")
        Path(pending.name).replace(run_dir / "monitor-latest.txt")
    print(json.dumps(entry, ensure_ascii=False), flush=True)
    return "report_ja" in entry


async def supervise(args):
    if args.report_only:
        status_file = args.output / "exit.json"
        code = json.loads(status_file.read_text())["returncode"] if status_file.exists() else None
        return 0 if await save_report(args.output, snapshot(args.output, code, 0, False)) else 1

    args.output.mkdir(parents=True, exist_ok=False)
    argv = [str(args.python), str(TRIAL_SCRIPT), "--output", str(args.output / "trials")]
    if args.smoke:
        argv.append("--smoke")
    with (args.output / "simulation.log").open("w") as log:
        proc = await asyncio.create_subprocess_exec(*argv, stdout=log, stderr=log)
        child = asyncio.create_task(proc.wait())
        report_task = None
        last_completed = 0
        changed_at = time.monotonic()
        next_report = changed_at + args.interval
        was_stalled = False
        try:
            while not child.done():
                done, _ = await asyncio.wait((child,), timeout=min(5., args.interval))
                if done:
                    break
                now = time.monotonic()
                data = snapshot(args.output, None, now - changed_at, False)
                if data["completed"] != last_completed:
                    last_completed = data["completed"]
                    changed_at = now
                data["seconds_since_progress"] = round(now - changed_at)
                data["stalled"] = now - changed_at >= args.stall_seconds
                if (now >= next_report or data["stalled"] != was_stalled) and (
                    report_task is None or report_task.done()
                ):
                    if report_task is not None:
                        report_task.result()
                    report_task = asyncio.create_task(save_report(args.output, data))
                    next_report = now + args.interval
                    was_stalled = data["stalled"]
            code = child.result()
            (args.output / "exit.json").write_text(json.dumps({"returncode": code}) + "\n")
            if report_task is not None:
                await report_task
            await save_report(args.output, snapshot(args.output, code, time.monotonic() - changed_at, False))
            return code if code >= 0 else 128 - code
        finally:
            if not child.done() and proc.returncode is None:
                proc.terminate()
                await child


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--python", type=Path, default=Path.home() / "isaacsim-env/bin/python")
    parser.add_argument("--interval", type=int, default=120, help="Progress report interval in seconds")
    parser.add_argument("--stall-seconds", type=int, default=600)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--report-only", action="store_true", help="Summarize existing output once")
    args = parser.parse_args()
    if min(args.interval, args.stall_seconds) <= 0:
        parser.error("Intervals must be positive")
    if args.report_only and not args.output.is_dir():
        parser.error("--report-only needs an existing output directory")
    return asyncio.run(supervise(args))


if __name__ == "__main__":
    sys.exit(main())
