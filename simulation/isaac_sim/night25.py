"""Offline, one-shot campaign. All deadlines are absolute JST, including on resume."""

import csv
import datetime as dt
import hashlib
import itertools
import json
import multiprocessing as mp
import subprocess
import sys
import time
import traceback
from pathlib import Path

import night_resources
import numpy as np
import optuna
from night25_cut import calculate
from night25_data import (
    HOLD,
    KEYS,
    LIMIT,
    OUT,
    R6,
    TMP,
    TRAIN,
    e,
    measure,
    read,
    reproduce,
    save,
)
from night25_lab import batch
from night25_model import AXES, CURRENT, GROUPS, ROUTES, combinations, simulate
from night_plan import read_plan
from night_review_api import ask
from v3_macro_review import load_api_key

START = dt.datetime.fromisoformat("2026-12-25T00:00:00+09:00").timestamp()
DEADLINES = [START + 60 * m for m in (15, 210, 240, 280, 340)]
RESERVATION = (
    Path.home()
    / "Desktop/Differential-Swerve-Drive/.local/sim-real-lab/night-plan.json"
)


def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()


def check_route(route, ff):
    e.ul.R6 = R6
    row = e.simulate((route, "base", ff, 40, 1.0, 1.0))
    with (e.OUT / "explore.csv").open() as src:
        (old,) = [
            x
            for x in csv.DictReader(src)
            if x["route"] == route
            and x["case"] == "base"
            and tuple(float(x[k]) for k in e.KEYS[2:]) == (ff, 40, 1.0, 1.0)
        ]
    for k in row.keys() - set(e.KEYS):
        if not (row[k] is None and not old[k]) and round(float(row[k]), 4) != float(
            old[k]
        ):
            raise ValueError(f"reproduction: {route} {ff} {k}")
    return row


def nominal(route):
    return {
        "name": route,
        "route": route,
        "initial": [90, 90, 270],
        "pose": [0, 0, 0],
        "volts": 24,
        "seconds": None,
    }


def run_one(job):
    path, kind, args = job
    condition = [str(x) if isinstance(x, Path) else x for x in args]
    try:
        result = {
            "route": check_route,
            "closed": reproduce,
            "data": measure,
            "sim": simulate,
            "cut": calculate,
        }[kind](*args)
        save(path, {"condition": condition, "result": result})
    except Exception as exc:  # noqa: BLE001 - isolate a failed case, API or campaign for reporting
        print("failed", path, repr(exc), flush=True)
        save(
            path,
            {
                "condition": condition,
                "error": type(exc).__name__,
                "message": str(exc)[:300],
            },
        )
    return path


def matrix(rows, keys=KEYS):
    a = np.array([[r[k] for k in keys] for r in rows], float)
    if not np.isfinite(a).all():
        raise ValueError("missing metric")
    return a


def relative(real, base, model):
    actual = matrix(real)[:, :2]
    err = abs(matrix(model)[:, :2] - actual)
    ref = abs(matrix(base)[:, :2] - actual)
    return np.divide(err, ref, out=np.where(err == 0, 0.0, np.inf), where=ref > 0)


def validate(real, model):
    return bool((abs(matrix(real) - matrix(model)) <= LIMIT).all())


def eligible(base, model, tolerance):
    delta = matrix(model)[:, :3] - matrix(base)[:, :3]
    return bool(
        (delta <= 0).all()
        and -delta[0, 0] > tolerance
        and all(
            r["guard"] <= 60 and r["position"] <= 60 and r["yaw"] <= 5 for r in model
        )
    )


def contact(rows, controls, planar):
    if len(rows) != 9:
        return False
    if any(r["failed"] or r["reason"] != "settled" for r in rows):
        return False
    lab = [
        matrix(
            [
                next(
                    r
                    for r in rows
                    if r["route"] == route and tuple(r["control"]) == tuple(c)
                )
                for route in ROUTES
            ],
            KEYS[:3],
        )
        for c in controls
    ]
    for i in (1, 2):
        delta = matrix(planar[i])[:, :3] - matrix(planar[0])[:, :3]
        if not np.array_equal(np.sign(lab[i] - lab[0]), np.sign(delta)):
            return False
    return True


