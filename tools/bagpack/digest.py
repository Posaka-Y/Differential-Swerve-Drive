"""Bounded summaries of observed evidence, with explicit counter baselines."""

import itertools
import json
import math
import shlex
from collections import Counter, defaultdict
from statistics import median

from .mcap_reader import read, sha


def compact(d):
    return (
        json.dumps(d, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    )


def stats(xs):
    a = sorted(abs(x) for x in xs if math.isfinite(x))
    if a:
        return {
            "p50": round(median(a), 6),
            "p95": round(a[math.ceil(0.95 * len(a)) - 1], 6),
            "max": round(a[-1], 6),
        }


def vector(v):
    return v if isinstance(v, list) else [v]


def summarize(path):
    rows = read(path)
    times = defaultdict(list)
    values = defaultdict(list)
    events = []
    seen = set()
    tags = {}
    faults = Counter()
    baseline = {}
    prev = {}
    active = {}
    moving = {}
    offsets = {}
    observed = set()
    wheels = {
        str(i): {"rerotations": None, "hold_peak": None, "tracking_peak": None}
        for i in range(1, 4)
    }
    outcome = "unknown"
    first = None
    boot = None

    def event(t, c):
        c = str(c)[:64]
        if c not in seen and len(events) < 12:
            seen.add(c)
            events.append([round(t, 6), c])

    def fault(t, c):
        nonlocal first
        if first is None:
            first = [round(t, 6), c[:64]]
        faults[c[:48]] += 1
        event(t, c)

    def peak(w, key, v):
        w[key] = round(max(w[key] or 0, abs(v)), 6)

    for t, k, d in rows:
        times[k].append(t)
        observed.update(d)
        if "central_boot_id" in d and d["central_boot_id"] != boot:
            if boot is not None:
                event(t, "reboot")
                prev.clear()
                active.clear()
                moving.clear()
                offsets.clear()
            boot = d["central_boot_id"]
        if "central_time_us" in d and "stamp_ns" in d:
            offset = d["stamp_ns"] - 1000 * d["central_time_us"]
            values["clock_delta_us"].append(
                (offset - offsets.setdefault(k, offset)) / 1000
            )
        for key in ("fw", "firmware", "fw_version", "config", "config_hash", "fw_hash"):
            if key in d:
                tags[key] = str(d[key])[:48]
        if k == "/trial/status":
            outcome = str(d.get("outcome", d.get("status", d.get("data", outcome))))[
                :48
            ]
            event(t, outcome)
        if k == "/diagnostics":
            for s in d.get("status", []):
                if s["level"] >= 2:
                    event(t, s["name"] + " " + s["message"])
                for key, v in s.get("values", {}).items():
                    if key.startswith(("fw", "config")) and len(tags) < 8:
                        tags[key[:32]] = str(v)[:48]
        for key in ("fault_reason", "fault_code", "fault", "op_state"):
            if key not in d:
                continue
            for i, v in enumerate(vector(d[key])):
                label = (k, i, key)
                if (
                    v
                    and (key != "op_state" or (v == 5 and not d.get("fault_reason")))
                    and active.get(label) != v
                ):
                    fault(t, f"{k}#{i + 1} {key}={v}")
                active[label] = v
        for key in ("fault_count", "can_drops", "usb_drops", "boot_count"):
            for i, v in enumerate(vector(d.get(key, []))):
                name = f"{k[:24]}:{key}:{i + 1}"
                entry = baseline.setdefault(name, {"history": 0, "new": 0})
                if name not in prev or v < prev[name]:
                    entry["history"] += v
                elif v > prev[name]:
                    entry["new"] += v - prev[name]
                    if (
                        key == "fault_count"
                        and not any(
                            any(vector(d.get(f, 0)))
                            for f in ("fault_reason", "fault_code", "fault")
                        )
                        and d.get("op_state") != 5
                    ):
                        fault(t, name)
                    else:
                        event(t, name)
                prev[name] = v
        for key in (
            "sync_residual_us",
            "residual_m",
            "battery_v",
            "battery_a",
            "aux_v",
            "aux_a",
            "can_tec",
            "can_rec",
            "cmd_rad_s",
            "current_cmd_a",
        ):
            values[key].extend(x for x in vector(d.get(key, [])) if math.isfinite(x))
        for key in ("slip", "slip_flags", "saturated", "allocation_clipped"):
            if any(vector(d.get(key, 0))):
                values[key].append(t)
                event(t, key)
        if k == "/state/drive":
            for i, x in enumerate(d.get("wheel_rad_s", [])[:3]):
                if not math.isfinite(x):
                    continue
                w = wheels[str(i + 1)]
                cmds = d.get("cmd_rad_s", [])
                if i < len(cmds):
                    peak(w, "tracking_peak", x - cmds[i])
                if d.get("hold", False) or (i < len(cmds) and cmds[i] == 0):
                    peak(w, "hold_peak", x)
                    w["rerotations"] = w["rerotations"] or 0
                    if moving.get(i) is False and abs(x) > 0.1:
                        w["rerotations"] += 1
                        event(t, f"ID{i + 1} rerotation")
                    moving[i] = abs(x) > 0.1
                else:
                    moving.pop(i, None)
    topics = {}
    gaps = 0
    intervals = []
    for k, a in sorted(times.items(), key=lambda x: -len(x[1])):
        dt = [y - x for x, y in itertools.pairwise(a)]
        topics[k] = [
            len(a),
            round(len(dt) / (a[-1] - a[0]), 3) if a[-1] > a[0] else None,
        ]
        if dt:
            period = median(dt)
            for t, v in zip(a[1:], dt):
                intervals.append(1000 * abs(v - period))
                if period and v > 2.5 * period:
                    gaps += 1
                    event(t, "gap " + k)

    def bounds(k):
        a = values[k]
        if a:
            return [min(a), max(a)]

    def maximum(k):
        return max(map(abs, values[k]), default=None)

    events.sort()
    windows = []
    for t, c in ([first] if first else []) + events:
        if any(abs(t - w[0]) < 0.5 for w in windows):
            continue
        windows.append(
            [
                t,
                f"python3 -m tools.bagpack window {shlex.quote(str(path))} --t0 {t - 0.5:.6f} --t1 {t + 0.5:.6f}",
            ]
        )
        if len(windows) == 3:
            break
    result = {
        "schema": "dsd-bag-digest/1",
        "path": str(path)[:256],
        "sha256": sha(path),
        "duration_s": round(rows[-1][0], 9),
        "messages": len(rows),
        "topic_count": len(topics),
        "topics": topics,
        "tags": tags,
        "outcome": outcome,
        "first_fault": first,
        "fault_count": sum(faults.values()),
        "faults": dict(faults.most_common(6)),
        "counters": baseline,
        "events": events,
        "timing": {
            "jitter_ms": stats(intervals),
            "clock_delta_us": stats(values["clock_delta_us"]),
            "sync_us": stats(values["sync_residual_us"]),
            "gaps": gaps,
        },
        "estimator": {
            "residual_m": stats(values["residual_m"]),
            "slip_samples": len(values["slip"]) + len(values["slip_flags"])
            if observed.intersection({"slip", "slip_flags"})
            else None,
        },
        "allocation": {
            "cmd_rad_s": bounds("cmd_rad_s"),
            "current_cmd_a": bounds("current_cmd_a"),
            "clipped": len(values["saturated"]) + len(values["allocation_clipped"])
            if observed.intersection({"saturated", "allocation_clipped"})
            else None,
        },
        "drive": wheels,
        "power": {
            "battery_v": bounds("battery_v"),
            "peak_a": maximum("battery_a"),
            "aux_v": bounds("aux_v"),
            "aux_peak_a": maximum("aux_a"),
        },
        "bus": {"tec": maximum("can_tec"), "rec": maximum("can_rec")},
        "windows": windows,
    }
    for group in (topics, windows, events, baseline, tags, result["faults"]):
        if len(group) > 64:
            result["truncated"] = True
            while len(group) > 64:
                group.popitem()
        while group and len(compact(result).encode()) > 6144:
            result["truncated"] = True
            if isinstance(group, list):
                group.pop()
            else:
                group.popitem()
    if len(compact(result).encode()) > 6144:
        result = {
            k: result[k]
            for k in ("schema", "sha256", "duration_s", "messages", "truncated")
        }
    return result


def write(path, out):
    d = summarize(path)
    out.mkdir(parents=True, exist_ok=True)
    (out / "digest.json").write_text(compact(d))
    lines = ["# V3 bag digest"]
    for k in (
        "outcome",
        "first_fault",
        "fault_count",
        "duration_s",
        "messages",
        "timing",
        "estimator",
        "allocation",
        "drive",
        "power",
        "bus",
        "windows",
        "counters",
        "events",
        "tags",
        "path",
        "sha256",
        "topics",
        "truncated",
    ):
        if k in d:
            line = f"- **{k}** `{compact(d[k]).strip()}`"
            if len(("\n".join(lines + [line]) + "\n").encode()) <= 4096:
                lines.append(line)
    (out / "digest.md").write_text("\n".join(lines) + "\n")
    return d
