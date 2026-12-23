"""One isolated, time-bounded batch of the 1 ms Isaac Lab chassis bench."""

import argparse
import ctypes
import json
import math
import os
import sys
import traceback
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from curve_validation import check_model
from drive import (
    DEFAULT_ASSET,
    DRIVE_RATIO,
    DT,
    GEAR_EFFICIENCY,
    RPM_PER_RAD_S,
    STEER_RATIO,
    TORQUE_PER_RAW,
)
from field_alignment import FRONT, LIBRARIES, PACKAGE, WHEEL_SIGNS, digest
from ground_physx_replay import ChassisOnly
from lab_batch import build_scene
from lab_translation_odometry import TranslationOdometry, gyro_stride
from odom_roller_contact import JOINTS, prepare_contacts
from steer_tune import SteeringControl

# Values fixed per lane for the entire batch. Scales multiply CAD/bench parameters.
BASE = {
    "friction": 0.45,
    "torque_scale": 1.0,
    "wheel_armature": 0.001,
    "steer_armature": 0.003,
    "drag_nm": 0.0,
    "lag_ms": 0,
    "delay_ms": 0,
    "roller_mu": 0.45,
    "lateral_mu": 0.0,
    "bearing_nm": 0.0,
    "spring_scale": 1.0,
    "suspension_damping": 5.0,
    "radius_m": 0.034,
    "toe1": 0.0,
    "toe2": 0.0,
    "toe3": 0.0,
}
PRE = 1500
COLUMNS = [
    "t_s",
    "x_mm",
    "y_mm",
    "yaw_deg",
    "f405_x_mm",
    "f405_y_mm",
    "f405_yaw_deg",
    "j4",
    "j5",
    "j6",
    "steer1",
    "steer2",
    "steer3",
    "rpm1",
    "rpm2",
    "rpm3",
    "load4",
    "load5",
    "load6",
    "slip4",
    "slip5",
    "slip6",
    "gyro_deg_s",
    "cmd_rpm1",
    "cmd_rpm2",
    "cmd_rpm3",
]


class SteeringEncoder:
    """Per-lane AMT22 readings, with the signed count delta of drive_v3_main.c."""
    def __init__(self):
        self.previous = None

    def sample(self, degrees):
        if not np.isfinite(degrees).all():
            raise ValueError("nonfinite steering sample")
        counts = np.rint(degrees * 4096 / 360).astype(np.int64)
        if self.previous is None:
            # The bench starts with an already calibrated, signed steering pose.
            self.angle = counts.copy()
            self.wraps = np.zeros_like(counts)
        else:
            delta = counts - self.previous
            self.wraps += np.abs(delta) > 2048
            self.angle += (delta + 2048) % 4096 - 2048
        self.previous = counts
        return self.angle * (360 / 4096)


def verify_libraries():
    for name, expected in LIBRARIES.items():
        if digest(PACKAGE / name) != expected:
            raise ValueError("unverified library: " + name)
    library = ctypes.CDLL(str(PACKAGE / "drive.so"))
    library.dsd_sim_drive_profile.restype = ctypes.c_char_p
    if library.dsd_sim_drive_profile() != b"cbc11e52":
        raise ValueError("unexpected drive profile")


def contact_force(slip, lateral, mass, normal, mu, cross_mu):
    """Directional rolling impulse and dissipative free-roller resistance."""
    limit = np.maximum(0.0, normal)
    rolling = np.clip(-mass * slip / DT, -mu * limit, mu * limit)
    cross = -cross_mu * limit * np.tanh(lateral / 0.025)
    return rolling, cross


