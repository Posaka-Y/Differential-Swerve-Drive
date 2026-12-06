"""Preview guarded upper-body motion with the CAD collision proxies and export a USD timeline."""

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import struct
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation

from drive import DEFAULT_URDF, LOWERED_LIDAR_ASSET as DEFAULT_ASSET

AXES = ("theta", "z", "r")
JOINT_NAMES = ("link", "z_link", "r_link")
LINKS = ("139", "z_frame_3", "aluminium_plate_2_1", "r_link_3", "SXEBSZ13_95_assembly_LAYOUT_1")
USD_LINKS = ("tn__139_", *LINKS[1:])
SWITCHES = ("J501", "J502", "J503", "J504", "J505", "J506")


def vector(text):
    return np.array([float(value) for value in text.split()])


def transform(xyz, rotation=None):
    matrix = np.eye(4)
    matrix[:3, 3] = xyz
    if rotation is not None:
        matrix[:3, :3] = rotation
    return matrix


def origin(node):
    return transform(vector(node.get("xyz", "0 0 0")),
                     Rotation.from_euler("xyz", vector(node.get("rpy", "0 0 0"))).as_matrix())


@dataclass
class Box:
    center: np.ndarray
    half: np.ndarray
    axes: np.ndarray

    def placed(self, matrix):
        axes = matrix[:3, :3]
        return Box(axes @ self.center + matrix[:3, 3], self.half, axes @ self.axes)


def box_from_stl(urdf, collision):
    mesh = collision.find("geometry/mesh")
    package, location = mesh.attrib["filename"].removeprefix("package://").split("/", 1)
    if package != urdf.parent.parent.name:
        raise ValueError(f"Unexpected collision mesh package {package}")
    data = (urdf.parent.parent / location).read_bytes()
    count, = struct.unpack_from("<I", data, 80)
    if count != 12 or len(data) != 84 + count * 50:
        raise ValueError(f"Expected a 12-triangle box proxy in {location}")
    triangles = np.array([struct.unpack_from("<9f", data, 96 + 50 * i) for i in range(count)]).reshape(-1, 3, 3)
    triangles *= vector(mesh.get("scale", "1 1 1"))
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    if np.any(lengths == 0):
        raise ValueError(f"Degenerate face in {location}")
    normals /= lengths[:, None]
    first = normals[0]
    second = normals[np.argmin(np.abs(normals @ first))]
    second -= np.dot(first, second) * first
    second /= np.linalg.norm(second)
    axes = np.column_stack((first, second, np.cross(first, second)))
    projected = triangles.reshape(-1, 3) @ axes
    low, high = projected.min(axis=0), projected.max(axis=0)
    if np.any(high <= low) or not np.all(np.isclose(projected, low, atol=1e-6) | np.isclose(projected, high, atol=1e-6)):
        raise ValueError(f"Proxy is not an oriented box in {location}")
    return Box(axes @ ((low + high) / 2), (high - low) / 2, axes).placed(origin(collision.find("origin")))


def separating_gap(a, b):
    """Largest separating-axis gap. Nonpositive means box contact or overlap."""
    cross = np.cross(a.axes.T[:, None, :], b.axes.T[None, :, :]).reshape(-1, 3)
    cross_length = np.linalg.norm(cross, axis=1)
    usable = cross_length > 1e-8
    axes = np.vstack((a.axes.T, b.axes.T, cross[usable] / cross_length[usable, None]))
    distance = np.abs(axes @ (a.center - b.center))
    return float(np.max(distance - np.abs(axes @ a.axes) @ a.half - np.abs(axes @ b.axes) @ b.half))