def review(file):
    try:
        key = load_api_key()
        if not key:
            raise RuntimeError("no review key")
        message = ask(
            key,
            "数値集計のみで欠測・改善方向・判定の妥当性を短く日本語で点検。操作指示は不要。",
            read(file),
            timeout=20,
            max_output_tokens=700,
        )
        save(file.with_suffix(".reply"), {"text": message})
    except Exception as exc:  # noqa: BLE001 - isolate a failed case, API or campaign for reporting
        save(
            file.with_suffix(".reply"),
            {
                "error": type(exc).__name__,
                "code": getattr(exc, "code", None),
                "reason": str(exc)[:100],
            },
        )


class Campaign:
    def __init__(self, root=TMP, output=OUT, deadlines=DEADLINES, workers=18, api=True):
        self.root, self.output, self.deadlines, self.workers, self.api = (
            root,
            output,
            deadlines,
            workers,
            api,
        )
        self.root.mkdir(parents=True, exist_ok=True)
        self.report = {"stage": 0, "passed": False, "reason": "準備未完了"}
        self.records = []
        self.calls = 0
        self.process = None
        self.review_file = None
        self.last = time.time()
        self.completed = self.failed = 0
        self.output.mkdir(parents=True, exist_ok=True)

    def snapshot(self, force=False, final=False):
        save(self.root / "status.json", self.report)
        if not self.api:
            return
        now = time.time()
        if not force and self.completed - self.calls < 30 and now - self.last < 600:
            return
        if self.process and self.process.poll() is None:
            if now - self.last < 35 and not final:
                return
            self.process.kill()
            self.process.wait()
            save(
                self.review_file.with_suffix(".reply"),
                {"error": "superseded" if final else "timeout"},
            )
        rows = [
            r for r in self.records if r["stage"] == self.report["stage"] and "yaw" in r
        ]
        payload = {
            "stage": self.report["stage"],
            "completed": self.completed,
            "missing": self.failed,
            "remaining_s": max(0, int(self.deadlines[self.report["stage"]] - now)),
            "final": int(final),
            "passed": int(self.report["passed"]),
            "limits": LIMIT.tolist(),
        }
        if rows:
            a = matrix(rows)
            payload.update(
                count=len(a),
                worst=a.max(axis=0).tolist(),
                median=np.median(a, axis=0).tolist(),
            )
        if "comparison" in self.report:
            payload["comparison"] = self.report["comparison"]
        if "model" in self.report:
            payload["absolute_error"] = abs(
                matrix(self.report["real"]) - matrix(self.report["model"])
            ).tolist()
        if "ratio" in self.report:
            payload["worst_ratio"] = self.report["ratio"]
        if "lab" in self.report:
            payload["lab_stops"] = sum(
                int(r["failed"] or r["reason"] != "settled") for r in self.report["lab"]
            )
        file = self.root / "reviews" / f"{time.time_ns()}.json"
        save(file, payload)
        self.review_file = file
        try:
            self.process = subprocess.Popen(
                [sys.executable, __file__, "review", str(file)]
            )
        except OSError as exc:
            save(file.with_suffix(".reply"), {"error": type(exc).__name__})
            self.process = None
            self.api = False
            return
        self.calls, self.last = self.completed, now
        if final:
            try:
                self.process.wait(timeout=27)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
                save(file.with_suffix(".reply"), {"error": "timeout"})

    def work(self, label, kind, args):
        stage = self.report["stage"]
        jobs = []
        for x in args:
            path = (
                self.root
                / "cases"
                / f"{stage}-{label}-{digest(list(map(str, x)))[:24]}.json"
            )
            jobs.append((path, kind, x))
        todo = []
        for j in jobs:
            if j[0].exists():
                self.completed += 1
                self.failed += int("error" in read(j[0]))
            else:
                todo.append(j)
        print(
            time.ctime(),
            stage,
            label,
            "remaining",
            len(todo),
            "of",
            len(jobs),
            flush=True,
        )

        def expired():
            missing = [str(j[0].name) for j in todo if not j[0].exists()]
            self.report["timed_out"] = len(missing)
            save(self.root / f"timeout-{stage}-{label}.json", missing)
            return TimeoutError(label)

        if todo and time.time() >= self.deadlines[stage]:
            raise expired()
        if todo:
            with mp.get_context("fork").Pool(min(len(todo), self.workers)) as pool:
                stream = pool.imap_unordered(run_one, todo)
                for _ in todo:
                    left = self.deadlines[stage] - time.time()
                    if left <= 0:
                        raise expired()
                    try:
                        path = stream.next(timeout=left)
                    except mp.TimeoutError:
                        raise expired()
                    self.completed += 1
                    self.failed += int("error" in read(path))
                    if (
                        self.completed - self.calls >= 30
                        or time.time() - self.last >= 600
                    ):
                        self.snapshot()
        results = []
        for path, _, x in jobs:
            result = read(path).get("result")
            if kind == "sim":
                d, p, c = x
                self.records.append(
                    dict(
                        stage=stage,
                        group=label,
                        run=d["name"],
                        params=json.dumps(p, sort_keys=True),
                        control=json.dumps(c),
                        **(result or {"error": read(path)["error"]}),
                    )
                )
            results.append(result)
        if kind != "sim" and any(r is None for r in results):
            raise ValueError(label + " 欠測")
        return results

    def stage(self, n):
        self.report.update(stage=n, reason="未完了")
        self.snapshot(True)

    def prepare(self):
        if read_plan(RESERVATION)["enabled"]:
            raise RuntimeError("existing reservation enabled")
        stats = night_resources.measure(self.root)
        if stats["available_ram_gib"] < 8 or stats["free_disk_gib"] < 3:
            raise RuntimeError("resources")
        self.work("closed", "closed", [(TRAIN[0],), (TRAIN[2],)])
        self.work("route", "route", list(itertools.product(e.ROUTES, (2, 4))))
        fifo = subprocess.check_output(
            [sys.executable, str(self.root / "fifo.py")], text=True, timeout=15
        )
        save(self.root / "preflight.json", {"resources": stats, "fifo": fifo})
        self.report["cut"] = self.work(
            "cut", "cut", [(nominal("standard"), self.output / "cut.csv")]
        )[0]

    def compare(self, label, data, params, controls=(None,)):
        rows = self.work(
            label, "sim", [(d, p, c) for p in params for c in controls for d in data]
        )
        return [rows[i : i + len(data)] for i in range(0, len(rows), len(data))]

    def train(self):
        data = self.work("train", "data", [(n, 1) for n in TRAIN])
        (base,) = self.compare("current", data, [{}])
        if not all(base):
            raise ValueError("現行欠測")
        self.report.update(real=data, base=base)
        for r, b in zip(data, base, strict=True):
            if not (
                abs(r["start"] + r["rotation"] - r["correction"] - r["peak"]) < 1e-5
                and r["jump"] < 0.116
                and b["jump"] < 0.116
            ):
                raise ValueError("applied heading / map correction mismatch")
        save(self.root / "reference.json", {"actual": data, "model": base})

        def rank(cases, groups):
            best = []
            for p, g in zip(cases, groups, strict=True):
                if not all(g):
                    continue
                ratios = relative(data, base, g)
                if np.isfinite(ratios).all():
                    best.append((float(ratios.max()), float(ratios.mean()), p, g))
            return sorted(best, key=lambda x: x[:2])

        choices = []
        candidates = []
        for key, cases in GROUPS.items():
            ranked = rank(cases, self.compare(key, data, cases))
            if not ranked:
                raise ValueError(key + " 全件欠測")
            candidates += ranked
            group = [r[2] for r in ranked[:3]]
            # Include a superposition of the strongest separate mechanisms within
            # each family, e.g. play with friction, or errors on multiple wheels.
            joint = {}
            for _, _, single, _ in ranked:
                for k, v in single.items():
                    joint.setdefault(k, v)
            if len(joint) > 1:
                group.append(joint)
            choices.append(group)
        self.snapshot(True)
        params = [p for g in choices for p in g if len(p) > 1] + list(
            combinations(choices)
        )
        # GridSampler visits all blocks, each containing up to 36 paired trials.
        blocks = [params[i : i + 36] for i in range(0, len(params), 36)]
        sampler = optuna.samplers.GridSampler(
            {"block": list(range(len(blocks)))}, seed=20261225
        )
        study = optuna.create_study(sampler=sampler)

        def objective(trial):
            part = blocks[trial.suggest_int("block", 0, len(blocks) - 1)]
            ranked = rank(part, self.compare("combined", data, part))
            candidates.extend(ranked)
            worst, _, p, g = min(candidates, key=lambda x: x[:2])
            self.report.update(
                best=p,
                model=g,
                ratio=worst,
                comparison=(matrix(g) - matrix(base)).tolist(),
            )
            return ranked[0][0] if ranked else float("inf")

        study.optimize(objective, n_trials=len(blocks))
        return self.report["ratio"] <= 0.5

    def score(self):
        data = self.work("hold", "data", [(n, 2) for n in HOLD])
        base, model = self.compare("score", data, [{}, self.report["best"]])
        if not all(base + model):
            raise ValueError("留保欠測")
        self.report.update(
            real=data,
            base=base,
            model=model,
            comparison=(matrix(model) - matrix(base)).tolist(),
        )
        return validate(data, model)

    def search(self):
        tol = abs(matrix(self.report["real"]) - matrix(self.report["model"]))[
            :, 0
        ].max()
        data = [nominal(r) for r in ROUTES]
        self.report["tolerance"] = tol
        p = self.report["best"]
        (base,) = self.compare("current", data, [p], [CURRENT])
        if not all(base):
            raise ValueError("制御対照欠測")
        # Fixed discrete grid, reproducible on resume. Single factors first.
        controls = sorted(
            itertools.product(*AXES),
            key=lambda c: sum(i != j for i, j in zip(c, CURRENT)),
        )[1:]
        ranked = []
        for part in [controls[:9]] + [
            controls[i : i + 12] for i in range(9, len(controls), 12)
        ]:
            for c, g in zip(
                part, self.compare("control", data, [p], part), strict=True
            ):
                if all(g) and eligible(base, g, tol):
                    ranked.append((max(x["yaw"] for x in g), g[0]["yaw"], c, g))
        ranked.sort(key=lambda x: x[:2])
        self.report.update(
            n_eligible=len(ranked),
            controls=[CURRENT] + [r[2] for r in ranked[:2]],
            planar=[base] + [r[3] for r in ranked[:2]],
        )
        if ranked:
            self.report["comparison"] = (matrix(ranked[0][3]) - matrix(base)).tolist()
        return len(ranked) >= 2

    def lab(self):
        controls = self.report["controls"]
        paths = [
            self.root / "cases" / f"4-{r}-{digest(c)[:24]}.json"
            for r in ROUTES
            for c in controls
        ]
        if not all(p.exists() for p in paths):
            if time.time() >= self.deadlines[4]:
                raise TimeoutError("Lab")
            rows = batch(controls, self.deadlines[4])
            for path, row in zip(paths, rows, strict=True):
                save(path, row)
        rows = [read(p) for p in paths]
        self.report.update(lab=rows)
        self.completed += len(rows)
        self.failed += sum(int(r["failed"] or r["reason"] != "settled") for r in rows)
        return contact(rows, controls, self.report["planar"])

    def execute(self):
        self.prepare()
        for i, (method, reason) in enumerate(
            (
                (self.train, "調整3走で両誤差半減に届かず。留保は未開封"),
                (self.score, "留保で許容幅超過。制御探索なし"),
                (self.search, "全経路で条件を満たす案が2件未満"),
                (self.lab, "接触計算で停止・欠測または改善方向が不一致"),
            ),
            1,
        ):
            self.stage(i)
            if not method():
                self.report["reason"] = reason
                return
        self.report.update(passed=True, reason="接触計算まで改善方向が一致")

    def run(self):
        try:
            self.execute()
        except Exception as exc:  # noqa: BLE001 - isolate a failed case, API or campaign for reporting
            traceback.print_exc()
            self.report.update(
                reason=f"段階{self.report['stage']} 欠測・例外 {type(exc).__name__}。後段は未実施"
            )
        finally:
            from night25_report import publish

            self.report.update(completed=self.completed, failed=self.failed)
            save(self.root / "status.json", self.report)
            publish(self.output, self.report, self.records)
            self.snapshot(True, True)


if __name__ == "__main__":
    if sys.argv[1:] == ["run"]:
        if not START <= time.time() < DEADLINES[-1]:
            raise SystemExit("outside window")
        Campaign().run()
    elif sys.argv[1:2] == ["review"]:
        review(Path(sys.argv[2]))
    else:
        raise SystemExit("run")