class Rollers:
    """Directional flat-floor traction, with one floor per isolated environment."""

    def __init__(self, tensor, view, specs, ids, param):
        self.view, self.ids = view, ids
        self.mu = param("roller_mu")
        self.cross_mu = param("lateral_mu")
        self.links = [view.shared_metatype.link_names.index(p.name) for p, _, _ in specs]
        self.centers = np.array([c for _, c, _ in specs])
        self.radii = np.array([r for _, _, r in specs])
        self.sensors = []
        for path, _, _ in specs:
            suffix = str(path).split("/env_00000/", 1)[1]
            sensor = tensor.create_rigid_contact_view("/World/envs/env_*/" + suffix, [])
            names = list(sensor.sensor_paths)
            order = [names.index(root.split("/Robot/", 1)[0] + "/" + suffix) for root in view.prim_paths]
            self.sensors.append((sensor, order))
        self.com = view.get_coms().cpu().numpy()[:, self.links, :3].copy()
        inertia = view.get_inertias().cpu().numpy()[:, self.links].reshape(view.count, 3, 3, 3)
        self.mass = inertia[:, :, 2, 2] / self.radii**2
        self.forces = np.zeros((view.count, view.max_links, 3), dtype=np.float32)
        self.points = np.zeros_like(self.forces)

    def apply(self):
        import torch
        from scipy.spatial.transform import Rotation

        # Only the floor and six treads are collidable. Sensors report the prior tick.
        a = self.view
        q = a.get_link_transforms().cpu().numpy()[:, self.links]
        rot = Rotation.from_quat(q[:, :, 3:].reshape(-1, 4)).as_matrix().reshape(a.count, 3, 3, 3)
        arm = np.einsum("nwij,nwj->nwi", rot, self.centers - self.com)
        arm[:, :, 2] -= self.radii
        axle = rot[:, :, :, 2]
        roll = np.stack((axle[:, :, 1], -axle[:, :, 0], np.zeros_like(axle[:, :, 0])), axis=-1)
        roll /= np.maximum(np.linalg.norm(roll, axis=2, keepdims=True), 1e-10)
        across = np.stack((-roll[:, :, 1], roll[:, :, 0], np.zeros_like(roll[:, :, 0])), axis=-1)
        vel = a.get_link_velocities().cpu().numpy()[:, self.links]
        point_vel = vel[:, :, :3] + np.cross(vel[:, :, 3:], arm)
        slip = np.sum(point_vel * roll, axis=2)
        cross = np.sum(point_vel * across, axis=2)
        normal = np.stack(
            [s.get_net_contact_forces(dt=DT).cpu().numpy()[order, 2] for s, order in self.sensors], axis=1
        )
        f, g = contact_force(slip, cross, self.mass, normal, self.mu, self.cross_mu)
        self.forces[:, self.links] = roll * f[:, :, None] + across * g[:, :, None]
        self.points[:, self.links] = q[:, :, :3] + np.einsum("nwij,wj->nwi", rot, self.centers)
        self.points[:, self.links, 2] -= self.radii
        a.apply_forces_and_torques_at_position(
            torch.as_tensor(self.forces, device=self.ids.device),
            None,
            torch.as_tensor(self.points, device=self.ids.device),
            self.ids,
            True,
        )
        return normal, slip


def yaw(pose):
    x, y, z, w = pose[:, 3:].T
    return np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def relative_trace(a):
    """Origin at first command. CAD -Y faces front, +X faces left, +Z yaw is CCW."""
    a = a.copy()
    first = a[0]
    for i, heading in [(1, first[3] - 90.0), (4, first[6])]:
        angle = math.radians(heading)
        c, s = math.cos(angle), math.sin(angle)
        a[:, i : i + 2] = (a[:, i : i + 2] - first[i : i + 2]) @ np.array([[c, -s], [s, c]])
        a[:, i + 2] = np.degrees(np.unwrap(np.radians(a[:, i + 2] - first[i + 2])))
    a[:, 7:10] -= first[7:10].copy()
    return a


