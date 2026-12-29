"""Clock and clearance checks for the alternative opening strategies.

Uses a recorded obstacle field and planned chassis poses. This never changes
the production speed limits and does not claim a new full PhysX wheel run.
"""

from __future__ import annotations

import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from .engine import CLEAN, Match
from .geometry import LOW
from .opening_race import choices
from .physical import DT, HERE, PROFILES, Shifted, SlowerOpening, fast, trajectory
from .planner import SETS, SUPPLIES

# isort: split
# physical adds the Isaac Sim sibling module directory on import.
from plan_arm_tip import Planner
from rolling.approach import EXIT, SCAN_END
from rolling.arm import DT as CONTROL_DT
from rolling.driveby import IDX, Options, run
from rolling.driveby_trials import Passive, scenarios
from rolling.running_guard import NAMES, Audit
from rolling.running_report import wheel_check
from rolling_rl.departure import load_departure
from rolling_rl.tasks import Geometry
from upper_sysid import CServoCore


def timings():
    trial = json.loads((HERE / "fixtures/trials.json").read_text())[0]["replay"]
    line = fast.Timeline(trial["start"])
    line.moves = trial["moves"]
    source = Shifted(line, trial["errors"])
    profile = PROFILES["recorded"]
    result = {}
    for factor in (1.0, 1.4, 1.5, 1.6, 1.7, 1.8, 2.0):
        spec = {**profile, **{k: factor * profile[k] for k in ("up_mm_s", "down_mm_s")}}
        trial_run = SlowerOpening(source, trial["events"], spec)
        stop = round((trial_run.events[-1]["t"] + fast.FALL_S) / DT) * DT
        dz = np.diff(trial_run.pose[:, 4])
        up = float(np.maximum(dz, 0).sum() * 1000)
        down = float(np.maximum(-dz, 0).sum() * 1000)
        result[str(factor)] = {
            "settle": stop,
            "pose": trial_run.sample([stop])[0].tolist(),
            "events": [r["t"] for r in trial_run.events],
            "up": spec["up_mm_s"],
            "down": spec["down_mm_s"],
            "up_mm": up,
            "down_mm": down,
            "z_min_s": up / spec["up_mm_s"] + down / spec["down_mm_s"],
        }
    return result


class Obstacles:
    def __init__(self, root, side):
        team = ("red", "blue")[side]
        folder = root / f"wheels-rgb-{team}-plane"
        rows = [json.loads(s) for s in (folder / "trace.jsonl").read_text().splitlines()]
        self.t = np.array([r["t_s"] for r in rows])
        self.p = np.array(
            [
                [fast.opposite(r["balls"][fast.blue_name(k)]) if side else r["balls"][k] for k in NAMES]
                for r in rows
            ]
        )
        if (np.diff(self.t) <= 0).any() or len(rows[-1]["stored"]) != 4:
            raise ValueError("need the full opening trace")
        self.moving = sorted(int(n[3:]) - 1 for n in fast.PUSHED)
        # Use the plant positions of untouched balls from the first sample.
        self.static = self.p[-1].copy()
        self.static[[i - 1 for i in SUPPLIES]] = self.p[0, [i - 1 for i in SUPPLIES]]

    def at(self, times, stored):
        t = np.asarray(times)
        xyz = np.tile(self.static, (len(t), 1, 1))
        for i in stored:
            xyz[:, i - 1] = self.p[-1, i - 1]
        for index in self.moving:
            for axis in range(3):
                xyz[:, index, axis] = np.interp(t, self.t, self.p[:, index, axis])
        return xyz


def early(robot, obstacles, plan, side):
    """Sweep through the first mouth with every uncollected plant present."""
    game = Match(plan, None, 0, side, CLEAN, True)
    game.play()
    actions = game.moves[side]
    count = plan.bank
    last = SETS[SUPPLIES[count - 1]][1]
    q = np.array(last["arm_end"])
    prev = np.r_[last["path"][-1][1:3], math.radians(last["path"][-1][3]), q]
    audit = Audit(robot)
    audit.active = np.array([i for i in range(len(NAMES)) if i + 1 not in SUPPLIES[:count]])
    stow = next(i for i, a in enumerate(actions) if a["name"] == "camp_stow")
    for a in actions[stow:]:
        if a["name"] not in ("camp_stow", "to_gate", "presteer", "enter"):
            raise ValueError("unexpected step before entry")
        pose, arm, _, t = trajectory(robot, a, side, q, plan)
        if side:
            pose[:, :2] = [7.0, 6.924] - pose[:, :2]
            pose[:, 2] -= math.pi
        q = arm[-1]
        series = np.c_[pose, arm]
        indices = np.r_[np.arange(4, len(t) - 1, 5), len(t) - 1]
        times = a["t"] + t[indices]
        cloud = obstacles.at(times, SUPPLIES[:count])
        for index, stamp, balls in zip(indices, times, cloud):
            curr = series[index].copy()
            curr[2] = prev[2] + math.remainder(curr[2] - prev[2], math.tau)
            # There is no target under the nozzle: retain all ball checks.
            reason = audit.check(prev, curr, balls, 0.0, False)
            if reason or audit.entry_depth >= 0.0:
                if not reason and a["name"] != "enter":
                    raise AssertionError("premature crossing")
                return {"why": reason, "phase": a["name"], "t": float(stamp), **audit.summary()}
            prev = curr
    raise ValueError("incomplete approach")


