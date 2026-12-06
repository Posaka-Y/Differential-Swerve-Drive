"""Offline release sensitivity and rear-first trench handoff for the red opening."""

import argparse
import json
import math
from pathlib import Path

import numpy as np

import trench_entry
from camp_deposit_bench import Dock, yaw_matrix
from opening_four_ball import BASE_Z, PLAN, TARGETS, Clearance, validate_route

ROOT = trench_entry.ROOT
SNAPSHOT = Path(__file__).with_name("fixtures") / "opening_complete_snapshot.json"
RECORDING = ROOT / "tmp/four-ball-entry/integration-six-repeat"
WORK = ROOT / "tmp/track-c"
SWEEPS = {
    "x_mm": (-180, 180),
    "y_mm": (-180, 180),
    "yaw_deg": (-40, 40),
    "theta_deg": (-40, 40),
    "r_mm": (-180, 180),
    "z_sag_mm": (-20, 20),
}


class StaticView:
    """Single recorded transform with zero linear and angular velocity."""

    def __init__(self, transform):
        # Opening traces store XYZ for balls and XYZ + XYZW for the basket.
        if len(transform) == 3:
            transform = [*transform, 0., 0., 0., 1.]
        self.transform = np.array([transform], dtype=float)

    def get_transforms(self):
        return self.transform.copy()

    def get_velocities(self):
        return np.zeros((1, 6))


def snapshot_clearance(library, frame):
    return Clearance(
        library,
        {name: StaticView(position) for name, position in frame["balls"].items()},
        StaticView(frame["basket"]),
    )


def release_frames(trace):
    """Get the final sampled held-ball pose before each recorded release."""
    frames = {}
    with trace.open() as stream:
        for line in stream:
            frame = json.loads(line)
            if frame["phase"] == "release" and frame["held"] in TARGETS:
                frames[frame["held"]] = frame
    missing = set(TARGETS) - frames.keys()
    if missing:
        raise ValueError(f"Missing held release frames: {', '.join(sorted(missing))}")
    return frames


class ReleaseClearance:
    def __init__(self, guard, action, site, frame, nominal_height_mm):
        self.guard = guard
        self.pose = np.asarray(action["deposit"]["pose"], dtype=float)
        self.joints = np.asarray(action["deposit"]["routes"][site][-1], dtype=float)
        self.balls, self.camps = guard.obstacles({*frame["stored"], action["ball"]})
        # Use the recorded release measurement for the nominal vertical gap.
        self.nominal_height_mm = nominal_height_mm
        self.inner_radius = guard.rim * math.cos(math.pi / 32)

    def evaluate(self, *, x_mm=0., y_mm=0., yaw_deg=0., theta_deg=0., r_mm=0., z_sag_mm=0.):
        x, y, yaw = self.pose + [x_mm / 1000, y_mm / 1000, yaw_deg]
        q = self.joints + [math.radians(theta_deg), -z_sag_mm / 1000, r_mm / 1000, 0.]
        xyz = np.array([x, y, BASE_Z])
        rotation = yaw_matrix(math.radians(yaw))
        guard = self.guard
        guard.motion.dock = Dock(xyz, rotation)
        payload = guard.motion.ball_world(q)
        offset = np.linalg.norm(payload[:2] - self.camps[0, :2])
        moving = guard.bounds.boxes(guard.motion.body.world(q), rotation, xyz)
        fixed = guard.bounds.boxes(None, rotation, xyz, fixed=True)
        centers, extents = (np.vstack(pair) for pair in zip(moving, fixed))
        return {
            "height_mm": self.nominal_height_mm - z_sag_mm,
            "horizontal_mm": float(1000 * (self.inner_radius - guard.radius - offset)),
            "cad_clear": guard.check(
                centers, extents, np.full(3, guard.margin), self.balls, self.camps, payload
            ),
        }


def _passes(metrics):
    return {
        "height_mm": metrics["height_mm"] > 0,
        "horizontal_mm": metrics["horizontal_mm"] > 0,
        "cad_clear": metrics["cad_clear"],
    }


