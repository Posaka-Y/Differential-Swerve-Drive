"""Apply the lifted wheel-axis fit to one running PhysX bench."""

import math
import numpy as np

from drive import DRIVE_RATIO, GEAR_EFFICIENCY, RPM_PER_RAD_S, TORQUE_PER_RAW


class FloatWheelLoad:
    def __init__(self, plant, parameters):
        self.plant = plant
        self.parameters = parameters
        self.current = np.zeros(3)
        # Bench identification gives raw drive-mode command per mode rpm/s.
        # Convert to wheel-axis inertia. Armature adds to the CAD wheel inertia.
        self.torque_per_raw = 2 * TORQUE_PER_RAW * GEAR_EFFICIENCY / DRIVE_RATIO
        armature = plant.articulation.get_dof_armatures().copy()
        for u, (_, wheel) in enumerate(plant.dofs):
            target = (
                parameters[u]["inertia"]
                * self.torque_per_raw
                * RPM_PER_RAD_S
                / DRIVE_RATIO
            )
            armature[0, wheel] = target
        plant.articulation.set_dof_armatures(armature, plant.indices)

    def step(self, targets, feedback):
        currents = list(self.plant.firmware.module_currents(targets, feedback))
        for u, p in enumerate(self.parameters):
            left, right = currents[2 * u : 2 * u + 2]
            steer = 0.5 * (left + right)
            drive = 0.5 * (left - right)
            self.current[u] += (drive - self.current[u]) / p["current_lag_ticks"]
            mode = feedback[3 * u + 2] / DRIVE_RATIO
            direction = mode if abs(mode) > 0.12 else self.current[u]
            friction = (
                p["positive_friction"] if direction >= 0 else p["negative_friction"]
            )
            drag = math.copysign(friction, direction) + p["viscosity"] * mode
            if abs(mode) < 0.12 and abs(self.current[u]) < p["static_friction"]:
                drag = self.current[u] + mode * p["inertia"] / 0.001
            net = self.current[u] - drag
            currents[2 * u : 2 * u + 2] = [steer + net, steer - net]
        self.plant.apply_currents(currents)


class FloatModuleLoad(FloatWheelLoad):
    """Simulate drive/steer interaction and apply both net efforts to PhysX."""

    def __init__(self, plant, drive_parameters, steer_parameters):
        from drive import STEER_RATIO

        super().__init__(plant, drive_parameters)
        self.steer_ratio = STEER_RATIO
        self.steer_parameters = steer_parameters
        self.steer_current = np.zeros(3)
        armature = plant.articulation.get_dof_armatures().copy()
        for unit, (steer, _) in enumerate(plant.dofs):
            armature[0, steer] = (
                steer_parameters[unit]["inertia"]
                * 2
                * TORQUE_PER_RAW
                * GEAR_EFFICIENCY
                * RPM_PER_RAD_S
                / STEER_RATIO**2
            )
        plant.articulation.set_dof_armatures(armature, plant.indices)

    def step(self, targets, feedback):
        currents = list(self.plant.firmware.module_currents(targets, feedback))
        for u, (p, s) in enumerate(zip(self.parameters, self.steer_parameters)):
            left, right = currents[2 * u : 2 * u + 2]
            self.current[u] += (0.5 * (left - right) - self.current[u]) / p[
                "current_lag_ticks"
            ]
            self.steer_current[u] += (0.5 * (left + right) - self.steer_current[u]) / s[
                "current_lag_ticks"
            ]
            ws = feedback[3 * u + 1] / self.steer_ratio
            wd = feedback[3 * u + 2] / DRIVE_RATIO
            steer_effort = (
                self.steer_current[u]
                - s["kinetic_friction"] * math.tanh(ws)
                - s["viscosity"] * ws
            )
            spin = min(1.0, abs(ws) / max(1.0, abs(wd)))
            coupling = (
                s["differential_drag"] * math.tanh(ws) * spin
                + s["cross_inertia"] * steer_effort / s["inertia"]
            )
            load = self.current[u] - coupling - p["viscosity"] * wd
            friction = p["positive_friction"] if wd >= 0 else p["negative_friction"]
            drive_effort = load - friction * (1 - spin) * math.tanh(wd / 0.3)
            if abs(wd) < 0.12 and abs(load) < p["static_friction"] * (1 - spin):
                drive_effort = -wd * p["inertia"] / 0.001
            currents[2 * u : 2 * u + 2] = [
                steer_effort + drive_effort,
                steer_effort - drive_effort,
            ]
        self.plant.apply_currents(currents)
