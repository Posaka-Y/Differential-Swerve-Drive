"""Audit the unmodified Fusion URDF against the V3 bridge and TF contract."""

import argparse
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
URDF = ROOT / "exports/urdf/URDF_description/urdf/URDF.urdf"
# Keep the CLI usable without ROS. The ROS test checks this list against JOINTS.
DRIVE = [f"{kind}_link_{n}" for kind in ("steering", "wheel") for n in range(1, 4)]
JOINTS = DRIVE + ["z_link", "r_link", "link", "gripper_link"]
TOL = 1e-6  # m or rad, allowing six-decimal CAD export rounding


def check(robot):
    constants = json.loads((ROOT / "config/robot_constants.json").read_text())
    camera = json.loads((ROOT / "config/camera_calibration.json").read_text())
    base = constants["frame_convention"]["frame"]
    mount = camera["frames"]["parent_frame"]
    upper = constants["upper_body"]
    limits = upper["urdf_limits"]
    expected = {
        "z_link": limits["z_m"],
        "r_link": limits["r_m"],
        "link": [math.radians(x) for x in limits["theta_deg"]],
        "gripper_link": [upper["gripper_open_m"], 0.0],
    }

    errors = []
    links = {node.get("name") for node in robot.findall("link")}
    if None in links or len(links) != len(robot.findall("link")):
        errors.append("unnamed or duplicate link")
        links.discard(None)
    children = {name: [] for name in links}
    parents = {}
    joints = {}
    for joint in robot.findall("joint"):
        name = joint.get("name")
        if not name or name in joints:
            errors.append(f"unnamed or duplicate joint: {name!r}")
        joints[name] = joint
        parent = joint.find("parent")
        child = joint.find("child")
        if parent is None or child is None:
            errors.append(f"{name}: missing parent or child")
            continue
        src, dst = parent.get("link"), child.get("link")
        if src not in links or dst not in links:
            errors.append(f"{name}: undeclared link in {src} -> {dst}")
            continue
        if dst in parents:
            errors.append(f"{dst}: multiple parent joints")
        parents[dst] = (src, name)
        children[src].append(dst)

    roots = sorted(links - parents.keys())
    if base != "base_link" or roots != [base]:
        errors.append(f"expected root base_link, config={base}, URDF roots={roots}")
    reachable = set()
    pending = [base] if base in links else []
    while pending:
        node = pending.pop()
        if node not in reachable:
            reachable.add(node)
            pending.extend(children[node])
    if links - reachable:
        errors.append(f"unreachable from {base}: {sorted(links - reachable)}")

    chain = []
    axes = []
    node = mount
    while node in links and node not in chain:
        chain.append(node)
        if node not in parents:
            break
        node, name = parents[node]
        if joints[name].get("type") != "fixed":
            axes.append(name)
    chain.reverse()
    axes.reverse()
    if mount != "r_link_3" or not chain or chain[0] != base or axes != ["link", "z_link", "r_link"]:
        errors.append(f"camera parent {mount}: expected base_link -> r_link_3 via theta/Z/R, got {chain} via {axes}")

    for name in JOINTS:
        if name not in joints:
            errors.append(f"missing bridge joint: {name}")
            continue
        joint = joints[name]
        kind = "continuous" if name in DRIVE else "prismatic"
        if name == "link":
            kind = "revolute"
        if joint.get("type") != kind:
            errors.append(f"{name}: expected {kind}, got {joint.get('type')}")
        if name not in expected:
            continue
        limit = joint.find("limit")
        try:
            actual = [float(limit.attrib[key]) for key in ("lower", "upper")] if limit is not None else []
        except (KeyError, ValueError):
            actual = []
        unit = "rad" if name == "link" else "m"
        if not actual or not all(map(math.isfinite, actual)):
            errors.append(f"{name}: missing or invalid lower/upper limits ({unit})")
        elif any(abs(a - b) > TOL for a, b in zip(actual, expected[name])):
            errors.append(f"{name} ({unit}): URDF {actual}, expected {expected[name]}")
    return {"roots": roots, "camera_chain": chain, "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--urdf", type=Path, default=URDF)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        report = check(ET.parse(args.urdf).getroot())
    except (OSError, ET.ParseError, ValueError, KeyError, TypeError) as exc:
        report = {"errors": [f"input error: {exc}"]}
    report.update(urdf=str(args.urdf), ok=not report["errors"])
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(args.urdf)
        if "camera_chain" in report:
            print("Camera chain:", " -> ".join(report["camera_chain"]))
        for error in report["errors"]:
            print("ERROR:", error)
        print("PASS" if report["ok"] else f"FAIL ({len(report['errors'])} errors)")
    return int(not report["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
