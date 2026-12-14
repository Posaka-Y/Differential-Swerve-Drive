"""Read the SimSync Real → Sim → Night → Field state from saved artifacts."""
from datetime import datetime, timedelta
from hashlib import file_digest
import json
import math
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

import motion_model
from experiment import HERE, STORE
from task_registry import TASKS, get_task

ROOT = HERE.parents[1]
NIGHT = re.compile(r"straight-f405-lab-(\d{4})(\d{2})(\d{2})-night")
SERIES = re.compile(r"[0-9a-f]{32}")
AXES = {"x": "final_x_mm", "y": "final_y_mm", "yaw": "final_yaw_deg"}
TOKYO = ZoneInfo("Asia/Tokyo")
sys.path.insert(0, str(ROOT / "simulation/isaac_sim"))
try:
    from night_plan import read_plan, validate_plan
    from course_pdca import prepare_night
finally:
    sys.path.pop(0)


def read(path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def review_status(folder):
    journal = folder / "monitor.jsonl"
    results = []
    if journal.exists():
        for line in journal.read_text().splitlines():
            try:
                entry = json.loads(line)
                results.append(entry.get("api_incomplete_reason") or entry.get("api", "unknown"))
            except json.JSONDecodeError:
                continue  # A live append may be incomplete.
    return dict(total=len(results), ok=results.count("ok"), latest=results[-1] if results else None)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def moment(value):
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value).timestamp()
        except ValueError:
            pass
    return 0


def day(value):
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    timestamp = moment(value)
    return datetime.fromtimestamp(timestamp, TOKYO).date().isoformat() if timestamp else None


def jobs_for(store, series_id):
    if not isinstance(series_id, str) or not SERIES.fullmatch(series_id):
        raise ValueError("Select a recorded series")
    rows = []
    for path in (store / "motion").glob(f"{series_id}-*/session-state.json"):
        row = read(path)
        if row and row.get("series_id") == series_id and row.get("id") == path.parent.name:
            rows.append(row)
    return sorted(rows, key=lambda row: row.get("attempt", 0))


def best_round(pdca):
    valid = [row for row in pdca.get("rounds", []) if row.get("evaluation", {}).get("passed")]
    measured = [row for row in valid if number(row["evaluation"].get("objective"))]
    return min(measured, key=lambda row: row["evaluation"]["objective"]) if measured else (valid[-1] if valid else None)


def trace_xy(series):
    """Normalize recorded start-body traces to millimetres without bridging log gaps."""
    def points(rows):
        return [[row[1], row[2], row[3]] for row in rows
                if isinstance(row, (list, tuple)) and len(row) == 4 and all(number(v) for v in row)]

    real = []
    for run in (series.get("identification") or {}).get("trajectories", []):
        real.extend({"points": path, "terminal": index == len(run["segments"]) - 1}
                    for index, segment in enumerate(run.get("segments", [])) if (path := points(segment)))
    sim = points((series.get("simulation") or {}).get("trajectory") or [])
    return {"real": real, "sim": [{"points": sim, "terminal": True}] if sim else []}


def verdict(facts):
    """Prioritized, read-only classification. Facts are prepared once per request."""
    for flag, status, label, action, tab, line in (
        ("stuck", "stuck", "Stuck", "Copy Prompt for AI", "prompt", "Review the latest evidence and choose the next check."),
        ("refit", "refit", "Re-fit Needed", "Re-fit model", "sim", "Compare the current model with the latest recorded runs."),
        ("field_pending", "field", "Good · Field Check", "Run Field Check", "field", "A candidate passed simulation. Match it to a recorded field series."),
        ("ready", "ready", "Ready for Tonight", "Edit plan", "night", facts.get("schedule", "Starts 00:00 · 6 h")),
        ("good", "good", "Good", "Plan next night", "night", "The latest field check passed."),
        ("idle", "idle", "Idle", "Use tonight for this task", "night", "No reservation is active for this task."),
    ):
        if facts.get(flag, flag == "idle"):
            return dict(status=status, headline=label, action=action, tab=tab, subline=line)


