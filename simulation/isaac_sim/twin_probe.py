"""Isolated field bench diagnostics. Run with Isaac Lab Python under gpu.lock."""

import argparse
import json
import os
import traceback
from pathlib import Path
from unittest.mock import patch

import field_lab as field
import numpy as np
from twin_lab import round_contacts
from v3_field_lab import data_root


def setup(source, root, mode):
    """Use the same initial angles and stow pose as the full replay."""
    job = json.loads(source.read_text())
    lanes = []

    def add(round_treads=False, yaw=0, rpm=0, **params):
        lanes.append(
            {
                "index": len(lanes),
                "name": "neutral",
                "fixed_upper_deg_mm": [-180, -156, -65, 0],
                "params": field.BASE | {"lag_ms": 3.77} | params,
                "yaw": yaw,
                "round_treads": round_treads,
                "rpm": rpm,
            }
        )

    if mode == "idle":
        for sphere in [False, True]:
            for params in [
                {},
                {"roller_mu": 0},
                {"roller_mu": 0, "friction": 0},
                {"spring_scale": 0},
                {"radius_m": 0.0325},
                {"toe1": 1, "toe2": 1, "toe3": 1},
                {"roller_mu": 0, "spring_scale": 0},
                {},
            ]:
                for yaw in [0, 90, 180]:
                    add(sphere, yaw, **params)
    elif mode == "rotate":
        for sphere in (False, True):
            for yaw in (0, 90, 180):
                add(sphere, yaw)
    elif mode == "single":
        add()
    else:
        for sphere in [False, True]:
            for speed in (0, 30, -30):
                add(sphere, rpm=speed)
        for extra in (
            {"dx_mm": 20},
            {"dx_mm": -20},
            {"mass_scale": 0.9},
            {"iterations": 16},
            {"lift": 0.01},
            {"flip": True},
        ):
            add()
            if "flip" in extra:
                lanes[-1]["params"].update(toe1=180, toe2=180, toe3=180)
            elif "lift" in extra or "iterations" in extra:
                lanes[-1].update(extra)
            else:
                lanes[-1]["chassis_load"] = {
                    "mass_scale": 1,
                    "dx_mm": 0,
                    "dy_mm": 0,
                } | extra
    if mode == "chassis":
        for lane in lanes:
            del lane["fixed_upper_deg_mm"]
        job["rig"] = "rollers"
    job.update(
        closed=False,
        duration_s=1 if mode in ("idle", "rotate", "single") else 2,
        lanes=lanes,
    )
    root.mkdir(parents=True, exist_ok=True)
    np.savez(
        root / "neutral.npz",
        initial=np.column_stack((job["initial_deg"], np.zeros(3))),
        cmd=np.zeros((1, 3, 4)),
    )
    (root / "batch.json").write_text(json.dumps(job))
    return job


