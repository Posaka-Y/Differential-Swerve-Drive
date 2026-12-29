"""Extract the two experiment-specific CAD assemblies and the competition field for Blender.

Run with the Isaac Python environment. Only visual meshes, never collision proxies,
are taken from the composed USD. Mesh coordinates are local to the rigid bodies.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from pxr import Gf, Usd, UsdGeom, UsdPhysics, UsdShade

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
from drive import DEFAULT_ASSET, DEFAULT_URDF, LOWERED_LIDAR_ASSET
from upper_motion import JOINT_NAMES, UpperBody


def visual(prim):
    return (
        prim.IsA(UsdGeom.Mesh)
        and "collision" not in str(prim.GetPath()).lower()
        and UsdGeom.Mesh(prim).ComputePurpose() != "guide"
        and UsdGeom.Mesh(prim).ComputeVisibility() != "invisible"
    )


def color(subset):
    material = UsdShade.MaterialBindingAPI(subset).ComputeBoundMaterial()[0]
    rgb = material.GetInput("diffuseColor").Get()
    return [material.GetPrim().GetName(), list(rgb)]


def export_robot(usd, name, out):
    stage = Usd.Stage.Open(str(usd))
    cache = UsdGeom.XformCache()
    root = stage.GetPrimAtPath("/URDF/Geometry/base_link")
    globals_ = {
        p.GetPath(): np.asarray(cache.GetLocalToWorldTransform(p)).T
        for p in Usd.PrimRange(root)
        if p.HasAPI(UsdPhysics.RigidBodyAPI)
    }
    joints = {
        p.GetName(): UsdPhysics.Joint(p)
        for p in stage.GetPrimAtPath("/URDF/Physics").GetChildren()
        if p.IsA(UsdPhysics.Joint)
    }
    names = {j.GetBody1Rel().GetTargets()[0]: k for k, j in joints.items()}
    names[root.GetPath()] = "root"
    # The nightly bench configures the fixed upper links from the URDF as well.
    arm = UpperBody(DEFAULT_URDF, {})
    arm_names = (*JOINT_NAMES, "gripper_link")
    frames = {}
    for key, joint in joints.items():
        (child,) = joint.GetBody1Rel().GetTargets()
        (parent,) = joint.GetBody0Rel().GetTargets()
        rest = np.linalg.inv(globals_[parent]) @ globals_[child]
        assert np.linalg.norm(joint.GetLocalPos1Attr().Get()) < 1e-7
        axis_name = joint.GetPrim().GetAttribute("physics:axis").Get()
        axis = np.zeros(3)
        if axis_name:
            basis = Gf.Vec3d.Axis("XYZ".index(axis_name))
            axis = np.array(Gf.Quatd(joint.GetLocalRot1Attr().Get()).Transform(basis))
        if key in arm_names:
            i = arm_names.index(key)
            rest, axis = arm.origins[i + 1], arm.axes[i]
        frame = {
            "parent": names[parent],
            "rest": rest.tolist(),
            "axis": axis.tolist(),
            "slide": joint.GetPrim().IsA(UsdPhysics.PrismaticJoint),
        }
        if key.startswith(("wheel_link_", "steering_link_")):
            world = np.linalg.inv(globals_[root.GetPath()]) @ globals_[child]
            v = world[:3, :3] @ axis
            frame["pivot"] = world[:3, 3].tolist()
            if key.startswith("wheel_link_"):
                frame["rolling_zero"] = float(np.arctan2(-v[0], v[1]))
            else:
                frame["sign"] = int(np.sign(v[2]))
        frames[key] = frame

    total = 0
    for p in Usd.PrimRange(root, Usd.TraverseInstanceProxies()):
        if not visual(p):
            continue
        link = p.GetParent()
        while not link.HasAPI(UsdPhysics.RigidBodyAPI):
            link = link.GetParent()
        key = names[link.GetPath()]
        m = UsdGeom.Mesh(p)
        if "materials" in frames[key]:
            raise ValueError(f"expected one visual mesh on {key}")
        mat = np.linalg.inv(globals_[link.GetPath()]) @ np.asarray(cache.GetLocalToWorldTransform(p)).T
        xyz = np.asarray(m.GetPointsAttr().Get()) @ mat[:3, :3].T + mat[:3, 3]
        assert m.GetOrientationAttr().Get() == "rightHanded" and np.linalg.det(mat[:3, :3]) > 0
        assert np.all(np.asarray(m.GetFaceVertexCountsAttr().Get()) == 3)
        faces = np.asarray(m.GetFaceVertexIndicesAttr().Get(), dtype=np.int32).reshape(-1, 3)
        subsets = UsdGeom.Subset.GetAllGeomSubsets(m)
        materials = [color(s) for s in subsets] or [color(m)]
        slots = np.full(len(faces), -1 if subsets else 0, dtype=np.int32)
        for index, subset in enumerate(subsets):
            slots[np.asarray(subset.GetIndicesAttr().Get())] = index
        if np.any(slots < 0):
            raise ValueError(f"missing USD material index in {key}")
        frames[key]["materials"] = materials
        np.savez(out / f"{name}-{key}.npz", v=xyz.astype(np.float32), f=faces, m=slots)
        total += len(faces)
    assert len(frames) == 29 and all("materials" in f for f in frames.values())
    (out / f"{name}.json").write_text(json.dumps(frames, indent=2))
    print(name, len(frames), "links", total, "triangles")


def export_field(out):
    stage = Usd.Stage.Open(str(SIM / "fields/kantou_haru_robocon_2027.usda"))
    tr = UsdGeom.XformCache()
    rows = []
    for p in Usd.PrimRange(stage.GetDefaultPrim()):
        if not visual(p):
            continue
        path = str(p.GetPath()).removeprefix("/Field/")
        matrix = np.asarray(tr.GetLocalToWorldTransform(p)).T
        mesh = UsdGeom.Mesh(p)
        points = np.asarray(mesh.GetPointsAttr().Get()) @ matrix[:3, :3].T + matrix[:3, 3]
        if path.startswith("Baskets/"):
            continue
        material = UsdShade.MaterialBindingAPI(p).ComputeBoundMaterial()[0]
        rows.append((path, points.min(0).tolist(), points.max(0).tolist(), material.GetPrim().GetName()))
    for p in stage.GetPrimAtPath("/Field/Baskets").GetChildren():
        xyz = list(tr.GetLocalToWorldTransform(p).ExtractTranslation())
        rows.append(("Baskets/" + p.GetName(), xyz, xyz, "Silver"))
    (out / "field.json").write_text(json.dumps(rows))
    basket = Usd.Stage.Open(str(SIM / "fields/n7876_basket.usdc"))
    for p in basket.GetPrimAtPath("/Basket/Visual").GetChildren():
        if visual(p):
            mesh = UsdGeom.Mesh(p)
            matrix = np.asarray(tr.GetLocalToWorldTransform(p)).T
            v = np.asarray(mesh.GetPointsAttr().Get()) @ matrix[:3, :3].T + matrix[:3, 3]
            n = np.asarray(mesh.GetFaceVertexCountsAttr().Get())
            assert np.all(n == n[0])
            f = np.asarray(mesh.GetFaceVertexIndicesAttr().Get(), dtype=np.int32).reshape(-1, n[0])
            np.savez(out / f"basket-{p.GetName()}.npz", v=v.astype(np.float32), f=f)
    print(len(rows), "field objects")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    args = ap.parse_args()
    target = args.work / "meshes"
    target.mkdir(parents=True, exist_ok=True)
    export_robot(DEFAULT_ASSET, "drive", target)
    export_robot(LOWERED_LIDAR_ASSET, "opening", target)
    export_field(target)
