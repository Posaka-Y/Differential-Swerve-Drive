"""Sim-only open catcher for contact with a 65 mm supply.

The standard safety box encloses the whole bracket, including its air inlet.
Keep the box above the throat, and cover each CAD triangle below that plane
with a convex sector. The unmodified chassis/arm sweep guard remains active.
"""

import math

import numpy as np
from scipy.optimize import brentq
from scipy.spatial import ConvexHull
from trimesh.triangles import closest_point

CUT = -0.037
SECTORS = 72


def ring_hulls(faces):
    """Vertices are relative to the nominal seated centre, +X down the tube."""
    lip = faces[faces[:, :, 0].max(axis=1) > CUT]
    p = lip.mean(axis=1)
    sector = (np.arctan2(p[:, 2], p[:, 1]) / math.tau + 0.5) * SECTORS
    index = (sector.astype(int) % SECTORS) + (p[:, 0] > -0.025) * SECTORS
    pieces = []
    for n in range(2 * SECTORS):
        vertices = np.unique(lip[index == n].reshape(-1, 3), axis=0)
        hull = ConvexHull(vertices)
        if len(hull.vertices) > 64:
            raise ValueError("contact hull exceeds PhysX vertex budget")
        remap = np.zeros(len(vertices), dtype=int)
        remap[hull.vertices] = np.arange(len(hull.vertices))
        triangles = remap[hull.simplices]
        v = vertices[hull.vertices]
        # Orient the USD faces consistently outward.
        a, b, c = v[triangles].transpose((1, 0, 2))
        reverse = (np.cross(b - a, c - a) * hull.equations[:, :3]).sum(axis=1) < 0
        triangles[reverse] = triangles[reverse, ::-1]
        pieces.append((v, triangles))
    return pieces


def seat_shift(triangles, radius):
    """Axial displacement at first centred tangency. No collision is suppressed."""
    triangles = triangles * 1000

    def gap(x):
        p = np.array([x * 1000, 0.0, 0.0])
        contact = closest_point(triangles, np.tile(p, (len(triangles), 1)))
        return np.linalg.norm(contact - p, axis=1).min() / 1000 - radius

    return brentq(gap, 0.0, radius)


def install(stage, root):
    from camp_deposit_bench import CATCHER_BALL, RADIUS
    from pxr import PhysxSchema, UsdGeom, UsdPhysics, Vt
    from upper_motion import link_paths

    link = link_paths(root.GetPath())["r_link_3"]
    frame = stage.GetPrimAtPath(link)
    cache = UsdGeom.XformCache()

    def local(mesh):
        m = np.asarray(cache.ComputeRelativeTransform(mesh.GetPrim(), frame)[0])
        return np.asarray(mesh.GetPointsAttr().Get()) @ m[:3, :3] + m[3, :3] - CATCHER_BALL

    source = UsdGeom.Mesh.Get(stage, link.AppendPath("r_link_3/r_link_3"))
    subset = stage.GetPrimAtPath(source.GetPath().AppendChild("GeomSubset_022"))
    rows = np.asarray(subset.GetAttribute("indices").Get())
    indices = np.asarray(source.GetFaceVertexIndicesAttr().Get()).reshape(-1, 3)[rows]
    cad = local(source)[indices]
    parts = ring_hulls(cad)
    nominal = seat_shift(cad, RADIUS)
    actual = seat_shift(np.vstack([p[f] for p, f in parts]), RADIUS)
    box = link.AppendChild("catcher_fan_bracket")
    raw = local(UsdGeom.Mesh.Get(stage, box.AppendChild("catcher_fan_bracket")))
    low, high = raw.min(0), raw.max(0)
    if not (
        np.all(low <= cad.min(axis=(0, 1)) + 1e-6)
        and np.all(high >= cad.max(axis=(0, 1)) - 1e-6)
        and 0.0 <= actual - nominal < 0.00030
        and CUT < -RADIUS
    ):
        raise ValueError("unexpected bracket geometry or excessive contact approximation")
    stage.GetPrimAtPath(box).SetActive(False)
    cap = UsdGeom.Cube.Define(stage, link.AppendChild("catcher_top"))
    hi = high.copy()
    hi[0] = CUT
    from pxr import Gf

    cap.CreateSizeAttr(1.0)
    cap.AddTranslateOp().Set(Gf.Vec3d(*(CATCHER_BALL + (low + hi) / 2)))
    cap.AddScaleOp().Set(Gf.Vec3d(*(hi - low)))
    cap.CreateVisibilityAttr("invisible")
    UsdPhysics.CollisionAPI.Apply(cap.GetPrim())
    for i, (v, f) in enumerate(parts):
        mesh = UsdGeom.Mesh.Define(stage, link.AppendChild(f"lip_{i:03d}"))
        mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy((v + CATCHER_BALL).astype("f")))
        mesh.CreateFaceVertexCountsAttr([3] * len(f))
        mesh.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(f.ravel().astype("i")))
        mesh.CreateSubdivisionSchemeAttr("none")
        mesh.CreatePurposeAttr("guide")
        mesh.CreateVisibilityAttr("invisible")
        prim = mesh.GetPrim()
        UsdPhysics.CollisionAPI.Apply(prim)
        UsdPhysics.MeshCollisionAPI.Apply(prim).CreateApproximationAttr("convexHull")
        props = PhysxSchema.PhysxCollisionAPI.Apply(prim)
        props.CreateRestOffsetAttr(0.0)
        props.CreateContactOffsetAttr(0.001)
    return {
        "cad_mm": nominal * 1000,
        "hulls_mm": actual * 1000,
        "box_mm": float((RADIUS + high[0]) * 1000),
        "pieces": len(parts),
        "faces": len(cad),
    }
