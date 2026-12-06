"""Check the swept arm against the chassis geometry in the composed USD."""

from dataclasses import dataclass

import fcl
import numpy as np

from upper_motion import link_paths

LINKS_TO_CHECK = ("139", "aluminium_plate_2_1", "r_link_3", "SXEBSZ13_95_assembly_LAYOUT_1")
CHASSIS = LINKS_TO_CHECK[0]


@dataclass
class MeshShape:
    collider: fcl.CollisionObject
    center: np.ndarray
    half_size: np.ndarray


def visual_triangles(link, transforms):
    from pxr import Usd, UsdGeom, UsdPhysics

    # Skip child rigid bodies, which move in their own joint frames.
    iterator = iter(Usd.PrimRange(link, Usd.TraverseInstanceProxies()))
    chunks, triangles = [], []
    offset = 0
    link_inverse = transforms.GetLocalToWorldTransform(link).GetInverse()
    for prim in iterator:
        if prim != link and prim.HasAPI(UsdPhysics.RigidBodyAPI):
            iterator.PruneChildren()
            continue
        if not prim.IsA(UsdGeom.Mesh):
            continue
        if any("collision" in part.lower() for part in str(prim.GetPath()).split("/")):
            continue
        mesh = UsdGeom.Mesh(prim)
        if mesh.ComputePurpose() == UsdGeom.Tokens.guide:
            continue
        relative = np.asarray(transforms.GetLocalToWorldTransform(prim) * link_inverse)
        points = np.asarray(mesh.GetPointsAttr().Get(), dtype=float)
        counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get())
        indices = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
        if np.all(counts == 3):
            faces = indices.reshape(-1, 3)
        else:
            starts = np.r_[0, np.cumsum(counts)]
            faces = np.array([
                (indices[first], indices[index], indices[index + 1])
                for first, end in zip(starts[:-1], starts[1:]) for index in range(first + 1, end - 1)
            ], dtype=np.int32).reshape(-1, 3)
        if not len(faces):
            continue
        chunks.append(points @ relative[:3, :3] + relative[3, :3])
        triangles.append(faces + offset)
        offset += len(points)
    if not triangles:
        raise ValueError(f"No visual mesh for arm clearance on {link.GetPath()}")
    points = np.concatenate(chunks)
    faces = np.concatenate(triangles)
    return points, faces


def build_shape(link, transforms):
    points, faces = visual_triangles(link, transforms)
    model = fcl.BVHModel()
    model.beginModel(len(faces), len(points))
    model.addSubModel(points, faces)
    model.endModel()
    low, high = points.min(axis=0), points.max(axis=0)
    return MeshShape(fcl.CollisionObject(model), (low + high) / 2, (high - low) / 2)


class ArmChassisClearance:
    def __init__(self, robot, body):
        from pxr import UsdGeom

        paths = link_paths(robot.GetPath())
        transforms = UsdGeom.XformCache()
        stage = robot.GetStage()
        self.shapes = {
            name: build_shape(stage.GetPrimAtPath(paths[name]), transforms) for name in LINKS_TO_CHECK
        }
        self.body = body
        self.from_body = np.linalg.inv(body.origins[0])
        self.distance_request = fcl.DistanceRequest()
        mesh_radius = max(
            np.linalg.norm(np.abs(shape.center) + shape.half_size)
            for name, shape in self.shapes.items() if name != CHASSIS
        )
        slides = np.vstack((body.limits[1:], body.gripper_limits))
        self.rotation_radius = (
            mesh_radius + sum(np.linalg.norm(matrix[:3, 3]) for matrix in body.origins[2:])
            + np.max(np.abs(slides), axis=1).sum()
        )

    def segment_blocked(self, start, goal, clearance):
        delta = np.abs(goal - start)
        movement = self.rotation_radius * delta[0] + float(delta[1:].sum())
        midpoint = (start + goal) / 2
        gap = self.midpoint_gap(midpoint, clearance + movement / 2)
        if gap <= clearance:
            return True
        if gap > clearance + movement / 2:
            return False
        if movement <= .00025:
            return True
        return self.segment_blocked(start, midpoint, clearance) or self.segment_blocked(midpoint, goal, clearance)

    def midpoint_gap(self, pose, cutoff):
        frames = self.body.world(pose)
        # Check in chassis-local coordinates, where its dense mesh stays fixed.
        chassis = self.shapes[CHASSIS]
        closest = np.inf
        for name in LINKS_TO_CHECK[1:]:
            shape = self.shapes[name]
            matrix = self.from_body @ frames[name]
            rotation, translation = matrix[:3, :3], matrix[:3, 3]
            center = rotation @ shape.center + translation
            extent = np.abs(rotation) @ shape.half_size
            separation = float(np.max(np.abs(center - chassis.center) - extent - chassis.half_size))
            if separation <= cutoff:
                shape.collider.setTransform(fcl.Transform(rotation, translation))
                separation = float(fcl.distance(
                    chassis.collider, shape.collider, self.distance_request, fcl.DistanceResult()
                ))
            closest = min(closest, separation)
        return closest
