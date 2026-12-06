"""Directional floor friction for the passive omni encoder wheels in the flat-floor bench."""
import math

import numpy as np
from scipy.spatial.transform import Rotation


JOINTS = ("oddom_wheel_link_2", "oddom_wheel_link_3", "oddom_wheel_limk_1")


def prepare_contacts(stage, robot):
    from pxr import Gf, PhysxSchema, UsdGeom, UsdPhysics, UsdShade

    material = UsdShade.Material.Define(stage, "/World/OdomRollerContact")
    contact = UsdPhysics.MaterialAPI.Apply(material.GetPrim())
    contact.CreateStaticFrictionAttr(0.)
    contact.CreateDynamicFrictionAttr(0.)
    PhysxSchema.PhysxMaterialAPI.Apply(material.GetPrim()).CreateFrictionCombineModeAttr("min")
    specs = []
    for name in JOINTS:
        joint = UsdPhysics.Joint.Get(stage, robot.GetPath().AppendPath("Physics/" + name))
        body_path, = joint.GetBody1Rel().GetTargets()
        body = stage.GetPrimAtPath(body_path)
        # PhysX clips the rigid body's spin independently of its revolute DOF.
        # Match the existing simulated encoder speed ceiling (USD degrees/s).
        PhysxSchema.PhysxRigidBodyAPI.Apply(body).CreateMaxAngularVelocityAttr(7500. * 6.)
        mesh = UsdGeom.Mesh.Get(stage, body_path.AppendChild("tread_collision"))
        low, high = np.array(mesh.GetExtentAttr().Get())
        center = (low + high) / 2
        radius = (high[0] - low[0]) / 2
        mesh.GetPrim().SetActive(False)
        sphere = UsdGeom.Sphere.Define(stage, body_path.AppendChild("odom_roller_envelope"))
        sphere.CreateRadiusAttr(float(radius))
        sphere.AddTranslateOp().Set(Gf.Vec3d(*map(float, center)))
        sphere.CreateVisibilityAttr(UsdGeom.Tokens.invisible)
        UsdPhysics.CollisionAPI.Apply(sphere.GetPrim())
        UsdShade.MaterialBindingAPI.Apply(sphere.GetPrim()).Bind(material, materialPurpose="physics")
        PhysxSchema.PhysxContactReportAPI.Apply(body).CreateThresholdAttr(0.)
        specs.append((body_path, center, radius))
    return specs


class RollerContact:
    def __init__(self, tensor, art, specs, floor, mu):
        self.art = art
        self.mu = mu
        self.links = [art.shared_metatype.link_names.index(path.name) for path, _, _ in specs]
        self.centers = np.array([center for _, center, _ in specs])
        self.radii = np.array([radius for _, _, radius in specs])
        self.contacts = [tensor.create_rigid_contact_view(str(path), [str(floor.GetPath())])
                         for path, _, _ in specs]
        self.com = art.get_coms()[0, self.links, :3].copy()
        self.indices = np.array([0], dtype=np.int32)
        self.forces = np.zeros((1, art.max_links, 3), dtype=np.float32)
        self.points = np.zeros_like(self.forces)
        # I/r² is the effective translating mass for spinning a free wheel.
        inertia = art.get_inertias()[0, self.links].reshape(-1, 3, 3)
        # The tensor is already expressed in the wheel prim frame (axle = local Z).
        self.effective_mass = inertia[:, 2, 2] / self.radii**2
        limits = art.get_dof_max_velocities().copy()
        limits[0, [art.shared_metatype.dof_names.index(n) for n in JOINTS]] = 7500 * math.tau / 60
        art.set_dof_max_velocities(limits, self.indices)

    def apply(self, dt):
        art = self.art
        pose = art.get_link_transforms()[0, self.links]
        rot = Rotation.from_quat(pose[:, 3:])
        center = pose[:, :3] + rot.apply(self.centers)
        point = center.copy()
        point[:, 2] -= self.radii
        arm = point - (pose[:, :3] + rot.apply(self.com))
        axle = rot.as_matrix()[:, :, 2]
        direction = np.column_stack((axle[:, 1], -axle[:, 0], np.zeros(3)))
        direction /= np.maximum(np.linalg.norm(direction, axis=1, keepdims=True), 1e-12)
        velocity = art.get_link_velocities()[0, self.links]
        slip = np.sum((velocity[:, :3] + np.cross(velocity[:, 3:], arm)) * direction, axis=1)
        load = np.maximum([v.get_contact_force_matrix(dt)[0, 0, 2] for v in self.contacts], 0.)
        traction = np.clip(-self.effective_mass * slip / dt, -self.mu * load, self.mu * load)
        self.forces[0, self.links] = direction * traction[:, None]
        self.points[0, self.links] = point
        art.apply_forces_and_torques_at_position(self.forces, None, self.points, self.indices, True)


