"""Tune a bounded residual Q-learning policy on the Isaac Sim drivetrain bench."""

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import optuna

from drive import DEFAULT_ASSET, DEFAULT_LIBRARY, DT, REPO, open_bench, start_app

# The policy scales a command; steering, yaw feedback and current control still
# run in the real firmware cores. A zero command is always passed through.
SCALES = (1.0, 0.55, 0.70, 0.85, 1.15, 1.25)
COMMANDS = ("forward", "lateral", "yaw")
ZERO = (0.0, 0.0, 0.0)
ACTION_SECONDS = 0.05
STOP_WEIGHT = 0.35
FAILURE_COST = 25.0


class Policy:
    def __init__(self, table=None):
        self.table = {} if table is None else table

    def action(self, state):
        return int(np.argmax(self.table.get(state, (0.0,) * len(SCALES))))

    def update(self, state, action, reward, following, alpha, gamma):
        values = self.table.setdefault(state, [0.0] * len(SCALES))
        next_values = self.table.get(following, (0.0,) * len(SCALES))
        values[action] += alpha * (reward + gamma * max(next_values) - values[action])


def body_twist(bench):
    from pxr import Gf
    from robot_tf import rotation_xyzw

    pose = bench.read_pose()
    velocities = bench.articulation.get_root_velocities()[0]
    if not pose["ret_val"] or not all(math.isfinite(x) for x in (*pose["rotation"], *pose["position"], *velocities)):
        return None
    x, y, z = pose["position"]
    if not 0 < z < 0.3 or max(abs(x), abs(y)) > 1.2 or sum(q * q for q in pose["rotation"][:2]) > 0.1:
        return None
    inverse = rotation_xyzw(pose["rotation"]).GetInverse()
    linear = inverse.Transform(Gf.Vec3d(*map(float, velocities[:3])))
    angular = inverse.Transform(Gf.Vec3d(*map(float, velocities[3:])))
    return np.array([linear[0], linear[1], angular[2]])


def state_key(axis, setpoint, measured):
    magnitude_bins = (0.34, 0.46) if axis == 2 else (0.125, 0.17)
    magnitude = int(np.searchsorted(magnitude_bins, abs(setpoint)))
    speed_ratio = int(np.searchsorted((0.35, 0.75, 1.0, 1.25), measured / setpoint))
    return f"{axis}:{int(setpoint < 0)}:{magnitude}:{speed_ratio}"