def _scan(release, axis, signed_limit, baseline):
    """Find the first sampled failure, then refine its pass/fail bracket."""
    boundaries = {
        name: {"last_pass": 0., "first_fail": None} if passed
        else {"last_pass": None, "first_fail": 0.}
        for name, passed in _passes(baseline).items()
    }

    def evaluate(amount):
        return _passes(release.evaluate(**{axis: amount}))

    sign = 1 if signed_limit > 0 else -1
    for magnitude in range(1, abs(signed_limit) + 1):
        amount = sign * magnitude
        for name, passed in evaluate(amount).items():
            row = boundaries[name]
            if row["first_fail"] is not None:
                continue
            if passed:
                row["last_pass"] = float(amount)
                continue
            low, high = row["last_pass"], float(amount)
            while abs(high - low) > 0.001:
                middle = (low + high) / 2
                if evaluate(middle)[name]:
                    low = middle
                else:
                    high = middle
            row.update(last_pass=low, first_fail=high)
        if all(row["first_fail"] is not None for row in boundaries.values()):
            break
    return boundaries


def write_clearance_boundaries(library, plan, frames, release_summary, output):
    """Write one-axis signed perturbation thresholds in mm or deg as named."""
    validate_route(plan)
    heights = {item["ball"]: item["rim_clearance_mm"] for item in release_summary["releases"]}
    results = {}
    for action in plan["route"]:
        ball = action["ball"]
        frame = frames[ball]
        release = ReleaseClearance(
            snapshot_clearance(library, frame), action, plan["release_sites"][ball],
            frame, heights[ball],
        )
        baseline = release.evaluate()
        results[ball] = {
            "frame_time_s": frame["t_s"],
            "baseline": baseline,
            "boundaries": {
                axis: {
                    "negative": _scan(release, axis, low, baseline),
                    "positive": _scan(release, axis, high, baseline),
                }
                for axis, (low, high) in SWEEPS.items()
            },
        }
    report = {
        "coarse_step": 1,
        "max_bracket_width": 0.001,
        "sweep_limits": SWEEPS,
        "releases": results,
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def verify_trench_handoff(library, frame, motor_rpm=60.):
    """Generate from a complete opening snapshot and verify the non-contact handoff."""
    guard = snapshot_clearance(library, frame)
    start = frame["pose"]
    steer = [-90.] * 3
    front = guard.field.camps["Front3"].copy()
    result = trench_entry.generate(guard, frame, start, steer, 3, front, motor_rpm)
    result.update(steer_assumed=True, assumed_steer_deg=steer, verified=False)
    if result["status"] != "ready":
        return result

    trajectory = result["trajectory"]
    initial = trajectory["pose_xy_rad"][0]
    xy_error = math.dist(initial[:2], start[:2])
    yaw_error = abs(math.remainder(initial[2] - math.radians(start[2]), math.tau))
    end_rpm = max(abs(rpm) for rpm in trajectory["wheel_rpm"][-1])
    handoff = result["handoff"]
    camps = dict(guard.field.camps)
    camps["RedCamp"] = frame["basket"][:3]
    camps["Front3"] = front
    positions = dict(guard.field.supplies)
    positions.update(frame["balls"])
    balls = np.array([xyz for name, xyz in positions.items() if name not in frame["stored"]])
    approach = trench_entry.approach_clear(
        guard, result["waypoints"][-1], handoff["pregrasp_waypoints"],
        balls, np.array(list(camps.values())),
    )
    result["checks"] = {
        "start_xy_error_m": xy_error,
        "start_yaw_error_rad": yaw_error,
        "end_max_abs_wheel_rpm": end_rpm,
        "approach_clear": approach,
    }
    result["verified"] = bool(
        xy_error <= 1e-6 and yaw_error <= 1e-6 and end_rpm <= 1e-8
        and result["entry_mode"] == "reverse" and approach
        and handoff["contact_verified"] is False
    )
    if result["verified"]:
        handoff["outcome"] = "待機姿勢到達（接触未検証）"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--recording", type=Path, default=RECORDING)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)

    def read(path):
        return json.loads(path.read_text())

    write_clearance_boundaries(
        args.library, read(PLAN), release_frames(args.recording / "trace.jsonl"),
        read(args.recording / "summary.json"), WORK / "clearance-boundaries.json",
    )
    handoff = verify_trench_handoff(args.library, read(args.snapshot))
    (WORK / "trench-handoff.json").write_text(
        json.dumps(handoff, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    return 0 if handoff["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
