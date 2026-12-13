"""Score course repeatability and produce compact evidence for the nightly reviews."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from math import ceil
from urllib.error import URLError

from night_review_api import DIAGNOSTIC_MODEL, REVIEW_MODEL


REVIEW_METRICS = ("peak_lateral_m", "cross_track_rms_m", "stop_error_m", "stop_time_s",
                  "peak_yaw_deg", "peak_wheel_rpm", "estimate_peak_error_m", "peak_correction_deg")


def review_metrics(values):
    return {name: round(values[name], 6) for name in REVIEW_METRICS if values.get(name) is not None}


def review_snapshot(snapshot):
    """Keep aggregate results and the measured conditions behind the main regressions."""
    if snapshot.get("profile") == "f405_validation":
        # Preserve the route and field comparisons. Per-friction guard and common-path
        # tables stay in summary.json so a failed run is not described several times.
        friction = {}
        for mu, groups in snapshot.get("by_friction", {}).items():
            if "arms" in groups:  # Legacy pilot used one group per friction.
                groups = {"all": groups}
            friction[mu] = {
                name: {"pairs": group["pairs"], "common_success": group["common_success"],
                       "arms": {arm: {k: row[k] for k in ("stops", "settle_timeouts", "worst_rpm",
                                                           "wheel_cruise_s", "cross_rms_mm") if k in row}
                                for arm, row in group["arms"].items()}}
                for name, group in groups.items()
            }
        comparison = deepcopy(snapshot["comparison"])
        for group in comparison.values():
            for row in group["arms"].values():
                guard = row.get("guard", {}).get("median", {})
                if "estimated_error_mm" in guard:
                    guard["f405_to_plan_stop_distance_mm"] = guard.pop("estimated_error_mm")
                if "odom_mm" in guard:
                    guard["f405_to_physx_distance_mm"] = guard.pop("odom_mm")
        return {**snapshot, "comparison": comparison, "by_friction": friction}
    if "course_comparison" not in snapshot:
        return snapshot
    result = {key: snapshot[key] for key in ("status", "backend", "rpm", "distance_m",
              "completed_runs", "planned_runs", "reference_gains", "model_ver", "ctrl_ver") if key in snapshot}
    result["course_comparison"] = {
        arm: {direction: {**{key: row[key] for key in ("runs", "failures")},
                         **{key: review_metrics(row.get(key, {})) for key in ("mean", "worst")}}
              for direction, row in directions.items()}
        for arm, directions in snapshot["course_comparison"].items()
    }
    result["paired_changes"] = review_comparisons(snapshot.get("paired_changes", {}))
    cases = snapshot.get("paired_conditions", [])
    worst = []
    for direction in (1, -1):
        directional = [row for row in cases if row["direction"] == direction]
        for arm in ("fixed_course", "cross_track"):
            paired = [row for row in directional if all(
                name in row["measurements"] and not row["measurements"][name].get("failed")
                for name in ("current", arm))]
            selected = {}
            for metric in ("peak_lateral_m", "stop_error_m", "peak_wheel_rpm"):
                available = [row for row in paired if all(row["measurements"][name].get(metric) is not None
                                                         for name in ("current", arm))]
                if not available:
                    continue
                row = max(available, key=lambda r: r["measurements"][arm][metric]
                          - r["measurements"]["current"][metric])
                entry = selected.setdefault((row["friction"], row["injected_steer_deg"]), {
                    **{key: row[key] for key in ("direction", "friction", "injected_steer_deg")},
                    "scenario_id": row.get("scenario_id"), "arm": arm, "worst_for": [],
                    "measurements": {name: review_metrics(row["measurements"][name]) for name in ("current", arm)}})
                entry["worst_for"].append(metric)
            worst.extend(selected.values())
    result["worst_paired_cases"] = worst
    return result


def review_comparisons(comparisons):
    return {label: {**{key: pair[key] for key in ("valid_pairs", "total_pairs", "improved_peak", "improved_rms")
                       if key in pair},
                    **{key: review_metrics(pair.get(key, {})) for key in ("mean_delta", "worst_delta")}}
            for label, pair in comparisons.items()}


def review_cycle(cycle):
    """Summarize each trial once and keep full comparison details for finalists."""
    result = {key: cycle[key] for key in ("status", "aa_noise_floor_m", "diagnostics",
              "day_validation_menu") if key in cycle}
    rounds = cycle.get("rounds", [])
    result["rounds"] = []
    result["rejection_counts"] = dict(Counter(
        reason for row in rounds for reason in row["evaluation"].get("reasons", [])))
    best = {}
    for row in rounds:
        plan, evaluation = row["plan"], row["evaluation"]
        comparisons = evaluation.get("comparisons", {})
        comparison = comparisons.get("cross_track", {})
        delta = comparison.get("mean_delta", {})
        peak = delta.get("peak_lateral_m")
        result["rounds"].append([plan.get("action"), plan.get("choice"), evaluation.get("passed"),
                                 round(peak, 6) if peak is not None else None, row.get("source")])
        if plan.get("action") != "explore" or "objective" not in evaluation:
            continue
        direction = (plan.get("choice") or "").split("/")[0]
        if direction not in best or evaluation["objective"] < best[direction]["evaluation"]["objective"]:
            best[direction] = row
    result["round_columns"] = ["phase", "candidate", "passed", "mean_peak_lateral_delta_m", "source"]
    result["details"] = [
        {"plan": row["plan"], "source": row.get("source"),
         "assessment": {key: row["evaluation"][key] for key in ("passed", "reasons", "runs",
                        "effective_min_improvement_m", "aa_noise_floor_m", "drift_point", "objective")
                        if key in row["evaluation"]},
         "comparisons": review_comparisons(row["evaluation"].get("comparisons", {}))}
        for row in rounds if any(row is candidate for candidate in best.values())
        or row["plan"].get("action") == "validate" or row is rounds[-1]]
    return result


def repeatability(reference, experiment):
    if (reference.get("ctrl_ver") is not None and experiment.get("reference_ctrl_ver") is not None
            and reference["ctrl_ver"] != experiment["reference_ctrl_ver"]):
        return {}
    scheduled = {row["scenario_id"]: row for row in reference.get("paired_conditions", [])
                 if "scenario_id" in row}
    groups = {}
    for row in experiment.get("paired_conditions", []):
        original = scheduled.get(row.get("scenario_id"))
        if original is None or any(original[key] != row[key] for key in
                                   ("direction", "friction", "injected_steer_deg")):
            continue
        direction = "forward" if row["direction"] == 1 else "reverse"
        for arm in ("fixed_course", "cross_track"):
            first, repeat = original["measurements"].get(arm), row["measurements"].get(arm)
            if first and repeat and not (first["failed"] or repeat["failed"]):
                groups.setdefault(direction, {}).setdefault(arm, []).append(
                    abs(first["peak_lateral_m"] - repeat["peak_lateral_m"]))
    return {direction: {arm: {"pairs": len(values),
                              "p95_abs_delta_m": sorted(values)[ceil(len(values) * 0.95) - 1]}
                        for arm, values in arms.items()} for direction, arms in groups.items()}


def noise_floors(rounds):
    floors = {}
    for row in rounds:
        for direction, arms in row["evaluation"].get("aa", {}).items():
            floors[direction] = max(floors.get(direction, 0), *(a["p95_abs_delta_m"] for a in arms.values()))
    return floors


def drift_point(result, plan, manifest, scenario):
    direction = plan["parameters"]["direction"]
    values = result["course_comparison"]
    initial, candidate = values["initial"][direction], values["probe"][direction]
    pair = result["paired_changes"][f"initial/probe/{'+1' if direction == 'forward' else '-1'}"]
    matched = [(row["measurements"]["initial"], row["measurements"]["probe"])
               for row in result["paired_conditions"]]
    complete = [(a, b) for a, b in matched if not (a["failed"] or b["failed"])]
    version = result["ctrl_ver"]
    return {"night": manifest["started_at"][:10], "model_ver": result["model_ver"], "ctrl_ver": version,
            "holdout_id": sha256(json.dumps(scenario, sort_keys=True).encode()).hexdigest()[:12],
            "direction": direction, "gain_deg_per_m": plan["parameters"]["lateral_gain_deg_per_m"],
            "initial_gain_deg_per_m": 25, "pairs": pair["valid_pairs"], "planned_pairs": pair["total_pairs"],
            "initial_score_m": sum(a["peak_lateral_m"] for a, _ in complete) / len(complete) if complete else None,
            "candidate_score_m": sum(b["peak_lateral_m"] for _, b in complete) / len(complete) if complete else None,
            "mean_delta_m": pair["mean_delta"].get("peak_lateral_m"),
            "initial_failures": initial["failures"], "candidate_failures": candidate["failures"]}


def diagnostic_trigger(rounds, contract):
    validations = [row for row in rounds if row["plan"]["action"] == "validate"]
    threshold = contract["diagnose_after_validation_failures"]
    if len(validations) >= threshold and all(not row["evaluation"]["passed"] for row in validations[-threshold:]):
        return "repeated_validation_failure"
    best, stalled = 0, 0
    for row in rounds:
        if row["plan"]["action"] == "explore":
            evaluation = row["evaluation"]
            value = evaluation["objective"] if evaluation["passed"] else 0
            if best - value >= contract["min_peak_lateral_improvement_m"]:
                best, stalled = value, 0
            else:
                stalled += 1
    if stalled >= contract["plateau_rounds"]:
        return "plateau"
    return None


def advise(state, key, contract, ask):
    if not key:
        return False
    rounds = state["rounds"]
    trigger = diagnostic_trigger(rounds, contract)
    updated = False
    if trigger and not any(row["trigger"] == trigger for row in state.get("diagnostics", [])):
        model = DIAGNOSTIC_MODEL
        properties = {"classification": {"type": "string", "enum":
                      ["search_space", "physical_model", "control_structure", "undetermined"]},
                      "reason": {"type": "string"}, "next_check": {"type": "string"}}
        record = {"trigger": trigger, "model": model, "round": len(rounds)}
        try:
            record.update(json.loads(ask(key,
                "夜間シムの停滞を診断する。探索範囲、物理モデル、制御構造のどこに限界があるかを"
                "実測と失敗理由から切り分け、反証できる次の比較を日本語で示す。設定値の採否は変更しない。",
                {"trigger": trigger, "measurements": review_cycle(state), "contract": contract},
                {"type": "object", "properties": properties, "required": list(properties),
                 "additionalProperties": False}, model=model, max_output_tokens=3500, timeout=90)))
        except (URLError, OSError, ValueError, TypeError) as error:
            record["error"] = type(error).__name__
        state.setdefault("diagnostics", []).append(record)
        updated = True
    if state["status"] == "validated" and "day_validation_menu" not in state:
        model = REVIEW_MODEL
        properties = {"purpose": {"type": "string"}, "steps": {"type": "array", "items": {"type": "string"}},
                      "stop_conditions": {"type": "array", "items": {"type": "string"}}}
        record = {"model": model, "status": "pending_human_validation"}
        try:
            record.update(json.loads(ask(key,
                "人が確認して翌昼に実施する3 m直進の実機試験メニューを日本語で作る。"
                "120 rpmで候補と現行を比較し、方向、距離、必要ログ、停止条件を示す。"
                "実機試験の予定であり、合格済みの実機結果として扱わない。",
                rounds[-1], {"type": "object", "properties": properties, "required": list(properties),
                             "additionalProperties": False}, model=model)))
        except (URLError, OSError, ValueError, TypeError) as error:
            record["error"] = type(error).__name__
        state["day_validation_menu"] = record
        return True
    return updated