class BatchRollerContact:
    """Same flat-floor traction law for all Lab lanes in articulation-view order."""
    def __init__(self, tensor, view, specs, env_paths, source, floor, mu, device):
        import torch
        self.view = view
        self.device = device
        self.mu = mu
        self.links = [view.shared_metatype.link_names.index(p.name) for p, _, _ in specs]
        self.centers = np.asarray([c for _, c, _ in specs])
        self.radii = np.asarray([r for _, _, r in specs])
        self.contacts = []
        for path, _, _ in specs:
            suffix = str(path)[len(source):]
            contacts = tensor.create_rigid_contact_view("/World/envs/env_*"+suffix, [str(floor.GetPath())])
            names = list(contacts.sensor_paths)
            self.contacts.append((contacts, [names.index(env+suffix) for env in env_paths]))
        self.com = view.get_coms().cpu().numpy()[:, self.links, :3].copy()
        inertia = view.get_inertias().cpu().numpy()[:, self.links].reshape(view.count, 3, 3, 3)
        self.effective_mass = inertia[:, :, 2, 2] / self.radii**2
        self.indices = torch.arange(view.count, dtype=torch.int32, device=device)
        self.forces = np.zeros((view.count, view.max_links, 3), dtype=np.float32)
        self.points = np.zeros_like(self.forces)

    def apply(self, dt):
        import torch
        pose = self.view.get_link_transforms().cpu().numpy()[:, self.links]
        rot = Rotation.from_quat(pose[:, :, 3:].reshape(-1, 4)).as_matrix().reshape(-1,3,3,3)
        point = pose[:, :, :3] + np.einsum("nwij,wj->nwi", rot, self.centers)
        point[:, :, 2] -= self.radii
        arm = point - pose[:, :, :3] - np.einsum("nwij,nwj->nwi", rot, self.com)
        axle = rot[:, :, :, 2]
        direction = np.stack((axle[:,:,1], -axle[:,:,0], np.zeros_like(axle[:,:,0])), axis=-1)
        direction /= np.maximum(np.linalg.norm(direction, axis=-1, keepdims=True), 1e-12)
        velocity = self.view.get_link_velocities().cpu().numpy()[:, self.links]
        slip = np.sum((velocity[:,:,:3] + np.cross(velocity[:,:,3:], arm))*direction, axis=-1)
        loads = np.stack([v.get_contact_force_matrix(dt).cpu().numpy()[order,0,2]
                          for v,order in self.contacts], axis=-1)
        bound = self.mu*np.maximum(loads, 0.)
        traction = np.clip(-self.effective_mass*slip/dt, -bound, bound)
        self.forces[:,self.links] = direction * traction[:,:,None]
        self.points[:,self.links] = point
        self.view.apply_forces_and_torques_at_position(
            torch.as_tensor(self.forces, device=self.device), None,
            torch.as_tensor(self.points, device=self.device), self.indices, True)
