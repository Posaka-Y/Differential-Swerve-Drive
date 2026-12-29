"""Batched PhysX screening of south-side contacts. No shot is launched by setting a ball velocity."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
from drive import start_app

from .contact import (
    BASE_HANDOFF,
    END_SOUTH,
    Impact,
    Push,
    contact_offsets,
    mount_frame,
    opening,
    set_sphere,
)


def build(stage, cases):
    from keyboard_drive import COMPETITION_FIELD
    from pxr import Gf, PhysxSchema, UsdGeom, UsdPhysics, UsdShade

    from tools.localization.eval_trench_lines import TIMBER_BOXES

    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    scene = UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    scene.CreateGravityMagnitudeAttr(9.81)
    api = PhysxSchema.PhysxSceneAPI.Apply(scene.GetPrim())
    api.CreateTimeStepsPerSecondAttr(500)
    api.CreateEnableGPUDynamicsAttr(False)
    api.CreateBroadphaseTypeAttr("MBP")
    floor = UsdGeom.Plane.Define(stage, "/World/Floor")
    floor.CreateAxisAttr(UsdGeom.Tokens.z)
    UsdPhysics.CollisionAPI.Apply(floor.GetPrim())
    mat = UsdShade.Material.Define(stage, "/World/Ground")
    material = UsdPhysics.MaterialAPI.Apply(mat.GetPrim())
    material.CreateStaticFrictionAttr(0.60)
    material.CreateDynamicFrictionAttr(0.50)
    material.CreateRestitutionAttr(0.0)
    UsdShade.MaterialBindingAPI.Apply(floor.GetPrim()).Bind(mat, materialPurpose="physics")
    contact_offsets(floor.GetPrim())

    def box(path, location, size):
        shell = UsdGeom.Cube.Define(stage, path)
        shell.CreateSizeAttr(1.0)
        shell.AddTranslateOp().Set(Gf.Vec3d(*location))
        shell.AddScaleOp().Set(Gf.Vec3f(*size))
        UsdPhysics.CollisionAPI.Apply(shell.GetPrim())

    positions = []
    for j, case in enumerate(cases):
        lab = f"/World/L{j:03d}"
        shift = [(j % 6 - 2) * 7.5, (j // 6 - 2) * 7.5, 0.0]
        positions.append(shift)
        frame = UsdGeom.Xform.Define(stage, lab)
        frame.AddTranslateOp().Set(Gf.Vec3d(*shift))
        for key, (x, y, xx, yy) in TIMBER_BOXES.items():
            box(lab + "/" + key, [(x + xx) / 2, (y + yy) / 2, 0.0445], [xx - x, yy - y, 0.089])
        for k in range(1, 4):
            ball = stage.OverridePrim(f"{lab}/Supply{k}")
            ball.GetReferences().AddReference(str(COMPETITION_FIELD), f"/Field/Supplies/Red{k:02d}")
            set_sphere(stage, ball, case)
        car = UsdGeom.Xform.Define(stage, lab + "/Chassis")
        car.AddTranslateOp().Set(Gf.Vec3d(0.53, 4.39, 0.0))
        UsdPhysics.RigidBodyAPI.Apply(car.GetPrim()).CreateKinematicEnabledAttr(True)
        if case.cad:
            mount_frame(stage, car)
        else:
            box(lab + "/Chassis/Shell", [0.0, 0.006, 0.057], [0.673, 0.675, 0.110])
        contact_offsets(frame.GetPrim())
    return np.asarray(positions)


def simulate(cases):
    from omni.physics.tensors import create_simulation_view
    from omni.physx import get_physx_simulation_interface
    from pxr import Usd, UsdUtils

    stage = Usd.Stage.CreateInMemory()
    shifts = build(stage, cases)
    cache = UsdUtils.StageCache.Get()
    ident = cache.Insert(stage)
    engine = get_physx_simulation_interface()
    if not engine.attach_stage(ident.ToLongInt()):
        raise ValueError("PhysX stage attach failed")
    try:
        engine.simulate(0.002, 0.0)
        engine.fetch_results()
        view = create_simulation_view("numpy", stage_id=ident.ToLongInt())
        body = view.create_rigid_body_view("/World/L*/Chassis")
        spheres = view.create_rigid_body_view("/World/L*/Supply*")
        n = len(cases)
        if body.count != n or spheres.count != 3 * n:
            raise ValueError((body.count, spheres.count, n))

        def index(p):
            return int(p.split("/")[2][1:])

        order = np.array([index(p) for p in body.prim_paths])
        ball_order = np.argsort([index(p) * 3 + int(p[-1]) - 1 for p in spheres.prim_paths])
        ids = np.arange(n, dtype=np.int32)
        start = spheres.get_transforms()[ball_order, :3].reshape(n, 3, 3) - shifts[:, None, :]
        np.testing.assert_allclose(start[0, :, 0], [0.188, 0.488, 0.788], atol=1e-5)
        np.testing.assert_allclose(start, start[0] + np.zeros_like(start), atol=1e-5)
        source, _ = opening()
        # Track the entire interaction and continue rolling to the end of
        # the post-camp time window. Only the pusher gets kinematic targets.
        t0 = 2.590
        delays = np.array([case.delay for case in cases])
        end = BASE_HANDOFF + delays
        stop = END_SOUTH + delays
        steps = round((max(end) + 22.01 - t0) / 0.002)
        stamps = t0 + np.arange(round((max(stop) - t0) / 0.002) + 3) * 0.002
        poses = np.stack([Push(source, c).sample(stamps)[:, :3] for c in cases], axis=1)
        car = np.zeros((len(stamps), n, 7), dtype=np.float32)
        car[:, :, :2] = poses[:, :, :2] + shifts[:, :2]
        angle = (poses[:, :, 2] - np.pi / 2) * 0.5
        car[:, :, 5] = np.sin(angle)
        car[:, :, 6] = np.cos(angle)
        car[:, :, 2] = np.where(stamps[:, None] > stop, 5.0, 0.0)
        # No upward sweep through a ball at release.
        out = np.empty((steps // 5 + 1, n, 3, 7), np.float32)
        for i in range(steps + 1):
            if i < len(stamps):
                target = np.ascontiguousarray(car[i, order])
                raised = np.where((stamps[i] > stop[order]) & (stamps[i] - 0.002 <= stop[order]))[0].astype(
                    np.int32
                )
                if len(raised):
                    body.set_transforms(target, raised)
                body.set_kinematic_targets(target, ids)
            engine.simulate(0.002, (i + 1) * 0.002)
            engine.fetch_results()
            if i % 5 == 0:
                out[i // 5, :, :, :3] = (
                    spheres.get_transforms()[ball_order, :3].reshape(n, 3, 3) - shifts[:, None, :]
                )
                v = spheres.get_velocities()[ball_order].reshape(n, 3, 6)
                out[i // 5, :, :, 3:6] = v[:, :, :3]
                out[i // 5, :, :, 6] = v[:, :, 5]
        if not np.isfinite(out).all():
            raise ValueError("invalid rigid body state")
        return out.transpose(1, 0, 2, 3)
    finally:
        engine.detach_stage()
        cache.Erase(ident)


def cases_for(seed, n, drag=False, medium=False):
    rng = np.random.default_rng(seed)
    if seed == 0:
        return [
            Impact(x, y, cad=cad)
            for cad in [True, False]
            for y in [0.0, -2.0, 2.0]
            for x in [-24, -8, 0, 8, 24, 48]
        ]
    limits = (0.8, 2.2) if drag else (0.085, 0.8) if medium else (0.025, 0.085)
    return [
        Impact(
            dx_mm=rng.uniform(-30.0, 60.0),
            yaw_deg=rng.uniform(-4.0, 4.0),
            speed=rng.uniform(0.72, 1.0),
            damping=rng.uniform(*limits),
            restitution=rng.choice([0.0, 0.04, 0.10]),
            side_mm_s=rng.uniform(-35, 35),
        )
        for _ in range(n)
    ]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--count", type=int, default=36)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--drag", action="store_true", help="higher angular damping stress cases")
    group.add_argument("--medium", action="store_true", help="intermediate angular damping")
    args = p.parse_args()
    if args.count < 1 or (not args.seed and (args.drag or args.medium)):
        p.error("positive case count required, seed 0 is the fixed geometry comparison")
    args.work.mkdir(parents=True, exist_ok=True)
    app = start_app(cpu_threads=4)
    status = 1
    try:
        cases = cases_for(args.seed, args.count, args.drag, args.medium)
        trace = simulate(cases)
        np.savez_compressed(
            args.work / f"push-{args.seed}.npz", motion=trace, cases=json.dumps([asdict(c) for c in cases])
        )
        for i, (case, r) in enumerate(zip(cases, trace)):
            j = round((BASE_HANDOFF + case.delay - 2.590) / 0.010)
            print(
                i,
                int(case.cad),
                round(case.dx_mm),
                round(case.yaw_deg, 1),
                r[j, :, :2].astype(float).round(3).tolist(),
                np.round(r[j, :, 3:5] * 1000).astype(int).tolist(),
                flush=True,
            )
        status = 0
    except Exception:  # noqa: BLE001 - close terminates the Kit process
        import traceback

        traceback.print_exc()
    finally:
        app.close(exit_code=status)


if __name__ == "__main__":
    main()
