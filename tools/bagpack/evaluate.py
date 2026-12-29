"""One offline trial review. Missing measurements stay unknown."""

import csv
import json
import math

from . import digest, sysid_export
from .mcap_reader import read

LIMIT = 6 * 1024


def bag_path(path):
    if path.is_dir() and not any(path.glob("*.mcap")):
        bags = {p.parent for p in path.rglob("*.mcap")}
        if len(bags) != 1:
            raise ValueError("expected one rosbag directory")
        return bags.pop()
    return path


def diagnostic(root):
    for name in ("diagnostics/report.json", "result.json"):
        path = root / name
        if path.is_file():
            data = json.loads(path.read_text())
            if "primary" not in data:
                from tools.trial_diagnostics.codes import classify

                data = {**data, **classify(data)}
            kinds = {
                f"{unit}/{motor}": m["inference"]["kind"]
                for unit, d in data.get("drives", {}).items()
                for motor, m in d.get("motors", {}).items()
            }
            return {
                "primary": data["primary"]["code"],
                "isolated_rpm_spike": "isolated_rpm_spike" in kinds.values()
                if kinds
                else None,
                "motors": kinds,
            }


def identify(path, out, rows, enabled):
    if enabled is False:
        return {"status": "disabled"}
    if not any(
        k == "/sysid/telemetry"
        or any(
            key in d
            for key in (
                "current_cmd_a",
                "current_a_cmd_a",
                "current_b_cmd_a",
                "j4_m_s",
                "j5_m_s",
                "j6_m_s",
            )
        )
        for _, k, d in rows
    ):
        return {"status": "skipped (no signed current/wheel signals)"}
    from simulation.sysid_pipeline import profile_schema
    from simulation.sysid_pipeline.__main__ import fit_dataset

    sysid_export.export(path, out, rows=rows)
    profile = fit_dataset(out)
    profile_schema.save(out, profile, "candidate_sim_profile.json")
    fits = [v for v in profile["drive"].values() if v]
    result = {
        "status": "fit" if fits else "insufficient drive data",
        "validated_on_holdout": profile_schema.validate(profile),
    }
    for axis in ("velocity", "position"):
        scores = [v[axis] for v in fits]
        result[axis] = {
            "max_rmse": max((s["rmse"] for s in scores), default=None),
            "min_r2": min(
                (s["r2"] for s in scores if s["r2"] is not None), default=None
            ),
        }
    return result


def metrics(d):
    wheels = list(d["drive"].values())

    def values(key):
        return [w[key] for w in wheels if w[key] is not None]

    turns = values("rerotations")
    return {
        "fault_count": d["fault_count"],
        "sync_us": (d["timing"]["sync_us"] or {}).get("p95"),
        "rerotations": sum(turns) if turns else None,
        "hold_peak": max(values("hold_peak"), default=None),
        "tracking_peak": max(values("tracking_peak"), default=None),
    }


def compare(path, current):
    if path.suffix == ".json":
        data = json.loads(path.read_text())
        if data.get("schema") == "dsd-bag-eval/1":
            previous = data["metrics"]
        elif data.get("schema") == "dsd-bag-digest/1":
            previous = metrics(data)
        else:
            raise ValueError("expected digest or eval report")
    else:
        previous = analyse(bag_path(path), {})[0]["metrics"]
    result = {}
    for key, b in current.items():
        a = previous.get(key)
        if a is not None and b is not None:
            delta = b - a
            result[key] = {
                "A": a,
                "B": b,
                "delta": delta,
                "status": "IMPROVED"
                if delta < 0
                else "REGRESSED"
                if delta > 0
                else "UNCHANGED",
            }
    return result


def completion(last, scenario, outcome, mismatch, spec):
    """Preserve the recorded phase. A terminal MultiTrial home check follows dwell."""
    if mismatch or not scenario:
        return None, None
    complete = outcome in ("complete", "completed", "PASS")
    if scenario == "multi":
        from tools.fullrate.multi_plan import PRESETS

        count = sum(c.count for c in PRESETS.get(last.get("preset"), ()))
        if (outcome == "aborted" and last.get("reason") == "home outside 30 mm / 2 degrees"
                and count and last.get("round_index") == count and last.get("leg") == 2 * count - 1
                and last.get("segment") == "home" and last.get("dwell") is True):
            return True, False
        if not complete or last.get("segment") != "home":
            return complete, None
        limits = .030, math.radians(2)
    else:
        if not complete:
            return False, None
        limits = tuple(spec.get(key, last.get(key, default)) for key, default in
                       (("tolerance_m", .03), ("tolerance_rad", .08)))
    errors = last.get("error_m"), last.get("error_rad")
    if not all(type(x) in (int, float) and math.isfinite(x) for x in errors):
        return True, None
    return True, all(abs(x) <= limit for x, limit in zip(errors, limits))


