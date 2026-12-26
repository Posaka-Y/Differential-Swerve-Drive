"""Arm-camera correction in the overlapped opening four-ball sequence.

  plan    leave time for one correction before every last descent
  trials  displaced balls and base pose errors: render, detect, correct, score (no PhysX)
  run     replay one saved trial in PhysX

Each pickup: the arm arrives high over the expected ball, the next 30 fps frame is rendered from
CAD through the 2026-12-16 lens calibration, the visible edge of the red ball gives its centre,
and theta/R move to the measured position while Z keeps descending. A second frame must agree
before the last 75 mm, otherwise the descent stops. Deposits use the field pose alone.
Units: m, rad, s.
"""

import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import fast_four_ball as fast
import numpy as np
from fast_four_ball import BASE_Z, HERE, THETA, YAW, R, X, Y, Z

sys.path.insert(0, str(HERE.parents[1]))
FPS = 30.0
LATENCY_S = 0.08  # exposure to corrected command; assumption, not measured on the robot
CORRECTION_M = 0.030  # largest correction the time budget covers
EARLY_S = 0.04  # the frame may be taken this long before the arm has settled
REACT_S = 0.32  # waiting for a frame, latency and a CORRECTION_M move (0.245 s at the R limits)
AGREE_M = 0.005  # existing pickup criterion of the simulator
GATE_M = 0.060  # below half of the 150 mm ball spacing
STAMP_S = 0.015  # uniform error of the image time stamp
BASE_M, BASE_RAD, BALL_M = 0.015, math.radians(1.0), 0.005  # uniform disc / range / disc
LENS_IN_LINK = np.array([0.0345, 0.000001, -0.055])
AXES_IN_LINK = np.array([[0.0, -1.0, 0.0], [0.0, 0.0, 1.0], [-1.0, 0.0, 0.0]])  # image right, up, back
SIZE, PIN, PIN_F = (1344, 760), (1400, 860), 710.0
# Unlike fast_four_ball.DOCKS, the arm reaches 32 mm around each ball (chassis clearance included) and
# the chassis stays clear when it stops 18 mm or more off. No single stop does that for Red04 and still
# reaches the camp, so the base shifts to the Red09 stop while lifting it.
DOCKS = {
    "Red04": (1.54, 2.87, 105.0, 0.075),
    "Red09": (1.54, 2.95, 100.0, 0.075),
    "Red10": (1.50, 2.97, 80.0, 0.075),
    "Red11": (1.42, 3.02, 70.0, 0.082),
}
DROPS = {"Red04": "Red09"}
PLAN = HERE / "camera_four_ball_plan.json"


def turn(yaw, xy):
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([c * xy[0] - s * xy[1], s * xy[0] + c * xy[1]])


def lens_pose(robot, pose):
    """Lens position and image axes in the field, from the CAD kinematics."""
    from camp_deposit_bench import yaw_matrix

    link = robot.body.world(np.r_[pose[3:], 0.0])["r_link_3"]
    rot = yaw_matrix(pose[YAW])
    return (
        rot @ (link[:3, :3] @ LENS_IN_LINK + link[:3, 3]) + [pose[X], pose[Y], BASE_Z],
        AXES_IN_LINK @ link[:3, :3].T @ rot.T,
    )


