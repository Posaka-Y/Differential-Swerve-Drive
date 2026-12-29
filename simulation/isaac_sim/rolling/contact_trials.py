"""Paired, held-out approach tests. No ball identity is an input to the planner.

Only the three southern supplies are dynamic in this screening benchmark.
Keep the other field obstacles, mark four balls as stored, and use the same
motion and random draws on each side of a comparison. The independent
running_field trials check the entire opening and actual sensor images.
"""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from fast_four_ball import TARGETS, Robot
from upper_sysid import CServoCore

from .contact import BASE_HANDOFF, Impact, opening
from .driveby import NAMES, Options, run
from .driveby_trials import Passive
from .recorded import load, window
from .running_guard import Audit

BLOCKS = (281301, 281302, 281303, 281304, 281305, 281306)


def records(path):
    with np.load(path) as archive:
        states = archive["motion"]
        cases = json.loads(str(archive["cases"]))
    for index, case in enumerate(cases):
        impact = Impact(**case)
        # Align the free rollout to the shifted fourth-deposit handoff.
        step = (BASE_HANDOFF + impact.delay - 2.590) * 100
        i = int(step)
        initial = states[index, i : i + 2201, :, :3].astype(float)
        following = states[index, i + 1 : i + 2202, :, :3].astype(float)
        if len(following) != 2201:
            raise ValueError("incomplete rollout")
        yield index, impact, initial + (step - i) * (following - initial)


def screen(
    robot,
    start,
    core,
    impact,
    positions,
    seed,
    bias=0.0,
    wall_fit=False,
    plan_ahead_ms=0,
    records=None,
    motion_prior=False,
    early_camera=False,
):
    setup = np.array([robot.field.supplies[n] for n in NAMES])
    for name in TARGETS:
        setup[NAMES.index(name)] = robot.camp + [0, 0, 0.18]
    rows = np.tile(setup, (len(positions), 1, 1))
    rows[:, :3] = positions
    rng = np.random.default_rng(seed)
    replay = window(records, seed) if records else None
    options = Options(
        seed=seed,
        latency=rng.uniform(0.030, 0.055),
        phase=rng.random() / 30,
        range_bias=bias,
        wall_fit=wall_fit,
    )
    result = {
        "seed": seed,
        "impact": asdict(impact),
        "positions": positions[0].tolist(),
        "velocity_mm_s": (1000 * (positions[100, :, :2] - positions[0, :, :2])).tolist(),
    }
    for name, adaptive in [("baseline", False), ("adaptive", True)]:
        field = Passive(robot, rows)
        field.reset()
        audit = Audit(robot)
        params = replace(
            options,
            adaptive=adaptive,
            plan_ahead_ms=plan_ahead_ms if adaptive else 0,
            motion_prior=adaptive and motion_prior,
            early_camera=adaptive and early_camera,
        )
        q = run(field, robot, start, core, options=params, paired=True, audit=audit, replay=replay)
        if q["success"]:
            index = NAMES.index(q["target"])
            if index >= 3 or np.linalg.norm(setup[index, :2] - positions[0, index, :2]) < 0.25:
                raise ValueError("this is not a displaced supply")
        result[name] = q
    return result


def evaluate(block):
    work, outdir, seed, bias, wall_fit, plan_ahead_ms, recordings, motion_prior, early_camera = block
    robot = Robot(work / "host/libupper_arm_path.so")
    start = opening()[0].pose[-1]
    rows = []
    out = outdir / f"paired-{seed}.jsonl"
    with TemporaryDirectory(dir=work) as build, out.open("w") as stream:
        core = CServoCore(Path(build))
        for i, c, xyz in records(work / f"push-{seed}.npz"):
            row = screen(
                robot,
                start,
                core,
                c,
                xyz,
                100 * seed + i,
                bias,
                wall_fit,
                plan_ahead_ms,
                recordings,
                motion_prior,
                early_camera,
            )
            print(json.dumps(row, allow_nan=False), file=stream, flush=True)
            rows.append(row)
            if (i + 1) % 8 == 0:
                print(
                    seed,
                    i + 1,
                    "attempted",
                    sum("cue" in x["adaptive"] for x in rows),
                    "held",
                    sum(x["adaptive"]["success"] for x in rows),
                    flush=True,
                )
    return summarize(rows)


def failure_reason(s):
    if s["reason"]:
        return s["reason"]
    if s.get("identity_valid") is False:
        return "unverified_identity"
    if s.get("min_body_m_s") is not None and s["min_body_m_s"] <= 0.05:
        return "low_speed"
    return "pickup_limits" if s["final"] == "enter" else s["final"]