class LoopStore:
    def __init__(self, store=STORE, root=ROOT, now=None):
        self.store, self.root = Path(store), Path(root)
        self.now = now or datetime.now(TOKYO)

    @property
    def today(self):
        return self.now.astimezone(TOKYO).date().isoformat()

    @property
    def plan_path(self):
        return self.store / "night-plan.json"

    def frozen(self):
        date = self.today.replace("-", "")
        return (self.root / "tmp" / f"straight-f405-lab-{date}-night" / "run-manifest.json").is_file()

    def save_plan(self, payload):
        from motion_nightly import _write

        if not isinstance(payload, dict):
            raise ValueError("Enter a valid night plan")
        payload = payload.copy()
        task = get_task(payload.get("task_id"))
        if not task.enabled:
            raise ValueError("This task cannot be reserved yet")
        if payload.get("model_ver") == "current":
            model = self.model_state(task)
            if model["status"] != "resolved" or model["profile"] is None:
                raise ValueError("No compatible current model is available")
            payload["model_profile"] = model["profile"]
        plan = validate_plan(payload)
        if plan["model_ver"] not in (None, "nominal"):
            self.check_night_model(plan)
        self.store.mkdir(parents=True, exist_ok=True)
        _write(self.plan_path, plan)
        return {"plan": plan, "next_freeze": self.frozen()}

    def check_night_model(self, plan):
        folder = self.root / "tmp" / f"straight-f405-lab-{self.today.replace('-', '')}-night"
        prepare_night(plan, self.store, folder, self.now.astimezone(TOKYO).date().toordinal())

    def nights(self, task):
        entries = []
        for path in sorted((self.root / "tmp").glob("straight-f405-lab-*-night"), reverse=True):
            match = NIGHT.fullmatch(path.name)
            if not match:
                continue
            manifest = read(path / "run-manifest.json")
            alignment = (manifest or {}).get("task_id") == "field_alignment"
            category = "curve_tracking" if alignment else (manifest or {}).get("task_id")
            if manifest is not None and (not manifest.get("enabled", True) or category != task.night_task_id):
                continue
            if manifest is None and task.id != "straight_course":
                continue
            if not task.enabled:
                continue
            summary = read(path / "summary.json")
            if manifest is None and not summary:
                continue
            date = "-".join(match.groups())
            pdca = read(path / "pdca.json", {}) if manifest is not None else {}
            diagnosis = read(path / "fixed-diagnostic.json", {})
            if alignment or (manifest or {}).get("search_engine") == "robust":
                records = read(path / "field-diagnostic.json", [])
                diagnosis = records[-1] if records else {}
            report = self.root / "output/sim-review/nightly" / date
            entries.append({"date": date, "legacy": manifest is None, "manifest": manifest or {},
                            "summary": summary or {}, "pdca": pdca, "reviews": review_status(path),
                            "diagnostic_api": diagnosis.get("api"),
                            "contract": read(path / "pdca-contract.json", {}) if manifest is not None else {},
                            "reports": {name: f"/review/nightly/{date}/{name}" for name in
                                        ("index.html", "evidence.md", "drift.json") if (report / name).is_file()}})
        return entries

    def series(self, task):
        rows = []
        for path in (self.store / "motion-series").glob("*/series.json"):
            if not SERIES.fullmatch(path.parent.name):
                continue
            raw = read(path)
            if raw and raw.get("id") == path.parent.name and task.real_condition_filter(raw.get("condition", {})):
                rows.append(raw)
        return sorted(rows, key=lambda row: moment(row.get("created")), reverse=True)

    def series_stats(self, raw):
        from motion_series import _analysis
        jobs = jobs_for(self.store, raw["id"])
        analysis = _analysis(raw, jobs)
        valid = [job for job in jobs if job.get("result", {}).get("outcome") == "completed"
                 and job.get("inspection", {}).get("valid_for_repeats", True)]
        return {"id": raw["id"], "created": raw.get("created"), "condition": raw["condition"],
                "completed": analysis["completed"], "valid": analysis["valid"],
                "metrics": analysis["metrics"], "last_run": max((job.get("created", "") for job in valid), default="")}

    def traces(self, series):
        if series is None:
            return trace_xy({})
        from motion_identification import trajectory

        analysis = read(self.store / "motion-series" / series["id"] / "identification.json", {})
        if not analysis.get("trajectories"):
            trajectories = []
            for job in jobs_for(self.store, series["id"]):
                if job.get("result", {}).get("outcome") != "completed":
                    continue
                directory = self.store / "motion" / job["id"]
                source = next((directory / name for name in ("roundtrip.jsonl", "straight-drive.jsonl",
                               "roundtrip.jsonl.gz", "straight-drive.jsonl.gz") if (directory / name).is_file()), None)
                if source:
                    try:
                        trajectories.append({"segments": trajectory(source)})
                    except (OSError, ValueError, KeyError, TypeError):
                        continue
            analysis = {"trajectories": trajectories}
        return trace_xy({**series, "identification": analysis})

    def model_state(self, task, latest=None):
        from motion_predict import _physics_environment
        from motion_refinement import adoptable
        if not task.enabled or task.id == "curve_tracking":
            return dict(current=None, candidates=[], status="nominal", profile=None)
        candidates = []
        result = dict(current=None, candidates=candidates, status="nominal", profile=None)
        entries = self.series(task)
        latest = latest or (entries[0] if entries else None)
        profile = None
        try:
            index = motion_model.read_index(self.store)
            profiles = motion_model.profiles(self.store, index)
            config = read(self.store / "motion-session.json", {})
            if latest:
                jobs = jobs_for(self.store, latest["id"])
                scope = next((j["inspection"]["identity"] for j in reversed(jobs)
                              if j.get("inspection", {}).get("identity", {}).get("drive_tag")), config)
                current = motion_model.resolve(self.store, latest["condition"], latest.get("body"), scope)
                if current:
                    profile = {"scope": {key: scope[key] for key in motion_model.SCOPE_FIELDS if scope.get(key) is not None},
                               "condition": latest["condition"], "body": latest.get("body")}
            else:
                current = None
            if not latest and profiles:
                match = next((row for row in reversed(profiles) if task.real_condition_filter(row["condition"])), None)
                if match:
                    profile = {k: match[k] for k in ("scope", "condition", "body")}
                    current = motion_model.read_model(self.store, match["version"])
            if current:
                env, missing = _physics_environment()
                hashes = motion_model.artifact_hashes(current)
                if any(hashes.values()) and (missing or any(
                    hashes.get(key) and self._digest(path) != hashes[key]
                    for key, path in zip(("usd", "library"), env[1:]))):
                    result.update(status="mismatch", reason="Local simulator artifacts do not match the adopted model. Nominal fallback.")
                else:
                    result["status"] = "resolved"
                result["current"] = self._public_model(current)
                result["profile"] = profile
        except (OSError, ValueError, KeyError, TypeError):
            result.update(status="unresolved", reason="The adopted model could not be resolved.")
        for row in entries[:12]:
            directory = self.store / "motion-series" / row["id"]
            nightly = read(directory / "nightly.json", {})
            if nightly.get("phase") == "done":
                model = adoptable(self.store, directory)
                if model:
                    candidates.append({"series_id": row["id"], **self._public_model(model)})
        for path in sorted((self.store / "model-refinement/candidates").glob("*/model.json")):
            model = read(path)
            if model:
                candidates.append(self._public_model(model))
        for path in sorted((self.store / "model-refinement/candidates").glob("*/candidate.json")):
            if read(path, {}).get("status") == "candidate":
                candidates.append({"version": path.parent.name})
        return result

    @staticmethod
    def _digest(path):
        with path.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest()

    @staticmethod
    def _public_model(model):
        return {"version": model.get("version"), "accepted": model.get("accepted"),
                "artifact_sha256": motion_model.artifact_hashes(model),
                "parameters": motion_model.physical_parameters(model),
                "scope": {key: model.get("scope", {}).get(key) for key in motion_model.SCOPE_FIELDS},
                "verified": model.get("verified", [])}

    def field_checks(self, task):
        rows = [read(path) for path in sorted((self.store / "field-checks" / task.id).glob("*.json"), reverse=True)]
        return [row for row in rows if row and row.get("task") == task.id]

    def trend(self, task, entries, fields, model):
        points = {}
        for night in reversed(entries):
            ps = night["summary"].get("drift", {}).get("points", [])
            for point in ps:
                if not point.get("night"):
                    continue
                key = (point["night"], point.get("direction"), point.get("holdout_id"), point.get("model_ver"))
                points[key] = {"date": point["night"], "model_ver": point.get("model_ver"),
                               "holdout_id": point.get("holdout_id"), "direction": point.get("direction"),
                               **task.trend_adapter(point)}
            if any(point.get("night") == night["date"] for point in ps):
                continue
            row = best_round(night["pdca"])
            if row and number(row["evaluation"].get("objective")):
                plan = row["plan"]
                mf = night["manifest"]
                direction = plan.get("parameters", {}).get("direction") or plan["choice"].split("/")[0]
                initial = row["evaluation"].get("comparisons", {}).get("cross_track", {})
                # The Optuna objective is a signed delta. Keep it separate from absolute holdout scores.
                key = (night["date"], direction, None, mf.get("model_ver"))
                points[key] = {"date": night["date"], "direction": direction, "model_ver": mf.get("model_ver"),
                               "holdout_id": None, "objective": row["evaluation"]["objective"],
                               "baseline": None, "candidate": None, "pairs": initial.get("valid_pairs")}
        for point in points.values():
            night = next((n for n in entries if n["date"] == point["date"]), None)
            if night:
                floor = night["pdca"].get("aa_noise_floor_m", {}).get(point.get("direction"))
                factor = night["contract"].get("aa_noise_multiplier", 2)
                if number(floor) and number(factor):
                    point["noise"] = floor * factor
        adoption = set()
        for path in (self.store / "model-refinement").glob("*/model.json"):
            if not re.fullmatch(r"[0-9a-f]{12}", path.parent.name):
                continue
            item = read(path, {})
            if item.get("accepted") and task.real_condition_filter(item.get("condition", {})):
                adopted = day(item["accepted"])
                if adopted:
                    adoption.add(adopted)
        if model.get("current") and model["current"].get("accepted"):
            adopted = day(model["current"]["accepted"])
            if adopted:
                adoption.add(adopted)
        return {"points": sorted(points.values(), key=lambda point: point["date"]),
                "adoptions": sorted(adoption),
                "field": [{"date": day(row["created"]), "value_mm": row.get("trend_mm"), "result": row["result"]}
                          for row in fields if number(row.get("trend_mm")) and day(row.get("created"))]}

    @staticmethod
    def candidate(entries):
        for night in entries:
            pdca = night["pdca"]
            if pdca.get("status") != "validated":
                continue
            for row in reversed(pdca.get("rounds", [])):
                plan, evaluation = row["plan"], row["evaluation"]
                if plan.get("action") == "validate" and evaluation.get("passed"):
                    return {"night": night["date"], "choice": plan["choice"],
                            "parameters": plan.get("parameters", {}), "ctrl_ver": evaluation.get("ctrl_ver"),
                            "recorded_at": row.get("completed_at") or evaluation.get("completed_at"),
                            "improvement_m": evaluation.get("comparisons", {}).get(
                                "cross_track", {}).get("mean_delta", {}).get("peak_lateral_m")}
        return None

    def overview(self, task):
        entries = self.nights(task)
        values = self.series(task)
        series = [self.series_stats(row) for row in values]
        recorded_index = next((i for i, row in enumerate(series) if row["valid"]), 0)
        recent = values[recorded_index] if values else None
        model = self.model_state(task, recent)
        fields = self.field_checks(task)
        candidate = self.candidate(entries)
        latest = entries[0] if entries else {}
        status = latest.get("pdca", {})
        plan = read_plan(self.plan_path)
        chosen = plan.get("task_id") == task.night_task_id
        queued = plan["enabled"] and chosen
        assessed = next((row for row in fields if candidate and
                         all(row.get(key) == candidate[key] for key in ("night", "choice", "ctrl_ver"))), None)
        newer_problem = bool(assessed and latest and latest["date"] > assessed["night"] and
                             latest["pdca"].get("status") in ("failed", "rejected", "no_candidate", "deadline_reached"))
        metrics = series[recorded_index]["metrics"] if series else {}
        errors = {axis: {"value": metrics.get(key, {}).get("error"), "limit": task.refit_threshold[axis]}
                  for axis, key in AXES.items()}
        endpoints_exceed = any(number(row["value"]) and abs(row["value"]) > row["limit"] for row in errors.values())
        xy = [errors[axis]["value"] for axis in ("x", "y")]
        if all(number(value) for value in xy):
            endpoints_exceed |= math.hypot(*xy) > max(task.refit_threshold["x"], task.refit_threshold["y"])
        model_version = (model.get("current") or {}).get("version")
        accepted_at = moment((model.get("current") or {}).get("accepted"))
        new_runs = bool(series and moment(series[recorded_index]["last_run"]) > accepted_at
                        and recent["id"] not in (model.get("current") or {}).get("verified", [])
                        and not (assessed and assessed["result"] == "pass" and assessed["series_id"] == recent["id"]))
        latest_comparison = next((comparison for raw in values
                                  if (comparison := read(self.store / "motion-series" / raw["id"] / "nightly.json"))), {})
        model_explicit_missing = False
        if task.enabled and queued and plan.get("model_ver") not in (None, "nominal"):
            try:
                self.check_night_model(plan)
            except (OSError, ValueError, KeyError, TypeError):
                model_explicit_missing = True
                model["night_issue"] = "The reserved model is unavailable or incompatible with the Lab inputs."
        fact = {
            "stuck": task.enabled and (status.get("status") == "failed" or
                any(row.get("trigger") in ("plateau", "repeated_validation_failure") and not row.get("resolved")
                    for row in status.get("diagnostics", [])) or latest_comparison.get("phase") == "error"
                or model["status"] in ("unresolved", "mismatch") or model_explicit_missing
                or (status.get("status") == "deadline_reached" and not status.get("rounds"))),
            "refit": task.enabled and (not model_version or new_runs or (
                ((recent or {}).get("simulation") or {}).get("model_version") == model_version and
                endpoints_exceed)),
            "field_pending": bool(candidate and not assessed),
            "ready": queued and model["status"] == "resolved" and not self.frozen(),
            "good": bool(assessed and assessed["result"] == "pass" and not newer_problem),
            "schedule": f"Starts 00:00 · {plan['duration_minutes']/60:g} h",
        }
        next_date = self.now.astimezone(TOKYO).date() + timedelta(days=1)
        alignment = (chosen and task.id == "curve_tracking" and
                     plan.get("field_alignment_on") == next_date.isoformat())
        if task.id == "curve_tracking":
            fact.update(refit=False, ready=queued)
            if alignment:
                fact["schedule"] += " · Field alignment · cbc11e52"
            elif chosen and plan.get("search_engine") == "robust":
                fact["schedule"] += " · Robust control · 2 m/s"
        return {"task": task.id, "title": task.title, "enabled": task.enabled, "metric": task.metric,
                "verdict": verdict(fact), "nights": entries, "series": series, "model": model,
                "comparison": {"errors": errors, **self.traces(recent)}, "candidate": candidate, "field": fields,
                "trend": self.trend(task, entries, fields, model), "plan": plan, "field_alignment": alignment, "next_freeze": self.frozen(),
                "stages": {"Real": self._stage("done" if any(row["valid"] for row in series) else
                                               "running" if recent and recent.get("sim_phase") == "running" else
                                               "error" if recent and recent.get("sim_phase") == "error" else "idle",
                                               recent and recent.get("created")),
                           "Sim": self._stage("done" if model["status"] == "resolved" else
                                              "error" if model["status"] in ("mismatch", "unresolved") else
                                              "running" if latest_comparison.get("phase") in ("queued", "running")
                                              else "idle", (model.get("current") or {}).get("accepted")),
                           "Night": self._stage("error" if status.get("status") == "failed" else
                                                "running" if latest.get("summary", {}).get("status") == "running" or
                                                (latest.get("manifest") and not latest.get("summary")) else
                                                "done" if latest else "idle", latest.get("date")),
                           "Field": self._stage("error" if assessed and assessed["result"] == "reject" else
                                                "done" if assessed else "idle", assessed and assessed.get("created"))}}

    @staticmethod
    def _stage(status, date):
        return {"status": status, "date": day(date) if date else None}

    def tasks(self):
        result = []
        for task in TASKS.values():
            info = self.overview(task) if task.enabled else None
            points = info["trend"]["points"] if info else []
            comparable = [row for row in points if number(row.get("candidate"))]
            tail = comparable[-1] if comparable else {}
            key = lambda point: (point.get("model_ver"), point.get("holdout_id"), point.get("direction"))
            spark = [p["candidate"] * 1000 for p in comparable if key(p) == key(tail)]
            result.append(dict(task=task.id, title=task.title, enabled=task.enabled,
                               verdict=info["verdict"] if info else verdict({}), latest_mm=spark[-1] if spark else None,
                               sparkline=spark))
        return result