class Eye:
    """Renders the sensor image and measures red balls in it."""

    def __init__(self, work, seed, lens_bias=(0.0, 0.0), gain=1.0):
        import cv2
        from perception.ak_camera import world_slopes
        from perception.occluded_ball import locate

        self.cv2, self.detect = cv2, locate
        self.work, self.count, self.rng = work, 0, np.random.default_rng(seed)
        self.lens_bias, self.gain = lens_bias, gain  # believed minus true lens: outward, up [m]
        self.images = work / "images"
        self.images.mkdir(exist_ok=True)
        y, x = np.indices(SIZE[::-1], dtype=float)
        s = world_slopes(np.stack((x, y), axis=-1), 2)
        self.maps = [(s[..., i] * PIN_F + (PIN[i] - 1) / 2).astype(np.float32) for i in range(2)]
        if any(m.min() < 0 or m.max() > n - 1 for m, n in zip(self.maps, PIN)):
            raise ValueError("pinhole render is narrower than the lens")
        self.log = (work / "blender.log").open("w")
        self.process = subprocess.Popen(
            [
                "blender",
                "--background",
                "--factory-startup",
                "--threads",
                "4",
                "--python-exit-code",
                "1",
                "--python",
                str(HERE / "blender_replay/arm_eye.py"),
                "--",
                str(work),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.log,
            text=True,
        )
        self.wait("EYE READY")

    def wait(self, mark):
        for text in self.process.stdout:
            self.log.write(text)
            if text.startswith(mark):
                return
        raise RuntimeError("Blender stopped, see blender.log")

    def shoot(self, robot, pose, balls):
        """8-bit RGB sensor image at the true pose."""
        lens, axes = lens_pose(robot, pose)
        path = self.images / f"{self.count:04d}.png"
        self.count += 1
        request = {
            "root": [*pose[:2], BASE_Z, pose[YAW]],
            "lens": lens.tolist(),
            "axes": axes.tolist(),
            "size": PIN,
            "focal_px": PIN_F,
            "path": str(path),
            "balls": {k: list(map(float, v)) for k, v in balls.items()},
            "joints": {"link": pose[THETA], "z_link": pose[Z], "r_link": pose[R], "gripper_link": 0.0},
        }
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()
        self.wait("EYE DONE")
        image = self.cv2.remap(self.cv2.imread(str(path)), *self.maps, self.cv2.INTER_LINEAR)
        image = np.clip(image * self.gain + self.rng.normal(0, 3, image.shape), 0, 255).astype(np.uint8)
        self.cv2.imwrite(str(path), image)
        return image[:, :, ::-1].copy(), path

    def measure(self, robot, rgb, pose):
        """Field XY of every red ball, as seen from the believed pose."""
        start = time.perf_counter()
        lens, axes = lens_pose(robot, pose)
        lens = lens + self.lens_bias[0] * axes[1] + self.lens_bias[1] * axes[2]
        found = self.detect(rgb, lens[2])
        self.detect_ms = 1000 * (time.perf_counter() - start)
        out = []
        for (right, down), _ in found:
            ray = right * axes[0] - down * axes[1] - axes[2]
            out.append((lens + ray * (lens[2] - robot.radius) / -ray[2])[:2])
        return np.array(out).reshape(-1, 2)

    def close(self):
        self.process.stdin.close()
        self.process.wait()
        self.log.close()


class Shifted:
    """True motion: the believed timeline displaced by the base pose error at each stop."""

    def __init__(self, line, errors):
        self.line, self.errors = line, errors  # [(start, end of the change, (x, y, yaw))]
        self.start = line.start

    def sample(self, t, lag=(0.0, 0.0, 0.0)):
        t = np.atleast_1d(np.asarray(t, dtype=float))
        out = self.line.sample(t, lag)
        old = np.zeros(3)
        for begin, end, value in self.errors:
            out[:, :3] += np.clip((t - begin) / (end - begin), 0, 1)[:, None] * (np.asarray(value) - old)
            old = np.asarray(value)
        return out


def draw(rng, names, stamp=STAMP_S):
    def disc(radius):
        a = rng.uniform(0, math.tau)
        return radius * math.sqrt(rng.uniform()) * np.array([math.cos(a), math.sin(a)])

    stops = [np.r_[disc(BASE_M), rng.uniform(-BASE_RAD, BASE_RAD)] for _ in fast.TARGETS]
    return {
        "base": dict(zip(fast.TARGETS, stops)),
        "balls": {k: disc(BALL_M) for k in names},
        "stamp": float(rng.uniform(-stamp, stamp)),
        "phase": float(rng.uniform(0, 1 / FPS)),
    }


def execute(robot, plan, supplies, case, eye=None):
    """One sequence. eye=None drives to the nominal positions."""
    line = fast.Timeline(plan["start"])
    t = 0.0
    for m in plan["moves"][:3]:  # the push, unchanged
        line.move(m["axis"], line.last[m["axis"]] + m["delta"], m["at"])
    t = plan["events"][1]["t"]
    events = [{"t": 0.0, "kind": "start"}, {"t": t, "kind": "push_end"}]
    true = {k: np.r_[v[:2] + case["balls"].get(k, 0.0), v[2]] for k, v in supplies.items()}
    errors, picks, stored = [], [], []
    for name in fast.TARGETS:
        x, y, yaw, _ = DOCKS[name]
        dock = np.array([x, y, math.radians(yaw)])
        arm = robot.solve(dock, supplies[name], robot.z_floor, line.last[THETA])
        side, end = fast.fetch_moves(line, t, dock, arm, plan["delays_s"]["fetch_" + name])
        error = case["base"][name]
        if not errors or not np.array_equal(errors[-1][2], error):
            errors.append((t, side, error))
        truth = Shifted(line, errors)
        visible = {k: p for k, p in true.items() if k not in stored}
        visible.update({k: np.array([20.0, 20.0, 0.0]) for k in stored})
        pick = {"ball": name, "frames": [], "stop": None}

        def look(after, truth=truth, visible=visible, name=name, pick=pick):
            at = case["phase"] + math.ceil((after - case["phase"]) * FPS - 1e-9) / FPS
            rgb, path = eye.shoot(robot, truth.sample(at)[0], visible)
            seen = eye.measure(robot, rgb, line.sample(at + case["stamp"])[0])
            near = [p for p in seen if np.linalg.norm(p - supplies[name][:2]) < GATE_M]
            pick["frames"].append(
                {
                    "t": at,
                    "image": path.name,
                    "detect_ms": eye.detect_ms,
                    "seen": seen.tolist(),
                    "z_m": float(truth.sample(at)[0, Z]),
                }
            )
            return at + LATENCY_S, near[0] if len(near) == 1 else None

        if eye:
            command, found = look(side - EARLY_S)
            if found is None:
                pick["stop"] = "ball not identified"
            elif np.linalg.norm(found - supplies[name][:2]) > CORRECTION_M:
                pick["stop"] = "correction too large"
            else:
                try:
                    aim = robot.solve(dock, found, robot.z_floor, line.last[THETA])
                    if not robot.lib.arm_segment_clear(robot.Pose(*aim, 0.0), robot.Pose(*aim, 0.0)):
                        raise ValueError
                except ValueError:
                    aim = arm
                    pick["stop"] = "outside the arm range"
                done = max(line.move(THETA, aim[0], command), line.move(R, aim[2], command))
                pick["correction_mm"] = 1000 * float(np.linalg.norm(found - supplies[name][:2]))
                pick["spare_s"] = end - fast.last_descent() - done
                answer, again = look(done)
                tip = turn(dock[2], robot.tip(line.last[3:])[:2]) + dock[:2]
                pick["before_contact_s"] = end - answer
                if pick["stop"]:
                    pass
                elif pick["spare_s"] < 0:
                    pick["stop"] = "correction too late"
                elif again is None or np.linalg.norm(again - tip) > AGREE_M:
                    pick["stop"] = "second frame disagrees"
        t = max(side, end) + fast.CATCH_S
        pose = truth.sample(t)[0]
        tip = turn(pose[YAW], robot.tip(pose[3:])[:2]) + pose[:2]
        pick["miss_mm"] = 1000 * float(np.linalg.norm(tip - true[name][:2]))
        picks.append(pick)
        events.append({"t": t, "kind": "catch", "ball": name})
        stored.append(name)
        other = DROPS.get(name, name)
        x, y, yaw, offset = DOCKS[other]
        dock = np.array([x, y, math.radians(yaw)])
        arm = robot.solve(dock, fast.drop_point(robot, dock, offset), robot.z_top, line.last[THETA])
        begin, t = t, fast.carry_moves(line, t, dock, arm, plan["delays_s"]["carry_" + name])
        if other != name:
            errors.append((begin, t, case["base"][other]))
        t += fast.RELEASE_S
        pose = truth.sample(t)[0]
        pick["deposit_mm"] = 1000 * float(
            np.linalg.norm(turn(pose[YAW], robot.tip(pose[3:])[:2]) + pose[:2] - robot.camp[:2])
        )
        events.append({"t": t, "kind": "release", "ball": name})
    return truth, events, picks, true


def contact(robot, line, events, balls):
    """First actual contact on the true motion (CAD boxes, no added margin)."""
    margin, fast.MARGIN = fast.MARGIN, np.zeros(3)
    try:
        gone, begin, held = set(fast.PUSHED), 0.0, False
        for event in events[1:]:
            skip = gone if held or "ball" not in event else gone | {event["ball"]}
            rest = np.array([p for k, p in balls.items() if k not in skip])
            bad = robot.check(line, begin, event["t"], rest, held, step=0.008)
            if bad:
                return {"t_s": bad[0], "reason": bad[1]}
            begin, held = event["t"], event["kind"] == "catch"
            gone = gone | {event.get("ball")} if held else gone
            if event["kind"] == "push_end":
                gone = set()
        return None
    finally:
        fast.MARGIN = margin


def field_balls(robot, run):
    supplies = {
        k: np.asarray(v, dtype=float) for k, v in robot.field.supplies.items() if k.startswith("Red")
    }
    moved = json.loads(run.read_text())["push_end_balls"]
    return {**supplies, **{k: np.array(moved[k]) for k in fast.PUSHED}}


def encode(value):
    return value.tolist() if isinstance(value, (np.ndarray, np.generic)) else str(value)


def trials(args, robot, plan, supplies):
    eye = Eye(args.work.resolve(), args.seed, np.array(args.lens_bias_mm) / 1000, args.gain)
    rows = []
    try:
        for i in range(args.count):
            rng = np.random.default_rng([args.seed, i])
            case = draw(rng, [k for k in supplies if k not in fast.PUSHED], args.stamp_ms / 1000)
            row = {"index": i, "case": case}
            for label, use in (("camera", eye), ("blind", None)):
                line, events, picks, balls = execute(robot, plan, supplies, case, use)
                hit = contact(robot, line, events, balls)
                row[label] = {
                    "picks": picks,
                    "contact": hit,
                    "last_release_s": events[-1]["t"],
                    "good": hit is None
                    and all(p["stop"] is None and p["miss_mm"] <= 1000 * AGREE_M for p in picks),
                }
                if label == "camera":
                    row["replay"] = {
                        "start": line.line.start,
                        "moves": line.line.moves,
                        "errors": line.errors,
                        "events": events,
                        "balls": balls,
                    }
            rows.append(row)
            print(
                i,
                {
                    k: (
                        row[k]["good"],
                        [round(p["miss_mm"], 1) for p in row[k]["picks"]],
                        [p["stop"] for p in row[k]["picks"] if p["stop"]],
                        row[k]["contact"],
                    )
                    for k in ("camera", "blind")
                },
                flush=True,
            )
    finally:
        eye.close()
    (args.work / "trials.json").write_text(json.dumps(rows, default=encode) + "\n")
    summary = {
        "trials": len(rows),
        "seed": args.seed,
        "stamp_ms": args.stamp_ms,
        "lens_bias_mm": args.lens_bias_mm,
        "gain": args.gain,
    }
    for label in ("camera", "blind"):
        picks = [p for r in rows for p in r[label]["picks"]]
        miss = np.array([p["miss_mm"] for p in picks])
        summary[label] = {
            "sequences_good": sum(r[label]["good"] for r in rows),
            "picks": len(picks),
            "picks_within_5mm": int((miss <= 5).sum()),
            "miss_median_mm": float(np.median(miss)),
            "miss_max_mm": float(miss.max()),
            "stops": [p["stop"] for p in picks if p["stop"]],
            "contacts": sum(r[label]["contact"] is not None for r in rows),
            "deposit_max_mm": max(p["deposit_mm"] for p in picks),
            "last_release_s": [
                min(r[label]["last_release_s"] for r in rows),
                max(r[label]["last_release_s"] for r in rows),
            ],
        }
        if label == "camera":
            summary[label].update(
                {
                    k: [f(p[k] for p in picks if k in p) for f in (min, max)]
                    for k in ("correction_mm", "spare_s", "before_contact_s")
                },
                detect_ms_max=max(f["detect_ms"] for p in picks for f in p["frames"]),
            )
    (args.work / "summary.json").write_text(json.dumps(summary, indent=1, default=encode) + "\n")
    print(json.dumps(summary, indent=1, default=encode))


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("plan", "trials", "run"))
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument(
        "--balls", type=Path, help="summary.json of a fast_four_ball.py run (pushed ball positions)"
    )
    parser.add_argument(
        "--work", type=Path, help="holds meshes/ from cad_export.py; receives images and results"
    )
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=1223)
    parser.add_argument(
        "--stamp-ms", type=float, default=1000 * STAMP_S, help="largest image time stamp error"
    )
    parser.add_argument(
        "--lens-bias-mm",
        type=float,
        nargs=2,
        default=(0.0, 0.0),
        metavar=("OUT", "UP"),
        help="calibration error",
    )
    parser.add_argument("--gain", type=float, default=1.0, help="image brightness")
    parser.add_argument("--trial", type=int, default=0)
    parser.add_argument(
        "--blue",
        action="store_true",
        help="Replay the saved correction sequence on the actual blue camp and balls",
    )
    parser.add_argument(
        "--plane", action="store_true", help="Compare Z=0 plane contact against the default floor"
    )
    parser.add_argument("--output", type=Path, help="new directory for run")
    args = parser.parse_args()
    if args.command == "run":
        case = json.loads((args.work / "trials.json").read_text())[args.trial]["replay"]
        line = fast.Timeline(case["start"])
        line.moves = case["moves"]
        args.output.mkdir(parents=True)
        balls = {k: v for k, v in case["balls"].items() if k not in fast.PUSHED}
        fast.MARGIN = np.zeros(3)  # the errors are already in the motion: test for real contact
        fast.simulate(
            args.library,
            Shifted(line, case["errors"]),
            case["events"],
            args.output,
            balls,
            blue=args.blue,
            plane=args.plane,
        )
        return
    if args.blue or args.plane:
        parser.error("--blue and --plane are for run only; camera trials use the red images")
    robot = fast.Robot(args.library)
    supplies = field_balls(robot, args.balls)
    if args.command == "plan":
        line, events, delays = fast.make_plan(robot, supplies, REACT_S, DOCKS, DROPS)
        result = fast.audit(robot, line, events, lambda t: supplies, events[-1]["t"])
        PLAN.write_text(
            json.dumps(
                fast.dump(line, events, {"delays_s": delays, "audit": result}), indent=1, default=encode
            )
            + "\n"
        )
        print(json.dumps(result, indent=1), events[-1])
        return
    trials(args, robot, json.loads(PLAN.read_text()), supplies)


if __name__ == "__main__":
    main()
