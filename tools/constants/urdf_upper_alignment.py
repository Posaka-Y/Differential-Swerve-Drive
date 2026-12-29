"""Compare Fusion limits, Isaac CAD contacts and V3 upper-body coordinates (CPU only).

The profile overrides limits, never joint transforms. See UpperBody.local/world
and apply_joint_limits in simulation/isaac_sim/upper_motion.py. No clipping,
angle wrapping or rescaling is appropriate for TF. This is not a motion guard.
"""
from __future__ import annotations

import argparse
import ast
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np

from tools.constants import camera_calibration

ROOT = Path(__file__).resolve().parents[2]
URDF = ROOT / "exports/urdf/URDF_description/urdf/URDF.urdf"
SIM = ROOT / "simulation/isaac_sim"
PROFILE = SIM / "upper_limits_2026-11-28.json"
UPPER = json.loads((ROOT / "config/robot_constants.json").read_text())["upper_body"]
LIMITS = UPPER["urdf_limits"]
ISAAC = json.loads(PROFILE.read_text())
CONTACT = ISAAC["contact_estimates"]
J503 = CONTACT["J503"]["cad_contact_m"]
J505 = CONTACT["J505"]["cad_contact_m"]
CAMERA = camera_calibration.load()
SWEEP = CAMERA["extrinsics"]["z_sweep_2026_12_16"]
MOUNT = CAMERA["extrinsics"]["mount_to_parent_cad"]
OPTICAL_TO_CAMERA = np.array([[0, 0, 1], [-1, 0, 0], [0, -1, 0]])


def _grip_position(grip):
    if grip not in (1, 2):
        raise ValueError("grip must be known (1 closed or 2 open)")
    return UPPER["gripper_open_m"] if grip == 2 else 0.0


def _grip_state(q_grip):
    if q_grip not in (0.0, UPPER["gripper_open_m"]):
        raise ValueError("intermediate gripper position has no discrete inverse")
    return 2 if q_grip else 1


def upper_si_to_urdf_joints(z_m, r_m, theta_rad, grip):
    """ROS2_NODE_CONTRACT_V3 §3.2: travel from J503/J505, using CAD first contact.

    Return [z_link, r_link, link, gripper_link]. Grip 0 (hold/unknown)
    has no unique position. A publisher must retain its last known position.
    """
    return [J503 + z_m, J505 - r_m, theta_rad, _grip_position(grip)]


def upper_urdf_joints_to_si(q_z, q_r, q_link, q_grip):
    """Inverse for known discrete gripper endpoints."""
    return q_z - J503, J505 - q_r, q_link, _grip_state(q_grip)


def firmware_si_to_urdf_joints(z_m, r_m, theta_rad, grip):
    """Current upper_v3_main.c / frames.py SI, with switches labelled by guard endpoints."""
    return [z_m, sum(LIMITS["r_m"]) - r_m, theta_rad, _grip_position(grip)]


def urdf_joints_to_firmware_si(q_z, q_r, q_link, q_grip):
    """Inverse for current V3 guard coordinates, not switch-relative travel."""
    return q_z, sum(LIMITS["r_m"]) - q_r, q_link, _grip_state(q_grip)


def _rotation(axis, angle):
    x, y, z = axis / np.linalg.norm(axis)
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(angle) * skew + (1 - math.cos(angle)) * (skew @ skew)


def _transform(xyz, rotation):
    matrix = np.eye(4)
    matrix[:3, :3] = rotation
    matrix[:3, 3] = xyz
    return matrix


def _origin(joint):
    node = joint.find("origin")
    xyz = np.fromstring(node.get("xyz", "0 0 0"), sep=" ")
    r, p, y = map(float, node.get("rpy", "0 0 0").split())
    x_axis, y_axis, z_axis = np.eye(3)
    return _transform(xyz, _rotation(z_axis, y) @ _rotation(y_axis, p) @ _rotation(x_axis, r))


