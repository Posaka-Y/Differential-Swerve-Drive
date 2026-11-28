"""Build a coarse, offline URDF hand-to-body collision map in joint coordinates."""

import argparse
import base64
from dataclasses import dataclass, replace
import itertools
import json
import math
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import numpy as np


AXES = np.eye(3)
ROOT = "base_link"
RAIL = "r_link_3"
PUSHER = "SXEBSZ13_95_assembly_LAYOUT_1"
CHASSIS = "139"
MAST = "z_frame_3"
CARRIAGE = "aluminium_plate_2_1"
JOINTS = ("theta", "z", "r", "pusher")
LABELS = [
    "サンプル上は余裕あり", "床面", "車体のモーター", "車体・足回り",
    "旋回フレームのモーター", "旋回フレーム", "Z台車のモーター",
    "Z台車",
]
PARTS = {
    "fan": ("mat_30mm_duct_fan", "fan_bracket", "fan_mount", "l_amgle_plate", "mat_3mm_l_angle"),
    "camera": ("PCB_25x25", "Lens", "M12_lens", "USB_Type_C", "SH1_0", "Installed_corner_screw", "camera_"),
    "servo": ("DS3225", "SINGLE_ARM_HORN", "servo_housing", "mat_3dp_stopper"),
}
MOTOR = ("m3508", "dm3519", "dm35", "motor3510", "3510_3d", "2100_2_stp", "m2006")


@dataclass(frozen=True)
class Box:
    link: str
    part: str
    label: int
    low: np.ndarray
    high: np.ndarray

    @property
    def center(self):
        return (self.low + self.high) / 2

    @property
    def half(self):
        return (self.high - self.low) / 2


def mesh_triangles(path):
    root = ET.parse(path).getroot()
    ns = {"c": root.tag.split("}")[0][1:]}
    mesh = root.find(".//c:geometry/c:mesh", ns)
    sources = {
        source.attrib["id"]: np.fromstring(source.find("c:float_array", ns).text, sep=" ").reshape(-1, 3)
        for source in mesh.findall("c:source", ns)
        if source.attrib["id"].endswith("-positions")
    }
    vertices = {
        element.attrib["id"]: element.find("c:input[@semantic='POSITION']", ns).attrib["source"][1:]
        for element in mesh.findall("c:vertices", ns)
    }
    for element in mesh.findall("c:triangles", ns):
        inputs = element.findall("c:input", ns)
        vertex = next(item for item in inputs if item.get("semantic") == "VERTEX")
        width = 1 + max(int(item.attrib["offset"]) for item in inputs)
        offset = int(vertex.attrib["offset"])
        indices = np.fromstring(element.find("c:p", ns).text, dtype=np.int32, sep=" ")
        faces = indices[offset::width].reshape(-1, 3)
        yield element.attrib["material"], sources[vertices[vertex.attrib["source"][1:]]][faces]


def visual_boxes(link, element, package, rc, tile):
    visual = element.find("visual")
    if visual is None:
        return []
    mesh = visual.find("geometry/mesh")
    frame = rc.origin(visual.find("origin"))
    relative = mesh.attrib["filename"].split("/", 3)[3]
    mesh_scale = np.fromstring(mesh.get("scale", "1 1 1"), sep=" ")
    groups = {}
    for material, triangles in mesh_triangles(package / relative):
        if link == RAIL:
            part = next((part for part, prefixes in PARTS.items() if material.startswith(prefixes)), None)
            if part is None:
                continue
        elif link == PUSHER:
            part = "pusher"
        else:
            part = "motor" if any(word in material.lower() for word in MOTOR) else "structure"
        faces = (triangles * mesh_scale @ np.array(frame.axes) + frame.xyz) * 1000
        base = {CHASSIS: 2, MAST: 4, CARRIAGE: 6}.get(link, 0)
        label = base + (part == "structure") if base else 0
        if link in (RAIL, PUSHER):
            # Keep large brackets and motor housings separate from neighboring features.
            key = (part, label, material)
            groups[key] = (faces.min(axis=(0, 1)), faces.max(axis=(0, 1)))
            continue
        # Every triangle belongs to one tile. Its entire extent contributes to that tile's box.
        indices = np.floor(faces.mean(axis=1) / tile).astype(np.int32)
        tiles, inverse = np.unique(indices, axis=0, return_inverse=True)
        low = np.full((len(tiles), 3), np.inf)
        high = np.full((len(tiles), 3), -np.inf)
        np.minimum.at(low, inverse, faces.min(axis=1))
        np.maximum.at(high, inverse, faces.max(axis=1))
        for cell, a, b in zip(tiles, low, high):
            key = (part, label, tuple(cell))
            if key in groups:
                prev = groups[key]
                a, b = np.minimum(a, prev[0]), np.maximum(b, prev[1])
            groups[key] = a, b
    return [
        Box(link, part, label, a - 0.15, b + 0.15)
        for (part, label, _), (a, b) in groups.items()
    ]