def apply_load_case(robot, load):
    """Rigid chassis uncertainty. Scale inertia at the COM, then shift it in body XY."""
    from pxr import Gf, UsdGeom, UsdPhysics

    scale, dx, dy = load["mass_scale"], load["dx_mm"], load["dy_mm"]
    if not (0.90 <= scale <= 1.10 and math.hypot(dx, dy) <= 20):
        raise ValueError("outside the chassis sensitivity study")
    base = robot.GetStage().GetPrimAtPath(robot.GetPath().AppendPath("Geometry/base_link"))
    chassis = base.GetChild("tn__139_")
    body = UsdPhysics.MassAPI(chassis)
    if not body or not math.isclose(body.GetMassAttr().Get(), 9.984311, abs_tol=1e-5):
        raise ValueError("unexpected chassis mass")
    local, _ = UsdGeom.XformCache().ComputeRelativeTransform(chassis, base)
    # CAD -Y is forward and +X is left. A COM displacement is a vector, not a point.
    shift = local.GetInverse().TransformDir(Gf.Vec3d(dy / 1000, -dx / 1000, 0))
    body.GetMassAttr().Set(body.GetMassAttr().Get() * scale)
    body.GetDiagonalInertiaAttr().Set(body.GetDiagonalInertiaAttr().Get() * scale)
    body.GetCenterOfMassAttr().Set(body.GetCenterOfMassAttr().Get() + Gf.Vec3f(shift))


def configure_stowed(robot, q, body):
    """Use the CAD link frames as fixed joints. Retain all four inertial bodies and no payload."""
    from pxr import Gf, UsdGeom, UsdPhysics
    from scipy.spatial.transform import Rotation
    from upper_motion import JOINT_NAMES, LINKS, link_paths

    if not body.check_limits(q) or body.gap(q)[0] < 0.005:
        raise ValueError("invalid CAD stow pose")
    stage = robot.GetStage()
    links = link_paths(robot.GetPath())
    mass = 0.0
    for i, (name, local) in enumerate(zip((*JOINT_NAMES, "gripper_link"), body.local(q)[1:], strict=True)):
        old = UsdPhysics.Joint.Get(stage, robot.GetPath().AppendPath("Physics/" + name))
        parent, child = links[LINKS[i]], links[LINKS[i + 1]]
        if old.GetBody0Rel().GetTargets() != [parent] or old.GetBody1Rel().GetTargets() != [child]:
            raise ValueError("unexpected upper CAD hierarchy")
        old.GetPrim().SetActive(False)
        prim = stage.GetPrimAtPath(child)
        mass += UsdPhysics.MassAPI(prim).GetMassAttr().Get()
        ops = {op.GetOpType(): op for op in UsdGeom.Xformable(prim).GetOrderedXformOps()}
        x, y, z, w = map(float, Rotation.from_matrix(local[:3, :3]).as_quat())
        rot = Gf.Quatf(w, x, y, z)
        offset = local[:3, 3].tolist()
        ops[UsdGeom.XformOp.TypeTranslate].Set(Gf.Vec3d(*offset))
        ops[UsdGeom.XformOp.TypeOrient].Set(rot)
        joint = UsdPhysics.FixedJoint.Define(stage, robot.GetPath().AppendPath("Physics/stowed_" + name))
        joint.CreateBody0Rel().SetTargets([parent])
        joint.CreateBody1Rel().SetTargets([child])
        joint.CreateLocalPos0Attr().Set(Gf.Vec3f(*offset))
        joint.CreateLocalRot0Attr().Set(rot)
        joint.CreateLocalPos1Attr().Set(Gf.Vec3f(0))
        joint.CreateLocalRot1Attr().Set(Gf.Quatf(1))
    if not math.isclose(mass, 6.402373, abs_tol=1e-5):
        raise ValueError("unexpected upper mass")