def probe(root, job, detail):
    from pxr import PhysxSchema, Usd, UsdGeom, UsdPhysics
    from scipy.spatial.transform import Rotation

    field.PACKAGE = data_root(None) / "night-inputs"
    field.verify_libraries()
    paths = []
    check = field.check_model
    lanes = job["lanes"]

    def checked(stage, asset, cases):
        check(stage, asset, cases)
        round_contacts(stage, lanes)
        for i, lane in enumerate(lanes):
            robot = stage.GetPrimAtPath(f"/World/envs/env_{i:05d}/Robot")
            for j in range(1, 4):
                joint = UsdPhysics.Joint.Get(
                    stage, robot.GetPath().AppendPath(f"Physics/wheel_link_{j}")
                )
                (body,) = joint.GetBody1Rel().GetTargets()
                if not i:
                    paths.append(body)
                PhysxSchema.PhysxContactReportAPI.Apply(
                    stage.GetPrimAtPath(body)
                ).CreateThresholdAttr(0.0)
            if lane["yaw"]:
                UsdGeom.Xformable(robot).AddRotateZOp().Set(lane["yaw"])
            if "iterations" in lane:
                (art,) = [
                    p
                    for p in Usd.PrimRange(robot)
                    if p.HasAPI(UsdPhysics.ArticulationRootAPI)
                ]
                PhysxSchema.PhysxArticulationAPI.Apply(
                    art
                ).CreateSolverVelocityIterationCountAttr().Set(lane["iterations"])
            if "lift" in lane:
                attr = robot.GetAttribute("xformOp:translate")
                xyz = attr.Get()
                xyz[2] += lane["lift"]
                attr.Set(xyz)

    log = []
    commands = []
    details = []
    base = field.Rollers

    class Sensors(base):
        def __init__(self, tensor, view, specs, ids, param):
            super().__init__(tensor, view, specs, ids, param)
            self.drive = base(
                tensor, view, [(p, [0, 0, -0.027], 0.034) for p in paths], ids, param
            )
            order = [int(p.split("/env_")[1].split("/")[0]) for p in view.prim_paths]
            self.speed = (
                np.array([lanes[i]["rpm"] for i in order])[:, None] * field.WHEEL_SIGNS
            )
            self.detail = []
            if detail:
                for path in paths:
                    self.detail.append(
                        tensor.create_rigid_contact_view(
                            str(path).replace("env_00000", "env_*"),
                            ["/World/envs/env_*/Floor"],
                            16 * view.count,
                        )
                    )
            print(
                "dofs",
                view.shared_metatype.dof_names,
                view.get_dof_stiffnesses()[0],
                view.get_dof_dampings()[0],
                flush=True,
            )
            nonlocal sensors
            sensors = self

        def apply(self):
            normal, slip = super().apply()
            forces = np.stack(
                [
                    s.get_net_contact_forces(dt=field.DT).cpu().numpy()[order]
                    for s, order in self.drive.sensors + self.sensors
                ],
                1,
            )
            log.append(
                (
                    forces,
                    self.forces[:, self.links],
                    self.view.get_root_velocities().cpu().numpy().copy(),
                    self.view.get_dof_velocities().cpu().numpy().copy(),
                )
            )
            if detail:
                q = self.view.get_link_transforms().cpu().numpy()[:, self.drive.links]
                axes = (
                    Rotation.from_quat(q[:, :, 3:].reshape(-1, 4))
                    .as_matrix()[:, :, 2]
                    .reshape(*q.shape[:2], 3)
                )
                centers = q[:, :, :3] - 0.027 * axes
                details.append(
                    (
                        centers,
                        axes,
                        *[
                            x.cpu().numpy().copy()
                            for sensor in self.detail
                            # Both getters share index buffers. Copy before reuse.
                            for read in (
                                sensor.get_contact_data,
                                sensor.get_friction_data,
                            )
                            for x in read(field.DT)
                        ],
                    )
                )
            return normal, slip

    sensors = None

    class Control(field.SteeringControl):
        def joint_currents(self, targets, feedback):
            # Zero effort on idle lanes. Matched bidirectional speed probe only.
            speed = sensors.speed
            raw = np.where(
                speed == 0, 0, np.clip(100 * (speed - feedback[:, :, 2]), -1500, 1500)
            )
            commands.append(raw)
            return np.stack([raw, -raw], axis=-1)

    with (
        patch.object(field, "check_model", checked),
        patch.object(field, "Rollers", Sensors),
        patch.object(field, "SteeringControl", Control),
        patch.object(field, "PRE", 0),
    ):
        trace, info, _ = field.run(job, root)
    np.savez(
        root / "probe.npz",
        trace=trace,
        info=json.dumps(info),
        raw=commands,
        **dict(zip(["forces", "roller", "velocity", "dof"], map(np.stack, zip(*log)))),
    )
    if detail:
        np.savez_compressed(
            root / "contacts.npz",
            *map(np.stack, zip(*details)),
            paths=[list(s.sensor_paths) for s in sensors.detail],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="twin_lab batch.json")
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "mode", choices=["idle", "rotate", "single", "detail", "chassis"]
    )
    args = parser.parse_args()
    job = setup(args.source, args.root, args.mode)
    from isaaclab.app import AppLauncher

    app = AppLauncher(headless=True, device="cuda:0").app
    try:
        probe(args.root, job, args.mode in ("detail", "single", "rotate"))
    except Exception:  # noqa: BLE001 - Kit can discard failures on close.
        traceback.print_exc()
        os._exit(1)
    app.close()
