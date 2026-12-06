"""Compose the Vortex Catcher mounting adjustment over the Fusion USD export."""
import xml.etree.ElementTree as ET

import numpy as np
from pxr import Gf, Usd, UsdGeom, Vt

from drive import DEFAULT_URDF, LOWERED_LIDAR_ASSET
from upper_motion import link_paths

# The printed housing's upper face in the original r_link_3 export.
NOMINAL_MOUNT = np.array([.096, 0., .00925])
MOVING_PARTS = ("GeomSubset_020", "GeomSubset_021", "GeomSubset_022")
COLLISION_NAMES = ("catcher_fan_bracket", "catcher_fan")
LAYER = LOWERED_LIDAR_ASSET.with_name("catcher_mount.usdc")


def main():
    joint = ET.parse(DEFAULT_URDF).find("./joint[@name='vortex_catcher_mount']")
    mount = np.fromstring(joint.find("origin").get("xyz"), sep=" ")
    delta = mount - NOMINAL_MOUNT
    # The generated layer is a sibling of the pre-adjustment reference.
    stage = Usd.Stage.Open(str(LOWERED_LIDAR_ASSET.with_name("URDF") / "URDF.usda"))
    stage.GetDefaultPrim().GetVariantSet("Physics").SetVariantSelection("physx")
    link_path = link_paths(stage.GetDefaultPrim().GetPath())["r_link_3"]
    visual_path = link_path.AppendChild("r_link_3")
    mesh_path = visual_path.AppendChild("r_link_3")
    source = UsdGeom.Mesh(stage.GetPrimAtPath(mesh_path))
    points = np.asarray(source.GetPointsAttr().Get()).copy()
    counts = np.asarray(source.GetFaceVertexCountsAttr().Get())
    if not np.all(counts == 3):
        raise ValueError("Expected triangulated CAD geometry")
    faces = np.asarray(source.GetFaceVertexIndicesAttr().Get()).reshape(-1, 3)
    subsets = [np.asarray(stage.GetPrimAtPath(mesh_path.AppendChild(name))
                          .GetAttribute("indices").Get()) for name in MOVING_PARTS]
    moving_faces = np.concatenate(subsets)
    moving_vertices = np.unique(faces[moving_faces])
    fixed_faces = np.setdiff1d(np.arange(len(faces)), moving_faces)
    if np.intersect1d(moving_vertices, faces[fixed_faces]).size:
        raise ValueError("The catcher and fixed hardware share visual vertices")
    cache = UsdGeom.XformCache()
    link_to_mesh = cache.ComputeRelativeTransform(source.GetPrim(), stage.GetPrimAtPath(link_path))[0].GetInverse()
    points[moving_vertices] += np.asarray(link_to_mesh.TransformDir(Gf.Vec3d(*delta)))

    overlay = Usd.Stage.CreateInMemory()
    overlay.OverridePrim(visual_path).SetInstanceable(False)
    visual = UsdGeom.Mesh(overlay.OverridePrim(mesh_path))
    visual.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(points))
    visual.CreateExtentAttr(Vt.Vec3fArray.FromNumpy(np.array([points.min(0), points.max(0)])))
    for name in COLLISION_NAMES:
        path = link_path.AppendChild(name)
        original = stage.GetPrimAtPath(path).GetAttribute("xformOp:translate")
        overlay.OverridePrim(path).CreateAttribute(original.GetName(), original.GetTypeName()).Set(
            original.Get() + Gf.Vec3d(*delta))
    marker = UsdGeom.Xform.Define(overlay, link_path.AppendChild("vortex_catcher"))
    marker.AddTranslateOp().Set(Gf.Vec3d(*mount))
    if not overlay.GetRootLayer().Export(str(LAYER)):
        raise OSError(f"Could not export {LAYER}")


if __name__ == "__main__":
    main()
