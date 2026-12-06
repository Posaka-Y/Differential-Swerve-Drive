"""Share an Optuna study across the ordinary F405 workers for the entire night."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path

import optuna
from optuna.trial import TrialState

from paired_optuna import Pair
from straight_f405_drive_trials import write_json
from straight_optuna import ANCHORS, assess


class RollingOptuna:
    def __init__(self, directory, worker, db, width):
        self.directory, self.worker, self.db, self.width = directory, worker, db, width
        self.worker_dir = directory / worker
        self.worker_dir.mkdir(parents=True, exist_ok=True)
        self.block = self.plan = None
        with self.locked():
            paths = (Path(__file__), Path(__file__).with_name("straight_optuna.py"))
            design = dict(width=width, hashes={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
            design_path = directory / "design.json"
            if design_path.exists() and json.loads(design_path.read_text()) != design:
                raise ValueError("Nightly Optuna scoring version changed on resume")
            if not design_path.exists():
                write_json(design_path, design)
            self.study = optuna.create_study(
                study_name="f405-nightly-steering", direction="minimize", load_if_exists=True,
                storage=f"sqlite:///{directory / 'study.sqlite3'}",
                sampler=optuna.samplers.TPESampler(n_startup_trials=len(ANCHORS), constant_liar=True),
            )
            if not self.study.get_trials(deepcopy=False):
                for blend in ANCHORS:
                    self.study.enqueue_trial({"blend": blend})
            for path in self.worker_dir.glob("block-*.json"):
                self._complete(json.loads(path.read_text()))
            self.publish()

    @contextmanager
    def locked(self):
        with (self.directory / "study.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def report_path(self, plan):
        return self.worker_dir / f"result-{plan['block']:05d}.json"

    def publish(self):
        completed = self.study.get_trials(states=(TrialState.COMPLETE,))
        reports = [json.loads(path.read_text()) for path in sorted(
            self.directory.glob("worker-*/result-*.json"), key=lambda p: p.stat().st_mtime_ns)]
        checks = [r for r in reports if r["role"] == "validation"]
        search = [r for r in reports if r["role"] == "search"]
        eligible = [r for r in search if r["passed"] and r["blend"] != 0.]
        best = min(eligible, key=lambda r: r["delta"], default=None)
        write_json(self.directory / "summary.json", dict(
            protocol="all_regular_groups", cases_per_trial=self.width, completed_trials=len(completed),
            validation_blocks=len(checks), passed_validation_blocks=sum(r["passed"] for r in checks),
            best_training_candidate=best, recent_validations=checks[-5:]))
        return best

    def new_plan(self, block, lane):
        best = self.publish()
        if lane:
            # An upgrade in the middle of an existing nightly block cannot score missing cases.
            return dict(block=block, role="partial", number=-1, blend=0.)
        if block % 4 == 3 and best is not None:
            return dict(block=block, role="validation", number=best["number"], blend=best["blend"])
        assignment = f"{self.worker}/{block}"
        for pending in self.study.get_trials(states=(TrialState.RUNNING,)):
            owner = pending.user_attrs.get("assignment")
            if owner == assignment and "blend" in pending.params:
                return dict(block=block, role="search", number=pending.number, blend=pending.params["blend"])
            if owner is None or owner == assignment:
                # Proposals are written under this lock. An unassigned trial is from an interrupted ask.
                self.study.tell(pending.number, state=TrialState.FAIL)
        trial = self.study.ask()
        trial.set_user_attr("assignment", assignment)
        blend = trial.suggest_float("blend", 0., 1.)
        return dict(block=block, role="search", number=trial.number, blend=blend)

    def next(self, group, case):
        block, lane = divmod(group, self.width)
        if self.block != block:
            path = self.worker_dir / f"block-{block:05d}.json"
            with self.locked():
                if path.exists():
                    self.plan = json.loads(path.read_text())
                else:
                    self.plan = self.new_plan(block, lane)
                    write_json(path, self.plan)
            self.block = block
        return Pair(f"night-{self.plan['role']}-{block}", self.plan["number"], self.plan["blend"], lane, case)

    def record(self, group, pair, stock, candidate, trace):
        self.db.execute("INSERT INTO optuna_pairs VALUES (?,?,?,?,?,?,?)",
                        (group, pair.phase, pair.number, pair.lane, json.dumps({**pair.case, **stock}, allow_nan=False),
                         json.dumps({**pair.case, **candidate}, allow_nan=False), trace))

    def _complete(self, plan):
        if plan["role"] == "partial":
            return
        phase = f"night-{plan['role']}-{plan['block']}"
        rows = self.db.execute("SELECT base_json,candidate_json FROM optuna_pairs WHERE phase=? ORDER BY lane",
                               (phase,)).fetchall()
        if len(rows) != self.width:
            return
        path = self.report_path(plan)
        if path.exists():
            verified = json.loads(path.read_text())
        else:
            stock, candidate = ([json.loads(row[i]) for row in rows] for i in (0, 1))
            reference, result = assess(stock, stock), assess(candidate, stock)
            delta = result["score"] - reference["score"]
            verified = dict(plan, worker=self.worker, groups=len(rows), stock_score=reference["score"],
                            candidate_score=result["score"], delta=delta, regressions=result["regressions"],
                            passed=delta < 0 and not result["regressions"])
            write_json(path, verified)
        if plan["role"] == "search":
            self.study.tell(plan["number"], verified["delta"] + 1000*len(verified["regressions"]),
                            skip_if_finished=True)

    def after_commit(self, pair):
        if pair.lane == self.width - 1:
            with self.locked():
                self._complete(self.plan)
                self.publish()