def shifted(robot, obstacles, case, side, core, policy, options=None, *, audit=True):
    """Cue at an earlier time, with the *same* measured-speed arm after handoff."""
    start = case["settle"]
    if start + EXIT > obstacles.t[-1]:
        raise ValueError("no recorded passive trace through seating")
    times = start + np.arange(round(8.0 / CONTROL_DT)) * CONTROL_DT
    data = obstacles.at(times, SUPPLIES)
    field = Passive(robot, data)
    field.blue = bool(side)
    field.reset()
    trace = {"frames": [], "camera": []}
    result = run(
        field,
        robot,
        np.array(case["pose"]),
        core,
        options=options or Options(),
        departure=policy,
        audit=Audit(robot) if audit else None,
        trace=trace,
    )
    frames = trace["frames"]
    times = np.array([f["t"] for f in frames])
    pose = np.array([f["pose"] for f in frames])
    hull = np.array(LOW)
    rear = pose[:, 0] + np.min(
        hull[:, 0] * np.cos(pose[:, 2, None]) - hull[:, 1] * np.sin(pose[:, 2, None]), axis=1
    )
    inside = np.flatnonzero(rear >= 1.962)
    wheel = wheel_check(times, pose) if result["success"] or result["bypassed"] else {}
    return {
        "start": start,
        "rear_s": float(start + times[inside[0]]) if len(inside) else None,
        "y_at_scan_end": float(data[round(SCAN_END / CONTROL_DT), IDX, 1]),
        "reference": wheel,
        "case": result,
    }


def initialize(model, library, root, out, case):
    global worker
    import os

    model.lib = Planner(library).lib
    worker = (
        model,
        [Obstacles(root, s) for s in (0, 1)],
        case,
        CServoCore(out / str(os.getpid())),
        load_departure(HERE.parent / "isaac_sim/rolling_rl/policies/fixed.json"),
    )


def one(job):
    side, slow, seed = job
    model, sources, case, core, policy = worker
    opt = scenarios(seed)["nominal"]
    if slow:
        opt = replace(opt, spin=0.41, bearing=-78.0)
    row = shifted(model, sources[side], case, side, core, policy, opt, audit=False)
    result = row["case"]
    limits = row["reference"]
    eligible = bool(
        result["success"]
        and result["departure"]["accepted"]
        and limits["peak_steer_rpm"] <= 60.0
        and limits["peak_motor_rpm"] <= 100.0
        and limits["peak_base_m_s"] <= 0.75
        and limits["peak_yaw_rad_s"] <= 1.5
    )
    return {
        "seed": seed,
        "pickup": result["success"],
        "eligible": eligible,
        "rear_s": row["rear_s"],
        "reason": result["reason"],
        "bypass": result["bypassed"],
        "demand": limits,
    }


def main(root, out, workers, count):
    if workers < 1 or count < 0:
        raise ValueError("positive worker count and nonnegative trial count required")
    robot = fast.Robot(root / "host/libupper_arm_path.so")
    out.mkdir(parents=True, exist_ok=True)
    core = CServoCore(out / "host")
    fixed = load_departure(HERE.parent / "isaac_sim/rolling_rl/policies/fixed.json")
    clocks = timings()
    records = {"clocks": clocks}
    for side, team in enumerate(("red", "blue")):
        obstacles = Obstacles(root, side)
        routes = {
            p.name: early(robot, obstacles, p, side)
            for p in choices()
            if p.name.startswith("bank") and p.straight
        }
        checks = {k: shifted(robot, obstacles, v, side, core, fixed) for k, v in clocks.items() if k != "1.0"}
        wider = {
            k: shifted(robot, obstacles, clocks[k], side, core, fixed, Options(spin=0.41, bearing=-78.0))
            for k in ("1.4", "1.5", "1.6", "1.7")
        }
        records[team] = {"direct": routes, "sensitivity": checks, "slower_turn": wider}
        print(team, [(k, v["why"], round(v["t"], 3)) for k, v in routes.items()], flush=True)
        print(
            team,
            [
                (k, z["case"]["success"], z["rear_s"], z["reference"].get("peak_steer_rpm"))
                for k, z in checks.items()
            ],
            flush=True,
        )
    if count:
        groups = {}
        with ProcessPoolExecutor(
            workers,
            mp_context=get_context("spawn"),
            initializer=initialize,
            initargs=(
                Geometry(robot),
                root / "host/libupper_arm_path.so",
                root,
                out / "workers",
                clocks["1.6"],
            ),
        ) as pool:
            for side, team in enumerate(("red", "blue")):
                for slow in (False, True):
                    rows = list(pool.map(one, [(side, slow, 7460000 + i) for i in range(count)]))
                    key = team + ("_slow" if slow else "_default")
                    (out / (key + ".json")).write_text(json.dumps(rows, allow_nan=False) + "\n")
                    groups[key] = {
                        "n": count,
                        "pickup": sum(r["pickup"] for r in rows),
                        "eligible": sum(r["eligible"] for r in rows),
                        "bypass": sum(r["bypass"] for r in rows),
                    }
                    print(key, groups[key], flush=True)
        records["motion_trials"] = groups
    (out / "limits.json").write_text(json.dumps(records, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--count", type=int, default=128)
    args = parser.parse_args()
    main(args.root, args.out, args.workers, args.count)