def analyse(path, spec):
    rows = read(path)
    d = digest.summarize(path, rows=rows, full=True)
    statuses = [(t, r) for t, k, r in rows if k == "/trial/status"]
    last = statuses[-1][1] if statuses else {}
    scenario = spec.get("scenario", last.get("scenario"))
    safety, quality = {}, {}
    events = d["anomalies"].copy()
    m = metrics(d)

    def check(group, key, value, limit=0, warning=False):
        status = (
            "UNKNOWN"
            if value is None
            else "PASS"
            if value <= limit
            else "WARN"
            if warning
            else "FAIL"
        )
        group[key] = {"value": value, "max": limit, "status": status}

    def peak(group, key, pairs, limit):
        value, t = max(pairs, default=(None, None), key=lambda pair: pair[0])
        check(group, key, value, limit)
        if value is not None and value > limit:
            events.append((t, key))
        return value

    check(safety, "fault_count", m["fault_count"])
    peak(
        safety,
        "safety_fault",
        ((int(r["safety_fault"]), t) for t, r in statuses if "safety_fault" in r),
        0,
    )
    check(safety, "bus_off", d["bus_off"])
    critical = spec.get("critical_battery_v", 0)
    readings = (
        (t, digest.central_fields(r) if k == "/diagnostics" else r) for t, k, r in rows
    )
    power = [
        (
            int(
                r.get("power_critical", False)
                or r.get("voltage_warning") == "critical"
                or r.get("battery_v", math.inf) <= critical
            ),
            t,
        )
        for t, r in readings
        if any(k in r for k in ("battery_v", "power_critical", "voltage_warning"))
    ]
    peak(safety, "critical_power", power, 0)
    counters = {name: {**v, **d["counters"][name]} for name, v in d["evidence"].items()}
    delta = sum(v["new"] for v in counters.values())
    unknown = d["uncertain"] or any(
        v["first_s"] == v["last_s"] for v in counters.values()
    )
    check(safety, "new_drops", delta if delta or counters and not unknown else None)
    history = sum(
        v["history"] for name, v in d["counters"].items() if ":boot_count:" not in name
    )
    check(safety, "boot_history", history, warning=True)
    mismatch = any(
        r.get("scenario", scenario) != scenario
        or r.get("session") != last.get("session")
        for _, r in statuses
    )
    completed, accurate = completion(last, scenario, d["outcome"], mismatch, spec)
    check(quality, "incomplete", int(not completed))
    check(quality, "return_error", None if accurate is None else int(not accurate))
    peak(
        quality,
        "deviations",
        ((r["deviations"], t) for t, r in statuses if "deviations" in r),
        0,
    )
    if "quality_pass" in last:
        check(quality, "quality_rejected", int(not last["quality_pass"]))
    check(quality, "rerotations", m["rerotations"])
    check(quality, "sync_p95_us", m["sync_us"], 1000)
    if quality["sync_p95_us"]["status"] == "FAIL":
        events.append((d["sync_peak_s"], "sync_p95_us"))
    if last.get("phase") == "aborted" or last.get("quality_pass") is False:
        events.append((statuses[-1][0], "trial status"))
    for unit, tol, hard in (("m", 0.03, 0.35), ("rad", 0.08, 0.6)):
        errors = [
            (abs(r["error_" + unit]), t, r.get("dwell", False))
            for t, r in statuses
            if "error_" + unit in r
        ]
        if unit == "m" and errors:
            m["rms_m"] = math.sqrt(sum(x * x for x, _, _ in errors) / len(errors))
        limit = spec.get("tolerance_" + unit, last.get("tolerance_" + unit, tol))
        safety_limit = spec.get("safety_" + unit, last.get("safety_" + unit, hard))
        peak(safety, "error_" + unit, ((x, t) for x, t, _ in errors), safety_limit)
        for label, hold in (("tracking", False), ("hold", True)):
            peak(
                quality,
                label + "_" + unit,
                ((x, t) for x, t, h in errors if h == hold),
                limit,
            )
    for name in ("tracking_peak", "hold_peak"):
        if name in spec:
            check(quality, name, m[name], spec[name])
            if quality[name]["status"] == "FAIL":
                events.append((d["peak_times"][name][1], name))
    if any(v["status"] == "FAIL" for v in safety.values()):
        verdict = "FAIL"
    elif not scenario or mismatch or quality["incomplete"]["value"]:
        verdict = "INCOMPLETE"
    elif any(v["status"] == "FAIL" for v in quality.values()):
        verdict = "FAIL"
    elif history or unknown:
        verdict = "WARN"
    elif not statuses or "safety_fault" not in last or "deviations" not in last:
        verdict = "INCOMPLETE"
    else:
        verdict = "PASS"
    if unknown:
        for counter in counters.values():
            if not counter["new"]:
                counter["new"] = None
    report = {
        "schema": "dsd-bag-eval/1",
        "sha256": d["sha256"],
        "scenario": scenario,
        "session": last.get("session"),
        "phase": d["outcome"],
        "run_completed": completed,
        "return_accuracy_passed": accurate,
        "reason": last.get("reason"),
        "verdict": verdict,
        "safety": safety,
        "quality": quality,
        "metrics": m,
        "duration_s": d["duration_s"],
        "boot": d["boot"],
        "odom_link_age_ms": d["odom_link_age_ms"],
        "critical_battery_v": critical,
        "odom_boot": d["odom_boot"],
        "counter_uncertain": unknown,
        "scenario_or_session_mismatch": mismatch,
        "counters": counters,
        "budget": {k: d[k] for k in ("timing", "estimator", "allocation", "drive")},
        "power": d["power"],
    }
    return report, rows, events