def _chain(urdf_path):
    joints = ET.parse(urdf_path).getroot().findall("joint")
    parents = {j.find("child").attrib["link"]: j for j in joints}
    chain = []
    child = "r_link_3"
    if CAMERA["frames"]["parent_frame"] != child:
        raise ValueError("expected camera on r_link_3")
    while child != "base_link":
        if child not in parents or parents[child] in chain:
            raise ValueError(f"broken camera chain at {child}")
        joint = parents[child]
        chain.append(joint)
        child = joint.find("parent").attrib["link"]
    chain.reverse()
    moving = [(j.get("name"), j.get("type")) for j in chain if j.get("type") != "fixed"]
    if moving != [("link", "revolute"), ("z_link", "prismatic"), ("r_link", "prismatic")]:
        raise ValueError(f"unexpected upper chain: {moving}")
    return chain


def urdf_fk_r_link_3(urdf_path, q_link, q_z, q_r):
    """4x4 base_link_T_r_link_3, column vectors, continuous rad and metres."""
    positions = {"link": q_link, "z_link": q_z, "r_link": q_r}
    pose = np.eye(4)
    for joint in _chain(urdf_path):
        pose = pose @ _origin(joint)
        if joint.get("type") == "fixed":
            continue
        q = positions[joint.get("name")]
        axis = np.fromstring(joint.find("axis").attrib["xyz"], sep=" ")
        if joint.get("type") == "revolute":
            pose[:3, :3] = pose[:3, :3] @ _rotation(axis, q)
        else:
            pose[:3, 3] += pose[:3, :3] @ (axis / np.linalg.norm(axis)) * q
    return pose


