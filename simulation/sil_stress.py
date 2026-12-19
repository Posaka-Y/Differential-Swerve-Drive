"""Fixed-budget CPU experiments. Run against the swerve_sil executable, no Isaac imports."""
import argparse
import json
import subprocess
from pathlib import Path

import numpy as np

BUDGET = 48
SCORES = ("rms_mm", "peak_mm", "yaw_peak_deg", "saturation_ms", "timing_mm",
          "estimation_mm", "allocation_mm", "tracking_mm")


def hits(scores):
    return np.array([scores[1] > 150, scores[2] > 2, scores[3] >= 50])


def experiment(query, route, method, seed):
    rng = np.random.default_rng(seed)
    if method == "tpe":
        import optuna
        optuna.logging.set_verbosity(optuna.logging.ERROR)
        study = optuna.create_study(sampler=optuna.samplers.TPESampler(seed=seed))
    rows = []

    def run(x, kp=12):
        delay, friction, inertia, gap, cap = x
        args = [route, kp, round(50*delay), round(200*gap), 1+friction, 1+inertia, 1-.6*cap]
        # Compute distance using actual integer durations.
        point = [args[2]/50, friction, inertia, args[3]/200, cap]
        scores = query(args)
        rows.append((max(point), point, kp, scores))
        return scores

    if method == "faces":
        run(np.zeros(5))
        for axis in [np.ones(5), *(1-np.eye(5))]:
            run(axis)
            lo, hi = 0., 1.
            for _ in range(5):
                mid = (lo+hi)/2
                if hits(run(mid*axis))[0]:
                    hi = mid
                else:
                    lo = mid
        while len(rows) < BUDGET:
            best = min((d for d, _, _, a in rows if hits(a)[0]), default=1.)
            x = np.ones(5)
            x[rng.integers(5)] = rng.random()
            run(x*best*rng.uniform(.85, 1.))
    elif method == "initial":
        for x in [np.ones(5), *np.eye(5), *rng.random((BUDGET-6, 5))]:
            run(x)
    elif method == "grid":
        for d in np.linspace(0, 1, BUDGET):
            run(np.full(5, d))
    else:
        gains = np.random.default_rng(seed+1000).uniform(2, 12, BUDGET)
        for x, gain in zip(rng.random((BUDGET, 5)), gains):
            if method == "tpe":
                trial = study.ask()
                scores = run(x, trial.suggest_float("kp_xy", 2., 12.))
                study.tell(trial, scores[0])
            else:
                run(x, gain if method == "random_gain" else 12.)
    assert len(rows) == BUDGET
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sil", type=Path)
    parser.add_argument("--falsify", action="store_true")
    parser.add_argument("--compare", action="store_true", help="also run controls including Optuna TPE")
    args = parser.parse_args()
    with subprocess.Popen([args.sil, "--stress"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as proc:
        def query(params):
            print(*params, file=proc.stdin, flush=True)
            scores = list(map(float, proc.stdout.readline().split()))
            if len(scores) != len(SCORES) or not np.isfinite(scores).all():
                raise ValueError("bad SIL response")
            return scores

        try:
            for route in (1, 2):
                methods = ["faces"]
                if args.compare:
                    methods += ["fixed", "random_gain", "tpe", "initial"]
                for method in (["grid"] if args.falsify else methods):
                    for seed in ([0] if method == "grid" else range(21, 27)):
                        rows = experiment(query, route, method, seed)
                        # Null marks non-detection. Never extrapolate failed boundaries.
                        bounds = [min((d for d, _, _, a in rows if hits(a)[i]), default=None)
                                  for i in range(3)]
                        print(json.dumps(dict(route=route, method=method, seed=seed,
                                              min_d=bounds, worst_mm=max(row[3][1] for row in rows),
                                              score_columns=SCORES, rows=rows)), flush=True)
        finally:
            proc.stdin.close()
        if proc.wait():
            raise RuntimeError("SIL failed")


if __name__ == "__main__":
    main()