def windows(out, rows, events):
    for old in out.glob("event_[123].csv"):
        old.unlink()
    chosen = []
    for t, label in events:
        if len(chosen) == 3:
            break
        if any(abs(t - w["t"]) < 0.5 for w in chosen):
            continue
        out.mkdir(parents=True, exist_ok=True)
        file = out / f"event_{len(chosen) + 1}.csv"
        # Sample the whole interval and always retain the event timestamp.
        nearby = [r for r in rows if abs(r[0] - t) <= 0.500000001 and r[2]]
        step = max(1, math.ceil(len(nearby) / 60))
        with file.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["t", "topic", "data"])
            event_rows = 0
            for i, (at, k, r) in enumerate(nearby):
                if i % step == 0 or (at == t and event_rows < 16):
                    event_rows += int(at == t)
                    if k == "/diagnostics":
                        r = digest.central_fields(r) or r
                    writer.writerow(
                        [round(at, 9), k, json.dumps(r, ensure_ascii=False)[:1024]]
                    )
        chosen.append({"t": t, "event": label, "file": "windows/" + file.name})
    return chosen


def markdown(r):
    lines = [
        f"# {r['scenario']} — {r['verdict']}",
        f"Phase {r['phase']} · {r['duration_s']} s"
        + (f" · {r['reason']}" if r["reason"] else ""),
        "",
        f"run_completed = {r['run_completed']} · return_accuracy_passed = {r['return_accuracy_passed']}",
        "",
        "Group | Check | Value | Max | Result",
        "---|---|---:|---:|---",
    ]
    for group in ("safety", "quality"):
        for key, v in r[group].items():
            lines.append(f"{group} | {key} | {v['value']} | {v['max']} | {v['status']}")
    fit = r["sysid"]
    lines.extend(["", "## SysID · holdout RMSE / R²", "sysid: " + fit["status"]])
    if "validated_on_holdout" in fit:
        lines.append(f"- validated_on_holdout = {fit['validated_on_holdout']}")
        for axis, unit in (("velocity", "rad/s"), ("position", "rad")):
            v = fit[axis]
            lines.append(
                f"- {axis} · max RMSE {v['max_rmse']} {unit} · min R² {v['min_r2']}"
            )
    if r.get("baseline"):
        lines.extend(["", "Metric | A | B | B - A | Change", "---|---:|---:|---:|---"])
        for key, v in r["baseline"].items():
            lines.append(f"{key} | {v['A']} | {v['B']} | {v['delta']} | {v['status']}")
    for key in (
        "windows",
        "diagnostics",
        "session",
        "metrics",
        "boot",
        "odom_boot",
        "odom_link_age_ms",
        "critical_battery_v",
        "counter_uncertain",
        "scenario_or_session_mismatch",
        "counters",
        "power",
        "truncated",
    ):
        if key in r:
            lines.append(f"\n**{key}** `{digest.compact(r[key]).strip()}`")
    lines.append("\n## Budget")
    for key, value in r["budget"].items():
        lines.append(f"- {key} `{digest.compact(value).strip()}`")
    return "\n".join(lines) + "\n"


def evaluate(path, out, spec=None, baseline=None, sysid=None):
    config = {}
    if spec:
        try:
            import yaml
        except ImportError as exc:
            raise ValueError("--spec requires PyYAML") from exc

        try:
            config = yaml.safe_load(spec.read_text())
        except yaml.YAMLError as exc:
            raise ValueError(str(exc)) from exc
        if not isinstance(config, dict) or not config.get("scenario"):
            raise ValueError("expected trial scenario")
    bag = bag_path(path)
    report, rows, events = analyse(bag, config)
    root = path if path.is_dir() else path.parent
    report["diagnostics"] = diagnostic(root)
    if not report["diagnostics"] and (root / "metadata.yaml").exists():
        report["diagnostics"] = diagnostic(root.parent)
    if baseline:
        report["baseline"] = compare(baseline, report["metrics"])
    out.mkdir(parents=True, exist_ok=True)
    report["windows"] = windows(out / "windows", rows, events)
    report["sysid"] = identify(bag, out / "sysid", rows, sysid)
    for key in ("counters", "diagnostics", "reason", "session", "scenario"):
        if (
            max(len(digest.compact(report).encode()), len(markdown(report).encode()))
            <= LIMIT
        ):
            break
        report["truncated"] = True
        report[key] = None
    if (
        max(len(digest.compact(report).encode()), len(markdown(report).encode()))
        > LIMIT
    ):
        raise ValueError("evaluation report too large")
    (out / "eval_report.json").write_text(digest.compact(report))
    (out / "eval_report.md").write_text(markdown(report))
    return report