class UpperBody:
    def __init__(self, urdf, config):
        robot = ET.parse(urdf).getroot()
        joints = {node.attrib["name"]: node for node in robot.findall("joint")}
        links = {node.attrib["name"]: node for node in robot.findall("link")}
        chain = ("_29", *JOINT_NAMES, "gripper_link")
        self.origins = [origin(joints[name].find("origin")) for name in chain]
        self.axes = [vector(joints[name].find("axis").attrib["xyz"]) for name in chain[1:]]
        self.axes = [axis / np.linalg.norm(axis) for axis in self.axes]
        self.urdf_limits = np.array([[float(joints[name].find("limit").attrib[key]) for key in ("lower", "upper")]
                                     for name in JOINT_NAMES])
        self.limits = self.urdf_limits.copy()
        self.gripper_limits = np.array([float(joints["gripper_link"].find("limit").attrib[key])
                                        for key in ("lower", "upper")])
        self.camera = bool(config.get("camera", False))
        self.preview_base_yaw_deg = float(config.get("preview_base_yaw_deg", 0))
        if not math.isfinite(self.preview_base_yaw_deg):
            raise ValueError("Invalid preview base heading")
        profile = config.get("limit_profile", {})
        if "theta_soft_margin_deg" in profile:
            margin = profile["theta_soft_margin_deg"]
            contacts = profile["contact_estimates"]
            lo = contacts["J501"]["cad_contact_deg_approx"]
            hi = contacts["J502"]["cad_contact_deg_approx"]
            if not (0 < margin and 2*margin < hi-lo < 360):
                raise ValueError("Invalid theta contacts or soft margin")
            self.limits[0] = np.deg2rad([lo+margin, hi-margin])
        for axis, bounds in profile.get("sim_limits_m", {}).items():
            if axis not in ("z", "r", "gripper") or len(bounds) != 2 or not all(map(math.isfinite, bounds)) or bounds[0] >= bounds[1]:
                raise ValueError(f"Invalid CAD slide range for {axis}")
            if axis == "gripper":
                self.gripper_limits[:] = bounds
            else:
                self.limits[AXES.index(axis)] = bounds
        self.boxes = [box_from_stl(urdf, links[name].find("collision")) for name in LINKS]
        fixtures = config.get("keepouts", [])
        names = [fixture["name"] for fixture in fixtures]
        if len(set(names)) != len(names) or set(names) & set(LINKS):
            raise ValueError("Keep-out names must be unique")
        # Additional chassis collision meshes follow the legacy chassis box.
        # Keep these fixed obstacles in base_link, like the configured fixtures.
        self.chassis_keepouts = {}
        for collision in links[LINKS[0]].findall("collision")[1:]:
            name = collision.get("name")
            if not name or name in (*LINKS, *self.chassis_keepouts, *names):
                raise ValueError(f"Missing or duplicate chassis collision name: {name}")
            self.chassis_keepouts[name] = box_from_stl(urdf, collision).placed(self.origins[0])
        self.fixtures = self.chassis_keepouts.copy()
        self.moving_proxies = {}
        for link in LINKS[1:]:
            for collision in links[link].findall("collision")[1:]:
                name = collision.get("name")
                if not name or name in (*LINKS, *self.fixtures, *self.moving_proxies, *names):
                    raise ValueError(f"Missing or duplicate moving collision name: {name}")
                self.moving_proxies[name] = (link, box_from_stl(urdf, collision))
        for fixture in fixtures:
            xyz, size = np.array(fixture["center_m"]), np.array(fixture["size_m"])
            if (xyz.shape != (3,) or size.shape != (3,) or not np.isfinite([xyz, size]).all()
                    or np.any(size <= 0)):
                raise ValueError("Each keep-out box requires a finite center and positive size")
            self.fixtures[fixture["name"]] = Box(xyz, size / 2, np.eye(3))
        self.switches = {**profile.get("switch_frames", {}), **config.get("switch_frames", {})}
        for name, frame in self.switches.items():
            if name not in SWITCHES or frame["parent"] not in ("base_link", *LINKS):
                raise ValueError(f"Invalid switch frame {name}")
            if any(np.asarray(frame[key]).shape != (3,) or not np.isfinite(frame[key]).all()
                   for key in ("xyz_m", "rpy_rad")):
                raise ValueError(f"Invalid translation or rotation for switch frame {name}")

        # Adjacent link envelopes overlap at their intended bearings/guides. Interference
        # elsewhere within those same coarse box pairs needs finer CAD proxies.
        self.pairs = [(first, second) for i, first in enumerate(LINKS) for second in LINKS[i + 2:]]
        self.pairs.extend((link, fixture) for link in LINKS[1:] for fixture in self.fixtures)
        self.pairs.extend((name, fixed) for name in self.moving_proxies
                          for fixed in (LINKS[0], *self.fixtures))
        # Conservative radius from the theta pivot to any point on an upper-body box.
        moving_boxes = self.boxes[1:] + [box for _, box in self.moving_proxies.values()]
        radius = max(np.linalg.norm(box.center) + np.linalg.norm(box.half) for box in moving_boxes)
        travel = sum(max(abs(low), abs(high)) for low, high in self.limits[1:])
        self.rotation_radius = (sum(np.linalg.norm(m[:3, 3]) for m in self.origins[2:])
                                + travel + max(abs(self.gripper_limits)) + radius)

    def local(self, q):
        theta = transform([0, 0, 0], Rotation.from_rotvec(self.axes[0] * q[0]).as_matrix())
        gripper = self.origins[4] @ transform(self.axes[3] * (q[3] if len(q) == 4 else 0))
        return (self.origins[0], self.origins[1] @ theta,
                self.origins[2] @ transform(self.axes[1] * q[1]),
                self.origins[3] @ transform(self.axes[2] * q[2]), gripper)

    def world(self, q):
        frames = {"base_link": np.eye(4)}
        pose = frames["base_link"]
        for name, local in zip(LINKS, self.local(q)):
            pose = pose @ local
            frames[name] = pose
        return frames

    def gap(self, q):
        frames = self.world(q)
        boxes = {name: box.placed(frames[name]) for name, box in zip(LINKS, self.boxes)}
        boxes.update(self.fixtures)
        boxes.update({name: box.placed(frames[link]) for name, (link, box) in self.moving_proxies.items()})
        return min((separating_gap(boxes[a], boxes[b]), (a, b)) for a, b in self.pairs)

    def segment(self, start, target, clearance):
        # A known clearance and a bound on both boxes' movement certify the full segment.
        # Subdivide until it can be certified, or reject an unresolved close approach.
        midpoint = (start + target) / 2
        gap, pair = self.gap(midpoint)
        if gap <= clearance:
            return {"pair": pair, "gap_m": gap, "pose": midpoint.tolist()}
        delta = np.abs(target - start)
        bound = self.rotation_radius * delta[0] + np.sum(delta[1:])
        if gap > clearance + bound:
            return None
        if bound < 0.00025:
            return {"pair": pair, "gap_m": gap, "pose": midpoint.tolist(), "unresolved_clearance": True}
        return self.segment(start, midpoint, clearance) or self.segment(midpoint, target, clearance)

    def check_limits(self, pose):
        limits = np.vstack((self.limits, self.gripper_limits)) if len(pose) == 4 else self.limits
        return np.isfinite(pose).all() and np.all((pose >= limits[:, 0]) & (pose <= limits[:, 1]))

    def virtual_limits(self, pose):
        return {f"{axis}_{end}": bool(np.isclose(value, limit, atol=1e-6, rtol=0))
                for axis, value, bounds in zip(AXES, pose, self.limits)
                for end, limit in zip(("lower", "upper"), bounds)}


