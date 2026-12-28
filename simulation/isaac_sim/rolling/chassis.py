"""Optional wheel-driven continuation. Initialise once at the stationary camp handoff.

The six wheel motors are driven by the host simulation firmware. They receive
velocity commands and joint feedback, never assigned wheel speeds or base poses
during the continuation. Pose feedback is ideal PhysX feedback, not a localization
accuracy claim. The upper articulation follows the identified actuator references.
"""

import math

import numpy as np
from drive import (
    DEFAULT_URDF,
    LOWERED_LIDAR_ASSET,
    FirmwareControl,
    SwervePlant,
    prepare_robot,
)
from fast_four_ball import BASE_Z, opposite
from four_ball_physx import DT as STEP
from odom_roller_contact import RollerContact, prepare_contacts
from scipy.spatial.transform import Rotation

from tools.localization.core import rotate

from .approach import scan_path


class Wheels:
    def __init__(self, work, blue, start, *, box=False):
        self.box = box
        self.cup = None
        self.shift = 0.0
        self.library = work / "host/libdsd_sim_control.so"
        self.blue = blue
        self.start = start
        self.peak_current = 0
        self.peak_pose = 0.0
        self.peak_yaw = 0.0
        self.peak_tilt = 0.0
        self.peak_fk = 0.0
        self.slip = 0.0
        self.controller = None

    def mount(self, stage):
        from keyboard_arm import KeyboardArm
        from pxr import Gf, PhysxSchema, UsdGeom, UsdPhysics, UsdShade

        self.floor = stage.GetPrimAtPath("/World/GroundContact")
        if not self.floor:
            raise ValueError("wheel test uses the diagnostic plane")
        root = UsdGeom.Xform.Define(stage, "/World/Drive")
        root.GetPrim().GetReferences().AddReference(str(LOWERED_LIDAR_ASSET))
        body, self.geometry, self.zeros, self.signs, self.names, z, treads = prepare_robot(
            stage, root.GetPrim(), round_treads=True, solver_iterations=(16, 4)
        )
        self.body = str(body.GetPath())
        self.rollers = prepare_contacts(stage, root)
        self.upper = KeyboardArm(DEFAULT_URDF, LOWERED_LIDAR_ASSET)
        self.upper.home[:3] = self.start[3:]
        self.upper.speed[:] = [3.0, 0.35, 0.35]
        self.upper.configure(root.GetPrim())
        if not self.box:
            from .cup import install

            self.cup = install(stage, root)
            self.shift = self.cup["hulls_mm"] * 0.001
            print("Catcher geometry", self.cup, flush=True)
        # Keep the dynamic chassis away from the match until the kinematic
        # opening has ended. The same plane extends beyond the timber.
        root.AddTranslateOp().Set(Gf.Vec3d(9.5, 3.0, z))
        surface = UsdShade.Material.Define(stage, "/World/Tread")
        mat = UsdPhysics.MaterialAPI.Apply(surface.GetPrim())
        mat.CreateStaticFrictionAttr(0.45)
        mat.CreateDynamicFrictionAttr(0.45)
        PhysxSchema.PhysxMaterialAPI.Apply(surface.GetPrim()).CreateFrictionCombineModeAttr("average")
        for tread in treads:
            UsdShade.MaterialBindingAPI.Apply(tread).Bind(surface, materialPurpose="physics")

    def begin(self, tensor, *, wide=False):
        from upper_motion import LINKS

        self.art = art = tensor.create_articulation_view(self.body)
        self.controller = FirmwareControl(self.library, self.geometry)
        self.plant = plant = SwervePlant(art, self.controller, self.zeros, self.signs, self.names)
        self.contact = RollerContact(tensor, art, self.rollers, self.floor, 0.45)
        self.link = art.shared_metatype.link_names.index(LINKS[-2])
        self.upper.bind(plant)
        self.yaw = self.start[2]
        # The opening ends with a one-second rest. Initialise the wheel
        # directions at the first tangent, no forward motion or acceleration.
        v = scan_path(self.start, wide=wide)(0.010, 1)
        xy = rotate(v[:2], -self.yaw)
        pos = art.get_dof_positions().copy()
        for (steer, _), zero, sign, (x, y, _) in zip(plant.dofs, self.zeros, self.signs, self.geometry):
            angle = math.atan2(xy[1] + x * v[2], xy[0] - y * v[2])
            target = -math.pi / 2 + math.remainder(angle + math.pi / 2, math.pi)
            pos[0, steer] = sign * math.remainder(target - math.radians(zero), 2 * math.pi)
        art.set_dof_positions(pos, plant.indices)
        art.set_dof_velocities(np.zeros_like(pos), plant.indices)
        base = art.get_root_transforms().copy()
        base[0, :2] = opposite(self.start[:2]) if self.blue else self.start[:2]
        base[0, 2] = BASE_Z
        base[0, 3:] = Rotation.from_euler("z", self.yaw + math.pi * self.blue).as_quat()
        art.set_root_transforms(base, plant.indices)
        art.set_root_velocities(np.zeros((1, 6), np.float32), plant.indices)

    def state(self):
        root = self.art.get_root_transforms()[0]
        roll, pitch, h = Rotation.from_quat(root[3:]).as_euler("xyz")
        self.peak_tilt = max(self.peak_tilt, math.hypot(roll, pitch))
        self.yaw += math.remainder(h - math.pi * self.blue - self.yaw, math.tau)
        point = opposite(root[:2]) if self.blue else root[:2]
        v = self.art.get_root_velocities()[0]
        return np.array([*point, self.yaw]), np.array(
            [(-1 if self.blue else 1) * v[0], (-1 if self.blue else 1) * v[1], v[5]], dtype=float
        )

    def tip(self):
        from camp_deposit_bench import CATCHER_BALL

        link = self.art.get_link_transforms()[0, self.link]
        tip = Rotation.from_quat(link[3:]).apply(CATCHER_BALL + [self.shift, 0.0, 0.0]) + link[:3]
        return np.asarray(opposite(tip)) if self.blue else tip

    def wheels(self):
        """Measured CAD steering angles and wheel joint rotations, in USD module order."""
        q = self.art.get_dof_positions()[0]
        return [
            [math.radians(zero) + float(q[steer]) * sign, float(q[wheel])]
            for (steer, wheel), sign, zero in zip(self.plant.dofs, self.signs, self.zeros)
        ]

    def step(self, t, route, goal):
        p, v = self.state()
        error = route(t) - p
        self.peak_pose = max(self.peak_pose, float(np.linalg.norm(error[:2])))
        self.peak_yaw = max(self.peak_yaw, abs(float(error[2])))
        # Feedforward the known command trajectory only. A later LiDAR cue
        # does not exist yet on the approach to the scan boundary.
        ref = route(min(t + 0.040, route.x[-1]) if hasattr(route, "x") else t + 0.040, 1)
        command = ref + 5.0 * error
        command[:2] = rotate(command[:2], -p[2])
        # Gravity offset of the position drive, measured on the same bench.
        self.upper.target[:3] = np.clip(goal + [0.0, 0.0088, 0.0], *self.upper.limits[:3].T)
        self.upper.apply_target()
        joints = self.plant.read_joints()
        heading = np.degrees([p[2], v[2]])
        commands = [
            list(self.controller.currents(command, joints, heading)) for _ in range(round(STEP / 0.001))
        ]
        self.peak_current = max(self.peak_current, self.plant.apply_currents(np.mean(commands, axis=0)))
        self.contact.apply(STEP)

    def close(self):
        if self.controller:
            self.controller.close()

    def summary(self):
        return {
            "cup": self.cup,
            "slip_2ms_mm_s": self.slip * 1000,
            "peak_xy_mm": self.peak_pose * 1000,
            "peak_heading_deg": math.degrees(self.peak_yaw),
            "peak_tilt_deg": math.degrees(self.peak_tilt),
            "peak_fk_mm": self.peak_fk * 1000,
            "peak_current_raw": float(self.peak_current),
        }