def episode(args, scenario, policy=None, learning=None, *, friction=None):
    axis, setpoint = scenario
    reference = np.zeros(3)
    reference[axis] = setpoint
    norm = np.array([0.15, 0.15, 0.45])
    norm[axis] = abs(setpoint)
    steps = round(ACTION_SECONDS / DT)
    active_steps = round(args.duration / ACTION_SECONDS)
    stop_steps = round(args.stop / ACTION_SECONDS)
    tracking, stopping, scales = [], [], []
    peak_current = 0

    def failed():
        return {"axis": COMMANDS[axis], "setpoint": setpoint, "friction": friction, "score": FAILURE_COST,
                "failed": True, "peak_current_raw": peak_current}

    with open_bench(args.usd, args.library, friction=friction) as bench:
        for _ in range(round(0.25 / DT)):
            bench.step(ZERO)
        observed = body_twist(bench)
        if observed is None:
            return failed()
        last_update = None
        for i in range(active_steps):
            state = state_key(axis, setpoint, observed[axis])
            action = policy.action(state) if policy else 0
            if learning and learning["rng"].random() < learning["epsilon"]:
                action = int(learning["rng"].integers(len(SCALES)))
            scale = SCALES[action]
            scales.append(scale)
            command = tuple(reference * scale)
            for _ in range(steps):
                peak_current = max(peak_current, bench.step(command))
            observed = body_twist(bench)
            if observed is None:
                return failed()
            error = float(np.sum(((observed - reference) / norm) ** 2))
            tracking.append(error)
            if learning:
                if i + 1 < active_steps:
                    following = state_key(axis, setpoint, observed[axis])
                    policy.update(state, action, -error, following, learning["alpha"], learning["gamma"])
                else:
                    last_update = (state, action, -error)
        before_stop = bench.read_pose()["position"]
        for _ in range(stop_steps):
            for _ in range(steps):
                peak_current = max(peak_current, bench.step(ZERO))
            observed = body_twist(bench)
            if observed is None:
                return failed()
            stopping.append(float(np.sum((observed / norm) ** 2)))
        after_stop = bench.read_pose()["position"]

    tracking_cost = float(np.mean(tracking))
    stop_cost = float(np.mean(stopping))
    if last_update:
        state, action, reward = last_update
        # Assign the cost of residual motion to the final action before release.
        policy.update(state, action, reward - STOP_WEIGHT * stop_cost, None,
                      learning["alpha"], learning["gamma"])
    return {
        "axis": COMMANDS[axis], "setpoint": setpoint, "friction": friction, "failed": False,
        "score": tracking_cost + STOP_WEIGHT * stop_cost,
        "tracking_rms": math.sqrt(tracking_cost), "stop_rms": math.sqrt(stop_cost),
        "post_release_distance_m": math.dist(before_stop[:2], after_stop[:2]),
        "final_twist": observed.tolist(), "mean_scale": float(np.mean(scales)),
        "peak_current_raw": peak_current,
    }


def suite(args, cases, frictions, policy=None):
    conditions, results = [], []
    for friction in frictions:
        runs = [episode(args, case, policy, friction=friction) for case in cases]
        conditions.append({"friction": friction, "score": float(np.mean([r["score"] for r in runs]))})
        results.extend(runs)
    return {"score": max(c["score"] for c in conditions), "conditions": conditions, "cases": results}


