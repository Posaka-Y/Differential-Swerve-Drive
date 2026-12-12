"""Persistent Optuna ask/tell adapter for nightly TaskSpec parameter spaces."""

from hashlib import sha256
import json


def parameter_key(parameters):
    return json.dumps(parameters, sort_keys=True, separators=(",", ":"))


class OptunaSearch:
    def __init__(self, path, task, seed):
        import optuna

        distributions = {}
        for name, field in task.parameter_space.items():
            kind = field["type"]
            if kind == "choice":
                distributions[name] = optuna.distributions.CategoricalDistribution(field["values"])
            elif kind == "integer":
                distributions[name] = optuna.distributions.IntDistribution(
                    field["min"], field["max"], step=field.get("step", 1))
            elif kind in ("float", "continuous"):
                distributions[name] = optuna.distributions.FloatDistribution(
                    field["min"], field["max"], step=field.get("step"))
            else:
                raise ValueError(f"Unsupported Optuna parameter type: {kind}")
        self.optuna = optuna
        self.distributions = distributions
        self.seed = seed
        self.study = optuna.create_study(storage=f"sqlite:///{path.resolve()}", study_name=task.task_id,
                                         direction="minimize", load_if_exists=True)
        definition = {name: optuna.distributions.distribution_to_json(item)
                      for name, item in distributions.items()}
        existing = self.study.user_attrs.get("parameter_space")
        if existing is not None and existing != definition:
            raise ValueError("Optuna study parameter space changed")
        if existing is None:
            self.study.set_user_attr("parameter_space", definition)

    def suggest(self, *, allowed=None, excluded=()):
        state = self.optuna.trial.TrialState
        trials = self.study.get_trials(deepcopy=False)
        blocked = {parameter_key(p) for p in excluded}
        blocked.update(parameter_key(trial.params) for trial in trials if trial.state == state.COMPLETE)
        allowed_by_key = None if allowed is None else {parameter_key(p): p for p in allowed}

        def usable(params):
            key = parameter_key(params)
            return (params.keys() == self.distributions.keys() and key not in blocked
                    and (allowed_by_key is None or key in allowed_by_key))

        for trial in trials:
            if trial.state == state.RUNNING:
                if usable(trial.params):
                    return trial.number, trial.params
                self.study.tell(trial.number, state=state.FAIL, skip_if_finished=True)
        for offset in range(12):
            # Derive the RNG seed from persistent trial numbers so a process restart is reproducible.
            self.study.sampler = self.optuna.samplers.TPESampler(
                seed=(self.seed + len(trials) + offset) % 2**32, n_startup_trials=2, multivariate=True)
            trial = self.study.ask(self.distributions)
            if usable(trial.params):
                return trial.number, trial.params
            self.study.tell(trial, state=state.FAIL)
        available = sorted(allowed_by_key.keys() - blocked) if allowed_by_key is not None else []
        if available:
            self.study.enqueue_trial(allowed_by_key[available[0]])
            trial = self.study.ask(self.distributions)
            return trial.number, trial.params
        raise ValueError("Optuna could not propose an untested candidate")

    def __call__(self, context, actions, rounds):
        choices = {action.split(":", 1)[1] for action in actions if action.startswith("explore:")}
        options = (context or {}).get("options")
        eligible = {name: options[name] for name in sorted(choices)} if options is not None else None
        trial, parameters = self.suggest(allowed=None if eligible is None else eligible.values(),
                                         excluded=[row["plan"]["parameters"] for row in rounds
                                                   if "parameters" in row["plan"]])
        choice = (next(name for name, value in eligible.items() if value == parameters)
                  if eligible is not None else sha256(parameter_key(parameters).encode()).hexdigest()[:12])
        return {"action": "explore", "choice": choice, "parameters": parameters, "trial_number": trial,
                "hypothesis": "Optuna TPEが選んだ候補", "prediction": "固定契約に従い基準との差を測定する。"}

    def observe(self, plan, objective):
        if "trial_number" in plan:
            self.study.tell(plan["trial_number"], objective, skip_if_finished=True)
