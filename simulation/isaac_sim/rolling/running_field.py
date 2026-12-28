"""Run the recorded-speed four-ball opening and intercept on the same PhysX stage."""

import argparse
import json
from functools import partial
from pathlib import Path

import numpy as np

from simulation.match_strategy.physical import fast

from .arm import DT
from .contact import Impact, Push, configure, opening
from .driveby import IDX, NAMES, Options, display_name, run, world


class Field:
    def __init__(self, physics, robot, blue, drive):
        self.physics, self.robot, self.blue = physics, robot, blue
        self.drive = drive
        self.target = IDX
        self.offset = None
        self.baskets = np.array(list(robot.field.camps.values()))

    @property
    def held(self):
        return self.physics.held == NAMES[self.target]

    def state(self):
        bodies = [self.physics.balls[n] for n in NAMES]
        xyz = np.array([world(b.get_transforms()[0, :3], self.blue) for b in bodies], float)
        velocity = np.array([b.get_velocities()[0, :3] for b in bodies], float)
        if self.blue:
            velocity[:, :2] *= -1
        return xyz, velocity

    def catch(self, tip, pose):
        from tools.localization.core import rotate

        xyz, _ = self.state()
        if np.argmin(np.linalg.norm(xyz - tip, axis=1)) != self.target:
            raise ValueError("another ball under the lip")
        self.physics.catch(NAMES[self.target], world(tip, self.blue))
        self.offset = rotate(xyz[self.target, :2] - tip[:2], -pose[2])

    def advance(self, a, b, now, path, phase):
        from camp_deposit_bench import yaw_matrix
        from four_ball_physx import DT as physics_dt

        count = round(DT / physics_dt)
        for i in range(1, count + 1):
            tip = None
            q = a + (b - a) * (i / count)
            if self.drive:
                self.drive.step(now + (i - 1) * physics_dt, path, q[3:])
                if phase in ("descend", "seat"):
                    before = (
                        self.drive.tip()[:2]
                        - world(self.physics.balls[NAMES[self.target]].get_transforms()[0, :3], self.blue)[:2]
                    )
            if self.held:
                if self.drive:
                    q = np.r_[self.drive.state()[0], self.drive.upper.position()[:3]]
                tip = yaw_matrix(q[2]) @ (
                    self.robot.tip(q[3:]) + [*self.offset, -self.drive.shift if self.drive else 0.0]
                ) + [*q[:2], fast.BASE_Z]
                tip = world(tip, self.blue)
            self.physics.step(tip)
            if self.drive and phase in ("descend", "seat"):
                after = (
                    self.drive.tip()[:2]
                    - world(self.physics.balls[NAMES[self.target]].get_transforms()[0, :3], self.blue)[:2]
                )
                self.drive.slip = max(self.drive.slip, float(np.linalg.norm(after - before) / physics_dt))