def guarded_motion(body, start, targets, clearance):
    if not body.check_limits(start):
        raise ValueError("Start is outside the URDF limits")
    gap, pair = body.gap(start)
    if gap <= clearance:
        raise ValueError(f"Start is too close: {pair}, proxy gap {gap:.4f} m")
    frames, commands = [start], []
    current = start
    for target in targets:
        check = None
        if not body.check_limits(target):
            check = {"reason": "joint_limit"}
        else:
            check = body.segment(current, target, clearance)
            if check:
                check["reason"] = "collision_or_clearance"
        if check is None:
            # ~30 Hz for comfortable inspection in the USD timeline.
            delta = np.abs(target - current)
            seconds = max(0.4, delta[0] / 0.7, delta[1] / 0.08, delta[2] / 0.08)
            samples = math.ceil(seconds * 30)
            frames.extend(np.linspace(current, target, samples + 1)[1:])
            current = target
        else:
            frames.extend([current] * 15)
        commands.append({"target": target.tolist(), "accepted": check is None,
                         "applied": current.tolist(), "blocked": check,
                         "virtual_limit_states": body.virtual_limits(current)})
    return frames, commands


def usd_matrix(matrix):
    from pxr import Gf

    return Gf.Matrix4d(*matrix.T.ravel().tolist())


def add_switch_frames(stage, frames_path, switches):
    from pxr import UsdGeom

    for name, frame in switches.items():
        path = frames_path[frame["parent"]].AppendChild(f"limit_{name}")
        marker = UsdGeom.Xform.Define(stage, path)
        rotation = Rotation.from_euler("xyz", frame["rpy_rad"]).as_matrix()
        marker.AddTransformOp().Set(usd_matrix(transform(frame["xyz_m"], rotation)))


def link_paths(root):
    paths = {"base_link": root.AppendPath("Geometry/base_link")}
    path = paths["base_link"]
    for name, usd_name in zip(LINKS, USD_LINKS):
        path = path.AppendChild(usd_name)
        paths[name] = path
    return paths


