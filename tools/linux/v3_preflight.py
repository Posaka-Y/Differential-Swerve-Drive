"""Read-only V3 checks. Exit 1 on FAIL. Known Fusion limit differences only warn."""

import argparse
from contextlib import suppress
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from tools.constants import camera_calibration, check_urdf_tf_contract as contract, gen_robot_constants as gen

HEADER = ROOT / "central_firmware/include/generated/robot_constants.h"
SIL = ROOT / "central_firmware/build/host/sil/sil_bridge_cli"
PORTS = ("/dev/dsd-central", "/dev/dsd-lidar", "/dev/dsd-camera")
KNOWN_LIMITS = {
    "z_link (m): URDF [-0.1675, 0.195], expected [-0.156, 0.2]",
    "r_link (m): URDF [0.125, 0.505], expected [-0.065, 0.305]",
    "link (rad): URDF [-4.712389, 0.0], expected [-6.258750697651666, -1.5952309363228172]",
}


def find_dualsense():
    """Return an open Sony gamepad, excluding motion and touch event nodes."""
    from evdev import InputDevice, ecodes as e, list_devices

    for path in sorted(list_devices()):
        try:
            device = InputDevice(path)
        except OSError:
            continue
        try:
            if (device.info.vendor, device.info.product) == (0x054C, 0x0CE6):
                caps = device.capabilities(absinfo=False)
                if {e.ABS_X, e.ABS_Y, e.ABS_RX, e.ABS_RY} <= set(caps.get(e.EV_ABS, ())) and {
                    e.BTN_START, e.BTN_EAST, e.BTN_TR, e.BTN_TL, e.BTN_WEST
                } <= set(caps.get(e.EV_KEY, ())):
                    return device
        except OSError:
            pass  # Unplugged during enumeration.
        with suppress(OSError):
            device.close()
    return None


def constants():
    def digest(header):
        match = re.search(r"^#define DSD_ROBOT_CONSTANTS_HASH UINT32_C\((0x[0-9a-fA-F]{8})\)$", header, re.M)
        if not match:
            raise ValueError("missing or malformed DSD_ROBOT_CONSTANTS_HASH")
        return match[1].lower()

    expected = digest(gen.generate(json.loads(gen.SOURCE.read_text()))[HEADER])
    actual = digest(HEADER.read_text())
    return ("PASS" if actual == expected else "FAIL", f"JSON {expected}, header {actual}")


def camera():
    camera_calibration.load()
    return "PASS", "config/camera_calibration.json"


def urdf():
    errors = contract.check(ET.parse(contract.URDF).getroot())["errors"]
    if not errors:
        return "PASS", "URDF and TF match"
    detail = " | ".join(("known: " if e in KNOWN_LIMITS else "unexpected: ") + e for e in errors)
    return ("WARN" if set(errors) <= KNOWN_LIMITS else "FAIL", detail)


def port(path):
    if not os.path.exists(path):
        return "FAIL", "missing"
    if not os.access(path, os.R_OK | os.W_OK):
        return "FAIL", "requires read and write permission"
    return "PASS", "read/write"


def dualsense():
    device = find_dualsense()
    if device is None:
        return "FAIL", "no accessible DualSense gamepad"
    try:
        device.active_keys()
        return "PASS", device.path
    finally:
        device.close()


def command(args, success, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, timeout=10, **kwargs)
    if result.returncode:
        return "FAIL", (result.stderr or result.stdout).strip() or f"exit {result.returncode}"
    return "PASS", success or result.stdout.strip()


def workspace():
    # Use the active ROS installation, or the same Jazzy runtime as the SIL tests.
    python = [sys.executable] if importlib.util.find_spec("rclpy") else [
        "bash", "simulation/isaac_sim/run_ros2.sh", "--python"
    ]
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([".", "ros2_ws/src/dsd_ros2", env.get("PYTHONPATH", "")])
    modules = "dsd_ros2.central_bridge_node, dsd_ros2.teleop_node"
    return command([*python, "-B", "-c", "import " + modules], modules, cwd=ROOT, env=env)


def diagnose(mode, ports=()):
    checks = []

    def check(name, probe, *args):
        try:
            status, detail = probe(*args)
        except Exception as exc:
            # One unavailable dependency must not hide the other diagnostics.
            status, detail = "FAIL", f"{type(exc).__name__}: {exc}"
        checks.append(dict(name=name, status=status, detail=detail))

    check("CONSTANTS_HASH", constants)
    if mode not in ("central", "bench"):
        check("camera_calibration", camera)
        check("urdf_tf", urdf)
    if mode == "sim":
        ready = SIL.is_file() and os.access(SIL, os.X_OK)
        checks.append(dict(name="sil_bridge_cli", status="PASS" if ready else "FAIL",
                           detail=str(SIL.relative_to(ROOT))))
        check("ros2_ws", workspace)
    else:
        required = ("/dev/dsd-central",) if mode in ("central", "bench") else PORTS
        for path in dict.fromkeys((*required, *ports)):
            check(path, port, path)
        if mode != "central":
            check("DualSense", dualsense)
        ros = shutil.which("ros2")
        checks.append(dict(name="ros2", status="PASS" if ros else "FAIL", detail=ros or "not on PATH"))
        if mode == "bench":
            for module in ("dsd_msgs.msg", "dsd_ros2.central_bridge_node", "dsd_ros2.teleop_node"):
                check(module, command, [sys.executable, "-B", "-c", "import " + module], module)
            return checks
        packages = ("dsd_msgs",) if mode == "central" else ("urg_node2_nl", "dsd_msgs", "rosbag2_storage_mcap")
        for package in packages:
            check(package, command, ["ros2", "pkg", "prefix", package], None)
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("sim", "hardware", "central", "bench"), default="sim",
                        help="central: USB/ROS only. bench: USB, DualSense and ROS imports. Neither checks motion readiness")
    parser.add_argument("--port", action="append", default=[], help="additional hardware port (repeatable)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    checks = diagnose(args.mode, args.port)
    ok = all(c["status"] != "FAIL" for c in checks)
    if args.json:
        print(json.dumps(dict(mode=args.mode, ok=ok, checks=checks), ensure_ascii=False))
    else:
        if args.mode == "central":
            print("Central USB/ROS environment only (no motion readiness check)")
        for row in checks:
            print("{status:4}  {name:24}  {detail}".format(**row))
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())