def summarize(rows):
    result = {"count": len(rows)}
    for key in ["baseline", "adaptive"]:
        values = [x[key] for x in rows]
        kept = [v for v in values if v["success"]]
        found = [v for v in values if "cue" in v]
        confirmed = [v for v in values if any(s == "align" for _, s in v["events"])]
        item = {
            "selected": len(found),
            "confirmed": len(confirmed),
            "held": len(kept),
            "moving": sum(v["moving_ball"] for v in values),
            "choice": dict(Counter(v["target"] for v in kept)),
            "unverified_identity": sum(v.get("identity_valid") is False for v in values),
            "bypassed": sum(v["bypassed"] for v in values),
            "stops": dict(
                Counter(failure_reason(v) for v in values if not v["bypassed"] and not v["success"])
            ),
        }
        if key == "adaptive":
            item["range_hits"] = sum(bool(v.get("search", {}).get("candidates")) for v in values)
            item["rechecked"] = sum(v.get("search", {}).get("refreshed", False) for v in values)
            for label, group in [
                ("held_cases", kept),
                ("moving_cases", [s for s in kept if s["moving_ball"]]),
            ]:
                summary = item[label] = {"n": len(group)}
                for metric in (
                    "cue_error_mm",
                    "near_error_mm",
                    "open_loop_mm",
                    "range_only_mm",
                    "observed_mm",
                    "contact_error_mm",
                    "peak_error_mm",
                ):
                    scores = [s[metric] for s in group]
                    summary[metric] = np.percentile(scores, [50, 90, 100]).tolist() if scores else None
                for metric in ("open_loop_mm", "range_only_mm", "observed_mm"):
                    summary[metric + "_above_5"] = sum(v[metric] > 5 for v in group)
        result[key] = item
    a, b = ([v[q]["success"] for v in rows] for q in ("baseline", "adaptive"))
    result["won"] = sum(y and not x for x, y in zip(a, b))
    result["lost"] = sum(x and not y for x, y in zip(a, b))
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--seeds", nargs="+", type=int, default=list(BLOCKS))
    p.add_argument("--resume", action="store_true")
    p.add_argument(
        "--bias", type=float, default=0.0, help="relative shift of measured LiDAR ranges, e.g. 0.02"
    )
    p.add_argument("--wall-fit", action="store_true")
    p.add_argument(
        "--plan-ahead-ms", type=int, default=0, help="reserve this much time for the adaptive planner"
    )
    p.add_argument("--recorded-motion", type=Path, help="directory with obj_back06 and obj_fwd06")
    p.add_argument("--motion-prior", action="store_true", help="shrink noisy LiDAR velocities near rest")
    p.add_argument("--early-camera", action="store_true", help="obtain a high camera fix during the approach")
    args = p.parse_args()
    if not np.isfinite(args.bias) or args.bias <= -1 or len(set(args.seeds)) != len(args.seeds):
        p.error("use a finite positive range scale (1+bias), and unique seeds")
    outdir = args.work / (("walls_" if args.wall_fit else "") + f"range_{args.bias:+g}")
    if args.plan_ahead_ms:
        outdir = outdir.with_name(f"lead{args.plan_ahead_ms}_" + outdir.name)
    recordings = None
    if args.recorded_motion:
        recordings = load(args.recorded_motion)
        outdir = outdir.with_name("recorded_" + outdir.name)
    if args.motion_prior:
        outdir = outdir.with_name("prior_" + outdir.name)
    if args.early_camera:
        outdir = outdir.with_name("early_" + outdir.name)
    outdir.mkdir(exist_ok=True)
    tasks = []
    for seed in args.seeds:
        file = outdir / f"paired-{seed}.jsonl"
        with np.load(args.work / f"push-{seed}.npz") as archive:
            count = len(json.loads(str(archive["cases"])))
        if not (args.resume and file.is_file() and len(file.read_text().splitlines()) == count):
            tasks.append(
                (
                    args.work,
                    outdir,
                    seed,
                    args.bias,
                    args.wall_fit,
                    args.plan_ahead_ms,
                    recordings,
                    args.motion_prior,
                    args.early_camera,
                )
            )
    with ProcessPoolExecutor(args.workers) as pool:
        for result in pool.map(evaluate, tasks):
            print("block", result["adaptive"]["held"], flush=True)
    rows = [
        json.loads(row)
        for seed in args.seeds
        for row in (outdir / f"paired-{seed}.jsonl").read_text().splitlines()
    ]
    summary = {
        "all": summarize(rows),
        "lower_drag": summarize([s for s in rows if s["impact"]["damping"] < 0.085]),
        "medium_drag": summarize([s for s in rows if 0.085 <= s["impact"]["damping"] < 0.8]),
        "higher_drag": summarize([s for s in rows if s["impact"]["damping"] >= 0.8]),
    }
    (outdir / "sensitivity.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print(summary["all"])


if __name__ == "__main__":
    main()