def export_preview(usd, output, body, frames, fps=30):
    from pxr import Gf, Sdf, Tf, Usd, UsdGeom

    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    stage.SetTimeCodesPerSecond(fps)
    stage.SetFramesPerSecond(fps)
    stage.SetStartTimeCode(0)
    stage.SetEndTimeCode(len(frames) - 1)
    robot = UsdGeom.Xform.Define(stage, "/Robot").GetPrim()
    robot.GetReferences().AddReference(str(usd))
    if body.preview_base_yaw_deg:
        UsdGeom.Xformable(robot).AddRotateZOp(opSuffix="baseHeading").Set(body.preview_base_yaw_deg)
    if not robot.GetVariantSet("Physics").SetVariantSelection("none"):
        raise ValueError("USD is missing the visual-only physics variant")
    stage.SetDefaultPrim(robot)
    frames_path = link_paths(Sdf.Path("/Robot"))
    ops = []
    for name in LINKS:
        path = frames_path[name]
        prim = UsdGeom.Xform.Get(stage, path)
        if not prim:
            raise ValueError(f"Missing articulation link in USD: {path}")
        operations = {op.GetOpType(): op for op in prim.GetOrderedXformOps()}
        ops.append((operations[UsdGeom.XformOp.TypeTranslate], operations[UsdGeom.XformOp.TypeOrient]))
    for index, q in enumerate(frames):
        for (translation, orientation), matrix in zip(ops, body.local(q)):
            x, y, z, w = Rotation.from_matrix(matrix[:3, :3]).as_quat()
            xyz = Gf.Vec3d(*matrix[:3, 3].tolist())
            rotation = Gf.Quatf(w, Gf.Vec3f(x, y, z))
            if index == 0:
                translation.Set(xyz)
                orientation.Set(rotation)
            translation.Set(xyz, index)
            orientation.Set(rotation, index)

    for i, (name, box) in enumerate(body.fixtures.items()):
        path = f"/Robot/Geometry/base_link/Keepouts/zone_{i}_{Tf.MakeValidIdentifier(name)}"
        marker = UsdGeom.Cube.Define(stage, path)
        marker.GetPrim().SetDisplayName(name)
        marker.CreateSizeAttr(2)
        marker.AddTranslateOp().Set(Gf.Vec3d(*box.center.tolist()))
        quat = Rotation.from_matrix(box.axes).as_quat()
        marker.AddOrientOp().Set(Gf.Quatf(float(quat[3]), Gf.Vec3f(*quat[:3].tolist())))
        marker.AddScaleOp().Set(Gf.Vec3d(*box.half.tolist()))
        marker.CreateDisplayColorAttr([(0.9, 0.12, 0.06)])
        marker.CreateDisplayOpacityAttr([0.25])
    add_switch_frames(stage, frames_path, body.switches)
    if body.camera:
        from upper_camera import add_camera

        add_camera(stage, frames_path["r_link_3"])
    if not stage.GetRootLayer().Export(str(output)):
        raise OSError(f"Could not export {output}")


def apply_joint_limits(joints, body):
    from pxr import UsdPhysics

    theta = UsdPhysics.RevoluteJoint(joints[JOINT_NAMES[0]])
    lo, hi = np.rad2deg(body.limits[0])
    theta.CreateLowerLimitAttr(float(lo))
    theta.CreateUpperLimitAttr(float(hi))
    for name, (low, high) in zip((*JOINT_NAMES[1:], "gripper_link"),
                                 (*body.limits[1:], body.gripper_limits)):
        joint = UsdPhysics.PrismaticJoint(joints[name])
        joint.CreateLowerLimitAttr(float(low))
        joint.CreateUpperLimitAttr(float(high))


def export_physics(usd, output, body, start):
    from pxr import Gf, Usd, UsdGeom, UsdPhysics

    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    robot = UsdGeom.Xform.Define(stage, "/URDF").GetPrim()
    robot.GetReferences().AddReference(str(usd))
    stage.SetDefaultPrim(robot)
    joints = {p.GetName(): p for p in Usd.PrimRange(robot) if p.IsA(UsdPhysics.Joint)}
    apply_joint_limits(joints, body)
    # Author the starting link transforms as well as targets. The source
    # assembly is posed at zero, outside the CAD theta operating interval.
    paths = link_paths(robot.GetPath())
    for name, matrix in zip(LINKS, body.local(start)):
        ops = UsdGeom.Xformable(stage.GetPrimAtPath(paths[name])).GetOrderedXformOps()
        by_type = {op.GetOpType(): op for op in ops}
        x, y, z, w = Rotation.from_matrix(matrix[:3, :3]).as_quat()
        by_type[UsdGeom.XformOp.TypeTranslate].Set(Gf.Vec3d(*matrix[:3, 3].tolist()))
        by_type[UsdGeom.XformOp.TypeOrient].Set(Gf.Quatf(w, Gf.Vec3f(x, y, z)))
    for i, name in enumerate(JOINT_NAMES):
        kind = "linear" if i else "angular"
        value = float(start[i]) if i else math.degrees(start[i])
        UsdPhysics.DriveAPI.Get(joints[name], kind).CreateTargetPositionAttr(value)
    add_switch_frames(stage, link_paths(robot.GetPath()), body.switches)
    if body.camera:
        from upper_camera import add_camera

        add_camera(stage, link_paths(robot.GetPath())["r_link_3"])
    output.parent.mkdir(parents=True, exist_ok=True)
    if not stage.GetRootLayer().Export(str(output)):
        raise OSError(f"Could not export {output}")


