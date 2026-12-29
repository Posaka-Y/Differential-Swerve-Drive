"""SimSync loop task definitions independent of HTTP and HTML."""
from dataclasses import dataclass, field
from typing import Callable


def straight_condition(condition):
    return (condition.get("motion") == "translate" and condition.get("mode") == "distance"
            and condition.get("distance_m") == 3 and condition.get("rpm") == 120
            and condition.get("direction") in ("forward", "backward", "reverse"))


def straight_trend(point):
    return {"baseline": point.get("initial_score_m"), "candidate": point.get("candidate_score_m")}


def translate_condition(condition):
    return condition.get("motion") == "translate" and condition.get("direction") in (
        "forward", "backward", "left", "right", "forward_left", "forward_right",
        "backward_left", "backward_right")


def straight_field(series, job_root, thresholds):
    from loop_field import evaluate_straight
    return evaluate_straight(series, job_root, thresholds)


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    night_task_id: str | None = None
    metric: str = "Mean peak lateral error"
    refit_threshold: dict = field(default_factory=lambda: {"x": 10, "y": 10, "yaw": 1.0, "distance": 10})
    real_condition_filter: Callable = lambda condition: False
    trend_adapter: Callable = straight_trend
    field_evaluator: Callable | None = None
    enabled: bool = False


TASKS = {task.id: task for task in (
    Task("straight_course", "Straight 3 m", "straight_course", real_condition_filter=straight_condition,
         field_evaluator=straight_field, enabled=True),
    Task("translate_8dir", "Translate 8-dir", "translate_8dir", metric="Worst cross-track error",
         real_condition_filter=translate_condition),
    Task("spin", "Spin"),
    Task("curve_tracking", "Curve Tracking", "curve_tracking", metric="Cross-track RMS", enabled=True),
    Task("localization", "Localization (offline)"),
    Task("ball_pickup", "Ball Pickup"),
)}


def get_task(task_id):
    if not isinstance(task_id, str) or task_id not in TASKS:
        raise ValueError("Unknown task")
    return TASKS[task_id]
