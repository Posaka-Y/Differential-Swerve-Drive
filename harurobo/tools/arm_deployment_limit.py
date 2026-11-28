"""Robot envelope for the starting and expanded size limits."""

import itertools
import math
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial import ConvexHull, QhullError


PHASES = {"start": (700, -16), "deployed": (1000, 0)}
JOINTS = ("theta", "z", "r", "pusher")
ARM_LINKS = {"z_frame_3", "aluminium_plate_2_1", "r_link_3", "SXEBSZ13_95_assembly_LAYOUT_1"}
PUSHER = "SXEBSZ13_95_assembly_LAYOUT_1"
CORNERS = np.array(list(itertools.product((0, 1), repeat=3)), dtype=bool)


def hull(points):
    if len(points) < 4:
        return points
    try:
        return points[ConvexHull(points).vertices]
    except QhullError:
        return np.where(CORNERS, points.max(axis=0), points.min(axis=0))


def apply(frame, points):
    return points @ np.array(frame.axes) + np.array(frame.xyz) * 1000


def visual_hull(link, package, rc):
    pieces = []
    for visual in link.findall("visual"):
        mesh = visual.find("geometry/mesh")
        if mesh is None:
            raise ValueError(f"{link.attrib['name']}: expected a visual mesh")
        _, _, name = mesh.attrib["filename"].partition("package://" + package.name + "/")
        path = package / name
        coords = []
        for _, element in ET.iterparse(path, events=("end",)):
            if element.tag.endswith("}float_array") and element.get("id", "").endswith("-positions-array"):
                coords.append(np.fromstring(element.text, sep=" ").reshape(-1, 3))
            element.clear()
        if not coords:
            raise ValueError(f"{path}: no visual position arrays")
        scale = np.fromstring(mesh.get("scale", "1 1 1"), sep=" ")
        points = hull(np.concatenate(coords) * scale * 1000)
        pieces.append(apply(rc.origin(visual.find("origin")), points))
    return hull(np.concatenate(pieces)) if pieces else None


def rotation_yaw(yaw):
    cosine, sine = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return np.array([[cosine, sine, 0], [-sine, cosine, 0], [0, 0, 1]])


def outline(points):
    xy = points[:, :2]
    if len(xy) < 3:
        return xy
    try:
        return xy[ConvexHull(xy).vertices]
    except QhullError:
        return xy[np.unique(xy, axis=0, return_index=True)[1]]


