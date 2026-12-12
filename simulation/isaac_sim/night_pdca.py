"""Advance one persisted experiment cycle using a campaign's planner, runner and judge."""

from collections.abc import Callable
from dataclasses import dataclass
import json
import math

from night_resources import save

MAX_ATTEMPTS = 2


@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    parameter_space: dict
    scenario_builder: Callable
    proposer: Callable
    runner: Callable
    contract: dict
    judge: Callable

    def validate_parameters(self, parameters):
        if set(parameters) != set(self.parameter_space):
            raise ValueError(f"Invalid parameters for {self.task_id}")
        for name, field in self.parameter_space.items():
            value = parameters[name]
            if field["type"] == "choice":
                valid = value in field["values"]
            else:
                valid = (type(value) in (int, float) and math.isfinite(value)
                         and field["min"] <= value <= field["max"]
                         and (field["type"] != "integer" or type(value) is int))
                if valid and "step" in field:
                    steps = (value - field["min"]) / field["step"]
                    valid = math.isclose(steps, round(steps), abs_tol=1e-9)
            if not valid:
                raise ValueError(f"Invalid parameter {name} for {self.task_id}")


def record_failure(directory, state, error_type, message):
    state = state or {"status": "exploring", "rounds": []}
    state["attempts"] = state.get("attempts", 0) + 1
    state.setdefault("errors", []).append({
        "round": len(state["rounds"]) + 1, "attempt": state["attempts"],
        "type": error_type, "message": message,
    })
    if state["attempts"] >= MAX_ATTEMPTS:
        state["status"] = "failed"
    save(directory / "pdca.json", state)
    return state


def advance(directory, task, options, can_start, *, context=None, cutoff=False,
            pending=(), observe=None, accept=None, continue_validation=False):
    exploration_budget = task.contract["exploration_rounds"]
    state_file = directory / "pdca.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {
        "status": "exploring", "rounds": [],
    }
    if state["status"] in ("validated", "rejected", "no_candidate", "deadline_reached", "failed"):
        return state

    rounds = state["rounds"]
    explored = {row["plan"]["choice"]: row for row in rounds if row["plan"]["action"] == "explore"}
    checked = {row["plan"]["choice"] for row in rounds if row["plan"]["action"] == "validate"}
    queue = {row["plan"]["choice"]: row for row in (*pending, *explored.values())
             if row["evaluation"]["passed"] and row["plan"]["choice"] not in checked}
    eligible = sorted(queue, key=lambda choice: queue[choice]["evaluation"].get("objective", 0))
    available = [choice for choice in options if choice not in explored and choice not in checked] if options is not None else ["*"]
    actions = [f"validate:{choice}" for choice in eligible]
    if len(explored) < exploration_budget:
        actions += [f"explore:{choice}" for choice in available]
    if not actions:
        state["status"] = "rejected" if checked else "no_candidate"
        state.pop("pending_validation", None)
        save(state_file, state)
        return state

    path = directory / "api-probes" / f"round-{len(rounds) + 1}"
    plan_file = path / "plan.json"
    result_file = path / "summary.json"
    result = json.loads(result_file.read_text()) if result_file.exists() else {}
    if not can_start and result.get("status") != "completed":
        if cutoff:
            state["status"] = "deadline_reached"
            if continue_validation and eligible:
                state["pending_validation"] = [queue[choice] for choice in eligible]
            save(state_file, state)
        return state
    if plan_file.exists():
        plan = json.loads(plan_file.read_text())
    else:
        if result:
            raise ValueError("PDCA measurement has no saved plan")
        if continue_validation and eligible:
            choice = eligible[0]
            plan = {**queue[choice]["plan"], "action": "validate"}
            plan.pop("trial_number", None)
        else:
            plan = task.proposer(context, sorted(actions), rounds)
    fields = {"choice", "hypothesis", "prediction", "action"}
    if (not isinstance(plan, dict) or set(plan) - {"parameters", "trial_number"} != fields
            or any(not isinstance(plan[field], str) or not plan[field].strip() for field in fields)
            or ("trial_number" in plan and (type(plan["trial_number"]) is not int or plan["action"] != "explore"))
            or (f"{plan['action']}:{plan['choice']}" not in actions
                and not (plan["action"] == "explore" and "explore:*" in actions))):
        raise ValueError("Invalid PDCA experiment plan")
    parameters = (options[plan["choice"]] if options is not None else
                  queue[plan["choice"]]["plan"]["parameters"] if plan["action"] == "validate" else plan["parameters"])
    task.validate_parameters(parameters)
    if plan.get("parameters", parameters) != parameters:
        raise ValueError("PDCA parameters do not match the saved candidate")
    plan["parameters"] = parameters
    if not plan_file.exists():
        path.mkdir(parents=True, exist_ok=True)
        save(plan_file, plan)

    if result.get("status") != "completed":
        task.runner(context, path, plan)
        result = json.loads(result_file.read_text())
    if result.get("status") != "completed":
        raise ValueError("Incomplete PDCA measurement")

    evaluation = task.judge(plan, result)
    if observe is not None:
        observe(plan, evaluation)
    if accept is not None and plan["action"] == "validate" and evaluation["passed"]:
        evidence = accept(path, plan, result)
        if evidence is None:
            if cutoff:
                state["status"] = "deadline_reached"
                state["pending_validation"] = [queue[choice] for choice in eligible]
                save(state_file, state)
            return state
        evaluation.update(evidence)
    rounds.append({"plan": plan, "evaluation": evaluation,
                   "source": str(path.relative_to(directory))})
    state.pop("attempts", None)
    if plan["action"] == "validate":
        if evaluation["passed"] or not continue_validation:
            state["status"] = "validated" if evaluation["passed"] else "rejected"
        else:
            resume = len(explored) < exploration_budget and bool(available)
            state["status"] = "exploring" if len(eligible) > 1 or resume else "rejected"
    elif len(explored) >= exploration_budget - 1 and not eligible and not evaluation["passed"]:
        state["status"] = "no_candidate"
    save(state_file, state)
    return state
