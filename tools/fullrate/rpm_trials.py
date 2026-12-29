"""Build four independent, offline ROS package overlays. Never starts ROS or opens hardware."""

import argparse
import hashlib
import json
import math
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from tools.constants.robot_constants import CONSTANTS_HASH, DRIVE

RPMS = (15, 30, 45, 60)
TAPE_HASH = "f6cded799fba0cac2703949569c4f9345638f9c0157b31414dc2b7f9875bb89b"
SESSION_HASH = "e3c28ad82b18884ea7752d3d4c6723bd498c68e6319952e3e71335e7d3ae54d9"


def checked(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected source: {path.name}")
    return data.decode()


def profile_source(root, rpm):
    if type(rpm) is not int or rpm not in RPMS or CONSTANTS_HASH != 0xCC9BA9FA:
        raise ValueError("Unexpected RPM or constants revision")
    checked(root / "tools/dev_drive.py", SESSION_HASH)
    tape = checked(root / "tools/tape_cycle.py", TAPE_HASH)
    # Copy only the motion plan. The separate non-ROS hardware runner is not needed.
    plan = tape[tape.index("DISTANCE = ") : tape.index("@contextmanager")]
    return (
        "import math\nfrom tools.constants.robot_constants import DRIVE, CONSTANTS_HASH\n"
        "if CONSTANTS_HASH != 0xcc9ba9fa:\n    raise ValueError('unexpected drive constants')\n"
        f"TRIAL_RPM = {rpm}\n" + plan.replace("SPEED = 30 *", "SPEED = TRIAL_RPM *")
    )


def preflight(plan):
    """Simulate an ideal tracking plant at the ROS tick interval, with no I/O."""
    speed = plan.TRIAL_RPM * math.tau * DRIVE["wheel_radius_m"] / 60
    if not math.isclose(plan.SPEED, speed) or speed >= 0.25 * plan.LEG / 2:
        raise ValueError("Invalid plateau")
    cycle = plan.Plan()
    phases = [cycle.phase]
    peaks = []
    for tick in range(9000):
        t = tick * 0.02
        pos = cycle.target
        if cycle.phase in ("out", "back"):
            distance, _ = plan.profile(t - cycle.since)
            pos = distance if cycle.phase == "out" else plan.DISTANCE - distance
        v = cycle.update(t, (0, pos, 0, 0, 0, 0, 0), (0, 0, 0))
        if cycle.phase != phases[-1]:
            phases.append(cycle.phase)
        if abs(v) > speed or (v and (v > 0) != (cycle.phase == "out")):
            raise ValueError("Direction or speed mismatch")
        peaks.append(v)
        if cycle.done:
            break
    if (
        not cycle.done
        or phases != ["start", "out", "turn", "back", "home"]
        or max(peaks) != speed
        or min(peaks) != -speed
        or cycle.target != 0
        or set(cycle.leg_stops) != {"out", "back"}
        or any(stop["timeout"] for stop in cycle.leg_stops.values())
        or set(cycle.windows) != {"start", "turn", "home"}
    ):
        raise ValueError("Incomplete round trip")
    nominal = plan.LEG - 2 * plan.RAMP
    rotor_hz = plan.TRIAL_RPM * 19 / DRIVE["drive_ratio"] / 60
    return {
        "wheel_rpm_limit": plan.TRIAL_RPM,
        "speed_mps": speed,
        "distance_each_m": plan.DISTANCE,
        "ramp_s": plan.RAMP,
        "leg_s": plan.LEG,
        "rest_s": plan.REST,
        "ideal_cycle_s": t,
        "nominal_cruise_each_s": nominal,
        "after_500ms_each_end_s": nominal - 1,
        "predicted_hz": {str(k): rotor_hz * k for k in (7, 14, 28)},
    }


def build(root, output):
    if output.exists():
        raise FileExistsError(output)
    package = root / "ros2_ws/src/dsd_ros2/dsd_ros2"
    checked(root / "tools/dev_drive.py", SESSION_HASH)
    checked(
        package / "roundtrip_node.py",
        "c1e6ef1eeb76e23fb4e972c4f2499f3043299dde272226737c7d3a234ebb0e1b",
    )
    checked(
        package / "trial_recorder_node.py",
        "19f1376dc3f989cb4d4c3d97e8e9a4b8a5fc1c815825890e4cdabffb0f8c76c4",
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / "plans"
        for rpm in RPMS:
            src = profile_source(root, rpm)
            dest = staging / f"rpm{rpm}"
            pkg = dest / "dsd_ros2"
            pkg.mkdir(parents=True)
            for path in package.glob("*.py"):
                shutil.copyfile(path, pkg / path.name)
            subprocess.run(
                [sys.executable, str(Path(__file__).with_name("host.py")), str(dest)],
                check=True,
            )
            profile = pkg / "rpm_profile.py"
            profile.write_text(src)
            report = preflight(SimpleNamespace(**runpy.run_path(str(profile))))
            runner = pkg / "roundtrip_node.py"
            text = (
                runner.read_text()
                .replace(
                    "from tools.tape_cycle import SPEED, Plan",
                    "from .rpm_profile import SPEED, Plan, TRIAL_RPM",
                )
                .replace(
                    'self.transition("中立でOptionsを1回")',
                    'self.transition(f"{TRIAL_RPM} rpm上限・中立でOptionsを1回")',
                )
                .replace('"vx": v,', '"vx": v, "trial_rpm_limit": TRIAL_RPM,')
            )
            runner.write_text(text)
            for path in pkg.glob("*.py"):
                compile(path.read_text(), str(path), "exec")
            report["sha256"] = {
                name: hashlib.sha256((pkg / name).read_bytes()).hexdigest()
                for name in (
                    "rpm_profile.py",
                    "roundtrip_node.py",
                    "central_bridge_node.py",
                    "trial_recorder_node.py",
                )
            }
            (dest / "plan.json").write_text(json.dumps(report, indent=2) + "\n")
        staging.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.source_root, args.output)