class CollisionMap:
    def __init__(self, rc, robot, tile, margin, floor):
        self.rc = rc
        self.robot = robot
        self.margin = margin
        self.floor = floor
        self.tile = tile
        root = ET.parse(robot.path).getroot()
        names = (CHASSIS, MAST, CARRIAGE, RAIL, PUSHER)
        assembled = {
            name: visual_boxes(name, root.find(f"./link[@name='{name}']"), robot.path.parent.parent, rc, tile)
            for name in names
        }
        self.hand = assembled[RAIL]
        self.pusher = assembled[PUSHER]
        self.fixed = sum((assembled[name] for name in names[:3]), [])
        # Full yaw envelope around each steering pivot. Wheel roll also fits inside the sphere bound.
        static = robot.frames(robot.state([]))
        parents = {joint.child: joint.parent for joint in robot.joints.values()}
        steer_links = tuple(robot.joints[f"steering_link_{i}"].child for i in range(1, 4))
        module_radii = dict.fromkeys(steer_links, 0.0)
        for box, frame in robot.geometry(static):
            if box.link in names:
                continue
            corners = np.array(frame.xyz) + (np.array(list(itertools.product((-1, 1), repeat=3))) * box.half_size) @ np.array(frame.axes)
            ancestor = box.link
            while ancestor not in steer_links and ancestor in parents:
                ancestor = parents[ancestor]
            if ancestor in steer_links:
                radius = np.linalg.norm(corners - static[ancestor].xyz, axis=1).max() * 1000
                module_radii[ancestor] = max(module_radii[ancestor], radius)
            else:
                self.fixed.append(Box(ROOT, box.link, 3, corners.min(axis=0)*1000, corners.max(axis=0)*1000))
        for link, radius in module_radii.items():
            center = np.array(static[link].xyz)*1000
            self.fixed.append(Box(ROOT, link, 3, center-radius, center+radius))
        self.fixed.sort(key=lambda b: b.part != "motor")
        if not self.hand or not self.pusher:
            raise ValueError("Expected hand and pusher visual meshes in the v31 URDF")
        self.bounds = {
            alias: tuple(robot.joints[name].from_si(x) for x in robot.joints[name].bounds)
            for alias, name in rc.ALIASES.items()
        }

    def boxes(self, theta, pusher):
        setting = 0 if pusher is None else pusher
        state = self.robot.state(zip(JOINTS, (theta, 0, 125, setting)))
        base = self.robot.frames(state)
        up = self.robot.frames(self.robot.state([("z", 1)], state))
        out = self.robot.frames(self.robot.state([("r", 126)], state))
        push_boxes = self.pusher
        if pusher is None:
            pushed = self.robot.frames(self.robot.state([("pusher", self.bounds["pusher"][0])], state))[PUSHER]
            original = base[PUSHER]
            delta = np.array(original.relative(pushed).xyz) * 1000
            push_boxes = [
                replace(box, low=box.low+np.minimum(0, delta), high=box.high+np.maximum(0, delta))
                for box in self.pusher
            ]
        def transform(box):
            f = base[box.link]
            axes = np.array(f.axes)
            center = np.array(f.xyz)*1000 + box.center @ axes
            mz = (np.array(up[box.link].xyz) - f.xyz)*1000
            mr = (np.array(out[box.link].xyz) - f.xyz)*1000
            return center, axes, box.half, mz, mr, box
        return [transform(box) for box in self.hand], [transform(box) for box in push_boxes], [transform(box) for box in self.fixed]

    @staticmethod
    def separating_axes(a, b):
        direction = np.r_[a, b, np.cross(a[:, None, :], b[None, :, :]).reshape(-1, 3)]
        length = np.linalg.norm(direction, axis=1)
        return direction[length > 1e-8] / length[length > 1e-8, None]

    def grid(self, theta, heights, extensions, pusher, details=False):
        z, r = np.broadcast_arrays(np.asarray(heights)[:, None], np.asarray(extensions)[None, :] - 125)
        dims = z.shape
        z, r = z.ravel(), r.ravel()
        hand, push, obstacles = self.boxes(theta, pusher)
        status = np.zeros(z.size, dtype=np.uint8)
        hits = set()
        for center, axes, half, dz, dr, box in hand + push:
            bottom = center[2] - half @ np.abs(axes[:, 2]) + z*dz[2] + r*dr[2]
            below = bottom < self.floor+self.margin
            status[below] = 1
            if details and np.any(below):
                hits.add((box.part, "floor", ROOT, LABELS[1]))
        z_ends = np.array([z.min(), z.max()])
        r_ends = np.array([r.min(), r.max()])
        def candidates(probes, stops):
            if not stops:
                return
            centers = np.array([b[0] for b in stops])
            z_axes = np.array([b[3] for b in stops])
            r_axes = np.array([b[4] for b in stops])
            outer = np.array([b[2] @ np.abs(b[1]) for b in stops])
            for a in probes:
                ac, aa, ah, az, ar, _ = a
                rel, relz, relr = centers-ac, z_axes-az, r_axes-ar
                lower = rel + np.minimum(z_ends[0]*relz, z_ends[1]*relz) + np.minimum(r_ends[0]*relr, r_ends[1]*relr)
                upper = rel + np.maximum(z_ends[0]*relz, z_ends[1]*relz) + np.maximum(r_ends[0]*relr, r_ends[1]*relr)
                radii = ah @ np.abs(aa) + outer + self.margin
                nearby = np.flatnonzero(np.all((lower <= radii) & (upper >= -radii), axis=1))
                for index in nearby:
                    b = stops[index]
                    yield a, b, b[-1].label, rel[index], relz[index], relr[index], radii[index]

        # Local contacts in the push/servo assembly do not vary with theta, Z or R.
        for a, b, label, rel, relz, relr, radius in candidates(hand+push, obstacles):
            _, aa, ah, _, _, ab = a
            _, ba, bh, _, _, bb = b
            delta = rel + z[:, None]*relz + r[:, None]*relr
            near_points = np.flatnonzero(np.all(np.abs(delta) <= radius, axis=1))
            if not details:
                near_points = near_points[status[near_points] == 0]
            if not len(near_points):
                continue
            asc = self.separating_axes(aa, ba)
            extent = np.abs(asc @ aa.T) @ ah + np.abs(asc @ ba.T) @ bh + self.margin
            overlap = near_points[np.all(np.abs(delta[near_points] @ asc.T) <= extent, axis=1)]
            if len(overlap):
                status[overlap] = np.where(status[overlap] == 0, label, status[overlap])
                if details:
                    hits.add((ab.part, bb.part, bb.link, LABELS[label]))
        return status.reshape(dims), [
            dict(zip(("hand", "obstacle", "link", "category"), hit)) for hit in sorted(hits)
        ]

    def sample(self, theta, z, r, pusher):
        values = (theta, z, r)
        for name, value in zip(JOINTS, values):
            lower, upper = self.bounds[name]
            if not math.isfinite(value) or not lower <= value <= upper:
                raise ValueError(f"{name}={value} outside [{lower}, {upper}]")
        status, hits = self.grid(theta, [z], [r], pusher, details=True)
        return {"theta": theta, "z": z, "r": r, "pusher": pusher, "code": int(status[0, 0]), "hits": hits}

    def export(self):
        theta = np.linspace(-270, 0, 55).tolist()
        z = sorted(set([-167.5, *range(-160, 191, 10), 195, -162.149]))
        r = list(range(125, 506, 10))
        modes = {}
        for mode, position in (("retracted", 0), ("stroke", None)):
            values = np.stack([self.grid(t, z, r, position)[0] for t in theta])
            modes[mode] = {
                "codes_b64": base64.b64encode(values.tobytes()).decode("ascii"),
                "clear": int(np.count_nonzero(values == 0)),
            }
        mouth_rows = []
        for angle in theta:
            def mouth(height, reach):
                state = self.robot.state(zip(JOINTS, (angle, height, reach, 0)))
                suction = self.robot.frames(state)["suction"]
                return np.array(suction.compose(self.rc.Frame((0, 0, .06309))).xyz)*1000
            origin = mouth(0, 125)
            mouth_rows.append(np.array([origin, mouth(1, 125)-origin, mouth(0, 126)-origin]).round(6).tolist())
        return {
            "schema": 1, "theta_deg": theta, "z_mm": z, "r_mm": r,
            "axes_order": ["theta", "z", "r"], "bounds": self.bounds,
            "collision_labels": LABELS, "modes": modes, "margin_mm": self.margin, "floor_z_mm": self.floor,
            "urdf": str(self.robot.path), "tile_mm": self.tile,
            "scope": "end effector and pusher vs body, mast, Z carriage and floor; no internal linkage or payload",
            "mouth": {"frame": ROOT, "z0_mm": 0, "r0_mm": 125, "affine_by_theta": mouth_rows},
            "boxes": {
                name: [
                    {"link": b.link, "part": b.part, "category": b.label, "low_mm": b.low.round(3).tolist(), "high_mm": b.high.round(3).tolist()}
                    for b in boxes
                ]
                for name, boxes in (("probes", self.hand + self.pusher), ("obstacles", self.fixed))
            },
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path, help="path to v2-agent-model/agent_model.py")
    parser.add_argument("--urdf", type=Path)
    parser.add_argument("--margin", type=float, default=8, help="nominal clearance screening margin in mm")
    parser.add_argument("--tile", type=float, default=45, help="mesh subdivision pitch in mm")
    parser.add_argument("--floor", type=float, default=-33.807, help="floor height in base_link coordinates, mm")
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--export", type=Path)
    operation.add_argument("--pose", type=float, nargs=3, metavar=("THETA", "Z", "R"))
    operation.add_argument("--sweep", type=float, nargs=6, metavar=("T0", "Z0", "R0", "T1", "Z1", "R1"))
    parser.add_argument("--pusher", type=float, default=0, help="pusher joint in mm")
    parser.add_argument("--full-pusher-stroke", action="store_true")
    parser.add_argument("--phase", choices=("start", "deployed", "collision-only"), default="deployed")
    parser.add_argument("--body-yaw", type=float, help="body yaw in the measurement frame; default -16° at start, 0° deployed")
    parser.add_argument("--size-margin", type=float, default=0, help="extra envelope allowance on each side in mm")
    args = parser.parse_args()
    if not all(map(math.isfinite, (args.margin, args.tile, args.floor, args.pusher))) or args.margin < 0 or args.tile <= 0:
        parser.error("use finite values, a positive tile pitch and a nonnegative margin")
    if not args.model.is_file() or args.model.name != "agent_model.py":
        parser.error("--model must point to agent_model.py")
    if not math.isfinite(args.size_margin) or args.size_margin < 0:
        parser.error("--size-margin must be nonnegative and finite")
    if args.body_yaw is not None and not math.isfinite(args.body_yaw):
        parser.error("--body-yaw must be finite")
    if args.export and args.body_yaw is not None:
        parser.error("--export uses the default measurement yaw for each phase")
    sys.path.insert(0, str(args.model.resolve().parent))
    import agent_model
    import robot_coordinates as rc
    robot = agent_model.AgentModel(args.urdf or rc.DEFAULT_URDF)
    checker = CollisionMap(rc, robot, args.tile, args.margin, args.floor)
    envelope = None
    if args.export or args.phase != "collision-only":
        from arm_deployment_limit import DeploymentEnvelope

        envelope = DeploymentEnvelope(rc, robot)
    pusher = None if args.full_pusher_stroke else args.pusher

    def assess(values, interval=0):
        result = checker.sample(*values, pusher)
        if envelope is not None:
            result["envelope"] = envelope.check(
                *values, pusher, args.phase, args.body_yaw, args.size_margin, interval
            )
        result["allowed_at_sample"] = not result["code"] and (
            envelope is None or result["envelope"]["fits"]
        )
        return result

    if args.export:
        data = checker.export()
        data["schema"] = 2
        data["deployment"] = envelope.export(data["theta_deg"], args.size_margin)
        args.export.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    elif args.pose:
        result = assess(args.pose)
        print(json.dumps(result, ensure_ascii=True))
        return 0 if result["allowed_at_sample"] else 2
    else:
        start, goal = np.array(args.sweep[:3]), np.array(args.sweep[3:])
        checker.sample(*start, pusher)
        checker.sample(*goal, pusher)
        steps = max(1, math.ceil(np.max(np.abs(goal - start) / [0.5, 2, 2])))
        interval = envelope.sample_margin((goal-start)/steps) if envelope is not None else 0
        for index, pose in enumerate(np.linspace(start, goal, steps + 1)):
            match = assess(pose, interval)
            if not match["allowed_at_sample"]:
                print(json.dumps({"clear_at_samples": False, "fraction": index/steps, **match}, ensure_ascii=True))
                return 2
        print(json.dumps({
            "clear_at_samples": True, "sample_count": steps + 1, "phase": args.phase,
            "size_interval_allowance_per_side_mm": round(interval, 4),
        }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