def provenance(args):
    from pxr import UsdUtils

    layers, assets, unresolved = UsdUtils.ComputeAllDependencies(str(args.usd))
    if unresolved:
        raise ValueError(f"USD has unresolved dependencies: {unresolved}")
    paths = set(map(Path, assets)) | {Path(layer.realPath) for layer in layers}
    paths.update((args.library, Path(__file__), Path(__file__).with_name("drive.py")))
    return {
        "model": str(args.usd), "controller": str(args.library),
        "sha256": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(paths)},
        "seed": args.seed, "training_episodes": args.episodes, "duration_s": args.duration,
        "stop_s": args.stop, "quick": args.quick, "scales": list(SCALES),
        "friction": args.friction, "holdout_friction": args.holdout_friction,
    }


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def run_study(args):
    metadata = provenance(args)
    args.output.mkdir(parents=True, exist_ok=True)
    study = optuna.create_study(
        study_name="isaac_residual_q",
        storage=f"sqlite:///{args.output / 'study.sqlite3'}",
        sampler=optuna.samplers.TPESampler(seed=args.seed),
        direction="minimize",
        load_if_exists=True,
    )
    if "provenance" in study.user_attrs and study.user_attrs["provenance"] != metadata:
        raise ValueError("Existing study uses different assets, code, or settings; use a new output directory")
    study.set_user_attr("provenance", metadata)
    validation = ((0, 0.16), (1, 0.14), (2, 0.44))
    holdout = ((0, -0.145), (1, 0.185), (2, -0.52))
    if args.quick:
        validation, holdout = validation[:1], holdout[:1]

    def objective(trial):
        policy = Policy()
        learning = {
            "alpha": trial.suggest_float("alpha", 0.08, 0.65),
            "gamma": trial.suggest_float("gamma", 0.70, 0.995),
            "epsilon": trial.suggest_float("epsilon", 0.15, 0.60),
            "rng": np.random.default_rng(args.seed),
        }
        scenario_rng = np.random.default_rng(args.seed + 1)
        progress = []
        for i in range(args.episodes):
            axis = 0 if args.quick else i % len(COMMANDS)
            amplitude = scenario_rng.uniform(0.27, 0.60) if axis == 2 else scenario_rng.uniform(0.10, 0.20)
            sign = 1 if scenario_rng.random() < 0.5 else -1
            for friction in scenario_rng.permutation(args.friction).tolist():
                result = episode(args, (axis, sign * amplitude), policy, learning, friction=friction)
                progress.append({"friction": friction, "score": result["score"]})
        evaluation = suite(args, validation, args.friction, policy)
        trial.set_user_attr("training_scores", progress)
        trial.set_user_attr("validation", evaluation)
        trial.set_user_attr("policy", policy.table)
        return evaluation["score"]

    if "baseline_validation" not in study.user_attrs:
        study.set_user_attr("baseline_validation", suite(args, validation, args.friction))
    study.optimize(objective, n_trials=args.trials)
    best = study.best_trial
    policy = Policy(best.user_attrs["policy"])
    baseline = study.user_attrs.get("baseline_holdout")
    if baseline is None:
        baseline = suite(args, holdout, args.holdout_friction)
        study.set_user_attr("baseline_holdout", baseline)
    candidate = suite(args, holdout, args.holdout_friction, policy)
    report = {
        "provenance": metadata, "best_trial": best.number, "best_params": best.params,
        "validation": {"baseline": study.user_attrs["baseline_validation"],
                       "policy": best.user_attrs["validation"]},
        "holdout": {"baseline": baseline, "policy": candidate},
    }
    write_json(args.output / "best-policy.json",
               {"trial": best.number, "scales": SCALES, "policy": policy.table})
    write_json(args.output / "report.json", report)
    print(json.dumps({"best_trial": best.number, "states": len(policy.table),
                      "holdout_baseline": baseline["score"], "holdout_policy": candidate["score"]}),
          flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--output", type=Path, default=REPO / "tmp/isaac-rl")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--trials", type=int, default=4)
    parser.add_argument("--episodes", type=int, default=9, help="training episodes per friction per trial")
    parser.add_argument("--duration", type=float, default=2.5, help="active seconds per episode")
    parser.add_argument("--stop", type=float, default=1.0, help="seconds to measure after release")
    parser.add_argument("--quick", action="store_true", help="one axis per suite for a smoke study")
    parser.add_argument("--friction", type=float, nargs="+", help="training and validation contact coefficients")
    parser.add_argument("--holdout-friction", type=float, nargs="+", help="unseen contact coefficients for final evaluation")
    args = parser.parse_args()
    if args.seed < 0 or min(args.trials, args.episodes) < 1:
        parser.error("trials and episodes must be positive and seed nonnegative")
    if not all(math.isfinite(v) and v >= ACTION_SECONDS for v in (args.duration, args.stop)):
        parser.error("duration and stop must be finite and at least 0.05 s")
    for coefficients in (args.friction, args.holdout_friction):
        if coefficients and (not all(math.isfinite(v) and v >= 0 for v in coefficients)
                             or len(set(coefficients)) != len(coefficients)):
            parser.error("contact coefficients must be finite, nonnegative, and unique within each set")
    if args.holdout_friction and (not args.friction or set(args.friction) & set(args.holdout_friction)):
        parser.error("holdout friction requires explicit, disjoint training friction")
    args.friction = args.friction or [None]
    args.holdout_friction = args.holdout_friction or args.friction
    args.usd = args.usd.resolve(strict=True)
    args.library = args.library.resolve(strict=True)
    args.output = args.output.resolve()
    app = start_app()
    try:
        run_study(args)
    except KeyboardInterrupt:
        pass
    except Exception as error:
        parser.exit(1, f"{type(error).__name__}: {error}\n")
    finally:
        app.close()


if __name__ == "__main__":
    main()
