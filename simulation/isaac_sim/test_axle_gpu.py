"""Run directly with the Isaac Lab Python under the shared GPU lock."""

import json
import os
import sys
import time
import traceback

import numpy as np

if __package__:
    from .axle_friction import coefficients, configure, float_prior, set_axis
else:
    from axle_friction import coefficients, configure, float_prior, set_axis


def run():
    import omni.physics.tensors
    import torch
    from drive import DEFAULT_ASSET, DT
    from isaaclab.sim import SimulationCfg, SimulationContext
    from isaaclab_physx.physics.physx_manager_cfg import PhysxCfg
    from lab_batch import build_scene
    from pxr import Gf, UsdGeom, UsdPhysics, UsdUtils

    sim = SimulationContext(
        SimulationCfg(
            device="cuda:0",
            dt=DT,
            physics_prim_path="/World/PhysicsScene",
            physics=PhysxCfg(),
            create_stage_in_memory=True,
        )
    )
    stage = sim.stage
    for i, props in enumerate(((0.1, 0.05, 0), (0.05, 0.05, 0), (0.1, 0.05, 0.01))):
        path = f"/World/Test{i}"
        base = UsdGeom.Xform.Define(stage, path)
        UsdPhysics.ArticulationRootAPI.Apply(base.GetPrim())
        anchor = UsdGeom.Xform.Define(stage, path + "/Anchor")
        UsdPhysics.RigidBodyAPI.Apply(anchor.GetPrim())
        fixed = UsdPhysics.MassAPI.Apply(anchor.GetPrim())
        fixed.CreateMassAttr(1.0)
        fixed.CreateDiagonalInertiaAttr(Gf.Vec3f(0.01))
        UsdPhysics.FixedJoint.Define(stage, path + "/Fix").CreateBody1Rel().SetTargets(
            [anchor.GetPath()]
        )
        rotor = UsdGeom.Xform.Define(stage, path + "/Rotor")
        UsdPhysics.RigidBodyAPI.Apply(rotor.GetPrim())
        mass = UsdPhysics.MassAPI.Apply(rotor.GetPrim())
        mass.CreateMassAttr(1.0)
        mass.CreateDiagonalInertiaAttr(Gf.Vec3f(0.01))
        joint = UsdPhysics.RevoluteJoint.Define(stage, path + "/Axis")
        joint.CreateAxisAttr("X")
        joint.CreateBody0Rel().SetTargets([anchor.GetPath()])
        joint.CreateBody1Rel().SetTargets([rotor.GetPath()])
        set_axis(joint.GetPrim(), *props)
    roots, _, _, zeros, signs, _ = build_scene(
        stage, DEFAULT_ASSET, [{"friction": 0.45}] * 48
    )
    paths = [f"/World/envs/env_{i:05d}/Robot" for i in range(48)]
    candidates = [
        dict(float_prior(), drive_static_nm1=0.08 + i * 0.001) for i in range(48)
    ]
    if "--stock" not in sys.argv:
        from drive import DEFAULT_URDF, HERE
        from field_lab import configure_stowed
        from odom_roller_contact import prepare_contacts
        from upper_motion import UpperBody

        profile = json.loads((HERE / "upper_limits_2026-11-28.json").read_text())
        body = UpperBody(DEFAULT_URDF, {"limit_profile": profile})
        for path in paths:
            robot = stage.GetPrimAtPath(path)
            configure_stowed(robot, np.array([-np.pi, -0.156, -0.065, 0]), body)
            contacts = prepare_contacts(stage, robot)
            if path == paths[0]:
                specs = contacts
    if "--more-iterations" in sys.argv:
        from pxr import PhysxSchema

        for root in roots:
            api = PhysxSchema.PhysxArticulationAPI.Apply(stage.GetPrimAtPath(root))
            api.CreateSolverVelocityIterationCountAttr().Set(16)
    configure(stage, paths, candidates)
    sim.reset()
    sim.step(render=False)
    tensor = omni.physics.tensors.create_simulation_view(
        "torch", stage_id=UsdUtils.StageCache.Get().GetId(stage).ToLongInt()
    )
    art = tensor.create_articulation_view("/World/Test*")
    print("PROBE", art.prim_paths, art.get_dof_friction_properties(), flush=True)
    assert art.prim_paths == [f"/World/Test{i}" for i in range(3)]
    np.testing.assert_allclose(
        art.get_dof_friction_properties()[:, 0].cpu().numpy(),
        [[0.1, 0.05, 0], [0.05, 0.05, 0], [0.1, 0.05, 0.01]],
        rtol=1e-5,
    )
    ids = torch.arange(3, dtype=torch.int32, device="cuda:0")
    floor = tensor.create_articulation_view(roots[0].replace("/env_00000/", "/env_*/"))
    robots = torch.arange(48, dtype=torch.int32, device="cuda:0")
    rollers = None
    if "--stock" not in sys.argv:
        from field_lab import BASE, WHEEL_SIGNS, Rollers

        steer = [
            floor.shared_metatype.dof_names.index(f"steering_link_{i}")
            for i in (2, 1, 3)
        ]
        q = floor.get_dof_positions().clone()
        start = (
            np.where(WHEEL_SIGNS > 0, -90.0, 90.0) - np.array(zeros)[[1, 0, 2]] + 180
        ) % 360 - 180
        q[:, steer] = torch.as_tensor(
            np.deg2rad(start) * np.array(signs)[[1, 0, 2]],
            dtype=q.dtype,
            device=q.device,
        )
        sign = signs[0]  # CAD 1 = ID2
        q[:, steer[1]] += sign * np.deg2rad(0.47)
        floor.set_dof_positions(q, robots)
    samples = []
    for n, tau in ((100, 0.08), (100, 0.2), (100, -0.2), (600, 0.0), (100, 0.08)):
        force = torch.full((3, 1), tau, device="cuda:0")
        for _ in range(n):
            if len(samples) == 750 and "--stock" not in sys.argv:
                pos = floor.get_dof_positions().clone()
                pos[:, steer] = q[:, steer]
                floor.set_dof_positions(pos, robots)
                floor.set_dof_velocities(torch.zeros_like(pos), robots)
                floor.set_root_velocities(
                    torch.zeros_like(floor.get_root_velocities()), robots
                )
                rollers = Rollers(
                    tensor, floor, specs, robots, lambda k: np.full((48, 1), BASE[k])
                )
            if rollers:
                rollers.apply()
            art.set_dof_actuation_forces(force, ids)
            sim.step(render=False)
            samples.append(art.get_dof_velocities().cpu().numpy().copy()[:, 0])
    v = np.array(samples)
    print("SPEED", v[[0, 99, 100, 199, 299, 899, 999]], flush=True)
    print(
        "HOLD ENERGY",
        abs(v[:100, 0]).max(),
        abs(v[899:, 0]).max(),
        np.max(np.diff(0.005 * v[299:900, 0] ** 2)),
        flush=True,
    )
    props = floor.get_dof_friction_properties().clone()
    wheels = [
        floor.shared_metatype.dof_names.index(f"wheel_link_{i}") for i in (2, 1, 3)
    ]
    print("FLOOR", props[0, wheels], floor.get_dof_armatures()[0, wheels], flush=True)
    assert len(floor.prim_paths) == 48
    np.testing.assert_allclose(
        floor.get_dof_armatures()[:, wheels].cpu().numpy(), 0.001, rtol=1e-5
    )
    expected = [
        [coefficients(candidates[roots.index(path)], "drive", i) for i in (1, 2, 3)]
        for path in floor.prim_paths
    ]
    np.testing.assert_allclose(props[:, wheels].cpu().numpy(), expected, rtol=1e-5)
    for _ in range(500):
        if rollers:
            rollers.apply()
        sim.step(render=False)
    start = floor.get_root_transforms()[:, :2].clone()
    motion = []
    drift = []
    for _ in range(1000):
        if rollers:
            rollers.apply()
        sim.step(render=False)
        if rollers:
            drift.append(
                (floor.get_dof_positions()[:, steer[1]] - q[:, steer[1]]).abs()
            )
        xy = floor.get_root_transforms()[:, :2]
        rpm = floor.get_dof_velocities()[:, wheels].abs().amax(dim=1) * 30 / np.pi
        motion.append(torch.stack(((xy - start).norm(dim=1) * 1000, rpm)))
    data = torch.stack(motion)
    peak = data.amax(dim=(0, 2)).tolist()
    print("WORST", data[:, 1].amax(dim=0), data[:, 1].mean(dim=0), flush=True)
    print("PEAK", peak, flush=True)
    if rollers:
        from axle_friction import raw_to_joint_nm

        idle = torch.rad2deg(torch.stack(drift)).max().item()
        force = torch.zeros_like(q)
        raw = torch.tensor([-300.0, -390.0, -460.0], device=q.device).repeat(16)
        force[:, steer[1]] = sign * raw_to_joint_nm("steer", raw)
        drift.clear()
        for _ in range(200):
            rollers.apply()
            floor.set_dof_actuation_forces(force, robots)
            sim.step(render=False)
            drift.append(
                (floor.get_dof_positions()[:, steer[1]] - q[:, steer[1]]).abs()
            )
        error = torch.rad2deg(torch.stack(drift)).amax(0).reshape(16, 3)
        print("STEER", idle, error.max(0).values, (error <= 0.088).sum(0), flush=True)
        floor.set_dof_actuation_forces(torch.zeros_like(force), robots)
    timings = [[], []]
    ids = torch.arange(48, dtype=torch.int32, device=props.device)
    for on in (0, 1, 1, 0, 0, 1):
        floor.set_dof_friction_properties(props * on, ids)
        torch.testing.assert_close(floor.get_dof_friction_properties(), props * on)
        for _ in range(50):
            sim.step(render=False)
        torch.cuda.synchronize()
        t = time.perf_counter()
        for _ in range(500):
            sim.step(render=False)
        torch.cuda.synchronize()
        timings[on].append(time.perf_counter() - t)
    print("TIME", timings, np.median(timings[1]) / np.median(timings[0]), flush=True)
    assert abs(v[:100, 0]).max() <= 1e-5 and v[99, 1] > 0
    assert abs(v[199, 0] - 1.5) <= 0.075 and v[299, 0] < 0
    assert abs(v[899:, 0]).max() <= 1e-5
    assert np.max(np.diff(0.005 * v[299:900, 0] ** 2)) <= 1e-8
    if rollers:
        assert idle <= 0.088 and error[:, 0].max().item() <= 0.088
    assert peak[0] <= 1 and peak[1] <= 0.1


if __name__ == "__main__":
    from isaaclab.app import AppLauncher

    app = AppLauncher(headless=True, device="cuda:0").app
    try:
        run()
    except Exception:  # noqa: BLE001 - Kit can discard failures on close.
        traceback.print_exc()
        os._exit(1)
    app.close()