def check_stowed(art, poses, body):
    """Independently check the live link transforms against the URDF relative to chassis link 139."""
    from scipy.spatial.transform import Rotation
    from upper_motion import LINKS, USD_LINKS

    link_ids = [art.shared_metatype.link_names.index(n) for n in USD_LINKS]
    state = art.get_link_transforms().cpu().numpy()[:, link_ids]
    worst_position = worst_angle = 0.0
    for live, q in zip(state, poses, strict=True):
        mats = np.tile(np.eye(4), (len(LINKS), 1, 1))
        mats[:, :3, 3] = live[:, :3]
        mats[:, :3, :3] = Rotation.from_quat(live[:, 3:]).as_matrix()
        world = body.world(q)
        for link, observed in zip(LINKS[1:], mats[1:], strict=True):
            rel = np.linalg.inv(mats[0]) @ observed
            delta = np.linalg.inv(world[link]) @ world[LINKS[0]] @ rel
            worst_position = max(worst_position, 1000 * np.linalg.norm(delta[:3, 3]))
            worst_angle = max(worst_angle, math.degrees(Rotation.from_matrix(delta[:3, :3]).magnitude()))
    if worst_position > 0.1 or worst_angle > 0.02:
        raise ValueError(f"upper pose not fixed, mm/deg: {worst_position}, {worst_angle}")
    return [float(worst_position), float(worst_angle)]


def gyro_diagnostics(samples):
    """Body yaw, in rad/s. Full windows (t, t+20 ms] never feed the controller."""
    windows = (samples.shape[1] - 1) // 20
    means = samples[:, 1 : 1 + 20 * windows].reshape(len(samples), windows, 20).mean(axis=2)
    return {
        "gyro_z_rad_s": samples,
        "gyro_z_mean_rad_s": means,
        "gyro_mean_capture_us": np.arange(windows, dtype=np.int64) * 20000 + 10500,
    }


