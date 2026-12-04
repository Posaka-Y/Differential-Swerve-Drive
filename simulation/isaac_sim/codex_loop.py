"""Have Codex select bounded simulation probes for a saved Optuna policy."""

import argparse
from contextlib import closing
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from drive import start_app
from rl_optuna import COMMANDS, Policy, SCALES, episode, provenance, write_json


def read_json(path):
    return json.loads(path.read_text())


def study_trials(database):
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as connection:
        rows = connection.execute(
            """SELECT trials.trial_id, trials.number, trial_values.value
               FROM trials JOIN trial_values USING (trial_id)
               WHERE trials.state = 'COMPLETE' AND trial_values.objective = 0
               ORDER BY trials.number DESC LIMIT 20"""
        ).fetchall()
        return [
            {"trial": number, "validation_score": score, "params": dict(connection.execute(
                "SELECT param_name, param_value FROM trial_params WHERE trial_id = ?", (trial_id,)
            ))}
            for trial_id, number, score in rows
        ]


def probe_candidates(report):
    validation = report["validation"]["baseline"]["cases"]
    previous_holdout = report["holdout"]["baseline"]["cases"]
    pairs = [
        (base, other)
        for base in validation for other in previous_holdout
        if not base["failed"] and not other["failed"]
        and base["axis"] == other["axis"]
        and base["setpoint"] * other["setpoint"] < 0
        and base["friction"] is not None and other["friction"] is not None
        and base["friction"] != other["friction"]
    ]
    if not pairs:
        raise ValueError("Source study needs opposite-direction cases at different friction coefficients")
    base, other = max(pairs, key=lambda pair: pair[0]["score"])
    return {
        "friction_only": {"axis": base["axis"], "setpoint": base["setpoint"], "friction": other["friction"]},
        "direction_only": {"axis": base["axis"], "setpoint": -base["setpoint"], "friction": base["friction"]},
    }


def choose_probe(diagnostics, candidates, history):
    schema = {
        "type": "object",
        "properties": {
            "probe": {"type": "string", "enum": list(candidates)},
            "reason": {"type": "string"},
        },
        "required": ["probe", "reason"],
        "additionalProperties": False,
    }
    context = {"study": diagnostics, "available_probes": candidates, "previous_probes": history}
    prompt = (
        "Choose the most informative remaining Isaac Sim probe. The saved policy and simulator "
        "stay fixed. The old holdout is diagnostic data for this loop. Explain in Japanese what "
        "the chosen comparison tests, citing a result from the supplied data. Use only this JSON. "
        "Return the selected key and a short reason.\n" + json.dumps(context, allow_nan=False)
    )
    proposal = run_codex(prompt, schema)
    if (type(proposal) is not dict or proposal.keys() != {"probe", "reason"}
            or type(proposal["probe"]) is not str or proposal["probe"] not in candidates
            or type(proposal["reason"]) is not str or not 1 <= len(proposal["reason"].strip()) <= 1000):
        raise ValueError("Codex returned a proposal outside the allowed experiment set")
    return proposal


def run_codex(prompt, schema, *, timeout=180):
    with TemporaryDirectory(prefix="dsd-codex-") as directory:
        work = Path(directory)
        write_json(work / "schema.json", schema)
        env = os.environ.copy()
        for name in ("OPENAI_API_KEY", "CODEX_API_KEY"):
            env.pop(name, None)
        completed = subprocess.run(
            ["codex", "-a", "never", "exec", "--sandbox", "read-only", "--ephemeral",
             "--ignore-user-config", "--skip-git-repo-check", "--output-schema", "schema.json",
             "--output-last-message", "proposal.json", "-"],
            cwd=work, env=env, input=prompt, text=True, capture_output=True, timeout=timeout,
        )
        if completed.returncode:
            # stdout and stderr can include the prompt and model events.
            error = completed.stderr.lower()
            category = next((hint for hint in ("not logged in", "rate limit", "usage limit", "sandbox", "401")
                             if hint in error), "see codex login status and CLI availability")
            raise RuntimeError(f"Codex exited {completed.returncode} ({category})")
        return read_json(work / "proposal.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True, help="directory from rl_optuna.py")
    parser.add_argument("--output", type=Path, required=True, help="new directory for proposal and results")
    parser.add_argument("--rounds", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    study_dir = args.study.resolve(strict=True)
    report = read_json(study_dir / "report.json")
    artifact = read_json(study_dir / "best-policy.json")
    settings = report["provenance"]
    if artifact["trial"] != report["best_trial"] or artifact["scales"] != list(SCALES):
        raise ValueError("Policy does not match the selected Optuna trial or action scales")
    bench = SimpleNamespace(
        usd=Path(settings["model"]), library=Path(settings["controller"]),
        duration=settings["duration_s"], stop=settings["stop_s"], seed=settings["seed"],
        episodes=settings["training_episodes"], quick=settings["quick"],
        friction=settings["friction"], holdout_friction=settings["holdout_friction"],
    )
    candidates = probe_candidates(report)
    for case in candidates.values():
        limit = 0.6 if case["axis"] == "yaw" else 0.2
        if not (0 < abs(case["setpoint"]) <= limit and math.isfinite(case["friction"])
                and case["friction"] >= 0):
            raise ValueError("Probe exceeds the existing simulation bench range")
    diagnostics = {key: report[key] for key in ("best_trial", "best_params", "validation")}
    diagnostics["previous_diagnostic_holdout"] = report["holdout"]
    diagnostics["recent_trials"] = study_trials(study_dir / "study.sqlite3")
    output = args.output.resolve()
    output.mkdir(parents=True)
    history = []
    policy = Policy(artifact["policy"])
    app = None
    try:
        for number in range(1, args.rounds + 1):
            proposal = choose_probe(diagnostics, candidates, history)
            case = candidates.pop(proposal["probe"])
            record = {**proposal, "case": case, "source_trial": report["best_trial"]}
            write_json(output / f"proposal-{number}.json", record)
            if app is None:
                app = start_app()
                # Kit must load its bundled USD bindings before provenance imports pxr.
                if provenance(bench) != settings:
                    raise ValueError("The study used different assets or simulator code")
            scenario = (COMMANDS.index(case["axis"]), case["setpoint"])
            record["baseline"] = episode(bench, scenario, friction=case["friction"])
            record["policy"] = episode(bench, scenario, policy, friction=case["friction"])
            history.append(record)
            write_json(output / "results.json", history)
    finally:
        if app is not None:
            app.close()
    print(f"Saved {len(history)} paired comparisons to {output}", flush=True)


if __name__ == "__main__":
    main()
