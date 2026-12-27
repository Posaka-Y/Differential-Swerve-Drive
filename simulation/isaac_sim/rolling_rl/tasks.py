"""Numerical rollouts with the existing laser, estimator, servo, geometry and success gates."""

import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from multiprocessing import get_context
from types import SimpleNamespace

import numpy as np
from camp_deposit_bench import CatcherPlanner
from fast_four_ball import Robot
from plan_arm_tip import Planner, Pose
from rolling.approach import SCAN_END
from rolling.arm import DT
from rolling.driveby import IDX, run
from rolling.driveby_trials import Passive, scenarios
from upper_sysid import CServoCore

from .policy import Policy


class Geometry:
    """Only pass numerical fields to spawned workers. Keep USD out of the rollout loop."""

    Pose = Pose
    solve = Robot.solve
    tip = Robot.tip

    def __init__(self, robot):
        self.motion = CatcherPlanner()
        self.motion.body = self.body = robot.body
        self.side, self.reach0 = robot.side, robot.reach0
        self.radius, self.z_floor = robot.radius, robot.z_floor
        self.field = SimpleNamespace(camps=robot.field.camps)


def pool(work, record, jobs):
    data = json.loads(record.read_text())
    if not data["result"]["bypassed"] or any(s["held"] for s in data["frames"]):
        raise ValueError("expected the uncollected reference run")
    xyz = np.asarray([s["balls"] for s in data["frames"]])
    if not np.allclose([s["t"] for s in data["frames"]], np.arange(len(xyz)) * DT, rtol=0, atol=1e-9):
        raise ValueError("non-uniform source clock")
    library = work / "host/libupper_arm_path.so"
    geometry = Geometry(Robot(library))
    args = work, library, geometry, xyz, np.array(data["frames"][0]["pose"])
    return ProcessPoolExecutor(
        max_workers=jobs, mp_context=get_context("spawn"), initializer=init, initargs=args
    )


def init(work, library, geometry, data, initial):
    global robot, recorded, start, core
    robot, recorded, start = geometry, data, initial
    robot.lib = Planner(library).lib
    core = CServoCore(work / "workers" / str(os.getpid()))


def scene(group, seed):
    """Keep the baseline trace intact. Other groups model drag after the laser handoff."""
    rng = np.random.default_rng(seed + 8100000)
    versions = scenarios(seed)
    if group == "mix":
        group = rng.choice(["nominal", "rough", "drag", "scatter"], p=[0.15, 0.20, 0.35, 0.30])
    if group in ("nominal", "rough"):
        return versions[group], recorded
    if group not in ("drag", "scatter"):
        raise ValueError(group)
    opt = versions["nominal"]
    if group == "scatter":
        opt = replace(
            opt,
            noise=rng.uniform(0.0004, 0.0009),
            loss=rng.uniform(0.04, 0.15),
            scan_noise=rng.uniform(0.002, 0.0037),
        )
    # Keep the handoff continuous. A new initial velocity shifts the
    # scan estimates as well. The drag change begins after the scan.
    t = DT * np.arange(len(recorded))
    xyz = recorded.copy()
    dv = rng.uniform([-0.006, -0.006], [0.006, 0.015])
    acc = rng.uniform(0.0005, 0.0055)
    motion = np.outer(t, dv)
    motion[:, 1] -= 0.5 * acc * np.maximum(0.0, t - SCAN_END) ** 2
    xyz[:, IDX, :2] += motion
    return opt, xyz


def reward(samples, frames, result):
    """Ground truth belongs to the independent scorer, never the policy."""
    # Penalize actual pose and slip during each interval, including early
    # alignment. Keep an explicit terminal penalty for any incomplete pass.
    steps = []
    for i, (t, x, z, mu) in enumerate(samples):
        begin = round(t / DT)
        end = round(samples[i + 1][0] / DT) if i + 1 < len(samples) else min(begin + 5, len(frames) - 1)
        cost = 0.0
        for j in range(begin + 1, end + 1):
            f = frames[j]
            b, p = f["balls"][IDX], f["tip"]
            delta = math.hypot(p[0] - b[0], p[1] - b[1])
            old = frames[j - 1]["balls"][IDX]
            v = f["tip_velocity"]
            slip = math.hypot(v[0] - (b[0] - old[0]) / DT, v[1] - (b[1] - old[1]) / DT)
            cost += 0.034 * min(delta / 0.004, 4.0) + 0.012 * min(slip / 0.025, 3.0) + 0.007
        cost += 0.025 * float(np.sum(np.tanh(z) ** 2))
        steps.append([x, z, mu, -cost])
    if steps:
        steps[-1][-1] += 4.0 if result["success"] else -4.0
    return steps


def simulate(group, seed, weights, std, *, departure=None, fault=None):
    opt, track = scene(group, seed)
    if fault == "late":
        opt = replace(opt, latency=0.12)
    elif fault == "invalid":
        opt = replace(opt, loss=1.0)
    elif fault:
        opt = replace(opt, fault=fault)
    field = Passive(robot, track)
    field.reset()
    policy = None if weights is None else Policy(weights, rng=np.random.default_rng(seed + 5100000), std=std)
    trace = {"frames": [], "camera": []}
    result = run(field, robot, start, core, options=opt, residual=policy, trace=trace, departure=departure)
    samples = policy.samples if policy is not None else []
    steps = reward(samples, trace["frames"], result)
    row = {
        key: result.get(key)
        for key in (
            "success",
            "bypassed",
            "reason",
            "end_s",
            "descent_s",
            "contact_s",
            "raised_s",
            "peak_error_mm",
            "peak_relative_mm_s",
            "dwell_error_mm",
            "dwell_slip_mm_s",
            "min_body_m_s",
            "contact_ball_m_s",
            "contact_body_m_s",
            "cue_error_mm",
            "departure",
        )
    }
    row.update(group=group, seed=seed, actions=len(steps))
    return row, steps


def episode(args):
    return simulate(*args)