class DeploymentEnvelope:
    def __init__(self, rc, robot):
        self.robot = robot
        root = ET.parse(robot.path).getroot()
        package = robot.path.parent.parent
        initial = robot.frames(robot.state([]))
        children = {joint.child: joint for joint in robot.joints.values()}
        steer_links = {robot.joints[f"steering_link_{i}"].child for i in range(1, 4)}
        fixed, self.arm, self.wheels = [], {}, []
        for link in root.findall("link"):
            name = link.attrib["name"]
            points = visual_hull(link, package, rc)
            if points is None:
                continue
            if name in ARM_LINKS:
                self.arm[name] = points
                continue
            world = apply(initial[name], points)
            node, rolls = name, []
            while node not in steer_links and node in children:
                joint = children[node]
                if joint.kind == "continuous":
                    rolls.append(joint)
                node = joint.parent
            if node not in steer_links:
                fixed.append(world)
                continue
            pivot = np.array(initial[node].xyz) * 1000
            if len(rolls) > 1:
                raise ValueError(f"{name}: unexpected nested rotary wheel joints")
            if rolls:
                roll = rolls[0]
                frame = initial[roll.child]
                joint_center = np.array(frame.xyz) * 1000
                axis = np.array(rc.apply_axes(frame.axes, roll.axis))
                along = ((world-joint_center) @ axis)[:, None]*axis + joint_center
                radius = np.linalg.norm(world - along, axis=1)
                radius_xy = np.linalg.norm((along-pivot)[:, :2], axis=1) + radius
                radius_z = radius * math.sqrt(max(0, 1-axis[2]**2))
                low, high = (along[:, 2]-radius_z).min(), (along[:, 2]+radius_z).max()
            else:
                radius_xy = np.linalg.norm((world-pivot)[:, :2], axis=1)
                low, high = world[:, 2].min(), world[:, 2].max()
            self.wheels.append((pivot, float(radius_xy.max()), float(low), float(high)))
        if set(self.arm) != ARM_LINKS or not fixed or not self.wheels:
            raise ValueError("Expected a complete v31 chassis, wheels and arm")
        self.fixed = hull(np.concatenate(fixed))
        self.radius = self.rotation_bound()

    def frames(self, theta, z, r, pusher):
        return self.robot.frames(self.robot.state(zip(JOINTS, (theta, z, r, pusher))))

    def rotation_bound(self):
        origin = self.frames(0, 0, 125, 0)["z_frame_3"].xyz
        pivot = 1000*np.array(origin)
        return max(
            float(np.linalg.norm(apply(f[name], points)-pivot, axis=1).max())
            for z, r, pusher in itertools.product((-167.5, 195), (125, 505), (-60, 0))
            for f in [self.frames(0, z, r, pusher)]
            for name, points in self.arm.items()
        )

    def rows(self, theta, pusher, yaw):
        rotation = rotation_yaw(yaw)
        fixed = self.fixed @ rotation
        low, high = fixed.min(axis=0), fixed.max(axis=0)
        for center, radius, bottom, top in self.wheels:
            x, y, _ = center @ rotation
            low = np.minimum(low, [x-radius, y-radius, bottom])
            high = np.maximum(high, [x+radius, y+radius, top])
        rows = [(low, high, np.zeros(3), np.zeros(3))]
        push = 0 if pusher is None else pusher
        f0 = self.frames(theta, 0, 125, push)
        fz = self.frames(theta, 1, 125, push)
        fr = self.frames(theta, 0, 126, push)
        for name, points in self.arm.items():
            f = f0[name]
            vertices = apply(f, points) @ rotation
            lower, upper = vertices.min(axis=0), vertices.max(axis=0)
            if name == PUSHER and pusher is None:
                end = self.frames(theta, 0, 125, -60)[name]
                delta = (np.array(end.xyz)-f.xyz) @ rotation * 1000
                lower += np.minimum(0, delta)
                upper += np.maximum(0, delta)
            dz = (np.array(fz[name].xyz)-f.xyz) @ rotation * 1000
            dr = (np.array(fr[name].xyz)-f.xyz) @ rotation * 1000
            rows.append((lower, upper, dz, dr))
        return np.array(rows)

    def check(self, theta, z, r, pusher, phase, yaw=None, margin=0, interval=0):
        limit, default_yaw = PHASES[phase]
        yaw = default_yaw if yaw is None else yaw
        rows = self.rows(theta, pusher, yaw)
        delta = rows[:, 2]*z + rows[:, 3]*(r-125)
        low = (rows[:, 0]+delta).min(axis=0)
        high = (rows[:, 1]+delta).max(axis=0)
        size = high-low
        return {
            "phase": phase, "limit_mm": limit, "body_yaw_deg": yaw,
            "size_mm": size.round(3).tolist(),
            "low_mm": low.round(3).tolist(), "high_mm": high.round(3).tolist(),
            "margin_per_side_mm": round(margin+interval, 4),
            "fits": bool(np.all(size[:2]+2*(margin+interval) <= limit)),
        }

    def sample_margin(self, per_step):
        theta, z, r = np.abs(per_step)
        # An intermediate pose is no farther than half a joint step from a checked endpoint.
        return (self.radius*math.radians(theta) + z + r)/2

    def export(self, theta, margin):
        arm_names = list(self.arm)
        arm_outlines, push_displacements = [], []
        for angle in theta:
            base = self.frames(angle, 0, 125, 0)
            extended = self.frames(angle, 0, 125, -60)[PUSHER]
            arm_outlines.append([
                outline(apply(base[name], self.arm[name])).round(3).tolist() for name in arm_names
            ])
            push = (np.array(extended.xyz)-base[PUSHER].xyz) * 1000
            push_displacements.append(push[:2].round(3).tolist())
        return {
            "checked_axes": ["x", "y"],
            "size_margin_per_side_mm": margin,
            "outline": {
                "fixed": outline(self.fixed).round(3).tolist(),
                "wheels": [[*center[:2].round(3).tolist(), round(radius, 3)] for center, radius, _, _ in self.wheels],
                "arm_names": arm_names,
                "arm_by_theta": arm_outlines,
                "pusher_delta_by_theta": push_displacements,
            },
            "modes": {
                phase: {
                    "limit_mm": limit,
                    "body_yaw_deg": yaw,
                    "rows": {
                        mode: [self.rows(angle, pusher, yaw).round(6).tolist() for angle in theta]
                        for mode, pusher in (("retracted", 0), ("stroke", None))
                    },
                }
                for phase, (limit, yaw) in PHASES.items()
            },
        }
