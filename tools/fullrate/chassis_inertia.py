"""Compute chassis mass and yaw inertia from the CAD default pose, in SI units."""

from pathlib import Path

import numpy as np
from pxr import Gf, Usd, UsdGeom, UsdPhysics

s = Usd.Stage.Open(
    str(
        Path(__file__).resolve().parents[2]
        / "output/isaac-sim-2026-11-28-full/URDF/URDF.usda"
    )
)
s.GetDefaultPrim().GetVariantSet("Physics").SetVariantSelection("physics")
cache = UsdGeom.XformCache()
rows = []
for p in s.Traverse():
    if not p.HasAPI(UsdPhysics.MassAPI):
        continue
    a = UsdPhysics.MassAPI(p)
    m = a.GetMassAttr().Get()
    w = cache.GetLocalToWorldTransform(p)
    c = np.array(w.Transform(Gf.Vec3d(a.GetCenterOfMassAttr().Get())))
    q = Gf.Matrix3d(Gf.Quatd(a.GetPrincipalAxesAttr().Get()))
    z = np.array(q * w.ExtractRotationMatrix())[:, 2]
    iz = z**2 @ np.array(a.GetDiagonalInertiaAttr().Get())
    if p.GetName() in (
        "z_frame_3",
        "aluminium_plate_2_1",
        "r_link_3",
        "SXEBSZ13_95_assembly_LAYOUT_1",
    ):
        continue
    rows.append([m, *c[:2], iz])
assert len(rows) == 26
m, x, y, iz = np.array(rows).T
cx = m @ x / m.sum()
cy = m @ y / m.sum()
print(
    "mass_kg",
    m.sum(),
    "com_xy_m",
    cx,
    cy,
    "izz_kg_m2",
    iz.sum() + m @ ((x - cx) ** 2 + (y - cy) ** 2),
)
