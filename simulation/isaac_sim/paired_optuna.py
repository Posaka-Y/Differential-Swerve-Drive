"""Ask and tell Optuna using reference pairs committed by the F405 worker."""

from dataclasses import dataclass
import json
import time

import optuna
from optuna.trial import TrialState

from straight_f405_drive_trials import write_json
from straight_optuna import ANCHORS, assess, cases


@dataclass(frozen=True)
class Pair:
    phase: str
    number: int
    blend: float
    lane: int
    case: dict


class PairedOptuna:
    def __init__(self, directory, db, deadline, seed, cap=24):
        self.directory, self.db, self.seed, self.cap = directory, db, seed, cap
        directory.mkdir(parents=True, exist_ok=True)
        metadata = directory / "plan.json"
        self.train, self.check = cases(False, False), cases(True, False)
        settings = dict(train=self.train, holdout=self.check, seed=seed, trials=cap)
        if metadata.exists():
            plan = json.loads(metadata.read_text())
            self.cutoff = plan.pop("cutoff")
            if plan != settings:
                raise ValueError("Paired Optuna conditions changed on resume")
        else:
            self.cutoff = min(time.time()+45*60, deadline)
            write_json(metadata, dict(settings, cutoff=self.cutoff))
        self.study = optuna.create_study(study_name="f405-paired-steering", direction="minimize",
            storage=f"sqlite:///{directory / 'study.sqlite3'}", load_if_exists=True)
        self.selection = directory / "selection.json"
        self.summary = directory / "summary.json"
        self.finished = self.summary.exists() and json.loads(self.summary.read_text())["status"] == "completed"

    def rows(self, phase, number):
        return [(json.loads(a), json.loads(b)) for a, b in self.db.execute(
            "SELECT base_json,candidate_json FROM optuna_pairs WHERE phase=? AND trial_number=? ORDER BY lane",
            (phase, number))]

    def result(self, phase, number):
        base, candidate = zip(*self.rows(phase, number), strict=True)
        return assess(candidate, base), assess(base, base)

    def reconcile(self):
        for pending in self.study.get_trials(states=(TrialState.RUNNING,)):
            if "blend" not in pending.params:
                self.study.tell(pending.number, state=TrialState.FAIL)
            elif len(self.rows("train", pending.number)) == len(self.train):
                result, stock = self.result("train", pending.number)
                self.study.tell(pending.number, result["score"] - stock["score"] + 1000*len(result["regressions"]))
        return self.study.get_trials(states=(TrialState.COMPLETE,))

    def publish(self, complete, status, **extra):
        pair_count, extra_runs = self.db.execute(
            "SELECT count(*), count(candidate_trace) FROM optuna_pairs").fetchone()
        best = min(complete, key=lambda item: item.value) if complete else None
        write_json(self.summary, dict(status=status, paired_groups=pair_count, extra_runs=extra_runs,
                                      completed_trials=len(complete), planned_trials=self.cap,
                                      best_blend=best.params["blend"] if best else None,
                                      recent_trials=[dict(number=t.number, blend=t.params["blend"],
                                                          **self.result("train", t.number)[0])
                                                     for t in complete[-5:]], **extra))
        self.finished = status == "completed"

    def next(self):
        if self.finished:
            return None
        complete = self.reconcile()
        pending = self.study.get_trials(states=(TrialState.RUNNING,))
        # Finish a started eight-case comparison when possible before choosing the holdout.
        if time.time() >= self.cutoff:
            self.publish(complete, "completed", accepted=False, reason="time_limit")
            return None
        if self.selection.exists() or (not pending and (len(complete) >= self.cap or time.time() >= self.cutoff-240)):
            if self.selection.exists():
                pick = json.loads(self.selection.read_text())
            else:
                acceptable = [t for t in complete if t.params["blend"] and t.value < 0
                              and not self.result("train", t.number)[0]["regressions"]]
                best = min(acceptable, key=lambda t: t.value) if acceptable else None
                pick = {"number": best.number, "blend": best.params["blend"]} if best else None
                write_json(self.selection, pick)
            if pick is None:
                self.publish(complete, "completed", accepted=False, reason="no_eligible_training_candidate")
                return None
            lane = len(self.rows("holdout", pick["number"]))
            if lane == len(self.check):
                result, stock = self.result("holdout", pick["number"])
                self.publish(complete, "completed", accepted=result["score"] < stock["score"] and not result["regressions"],
                             holdout=dict(stock=stock, candidate=result, **pick))
                return None
            self.publish(complete, "holdout", candidate_blend=pick["blend"])
            return Pair("holdout", pick["number"], pick["blend"], lane, self.check[lane])

        if pending:
            item = pending[0]
            number, blend = item.number, item.params["blend"]
        else:
            index = len(complete)
            if index < len(ANCHORS) and not self.study.get_trials(states=(TrialState.WAITING,)):
                self.study.enqueue_trial({"blend": ANCHORS[index]})
            self.study.sampler = optuna.samplers.TPESampler(seed=(self.seed+index) % (2**32),
                                                           n_startup_trials=len(ANCHORS))
            item = self.study.ask()
            number, blend = item.number, item.suggest_float("blend", 0., 1.)
        lane = len(self.rows("train", number))
        self.publish(complete, "running", candidate_blend=blend, current_trial=number, current_paired_cases=lane)
        return Pair("train", number, blend, lane, self.train[lane])

    def record(self, group, pair, stock, result, trace):
        self.db.execute("INSERT INTO optuna_pairs VALUES (?,?,?,?,?,?,?)",
                        (group, pair.phase, pair.number, pair.lane, json.dumps({**pair.case, **stock}, allow_nan=False),
                         json.dumps({**pair.case, **result}, allow_nan=False), trace))
