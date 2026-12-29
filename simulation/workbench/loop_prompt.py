"""Build bounded, export-safe Markdown prompts from SimSync loop evidence."""
import json
import os
import re

from loop_status import best_round, read

LIMIT = 12 * 1024
TEMPLATES = {
    "stuck": "Separate search-range, physical-model, and control-structure causes. Propose one falsifiable next experiment and a night-plan.json change.",
    "refit": "Identify the physical parameter most likely to explain the real/sim residual. Propose two independent comparison conditions.",
    "tonight": "Review the proposed night reservation against the last result in one paragraph.",
    "field": "Give a three-line replay verification procedure for the U-platform return or field localization logs.",
    "new_task": "Implement a TaskSpec for this task. Define a parameter space, scenario builder, proposer, runner, and judge.",
    "error": "Identify the cause from the error and available log tail. Propose the smallest safe repair.",
}
AUTO = {"stuck": "stuck", "refit": "refit", "field": "field", "ready": "tonight", "good": "tonight", "idle": "tonight"}


def _log_tail(root, date, round_count):
    if not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return []
    folder = root / "tmp" / ("straight-f405-lab-" + date.replace("-", "") + "-night")
    paths = [folder / "api-probes" / f"round-{attempt}" / "probe-batch.log"
             for attempt in (round_count + 1, round_count)]
    paths.extend(folder / name for name in ("cross_track.log", "fixed_course.log", "current.log", "simulation.log"))
    for last in paths:
        if last.is_file() and last.resolve().is_relative_to((root / "tmp").resolve()):
            with last.open("rb") as stream:
                stream.seek(0, 2)
                end = stream.tell()
                stream.seek(max(0, end-8192))
                return stream.read().decode(errors="replace").splitlines()[-40:]
    return []


def redact(text, repo, store):
    """Apply disclosure controls to composed output, including historic free-text logs."""
    secret_name = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|SSH|PRIVATE|COOKIE|AUTH", re.I)
    secrets = [value for name, value in os.environ.items() if secret_name.search(name) and len(value) > 2]
    try:
        config = read(store / "straight-ssh.json", {})
    except (OSError, ValueError):
        config = {}
    if isinstance(config, dict):
        for name, value in config.items():
            if isinstance(value, str) and value and (name in {"host", "hostname", "user"} or secret_name.search(name)):
                secrets.extend((value, value.split("@")[-1]))
    secrets.append("simsync-minipc")
    for secret in sorted(set(secrets), key=len, reverse=True):
        if secret:
            text = re.sub(re.escape(secret), "[redacted]", text, flags=re.I)
    text = re.sub(r"(?<!\w)(?:export\s+)?[A-Z_][A-Z0-9_]*\s*=\s*(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s,;]+)", "[environment redacted]", text)
    text = re.sub(r"""(?i)\b[\w-]*(?:key|token|secret|password|passwd|credential)[\w-]*(?:\\?["'])?\s*[:=]\s*(?:\\?["'].*?\\?["']|[^\s,;]+)""",
                  "[redacted]", text)
    text = re.sub(r"(?im)\b(?:authorization|x-api-key|api[_ -]?key|password|secret|token)\s*[:=]\s*[^\n]+",
                  "[redacted]", text)
    text = re.sub(r"(?i)\b(?:bearer\s+[^\s\"']+|(?:sk|rk)[-_][\w-]+|gh[pousr]_[\w]+|github_pat_[\w]+)", "[redacted]", text)
    text = re.sub(r"\b[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Z0-9_]*\b", "[redacted]", text)
    text = re.sub(r"\b[A-Za-z]+://[^\s\"'<>]+", "[url redacted]", text)
    text = re.sub(r"\b[\w.-]+@[\w.-]+(?::[^\s\"']+)?", "[ssh redacted]", text)
    text = text.replace(str(repo.resolve()) + "/", "")
    text = re.sub(r"(?<![\w./-])/[^\s\"'<>:,]+", "[path redacted]", text)
    text = re.sub(r"/home/[^\s\"'<>]*", "[path redacted]", text, flags=re.I)
    return text


def build_prompt(loop, task, kind="auto"):
    overview = loop.overview(task)
    status = overview["verdict"]["status"]
    if kind == "auto":
        kind = "new_task" if not task.enabled else AUTO.get(status, "error")
    if kind not in TEMPLATES:
        raise ValueError("Unknown prompt template")
    night = overview["nights"][0] if overview["nights"] else {}
    pdca = night.get("pdca", {})
    if kind == "stuck":
        tail = pdca.get("rounds", [])[-5:]
        best = best_round(pdca)
        evidence = {"night": night.get("date"), "situation": overview["verdict"]["headline"],
                    "model_issue": overview["model"].get("reason"),
                    "diagnostics": [{k: item.get(k) for k in ("trigger", "classification", "reason", "next_check")}
                                    for item in pdca.get("diagnostics", [])[-3:]],
                    "errors": [{k: item.get(k) for k in ("round", "attempt", "type", "message")}
                               for item in pdca.get("errors", [])[-5:]],
                    "rounds": [{"plan": {k: row["plan"].get(k) for k in ("choice", "action")},
                                "evaluation": {k: row["evaluation"].get(k) for k in ("passed", "objective", "reasons")}}
                               for row in tail + ([best] if best and best not in tail else [])]}
    elif kind == "refit":
        current = overview["model"].get("current") or {}
        evidence = {"endpoints": overview["comparison"]["errors"], "model": current.get("version"),
                    "parameters": current.get("parameters"), "recent_series": overview["series"][:1]}
    elif kind == "tonight":
        evidence = {"reservation": {k: overview["plan"].get(k) for k in
                    ("task_id", "enabled", "duration_minutes", "model_ver", "search_engine")},
                    "last_night": night.get("date"), "status": pdca.get("status"),
                    "round_count": len(pdca.get("rounds", []))}
    elif kind == "field":
        evidence = {"candidate": overview["candidate"], "thresholds": task.refit_threshold}
    elif kind == "new_task":
        evidence = {"task_id": task.id, "metric": task.metric, "enabled": task.enabled,
                    "example": "simulation/isaac_sim/course_pdca.py"}
    else:
        evidence = {"night": night.get("date"), "errors": pdca.get("errors", [])[-5:],
                    "log_tail": _log_tail(loop.root, night.get("date"), len(pdca.get("rounds", [])))}
    raw = f"# SimSync · {task.title}\n\n{TEMPLATES[kind]}\n\n## Evidence\n\n"
    raw += json.dumps(evidence, ensure_ascii=False, indent=2)
    data = redact(raw, loop.root, loop.store).encode()
    if len(data) > LIMIT:
        suffix = b"\n\n[Evidence truncated]"
        data = data[:LIMIT-len(suffix)].decode("utf-8", errors="ignore").encode() + suffix
    return {"kind": kind, "text": data.decode(), "bytes": len(data)}
