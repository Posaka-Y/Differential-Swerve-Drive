"""Export convex parts of the low perimeter frame from the grounded robot's CAD."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import trimesh
from pxr import Usd, UsdGeom, UsdPhysics
from scipy.spatial import ConvexHull

from drive import DEFAULT_URDF

OUTPUT = Path(__file__).with_name("ball_contact_frame.usdc")
# Fusion material groups can contain several copies of the same component.
PARTS = ("mat_430mm", "aluminium_pipe_10_15_205", "End_cap_10_10_60",
         "aluminium_latch_", "bottom_plate_left_", "bottom_plate_right_",
         "top_plate_left_", "top_plate_right_", "turntable_clump_",
         "mat_3dp_turntable_clamp_", "main_bodey_", "base_link_")


def main():
    robot = ET.parse(DEFAULT_URDF)
    visual = robot.find(".//link[@name='139']/visual")
    uri = visual.find("geometry/mesh").get("filename")
    dae = DEFAULT_URDF.parent.parent / uri.split("/", 3)[3]
    stage = Usd.Stage.CreateNew(str(OUTPUT))
    root = UsdGeom.Xform.Define(stage, "/Frame")
    stage.SetDefaultPrim(root.GetPrim())
    root.CreateVisibilityAttr("invisible")
    root.CreatePurposeAttr("guide")
    count = 0
    for _, node in ET.iterparse(dae):
        tag = node.tag.split("}")[-1]
        if tag == "float_array":
            if node.get("id").endswith("-positions-array"):
                points = np.fromstring(node.text, sep=" ").reshape(-1, 3)
            node.clear()
        elif tag == "triangles":
            name = node.get("material")
            if name.startswith(PARTS):
                inputs = node.findall("{*}input")
                stride = 1 + max(int(i.get("offset")) for i in inputs)
                offset = next(int(i.get("offset")) for i in inputs if i.get("semantic") == "VERTEX")
                faces = np.fromstring(node.findtext("{*}p"), sep=" ", dtype=int)[offset::stride].reshape(-1, 3)
                mesh = trimesh.Trimesh(points, faces, process=True)
                for part in mesh.split(only_watertight=False):
                    vertices = part.vertices
                    if len(vertices) < 4 or np.linalg.matrix_rank(vertices - vertices[0], tol=1e-7) < 3:
                        continue
                    hull = ConvexHull(vertices)
                    face = hull.simplices.copy()
                    a, b, c = vertices[face].transpose(1, 0, 2)
                    inward = (np.cross(b-a, c-a) * hull.equations[:, :3]).sum(axis=1) < 0
                    face[inward] = face[inward, ::-1]
                    ids, indices = np.unique(face, return_inverse=True)
                    label = re.sub(r"[^a-zA-Z0-9_]", "_", name.split("__")[0])
                    shape = UsdGeom.Mesh.Define(stage, f"/Frame/{label}_{count}")
                    shape.CreatePointsAttr(vertices[ids].astype("float32"))
                    shape.CreateFaceVertexIndicesAttr(indices.ravel().astype("int32"))
                    shape.CreateFaceVertexCountsAttr([3] * len(face))
                    shape.CreateSubdivisionSchemeAttr("none")
                    UsdPhysics.CollisionAPI.Apply(shape.GetPrim())
                    UsdPhysics.MeshCollisionAPI.Apply(shape.GetPrim()).CreateApproximationAttr("convexHull")
                    count += 1
            node.clear()
    if not count:
        raise ValueError("No CAD frame components found")
    stage.GetRootLayer().Save()
    print(f"Exported {count} convex parts")


if __name__ == "__main__":
    main()
