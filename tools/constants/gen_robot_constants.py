"""Generate C99/C++11 and Python constants from the REP-103 machine description."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from pprint import pformat
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "config/robot_constants.json"


def require(condition, field):
    if not condition:
        raise ValueError(f"invalid {field}")


def validate(c):
    def number(value):
        return type(value) in (float, int) and math.isfinite(value)

    require(c["schema_version"] == 1 and c["frame_convention"] == dict(
        standard="REP-103", frame="base_link", x="forward", y="left", z="up", yaw="ccw"), "frame")
    d = c["drive"]
    for key in ("wheel_radius_m", "module_radius_m", "drive_ratio", "steer_ratio", "planned_motor_rpm"):
        require(number(d[key]) and d[key] > 0, key)
    require(0 <= d["flip_hysteresis_deg"] < 180 and d["flip_max_wheel_rpm"] >= 0
            and d["zero_speed_epsilon_mps"] >= 0, "coordinator limits")
    require(len(d["modules"]) == 3, "module count")
    for i, module in enumerate(d["modules"]):
        angle = math.radians(d["unit1_phase_deg"] + 120 * i)
        for axis, direction in zip(("x_m", "y_m"), (math.cos(angle), math.sin(angle))):
            require(abs(module[axis] - direction * d["module_radius_m"]) < 1e-12, axis)
        require(module["radius_scale"] > 0, "radius scale")
    # The installed radial jig and CAN ID order are central-side calibration.
    # Keep the shared ring dimensions and node protocol profile unchanged.
    mounts = c["drive_installation"]
    require(len(mounts) == 3, "installation count")
    for i, mount in enumerate(mounts):
        pos, front, sign = (mount[k] for k in ("position_deg", "front_local_deg", "wheel_sign"))
        require(number(pos) and number(front) and -180 <= front <= 180
                and type(sign) is int and sign in (-1, 1), "installation values")
        require(abs(math.remainder(pos + front, 180)) < 1e-6, "radial jig")
        require(abs(math.remainder(pos - mounts[0]["position_deg"] + 120*i, 360)) < 1e-6,
                "installed CAN order")
    o = c["odometry"]
    require(o["wheel_diameter_m"] > 0 and type(o["counts_per_rev"]) is int
            and o["counts_per_rev"] > 0, "odometry")
    require(o["layout_to_base_xy"] == [[0, 1], [1, 0]], "layout axes")
    for name, axis, sign in (("j4", "y", -1), ("j5", "x", -1), ("j6", "x", 1)):
        wheel = o[name]
        require(wheel["axis"] == axis and wheel["count_sign"] == sign
                and wheel["x_m"] > 0 and abs(wheel["y_m"]) < d["module_radius_m"], name)
    def check_mount(mount, label):
        rot = mount["rotation_to_base"]
        require(len(mount["xyz_m"]) == 3 and all(map(number, mount["xyz_m"])), f"{label} xyz")
        require(len(rot) == 3 and all(len(row) == 3 and all(map(number, row)) for row in rot), f"{label} matrix")
        for r in range(3):
            for col in range(3):
                dot = sum(rot[r][k] * rot[col][k] for k in range(3))
                require(abs(dot - (1.0 if r == col else 0.0)) < 1e-9, f"{label} orthogonality")
        det = (rot[0][0] * (rot[1][1] * rot[2][2] - rot[1][2] * rot[2][1])
               - rot[0][1] * (rot[1][0] * rot[2][2] - rot[1][2] * rot[2][0])
               + rot[0][2] * (rot[1][0] * rot[2][1] - rot[1][1] * rot[2][0]))
        require(abs(det - 1.0) < 1e-9, f"{label} handedness")

    check_mount(o["lidar_link"], "LiDAR")
    check_mount(o["imu_link"], "IMU")
    u = c["upper_body"]
    for axis in ("z_m", "r_m", "theta_deg"):
        low, high = u["urdf_limits"][axis]
        require(number(low) and number(high) and low < high, axis)
    require(u["homing_order"] == ["Z_max", "R_min", "Z_min"]
            and u["homing_r_positive"] == "extend", "homing")
    require(number(u["gripper_open_m"]) and u["gripper_open_m"] < 0, "gripper opening")
    j601 = u["j601"]
    require(all(type(j601[k]) is int for k in ("close_us", "open_us", "slew_us_per_10ms"))
            and 500 <= j601["close_us"] <= 2500 and 500 <= j601["open_us"] <= 2500
            and j601["close_us"] != j601["open_us"] and j601["slew_us_per_10ms"] > 0, "J601")
    s = c["safety_limits"]
    low, high = s["chunk_horizon_ms"]
    require(all(type(x) is int and x > 0 for x in (low, high, s["teleop_timeout_ms"], s["commit_lease_ms"]))
            and low <= high, "timeouts")


def macros(key, value):
    if isinstance(value, dict):
        for name in sorted(value):
            yield from macros(key + "_" + name.upper(), value[name])
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from macros(f"{key}_{i}", item)
    else:
        literal = json.dumps(value) + ("f" if isinstance(value, float) else "")
        yield f"#define {key} ({literal})"


def compatible_profile(c):
    """V3 transport and chassis geometry only. The deployed geometry keeps
    its original wire number so a single drive can be replaced in the field."""
    shape = [c["schema_version"], c["frame_convention"], 3, 2, 8,
             {k: c["drive"][k] for k in ("modules", "module_radius_m", "unit1_phase_deg",
                                          "wheel_radius_m", "drive_ratio", "steer_ratio")}]
    canonical = json.dumps(shape, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(canonical.encode()).hexdigest()[:8]
    return {"9475ee2e": "cc9ba9fa"}.get(digest, digest)


def generate(c):
    validate(c)
    digest = compatible_profile(c)
    notice = "Generated by tools/constants/gen_robot_constants.py. Do not edit."
    header = [f"/* {notice} */", "#pragma once", "#include <stdint.h>", "",
              f"#define DSD_ROBOT_CONSTANTS_HASH UINT32_C(0x{digest})", *macros("DSD", c)]
    python = [f"# {notice}", f"CONSTANTS_HASH = 0x{digest}"]
    python.extend(f"{k.upper()} = {pformat(c[k], width=90)}" for k in sorted(c))
    return {ROOT / "central_firmware/include/generated/robot_constants.h": "\n".join(header) + "\n",
            Path(__file__).with_name("robot_constants.py"): "\n".join(python) + "\n"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        for path, content in generate(json.loads(SOURCE.read_text())).items():
            if args.check:
                if not path.is_file() or path.read_bytes() != content.encode():
                    sys.exit(f"missing or stale {path}")
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content.encode())
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
