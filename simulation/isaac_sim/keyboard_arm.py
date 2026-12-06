"""Jog the grounded robot's arm using the existing CAD limits and clearance model."""

import json
import math
from pathlib import Path

import numpy as np

from arm_collision import ArmChassisClearance
from upper_actuator import Actuators
from upper_motion import JOINT_NAMES, UpperBody, apply_joint_limits, load_limit_profile

HERE = Path(__file__).resolve().parent
JOINTS = (*JOINT_NAMES, "gripper_link")
CLEARANCE_M = .005
# The loaded Z position drive settles about 9 mm below its target in PhysX.
Z_TRACKING_MARGIN_M = .015


class KeyboardArm:
    def __init__(self, urdf, usd):
        profile = load_limit_profile(HERE / "upper_limits_2026-11-28.json", urdf, usd)
        self.body = UpperBody(urdf, {"limit_profile": profile})
        motor = Actuators(json.loads((HERE / "upper_actuators.json").read_text()), .20)
        self.limits = np.vstack((self.body.limits, self.body.gripper_limits))
        self.speed = np.minimum(motor.speed_limit, [.90, .10, .12])
        self.max_effort = motor.torque * motor.efficiency / motor.travel
        self.home = np.array([math.radians(-180), .0, .10, .0])
        if not self.body.check_limits(self.home) or self.body.gap(self.home)[0] <= CLEARANCE_M:
            raise ValueError("The keyboard arm home pose is outside the guarded CAD workspace")
        self.target = self.home.copy()
        self.blocked = False

    def configure(self, robot):
        from pxr import Usd, UsdPhysics

        self.chassis_clearance = ArmChassisClearance(robot, self.body)
        if self.chassis_clearance.segment_blocked(self.home, self.home, CLEARANCE_M):
            raise ValueError("The keyboard arm home pose overlaps the chassis mesh")
        joints = {p.GetName(): p for p in Usd.PrimRange(robot) if p.IsA(UsdPhysics.Joint)}
        apply_joint_limits(joints, self.body)
        for index, name in enumerate(JOINTS):
            prim = joints[name]
            kind = "angular" if index == 0 else "linear"
            drive = UsdPhysics.DriveAPI.Apply(prim, kind)
            stiffness = (2., 4200., 1800., 2000.)[index]
            damping = (.20, 190., 85., 100.)[index]
            drive.CreateStiffnessAttr(stiffness)
            drive.CreateDampingAttr(damping)
            if index < 3:
                drive.CreateMaxForceAttr(float(self.max_effort[index]))
            target = math.degrees(self.home[index]) if index == 0 else self.home[index]
            drive.CreateTargetPositionAttr(float(target))

    def bind(self, plant):
        self.view = view = plant.articulation
        self.ids = plant.indices
        self.dofs = [view.shared_metatype.dof_names.index(name) for name in JOINTS]
        limits = view.get_dof_max_velocities().copy()
        limits[0, self.dofs] = [*self.speed, .15]
        view.set_dof_max_velocities(limits, self.ids)
        positions = view.get_dof_positions().copy()
        velocities = view.get_dof_velocities().copy()
        positions[0, self.dofs] = self.home
        velocities[0, self.dofs] = 0.
        view.set_dof_positions(positions, self.ids)
        view.set_dof_velocities(velocities, self.ids)
        self.position_targets = view.get_dof_position_targets().copy()
        self.reset()

    def reset(self):
        self.target[:] = self.home
        self.blocked = False
        self.apply_target()

    def apply_target(self):
        self.position_targets[0, self.dofs] = self.target
        self.view.set_dof_position_targets(self.position_targets, self.ids)

    def position(self):
        return self.view.get_dof_positions()[0, self.dofs].astype(float)

    def jog(self, command, toggle_gripper, dt):
        if not (any(command) or toggle_gripper):
            self.blocked = False
            return
        proposed = self.target.copy()
        proposed[:3] += dt * self.speed * command
        if toggle_gripper:
            low, high = self.body.gripper_limits
            proposed[3] = low if self.target[3] > (low + high) / 2 else high
        proposed = np.clip(proposed, self.limits[:, 0], self.limits[:, 1])
        actual = self.position()
        bounded = np.clip(actual, self.limits[:, 0], self.limits[:, 1])
        loaded_target = proposed.copy()
        loaded_target[1] = max(self.limits[1, 0], loaded_target[1] - Z_TRACKING_MARGIN_M)
        self.blocked = bool(
            not np.isfinite(actual).all()
            or np.any(np.abs(bounded - actual) > [.005, .001, .001, .001])
            or self.body.segment(bounded, proposed, CLEARANCE_M) is not None
            or self.chassis_clearance.segment_blocked(bounded, proposed, CLEARANCE_M)
            or self.chassis_clearance.segment_blocked(bounded, loaded_target, CLEARANCE_M)
        )
        if not self.blocked:
            self.target[:] = proposed
            self.apply_target()
