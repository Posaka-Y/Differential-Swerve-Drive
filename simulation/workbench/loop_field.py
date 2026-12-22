"""Evaluate a recorded field series using immutable local log results."""
from datetime import timezone
import fcntl
from statistics import mean

from loop_status import SERIES, jobs_for, moment, number, read
from task_registry import get_task


def evaluate_straight(series, job_root, thresholds):
    data = []
    peaks = []
    modes = set()
    for job in jobs_for(job_root.parent, series["id"]):
        inspection = job.get("inspection", {})
        if job.get("result", {}).get("outcome") != "completed" or not inspection.get("valid_for_repeats", True):
            continue
        report = read(job_root / job["id"] / "evaluation.json", {})
        if not report:
            raise ValueError("The recorded run has no evaluated trajectory")
        localization = report.get("field_localization")
        if localization is not None:
            modes.add("field_localization")
            if not localization.get("reference"):
                raise ValueError("Field localization requires a recorded trajectory reference")
            row = {"position_rmse_mm": localization.get("position_rmse_mm"),
                   "yaw_rmse_deg": localization.get("yaw_rmse_deg")}
        else:
            modes.add("u_platform_return")
            trials = [item for item in report.get("trials", []) if item.get("completed") and not item.get("outbound_only")]
            if len(trials) != 1:
                raise ValueError("Select a completed outbound-and-return capture")
            sources = trials[0]["legs"]
            out = sources["out"]["sources"]
            back = sources["back"]["sources"]
            if not all(number(leg.get("lidar", {}).get("settled_endpoint", {}).get("lateral_mm")) for leg in (out, back)):
                raise ValueError("The round trip requires settled LiDAR and F405 records")
            outbound = out["f405"]["settled_endpoint"]
            returned = back["f405"]["settled_endpoint"]
            row = {"return_x_mm": returned.get("along_mm"), "return_y_mm": returned.get("lateral_mm"),
                   "return_yaw_deg": returned.get("heading_deg"), "distance_error_mm": outbound.get("along_error_mm")}
            peak = out["f405"].get("max_abs_lateral_mm")
            if number(peak):
                peaks.append(peak)
        if not all(number(value) for value in row.values()):
            raise ValueError("The recorded run is missing evaluation measurements")
        if localization is not None and any(value < 0 for value in row.values()):
            raise ValueError("Invalid recorded localization error")
        data.append(row)
    if not data or len(modes) != 1:
        raise ValueError("Select a completed series with one evaluation mode")
    limits = ({"position_rmse_mm": thresholds["x"], "yaw_rmse_deg": thresholds["yaw"]} if "field_localization" in modes else
              {target: thresholds[source] for target, source in (("return_x_mm", "x"), ("return_y_mm", "y"),
               ("return_yaw_deg", "yaw"), ("distance_error_mm", "distance"))})
    measured = {key: max((row[key] for row in data), key=abs) for key in limits}
    return {"evaluation_mode": modes.pop(), "measured": measured, "thresholds": limits, "completed": len(data),
            "trend_mm": mean(peaks) if len(peaks) == len(data) else None,
            "result": "pass" if all(abs(measured[key]) <= limit for key, limit in limits.items()) else "reject"}


def save_field_check(loop, payload):
    from motion_nightly import _write

    if not isinstance(payload, dict) or not {"series_id"} <= payload.keys() <= {"task", "series_id"}:
        raise ValueError("Select a recorded series. Measurements are read from logs.")
    task = get_task(payload.get("task", "straight_course"))
    if not task.enabled or not task.field_evaluator:
        raise ValueError("Field checks are not available for this task")
    series_id = payload["series_id"]
    if not isinstance(series_id, str) or not SERIES.fullmatch(series_id):
        raise ValueError("Select a recorded series")
    candidate = loop.candidate(loop.nights(task))
    if not candidate:
        raise ValueError("No validated night candidate")
    directory = loop.store / "field-checks" / task.id
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        existing = next((row for row in loop.field_checks(task) if row["series_id"] == series_id
                         and all(row.get(key) == candidate[key] for key in ("night", "choice", "ctrl_ver"))), None)
        if existing:
            return existing
        series = next((entry for entry in loop.series(task) if entry["id"] == series_id), None)
        if series is None:
            raise ValueError("The recorded series does not match this task")
        started = moment(candidate.get("recorded_at") or candidate["night"]+"T00:00:00+09:00")
        if not moment(series.get("created")) or moment(series["created"]) < started:
            raise ValueError("Select a series recorded after the night candidate")
        jobs = jobs_for(loop.store, series_id)
        direction = candidate["parameters"].get("direction", candidate["choice"].split("/")[0])
        canonical = lambda value: "reverse" if value == "backward" else value
        if canonical(series["condition"].get("direction")) != canonical(direction):
            raise ValueError("The recorded direction does not match the night candidate")
        completed = [job for job in jobs if job.get("result", {}).get("outcome") == "completed"
                     and job.get("inspection", {}).get("valid_for_repeats", True)]
        versions = {job.get("request", {}).get("ctrl_ver") or job.get("inspection", {}).get("identity", {}).get("ctrl_ver")
                    or series.get("ctrl_ver") for job in completed}
        if versions - {None, candidate["ctrl_ver"]}:
            raise ValueError("The recorded control version does not match the candidate")
        evaluation = task.field_evaluator(series, loop.store / "motion", task.refit_threshold)
        now = loop.now.astimezone(timezone.utc)
        record = {"schema_version": 1, "task": task.id, **candidate, "series_id": series_id, **evaluation,
                  "control_version_verified": bool(candidate["ctrl_ver"]) and versions == {candidate["ctrl_ver"]},
                  "created": now.isoformat()}
        _write(directory / (now.strftime("%Y%m%dT%H%M%S%fZ")+".json"), record)
        return record
