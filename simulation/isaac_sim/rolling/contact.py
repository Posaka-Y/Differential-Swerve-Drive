"""Counterfactual opening impacts. All spheres start at rest on their marks.
Angles are perturbations of the CAD heading during the southbound push.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fast_four_ball import BASE_Z

START_SOUTH = 2.5898161713363135
END_SOUTH = 6.088753418299875
BASE_HANDOFF = 40.224


@dataclass(frozen=True)
class Impact:
    dx_mm: float = 0.0
    yaw_deg: float = 0.0
    speed: float = 1.0
    damping: float = 0.05
    restitution: float = 0.0
    cad: bool = True
    side_mm_s: float = 0.0

    def __post_init__(self):
        values = (self.dx_mm, self.yaw_deg, self.speed, self.damping, self.restitution, self.side_mm_s)
        if not all(math.isfinite(v) for v in values) or type(self.cad) is not bool:
            raise ValueError("finite impact values and a boolean CAD switch required")
        if not (0 < self.speed <= 1 and self.damping >= 0 and 0 <= self.restitution <= 1):
            raise ValueError("invalid push speed, damping or restitution")

    @property
    def delay(self):
        return 0.002 * round((END_SOUTH - START_SOUTH) * (1 / self.speed - 1) / 0.002)


def opening():
    from simulation.match_strategy.physical import (
        HERE,
        PROFILES,
        Shifted,
        SlowerOpening,
        fast,
    )

    trial = json.loads((HERE / "fixtures/trials.json").read_text())[0]["replay"]
    line = fast.Timeline(trial["start"])
    line.moves = trial["moves"]
    motion = SlowerOpening(Shifted(line, trial["errors"]), trial["events"], PROFILES["recorded"])
    end = next(e["t"] for e in motion.events if e["kind"] == "push_end")
    handoff = max(e["t"] for e in motion.events if e["kind"] == "release") + fast.FALL_S
    if not math.isclose(end, END_SOUTH) or abs(handoff - BASE_HANDOFF) > 0.001:
        raise ValueError("recorded opening clock changed")
    return motion, {k: v for k, v in trial["balls"].items() if k not in fast.PUSHED}


class Push:
    def __init__(self, motion, impact):
        self.motion = motion
        self.impact = impact
        self.start = motion.start
        self.events = [
            {**e, "t": e["t"] + (impact.delay if e["t"] >= END_SOUTH - 1e-6 else 0.0)} for e in motion.events
        ]

    def sample(self, t, lag=(0.0, 0.0, 0.0)):
        i = self.impact
        clock = np.atleast_1d(np.asarray(t, float))
        u = np.interp(clock, [START_SOUTH, END_SOUTH + i.delay], [0.0, 1.0])
        source = clock - u * i.delay
        q = self.motion.sample(source, lag)

        def ease(r):
            z = np.clip(r, 0, 1)
            return z * z * z * (10 + z * (6 * z - 15))

        # Enter and leave the perturbation smoothly, without changing the
        # four retrieval poses or the original start-zone configuration.
        weight = ease((source - START_SOUTH) / 1.45) * ease((END_SOUTH - source) / 1.20)
        q[:, 0] += weight * (i.dx_mm + (source - 4.46) * i.side_mm_s) * 0.001
        q[:, 2] += weight * math.radians(i.yaw_deg)
        return q


def mount_frame(stage, actor):
    """Place the existing 48 low-frame convex parts using the 139 link transform."""
    from drive import LOWERED_LIDAR_ASSET
    from pxr import Gf, Usd, UsdGeom
    from upper_motion import link_paths

    model = Usd.Stage.Open(str(LOWERED_LIDAR_ASSET))
    paths = link_paths(model.GetDefaultPrim().GetPath())
    cache = UsdGeom.XformCache()
    m = cache.ComputeRelativeTransform(
        model.GetPrimAtPath(paths["139"]), model.GetPrimAtPath(paths["base_link"])
    )[0]
    transform = m * Gf.Matrix4d(1).SetRotate(Gf.Rotation(Gf.Vec3d(0, 0, 1), 90.0))
    transform *= Gf.Matrix4d(1).SetTranslate(Gf.Vec3d(0, 0, BASE_Z))
    frame = UsdGeom.Xform.Define(stage, actor.GetPath().AppendChild("Frame"))
    frame.GetPrim().GetReferences().AddReference(
        str(Path(__file__).resolve().parents[1] / "ball_contact_frame.usdc")
    )
    frame.AddTransformOp().Set(transform)
    if len(frame.GetPrim().GetChildren()) != 48:
        raise ValueError("expected all 48 CAD frame parts")


def set_sphere(stage, prim, impact):
    from pxr import PhysxSchema, UsdPhysics, UsdShade

    body = PhysxSchema.PhysxRigidBodyAPI.Apply(prim)
    body.CreateAngularDampingAttr(impact.damping)
    body.CreateSolverVelocityIterationCountAttr(4)
    body.CreateMaxDepenetrationVelocityAttr(0.2)
    if impact.restitution:
        mat = UsdShade.Material.Define(stage, f"/World/BallMat_{round(impact.restitution * 1000)}")
        m = UsdPhysics.MaterialAPI.Apply(mat.GetPrim())
        m.CreateStaticFrictionAttr(0.5)
        m.CreateDynamicFrictionAttr(0.5)
        m.CreateRestitutionAttr(impact.restitution)
        collider = stage.GetPrimAtPath(prim.GetPath().AppendChild("Collider"))
        UsdShade.MaterialBindingAPI.Apply(collider).Bind(mat, materialPurpose="physics")


def contact_offsets(prim):
    from pxr import PhysxSchema, Usd, UsdPhysics

    for p in Usd.PrimRange(prim):
        if p.HasAPI(UsdPhysics.CollisionAPI):
            api = PhysxSchema.PhysxCollisionAPI.Apply(p)
            api.CreateRestOffsetAttr(0.0)
            api.CreateContactOffsetAttr(0.002)


def configure(stage, impact, blue):
    from fast_four_ball import PUSHED, blue_name
    from pxr import UsdGeom

    actor = UsdGeom.Xform.Get(stage, "/World/Pusher")
    if impact.cad:
        stage.GetPrimAtPath("/World/Pusher/Shell").SetActive(False)
        mount_frame(stage, actor)
        contact_offsets(actor.GetPrim())
    for n in PUSHED:
        key = blue_name(n) if blue else n
        set_sphere(stage, stage.GetPrimAtPath("/World/Field/Supplies/" + key), impact)