def run(job, root):
    import omni.physics.tensors
    import torch
    from isaaclab.sim import SimulationCfg, SimulationContext
    from isaaclab_physx.physics.physx_manager_cfg import PhysxCfg
    from pxr import PhysxSchema, UsdPhysics, UsdUtils

    device = "cuda:0"
    lanes = job["lanes"]
    gyro_hz = job.get("gyro_hz", 50)
    stride = gyro_stride(gyro_hz)
    count = len(lanes)
    rig = job["rig"]
    if rig not in ("stock", "chassis", "rollers", "loaded_rollers", "stowed_rollers") or not 1 <= count <= 48:
        raise ValueError("unknown rig or lane count")
    omniwheel = rig in ("rollers", "loaded_rollers", "stowed_rollers")
    stowed = rig == "stowed_rollers"
    if stowed:
        from drive import DEFAULT_URDF, HERE
        from upper_motion import UpperBody

        profile = json.loads((HERE / "upper_limits_2026-11-28.json").read_text())
        body = UpperBody(DEFAULT_URDF, {"limit_profile": profile})
        poses = np.array([l["fixed_upper_deg_mm"] for l in lanes], dtype=float)
        if poses.shape != (count, 4) or not np.isfinite(poses).all():
            raise ValueError("missing fixed upper body pose")
        poses *= np.array([math.pi / 180, 0.001, 0.001, 0.001])
    elif any("fixed_upper_deg_mm" in l for l in lanes):
        raise ValueError("fixed upper pose needs the stowed rig")
    sim = SimulationContext(
        SimulationCfg(
            device=device,
            dt=DT,
            physics_prim_path="/World/PhysicsScene",
            physics=PhysxCfg(),
            create_stage_in_memory=True,
        )
    )
    cases = [
        {"environment": i, "friction": l["params"]["friction"], "distance_m": 6.0} for i, l in enumerate(lanes)
    ]
    roots, _, geometry, zeros, signs, names = build_scene(sim.stage, DEFAULT_ASSET, cases)
    check_model(sim.stage, DEFAULT_ASSET, cases)
    # Changes are in the in-memory stage, never in the source USD.
    for i, lane in enumerate(lanes):
        p = lane["params"]
        robot = sim.stage.GetPrimAtPath(f"/World/envs/env_{i:05d}/Robot")
        if rig in ("chassis", "rollers"):
            ChassisOnly().configure(robot)
        elif stowed:
            configure_stowed(robot, poses[i], body)
        if "chassis_load" in lane:
            apply_load_case(robot, lane["chassis_load"])
        if omniwheel:
            data = prepare_contacts(sim.stage, robot)
            if i == 0:
                specs = data
        for j in (1, 2, 3):
            for label, key in (("steering", "steer_armature"), ("wheel", "wheel_armature")):
                joint = sim.stage.GetPrimAtPath(f"{robot.GetPath()}/Physics/{label}_link_{j}")
                PhysxSchema.PhysxJointAPI.Apply(joint).CreateArmatureAttr().Set(p[key])
            (wheel_body,) = UsdPhysics.Joint(joint).GetBody1Rel().GetTargets()
            tread = sim.stage.GetPrimAtPath(wheel_body.AppendChild("tread_collision"))
            tread.GetAttribute("radius").Set(p["radius_m"])
            joint = sim.stage.GetPrimAtPath(f"{robot.GetPath()}/Physics/oddom_slide_link_{j}")
            slide = UsdPhysics.DriveAPI.Get(joint, "linear")
            slide.GetStiffnessAttr().Set(500.0 * p["spring_scale"])
            slide.GetDampingAttr().Set(p["suspension_damping"])
    sim.reset()
    sim.step(render=False)
    tensor = omni.physics.tensors.create_simulation_view(
        "torch", stage_id=UsdUtils.StageCache.Get().GetId(sim.stage).ToLongInt()
    )
    art = tensor.create_articulation_view(roots[0].replace("/env_00000/", "/env_*/"))
    order = [roots.index(v) for v in art.prim_paths]
    if sorted(order) != list(range(count)):
        raise ValueError("invalid articulation mapping")
    lanes = [lanes[i] for i in order]

    def param(k):
        return np.array([a["params"][k] for a in lanes])[:, None]

    dofs = art.shared_metatype.dof_names
    if stowed:
        if any(n in dofs for n in ("link", "z_link", "r_link", "gripper_link")):
            raise ValueError("upper body joints remain movable")
    elif ("z_link" in dofs) != (rig in ("stock", "loaded_rollers")):
        raise ValueError("unexpected chassis configuration")
    geom = np.array(geometry)
    mapping = [int(np.argmax(geom[:, 0])), int(np.argmin(geom[:, 0])), int(np.argmax(geom[:, 1]))]
    if mapping != [1, 0, 2]:
        raise ValueError("CAD module mapping changed")
    steer, wheel = ([dofs.index(names[j][k]) for j in mapping] for k in (0, 1))
    passive = [dofs.index(name) for name in JOINTS]
    signs = np.array(signs)[mapping]
    zeros = np.array(zeros)[mapping]
    ids = torch.arange(count, dtype=torch.int32, device=device)
    # All lanes use the measured parallel posture at the beginning of the pre-roll.
    trajectories = []
    for lane in lanes:
        with np.load(root / (lane["name"] + ".npz"), allow_pickle=False) as a:
            trajectories.append((a["cmd"], a["initial"]))
    initial = np.stack([x[1] for x in trajectories])
    front = np.where(WHEEL_SIGNS > 0, -90.0, 90.0)
    toe = np.hstack([param("toe" + str(j)) for j in range(1, 4)])
    start = (front + toe + initial[:, :, 0] - FRONT - zeros + 180) % 360 - 180
    offset = initial[:, :, 0] - start - zeros
    pose = art.get_dof_positions().clone()
    pose[:, steer] = torch.as_tensor(np.deg2rad(start) * signs, dtype=pose.dtype, device=device)
    art.set_dof_positions(pose, ids)
    for _ in range(750):
        sim.step(render=False)
    pos = art.get_dof_positions().clone()
    pos[:, steer] = pose[:, steer]
    vel = torch.zeros_like(pos)
    vel[:, wheel] = torch.as_tensor(initial[:, :, 1] / RPM_PER_RAD_S, dtype=pos.dtype, device=device)
    art.set_dof_positions(pos, ids)
    art.set_dof_velocities(vel, ids)
    art.set_root_velocities(torch.zeros_like(art.get_root_velocities()), ids)
    rollers = Rollers(tensor, art, specs, ids, param) if omniwheel else None
    frames = round(job["duration_s"] * 1000)
    target = np.empty((frames + PRE + 1, count, 3, 4), dtype=np.float32)
    for i, (cmd, _) in enumerate(trajectories):
        delay = lanes[i]["params"]["delay_ms"]
        target[:, i] = cmd[np.clip(np.arange(len(target)) - delay, 0, len(cmd) - 1)]
        target[len(cmd) + delay :, i, :, 1:] = 0
    output = np.empty((frames // 10 + 1, count, len(COLUMNS)))
    torque = TORQUE_PER_RAW * GEAR_EFFICIENCY * param("torque_scale")
    lag = 1.0 / (1 + param("lag_ms"))
    drag = param("drag_nm")
    bearing = param("bearing_nm")
    currents = np.zeros((2, count, 3))
    feedback = np.zeros((count, 3, 3), dtype=np.float32)
    load = slip = np.zeros((count, 3))
    efforts = np.zeros(tuple(pos.shape), dtype=np.float32)
    info = {"geometry": geom[mapping].tolist(), "mass_kg": float(art.get_masses()[0].sum()), "order": order,
            "gyro_hz": gyro_hz}
    gyro_samples = np.empty((count, frames + 1), dtype=np.float32) if gyro_hz == 1000 else None
    if any("chassis_load" in lane for lane in lanes):
        info["lane_mass_kg"] = art.get_masses().sum(1).cpu().numpy()[np.argsort(order)].tolist()
    if stowed:
        info["fixed_upper_max_mm_deg"] = check_stowed(art, poses[order], body)
    failed = np.zeros(count, dtype=bool)
    print("Ready", rig, count, info, flush=True)
    with ExitStack() as stack:
        control = SteeringControl(PACKAGE / "drive.so", geom[mapping], count, stack)
        odom = TranslationOdometry(PACKAGE / "f405.so", art, list(range(count)), stack, gyro_hz=gyro_hz)
        limits = art.get_dof_max_velocities().clone()
        limits[:, steer], limits[:, wheel] = control.velocity_limits
        limits[:, passive] = 7500.0 / RPM_PER_RAD_S
        art.set_dof_max_velocities(limits, ids.to(limits.device))
        closed = None
        if job.get("closed"):
            from field_follow import FeedbackRun

            closed = FeedbackRun(stack, lanes, root, frames)
        v3_mask = np.array([lane.get("arch") == "v3" for lane in lanes])[:, None]
        encoder = SteeringEncoder() if v3_mask.any() else None
        for tick in range(len(target)):
            q = art.get_dof_positions().cpu().numpy()
            vel = art.get_dof_velocities().cpu().numpy()
            if tick % stride == 0:
                gyro = art.get_root_velocities().cpu().numpy()[:, 5].copy()
            odom.update(q, gyro)
            if gyro_samples is not None and tick >= PRE:
                gyro_samples[:, tick - PRE] = odom.yaw_rate
            steer_deg = np.rad2deg(q[:, steer]) * signs + zeros + offset
            v = vel[:, wheel] * RPM_PER_RAD_S
            # Sample before the central CAN hold and the drive's live 1 ms read.
            if encoder is not None:
                feedback[:, :, 0] = encoder.sample(steer_deg)
            if encoder is None or not v3_mask.all():
                legacy = np.rint(steer_deg * 4096 / 360) * (360 / 4096)
                np.copyto(feedback[:, :, 0], legacy, where=~v3_mask, casting="unsafe")
            sv = vel[:, steer] * signs * RPM_PER_RAD_S / STEER_RATIO
            a, b = np.rint(19 * (sv + v / DRIVE_RATIO)), np.rint(19 * (sv - v / DRIVE_RATIO))
            feedback[:, :, 1] = (a + b) * STEER_RATIO / 38
            feedback[:, :, 2] = (a - b) * DRIVE_RATIO / 38
            if rollers:
                load, slip = rollers.apply()
            if closed and tick >= PRE:
                closed.step(tick - PRE, target[tick], odom, feedback)
            if tick >= PRE and tick % 10 == 0:
                pose = art.get_root_transforms().cpu().numpy().astype(float)
                failed |= (
                    ~np.isfinite(pose).all(axis=1)
                    | (pose[:, 2] < 0)
                    | (pose[:, 2] > 0.3)
                    | (pose[:, 3] ** 2 + pose[:, 4] ** 2 > 0.1)
                )
                output[(tick - PRE) // 10] = np.column_stack(
                    (
                        np.full(count, (tick - PRE) * DT),
                        pose[:, :2] * 1000,
                        np.degrees(yaw(pose)),
                        odom.pose[:, :2],
                        np.degrees(odom.pose[:, 2]),
                        odom.counts,
                        feedback[:, :, 0],
                        feedback[:, :, 2],
                        load,
                        slip,
                        np.degrees(gyro),
                        target[tick, :, :, 3],
                    )
                )
            raw = control.joint_currents(target[tick], feedback).transpose(2, 0, 1)
            currents += lag * (raw - currents)
            m1, m2 = currents
            efforts[:, steer] = (m1 + m2) * signs * torque / STEER_RATIO
            efforts[:, wheel] = (m1 - m2) * torque / DRIVE_RATIO - drag * np.tanh(vel[:, wheel] / 0.8)
            efforts[:, passive] = -bearing * np.tanh(vel[:, passive] / 0.5)
            art.set_dof_actuation_forces(torch.as_tensor(efforts, device=device), ids)
            sim.step(render=False)
            if closed and closed.all_finished(tick - PRE):
                output = output[: (tick - PRE) // 10 + 1]
                break
        if encoder is not None:
            info["steer_wraps"] = np.where(v3_mask, encoder.wraps, 0)[np.argsort(order)].tolist()
        failed |= odom.fault
        if stowed:
            info["fixed_upper_final_mm_deg"] = check_stowed(art, poses[order], body)
        if closed:
            info["closed"] = [dict(closed.status[i], phase=closed.hosts[i].ref) for i in np.argsort(order)]
    info["failed"] = failed[np.argsort(order)].tolist()
    indices = np.argsort(order)
    extra = {}
    if gyro_samples is not None:
        extra = gyro_diagnostics(gyro_samples[indices, : tick - PRE + 1])
    return np.stack([relative_trace(output[:, i]) for i in indices]), info, extra


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    args = parser.parse_args()
    job = json.loads(args.batch.read_text())
    verify_libraries()
    from isaaclab.app import AppLauncher

    app = AppLauncher(headless=True, device="cuda:0").app
    try:
        result, info, extra = run(job, args.batch.parent / "inputs")
        if not np.isfinite(result).all() or not all(np.isfinite(a).all() for a in extra.values()):
            raise ValueError("non-finite PhysX output")
        with args.batch.with_suffix(".partial").open("wb") as out:
            np.savez_compressed(out, trace=result, meta=json.dumps(info), **extra)
        args.batch.with_suffix(".partial").replace(args.batch.with_suffix(".npz"))
        print("completed", result.shape, info["failed"], flush=True)
    except Exception:  # noqa: BLE001 - Kit may discard the traceback during shutdown.
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    app.close()


if __name__ == "__main__":
    main()