def mapping(pose):
    return dict(zip(("theta_deg", "z_m", "r_m", "gripper_m"), (math.degrees(pose[0]), *pose[1:])))


def read_pose(value):
    if len(value) != 3:
        raise ValueError("A pose requires [theta_deg, z_m, r_m]")
    return np.array([math.radians(value[0]), value[1], value[2]], dtype=float)


def load_limit_profile(path, urdf, usd):
    profile = json.loads(path.read_text())
    digests = {}
    for models in [profile["source_models"], *profile.get("compatible_source_models", [])]:
        for entry in models:
            root = urdf if entry["relative_to"] == "urdf" else usd
            model = (root.parent / entry["path"]).resolve()
            if model not in digests:
                digests[model] = hashlib.sha256(model.read_bytes()).hexdigest()
            if digests[model] != entry["sha256"]:
                break
        else:
            return profile
    raise ValueError(f"CAD limit profile does not match {urdf} and {usd}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--urdf", type=Path, default=DEFAULT_URDF)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="destination .usda")
    parser.add_argument("--physics-output", type=Path, help="optional PhysX overlay with updated slide limits")
    parser.add_argument("--grid", type=int, choices=range(2, 22), help="also sample a theta/Z/R grid per axis")
    args = parser.parse_args()
    output = args.output.resolve()
    physics_output = args.physics_output.resolve() if args.physics_output else None
    if (output.suffix != ".usda" or output == args.usd.resolve()
            or output.with_suffix(".json") == args.config.resolve()):
        parser.error("--output requires a separate .usda preview path")
    if physics_output and (physics_output.suffix != ".usda" or physics_output in (output, args.usd.resolve())):
        parser.error("--physics-output requires a separate .usda path")
    try:
        config = json.loads(args.config.read_text())
        urdf, usd = args.urdf.resolve(strict=True), args.usd.resolve(strict=True)
        if "cad_profile" in config:
            config["limit_profile"] = load_limit_profile(args.config.parent / config["cad_profile"], urdf, usd)
        clearance = float(config.get("clearance_m", 0.005))
        if clearance < 0 or not math.isfinite(clearance):
            raise ValueError("Clearance must be finite and nonnegative")
        body = UpperBody(urdf, config)
        start = read_pose(config["start"])
        frames, commands = guarded_motion(body, start, [read_pose(pose) for pose in config["targets"]], clearance)
        for command in commands:
            for field in ("target", "applied"):
                command[field] = mapping(command[field])
            if command["blocked"] and "pose" in command["blocked"]:
                command["blocked"]["pose"] = mapping(command["blocked"]["pose"])
        report = {
            "urdf_limits": {name: list(bounds) for name, bounds in zip(AXES, body.urdf_limits)},
            "effective_sim_limits": {name: list(bounds) for name, bounds in zip(AXES, body.limits)},
            "cad_profile": config.get("cad_profile"),
            "cad_contact_estimates": config.get("limit_profile", {}).get("contact_estimates", {}),
            "limit_units": {"theta": "rad", "z": "m", "r": "m"},
            "clearance_m": clearance, "checked_pairs": body.pairs, "keepouts": config.get("keepouts", []),
            "physical_switch_frames": body.switches,
            "unlocated_switches": [name for name in SWITCHES if name not in body.switches],
            "start": mapping(start), "start_virtual_limit_states": body.virtual_limits(start),
            "commands": commands, "timeline_frames": len(frames),
        }
        if args.grid:
            from itertools import product

            samples = []
            for q in product(*(np.linspace(low, high, args.grid) for low, high in body.limits)):
                gap, pair = body.gap(q)
                samples.append({**mapping(q), "clear": gap > clearance, "gap_m": gap, "pair": pair})
            report["workspace_samples"] = samples
        output.parent.mkdir(parents=True, exist_ok=True)
        export_preview(usd, output, body, frames)
        if physics_output:
            export_physics(usd, physics_output, body, start)
        output.with_suffix(".json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")
    print(f"accepted={sum(command['accepted'] for command in commands)} checked={len(commands)} USD={args.output}")


if __name__ == "__main__":
    main()
