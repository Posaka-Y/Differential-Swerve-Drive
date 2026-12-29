"""3-wheel PhysX + synthetic RGB Isaac Sim paired verification: Rule-Based vs DR-PPO.

Runs one Kit simulation per invocation (matching rolling.running_field's single-stage
architecture) with identical opening contact, 3-wheel current-controlled chassis,
synthetic wrist RGB camera (30 fps, 50 ms latency), and safety audit.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from functools import partial
from pathlib import Path

import numpy as np
from rolling.chassis import Wheels
from rolling.contact import Impact, Push, configure, opening
from rolling.driveby import NAMES, Options, display_name, world
from rolling.recorded import load as load_recorded, window as recorded_window
from rolling.running_field import Field
from rolling.running_guard import Audit
from simulation.match_strategy.physical import fast

from .policy import ArmPolicy, PlannerPolicy, load_bundle
from .runner import run_episode


def _follow_physics(
    physics,
    tensor,
    robot,
    last,
    opening_trace,
    blue: bool,
    *,
    dest: Path,
    options: Options,
    drive: Wheels,
    policy_path: Path | None = None,
    impact: Impact | None = None,
    replay=None,
):
    from camera_four_ball import Eye
    from upper_sysid import CServoCore

    plant = Field(physics, robot, blue, drive)
    core = CServoCore(dest / "core")
    eye = None
    trace = {"camera": [], "frames": []}
    try:
        drive.begin(tensor, wide=True)
        eye = Eye(dest / "eye", options.seed)
        pp = ap = None
        if policy_path is not None:
            p_layers, a_layers, _ = load_bundle(policy_path)
            pp = PlannerPolicy(p_layers, rng=None, std=0.0)
            ap = ArmPolicy(a_layers, rng=None, std=0.0)
        result = run_episode(
            plant,
            robot,
            last,
            core,
            eye=eye,
            options=options,
            audit=Audit(robot),
            trace=trace,
            planner_policy=pp,
            arm_policy=ap,
            replay=replay,
            use_fast=True,
        )
        if policy_path is not None:
            result["rl_policy"] = policy_path.name
            result["arm_decisions"] = len(ap.samples)
        t0 = opening_trace[-1]["t_s"]
        camp = physics.basket_pose()
        stored = [display_name(n, blue) for n in fast.TARGETS if physics.inside(n, camp)]
        name = display_name(NAMES[plant.target], blue)
        path = np.array([world(r["balls"][name], blue) for r in opening_trace])
        pushed = np.linalg.norm(path[:, :2] - path[0, :2], axis=1)
        rebound = int(path[:, 1].argmin())
        result.update(
            handoff_s=t0,
            camp_at_end=stored,
            same_stage=True,
            blue=blue,
            push_start_s=next((r["t_s"] for r, d in zip(opening_trace, pushed) if d > 0.005), None),
            lowest_y_m=float(path[rebound, 1]),
            rebound_s=opening_trace[rebound]["t_s"],
            opening_peak_rise_mm=float(1000 * (path[:, 2] - robot.radius).max()),
            opening_displacement_m=float(pushed.max()),
        )
        result["pickup"] = result["success"]
        if impact:
            result["impact"] = asdict(impact)
        moved = pushed.max() > 0.25 and plant.target in (0, 1, 2)
        result["success"] = bool(result["pickup"] and moved and len(stored) == 4)
        trace["result"] = result
        return result
    finally:
        drive.close()
        if eye is not None:
            eye.close()
        (dest / "intercept.json").write_text(json.dumps(trace, allow_nan=False) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("dest", type=Path)
    ap.add_argument("--impact", type=Path, required=True)
    ap.add_argument("--blue", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--policy", type=Path, default=None, help="DR-PPO policy JSON (omit for rule-based)")
    ap.add_argument("--recorded-motion", type=Path, default=None)
    ap.add_argument("--motion-prior", action="store_true")
    ap.add_argument("--early-camera", action="store_true")
    args = ap.parse_args()

    work = args.work.resolve()
    dest = args.dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    eye_dir = dest / "eye"
    eye_dir.mkdir(exist_ok=True)
    meshes = work / "eye/meshes"
    if not (meshes / "opening.json").is_file():
        ap.error("export the opening CAD into WORK/eye first via blender_replay/cad_export.py")
    if not (eye_dir / "meshes").exists():
        (eye_dir / "meshes").symlink_to(meshes, target_is_directory=True)

    motion, balls = opening()
    drive = Wheels(work, args.blue, motion.pose[-1], box=False)
    impact = Impact(**json.loads(args.impact.read_text()))
    motion = Push(motion, impact)
    replay = recorded_window(load_recorded(args.recorded_motion), args.seed) if args.recorded_motion else None

    def prepare(stage):
        configure(stage, impact, args.blue)
        drive.mount(stage)

    fast.simulate(
        work / "host/libupper_arm_path.so",
        motion,
        motion.events,
        dest,
        balls,
        blue=args.blue,
        plane=True,
        prepare_continuation=prepare,
        after_opening=partial(
            _follow_physics,
            dest=dest,
            options=Options(
                seed=args.seed,
                adaptive=True,
                motion_prior=args.motion_prior,
                early_camera=args.early_camera,
            ),
            drive=drive,
            policy_path=args.policy.resolve() if args.policy else None,
            impact=impact,
            replay=replay,
        ),
    )


if __name__ == "__main__":
    main()