def follow(
    physics,
    tensor,
    robot,
    last,
    opening,
    blue,
    *,
    dest,
    mode,
    options,
    drive=None,
    arm_policy=None,
    return_policy=None,
    impact=None,
    replay=None,
):
    from camera_four_ball import Eye
    from upper_sysid import CServoCore

    from .running_guard import Audit

    plant = Field(physics, robot, blue, drive)
    core = CServoCore(dest / "core")
    eye = None
    trace = {"camera": [], "frames": []}
    try:
        if drive:
            drive.begin(tensor, wide=options.adaptive)
        if mode == "rgb":
            eye = Eye(dest / "eye", options.seed)
        residual = departure = None
        if arm_policy:
            from rolling_rl.policy import Policy, load

            residual = Policy(load(arm_policy))
        if return_policy:
            from rolling_rl.departure import load_departure

            departure = load_departure(return_policy)
        result = run(
            plant,
            robot,
            last,
            core,
            eye=eye,
            options=options,
            audit=Audit(robot),
            trace=trace,
            residual=residual,
            departure=departure,
            replay=replay,
        )
        if residual is not None:
            result["arm_policy"] = arm_policy.name
            result["decisions"] = len(residual.samples)
        if return_policy:
            result["return_policy"] = return_policy.name
        t0 = opening[-1]["t_s"]
        camp = physics.basket_pose()
        stored = [display_name(n, blue) for n in fast.TARGETS if physics.inside(n, camp)]
        # Only the referee can join an anonymous detection to its opening
        # trace. The old lane benchmark still requires a wall rebound.
        name = display_name(NAMES[plant.target], blue)
        path = np.array([world(r["balls"][name], blue) for r in opening])
        pushed = np.linalg.norm(path[:, :2] - path[0, :2], axis=1)
        rebound = int(path[:, 1].argmin())
        result.update(
            handoff_s=t0,
            camp_at_end=stored,
            same_stage=True,
            blue=blue,
            push_start_s=next((r["t_s"] for r, d in zip(opening, pushed) if d > 0.005), None),
            lowest_y_m=float(path[rebound, 1]),
            rebound_s=opening[rebound]["t_s"],
            opening_peak_rise_mm=float(1000 * (path[:, 2] - robot.radius).max()),
            opening_displacement_m=float(pushed.max()),
        )
        result["pickup"] = result["success"]
        if result["target"] is None:
            for key in (
                "push_start_s",
                "lowest_y_m",
                "rebound_s",
                "opening_peak_rise_mm",
                "opening_displacement_m",
                "final_ball_m",
            ):
                result.pop(key, None)
        if impact:
            from dataclasses import asdict

            result["impact"] = asdict(impact)
        moved = (
            (pushed.max() > 0.25 and plant.target in (0, 1, 2))
            if options.adaptive
            else (pushed.max() > 1.0 and path[rebound, 1] < 0.10 and path[-1, 1] > 1.0)
        )
        result["success"] = bool(
            ((result["pickup"] and moved) or (mode == "direct" and result["bypassed"])) and len(stored) == 4
        )
        trace["result"] = result
        return result
    finally:
        if drive:
            drive.close()
        if eye is not None:
            eye.close()
        (dest / "intercept.json").write_text(json.dumps(trace, allow_nan=False) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("mode", choices=["rgb", "position", "direct"])
    ap.add_argument("--blue", action="store_true")
    ap.add_argument("--plane", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--wheels", action="store_true")
    ap.add_argument(
        "--impact", type=Path, help="JSON contact parameters for the opening, e.g. from impact_sweep"
    )
    ap.add_argument("--adaptive", action="store_true", help="multi-ball search and range-to-RGB refinement")
    ap.add_argument("--range-bias", type=float, default=0.0, help="relative simulated range error")
    ap.add_argument(
        "--wall-fit", action="store_true", help="estimate range scale from the mapped walls before searching"
    )
    ap.add_argument("--arm-policy", type=Path, help="offline XY feedforward correction")
    ap.add_argument("--return-policy", type=Path, help="offline path from the arc to the trench")
    ap.add_argument("--box", action="store_true", help="retain the original filled bracket for comparison")
    ap.add_argument(
        "--plan-ahead-ms", type=int, default=0, help="fixed interval from last planning input to actuation"
    )
    ap.add_argument(
        "--recorded-motion", type=Path, help="parent of obj_back06 and obj_fwd06 for a correlated-error trial"
    )
    ap.add_argument("--motion-prior", action="store_true", help="shrink noisy LiDAR velocities near rest")
    ap.add_argument(
        "--early-camera", action="store_true", help="start high camera observations 1.2 s before handoff"
    )
    args = ap.parse_args()
    if (args.early_camera or args.motion_prior) and not args.adaptive:
        ap.error("--early-camera and --motion-prior need --adaptive")
    work = args.work.resolve()
    if args.plan_ahead_ms and (not args.adaptive or args.plan_ahead_ms not in range(0, 701, 10)):
        ap.error("advance planning needs --adaptive and a 10 ms multiple in [0,700]")
    if not np.isfinite(args.range_bias) or args.range_bias <= -1:
        ap.error("1 + range bias must be finite and positive")
    tag = "-".join((args.mode, "blue" if args.blue else "red", "plane" if args.plane else "native"))
    dest = work / ("wheels-" + tag if args.wheels else tag)
    if args.box:
        if not args.wheels:
            ap.error("--box requires --wheels")
        dest = work / ("box-" + tag)
    if args.arm_policy or args.return_policy:
        if args.adaptive:
            ap.error("the fixed-lane policies require the original observation clock")
        if args.mode == "direct":
            ap.error("policies require a pickup run")
        prefix = "both" if args.arm_policy and args.return_policy else "arm" if args.arm_policy else "return"
        dest = work / (prefix + "-" + dest.name)
    if args.impact:
        dest = dest.with_name(args.impact.stem + "-" + dest.name)
    if args.adaptive:
        dest = dest.with_name("adaptive-" + dest.name)
    if args.range_bias:
        dest = dest.with_name(f"bias{args.range_bias:+g}-" + dest.name)
    if args.wall_fit:
        dest = dest.with_name("walls-" + dest.name)
    if args.plan_ahead_ms:
        dest = dest.with_name(f"lead{args.plan_ahead_ms}-" + dest.name)
    replay = None
    if args.recorded_motion:
        from .recorded import load, window

        replay = window(load(args.recorded_motion), args.seed)
        dest = dest.with_name("recorded-" + dest.name)
    if args.motion_prior:
        dest = dest.with_name("prior-" + dest.name)
    if args.early_camera:
        dest = dest.with_name("early-" + dest.name)
    if args.adaptive and args.seed != 42:
        dest = dest.with_name(f"seed{args.seed}-" + dest.name)
    dest.mkdir(parents=True, exist_ok=True)
    if args.mode == "rgb":
        eye = dest / "eye"
        eye.mkdir(exist_ok=True)
        meshes = work / "eye/meshes"
        if not (meshes / "opening.json").is_file():
            ap.error("export the opening CAD into WORK/eye first")
        if not (eye / "meshes").exists():
            (eye / "meshes").symlink_to(meshes, target_is_directory=True)
    motion, balls = opening()
    drive = None
    if args.wheels:
        from .chassis import Wheels

        if not args.plane:
            ap.error("--wheels needs --plane")
        drive = Wheels(work, args.blue, motion.pose[-1], box=args.box)
    impact = None
    if args.impact:
        impact = Impact(**json.loads(args.impact.read_text()))
        motion = Push(motion, impact)

    def prepare(stage):
        if impact:
            configure(stage, impact, args.blue)
        if drive:
            drive.mount(stage)

    fast.simulate(
        work / "host/libupper_arm_path.so",
        motion,
        motion.events,
        dest,
        balls,
        blue=args.blue,
        plane=args.plane,
        prepare_continuation=prepare,
        after_opening=partial(
            follow,
            dest=dest,
            mode=args.mode,
            options=Options(
                seed=args.seed,
                direct=args.mode == "direct",
                adaptive=args.adaptive,
                range_bias=args.range_bias,
                wall_fit=args.wall_fit,
                plan_ahead_ms=args.plan_ahead_ms,
                motion_prior=args.motion_prior,
                early_camera=args.early_camera,
            ),
            impact=impact,
            replay=replay,
            drive=drive,
            arm_policy=args.arm_policy,
            return_policy=args.return_policy,
        ),
    )


if __name__ == "__main__":
    main()