def _sim_literal(filename, name):
    """Read constants without importing the simulation runtime or its dependencies."""
    for node in ast.parse((SIM / filename).read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError(f"missing {name} in {filename}")


def camera_mount():
    """r_link_3_T_camera_link (REP-103), with nominal CAD translation and orientation."""
    # JSON contains the transposed USD row-vector transform. USD looks down
    # -Z with +Y up. ROS optical looks down +Z with +Y down.
    usd = np.asarray(_sim_literal("upper_camera.py", "CAMERA_TO_LINK_USD")).reshape(4, 4).T
    if not np.allclose(usd, _transform(MOUNT["xyz_m"], MOUNT["rotation_to_parent"]), atol=1e-12, rtol=0):
        raise ValueError("USD and JSON camera mounts disagree")
    return _transform(usd[:3, 3], usd[:3, :3] @ np.diag([1, -1, -1]) @ OPTICAL_TO_CAMERA.T)


def registered_camera_mount(base_height_m):
    """Static TF fitted to the sweep for a specified level base height.

    Only the sum of base height, J503 datum and lens height is observed.
    Assign the residual to the mount for this fit only. Keep CAD XY.
    """
    mount = camera_mount()
    ref = urdf_fk_r_link_3(URDF, -math.pi, J503, J505)
    dz = SWEEP["h0_m"] - base_height_m - (ref @ mount)[2, 3]
    mount[:3, 3] += ref[2, :3] * dz
    # ak_camera.world_slopes applies Rx @ Ry to row-vector optical rays.
    x, y, _ = np.eye(3)
    tilt = (_rotation(x, math.radians(SWEEP["tilt_rx_deg"]))
            @ _rotation(y, math.radians(SWEEP["tilt_ry_deg"])))
    mount[:3, :3] = mount[:3, :3] @ OPTICAL_TO_CAMERA @ tilt.T @ OPTICAL_TO_CAMERA.T
    return mount


def _limit_rows(chain):
    theta = [CONTACT[j]["cad_contact_deg_approx"] for j in ("J501", "J502")]
    margin = ISAAC["theta_soft_margin_deg"]
    rows = {}
    for joint in chain:
        name = joint.get("name")
        if joint.get("type") == "fixed":
            continue
        xml = [float(joint.find("limit").attrib[k]) for k in ("lower", "upper")]
        if name == "link":
            xml = list(map(math.degrees, xml))
            bounds = theta
            guard = [theta[0] + margin, theta[1] - margin]
            key = "theta_deg"
        else:
            axis = name[0]
            bounds = sorted(c["cad_contact_m"] for c in CONTACT.values() if c["axis"] == axis)
            guard = ISAAC["sim_limits_m"][axis]
            key = axis + "_m"
        rows[name] = dict(unit=key.split("_")[-1], xml=xml, contact=bounds, guard=guard,
                          constants=LIMITS[key], guard_minus_xml=[g-x for g, x in zip(guard, xml)],
                          guard_inset=[guard[0]-bounds[0], bounds[1]-guard[1]])
    return rows


def diagnose():
    chain = _chain(URDF)
    rows = _limit_rows(chain)
    mount = camera_mount()
    base_z = _sim_literal("four_ball_physx.py", "BASE_Z")
    stroke = J505 - CONTACT["J506"]["cad_contact_m"]

    def fk(z, r):
        return urdf_fk_r_link_3(URDF, -math.pi, J503 + z, J505 - r)

    start = fk(0, 0)
    end = fk(0, stroke)
    heights = [base_z + float((fk(z, 0) @ mount)[2, 3]) for z in (0, SWEEP["z_max_m"])]
    calibrated = [SWEEP["h0_m"], SWEEP["h_top_m"]]
    grip = ET.parse(URDF).find("joint[@name='gripper_link']")
    gripper_mount = _origin(grip)
    return {
        "chain": ["base_link"] + [j.find("child").get("link") for j in chain],
        "limits": rows,
        "r_at_minus_180_deg": {
            "contact_stroke_m": stroke,
            "link_x_m": [float(p[0, 3]) for p in (start, end)],
            "gripper_x_m": [float((p @ gripper_mount)[0, 3]) for p in (start, end)],
        },
        "camera": {
            "r_offset_verified": MOUNT["r_offset_verified"],
            "cad_camera_link_to_parent": mount.tolist(),
            "sweep_fit_camera_link_to_parent": registered_camera_mount(base_z).tolist(),
            "sim_base_height_m": base_z,
            "cad_floor_heights_m": heights,
            "sweep_heights_m": calibrated,
            "sweep_minus_cad_m": [h-c for h, c in zip(calibrated, heights)],
            "travel_m": heights[1] - heights[0],
            "travel_minus_contact_stroke_m": SWEEP["z_max_m"] - (CONTACT["J504"]["cad_contact_m"] - J503),
        },
        "recommendations": [
            f"frames.py current V3 guard SI: q_z=z, q_r={sum(LIMITS['r_m']):g}-r, q_link=theta.",
            f"ROS switch-relative SI (CAD contacts): q_z=z{J503:+g}, q_r={J505:g}-r, q_link=theta.",
            f"q_grip: closed=0, open={UPPER['gripper_open_m']:g} m. Hold needs prior state.",
            "Use USD -Z = ROS camera_link +X. Register floor Z separately (conditional fit in --json).",
            "check_urdf_tf_contract.py: verify XML nominal limits separately from constants vs Isaac guards.",
            "Isaac overrides limits only. Preserve continuous angles and flag guard excursions outside XML.",
            "The theta guard is inset from J501/J502. Do not rotate the joint by pi/2.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = diagnose()
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
        return
    print(" -> ".join(report["chain"]))

    def pair(values):
        return "[" + ", ".join(f"{v:.6f}" for v in values) + "]"

    print(f"{'joint':14} {'Fusion nominal':27} {'CAD contact (~theta)':27} {'Isaac guard':27} "
          f"{'guard - nominal':27} constants")
    for name, row in report["limits"].items():
        same = np.allclose(row["guard"], row["constants"], atol=1e-12, rtol=0)
        print(f"{name:8} {row['unit']:5} {pair(row['xml']):27} {pair(row['contact']):27} "
              f"{pair(row['guard']):27} {pair(row['guard_minus_xml']):27} "
              f"{'match' if same else pair(row['constants'])}")
    r = report["r_at_minus_180_deg"]
    print(f"J505 -> J506 at -180 deg ({r['contact_stroke_m']:.6f} m): "
          f"link X {pair(r['link_x_m'])}, gripper X {pair(r['gripper_x_m'])} m")
    cam = report["camera"]
    print(f"Camera Z from J503, base {cam['sim_base_height_m']} m: CAD {pair(cam['cad_floor_heights_m'])}, "
          f"sweep {pair(cam['sweep_heights_m'])}, residual {pair(cam['sweep_minus_cad_m'])} m")
    print(f"Camera travel {cam['travel_m']:.6f} m (sweep minus CAD contact stroke "
          f"{cam['travel_minus_contact_stroke_m']:+.6f} m), R offset verified: {cam['r_offset_verified']}")
    for line in report["recommendations"]:
        print(line)
    print("r_link_3_T_camera_link (CAD):\n", np.array(cam["cad_camera_link_to_parent"]))


if __name__ == "__main__":
    main()
