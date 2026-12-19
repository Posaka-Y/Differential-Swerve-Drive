"""Read SimSync's reservation and freeze the effective plan for a Lab night."""

from datetime import date, timedelta
import fcntl
import json
from pathlib import Path
import re

from night_resources import save

REPO = Path(__file__).resolve().parents[2]
STORE = REPO / ".local/sim-real-lab"
TASKS = ("straight_course", "high_rpm_f405", "curve_tracking")
DEFAULT_PLAN = {"schema_version": 1, "enabled": True, "task_id": "straight_course",
                "duration_minutes": 360, "model_ver": None, "fw_ver": None, "search_engine": "optuna",
                "follow_up_tasks": []}


def read_plan(path, *, for_day=None):
    if not path.exists():
        return DEFAULT_PLAN.copy()
    plan = validate_plan(json.loads(path.read_text()))
    if for_day is not None and plan.get("field_alignment_on") == for_day.isoformat() and plan["enabled"]:
        # One date on the existing timer. Keep the recurring reservation intact.
        return {**plan, "task_id": "field_alignment", "search_engine": "optuna",
                "model_ver": "chassis_cbc11e52", "fw_ver": "cbc11e52", "follow_up_tasks": []}
    return plan


def validate_plan(fields):
    extra = {"model_profile", "field_alignment_on", "fixed_upper_deg_mm", "gyro_hz"}
    if not isinstance(fields, dict) or set(fields) - (DEFAULT_PLAN.keys() | extra):
        raise ValueError("Invalid night-plan.json fields")
    plan = {**DEFAULT_PLAN, **fields}
    if (type(plan["schema_version"]) is not int or plan["schema_version"] != 1
            or type(plan["enabled"]) is not bool or plan["task_id"] not in TASKS
            or plan["search_engine"] not in ("optuna", "llm", "fixed", "robust")
            or type(plan["duration_minutes"]) is not int or not 1 <= plan["duration_minutes"] <= 360
            or any(value is not None and (not isinstance(value, str) or not value.strip())
                   for value in (plan["model_ver"], plan["fw_ver"]))):
        raise ValueError("Invalid task, version or budget in night-plan.json")
    if plan["search_engine"] == "robust" and (
            plan["task_id"] != "curve_tracking" or plan["follow_up_tasks"] or
            plan["fw_ver"] not in (None, "cbc11e52") or plan["model_ver"] not in (None, "nominal")):
        raise ValueError("robust requires the cbc11e52 curve controller experiment alone")
    if "gyro_hz" in plan and (plan["search_engine"] != "robust" or type(plan["gyro_hz"]) is not int
                              or plan["gyro_hz"] not in (50, 1000)):
        raise ValueError("gyro_hz requires the robust screen and 50 or 1000 Hz")
    if "fixed_upper_deg_mm" in plan:
        pose = plan["fixed_upper_deg_mm"]
        # theta deg, Z mm, R mm, gripper mm. Only the robust control screen holds the upper body rigid.
        if (plan["search_engine"] != "robust" or not isinstance(pose, list) or len(pose) != 4
                or any(type(v) not in (int, float) or v != v for v in pose)):
            raise ValueError("fixed_upper_deg_mm needs [theta, Z, R, gripper] with the robust screen")
    if plan["search_engine"] == "fixed" and (plan["task_id"] != "curve_tracking" or plan["follow_up_tasks"]):
        raise ValueError("fixed requires curve_tracking without follow_up_tasks")
    if ("model_profile" in plan) != (plan["model_ver"] == "current"):
        raise ValueError("Selecting the current model requires a model_profile")
    if plan["model_ver"] not in (None, "nominal", "current") and not re.fullmatch(r"[a-f0-9]{12}", plan["model_ver"]):
        raise ValueError("model_ver must identify a SimSync model version")
    if plan["task_id"] in ("high_rpm_f405", "curve_tracking") and plan["model_ver"] not in (None, "nominal"):
        raise ValueError(f"{plan['task_id']} only supports the nominal model")
    if "field_alignment_on" in plan:
        day = plan["field_alignment_on"]
        if (not isinstance(day, str) or date.fromisoformat(day).isoformat() != day
                or plan["task_id"] != "curve_tracking" or plan["search_engine"] != "fixed"):
            raise ValueError("field_alignment_on needs a JST date and the fixed curve reservation")
    follow_up = plan["follow_up_tasks"]
    if (not isinstance(follow_up, list)
            or any(not isinstance(item, str) or item not in TASKS or item == plan["task_id"] for item in follow_up)
            or len(set(follow_up)) != len(follow_up)):
        raise ValueError("Invalid follow_up_tasks in night-plan.json")
    return plan


def freeze(directory, reservation, now, cutoff, build):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "run-manifest.json"
    with (directory / "run-manifest.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            return json.loads(path.read_text())
        plan = read_plan(reservation, for_day=cutoff.date())
        deadline = min(cutoff, now + timedelta(minutes=plan["duration_minutes"]))
        manifest = dict(plan, started_at=now.isoformat(), deadline=deadline.isoformat())
        if plan["enabled"]:
            manifest.update(build(plan, reservation.parent, directory, cutoff.date().toordinal()))
        save(path, manifest)
        return manifest
