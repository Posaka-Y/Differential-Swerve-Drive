"""Offline 12/17 Z/R comparison using the original axis_servo.c and SysID stepper."""

import json
from pathlib import Path

import numpy as np
from upper_sysid import TraceSegment, stage3_steps

from tools.constants.urdf_upper_alignment import J503, J505

from .arm import DT, Arm

MODEL = json.loads(Path(__file__).with_name("axes_20261217.json").read_text())
VELOCITY_MODE = 2  # axis_servo.h, simulated only


def stream(core, axis, start_m, r_m, slow):
    """Switch-relative plant coordinates. R extension is negative in the URDF."""
    if core.sha != MODEL["core_sha256_12"]:
        raise ValueError("revalidate the 12/17 fit for this axis_servo.c revision")
    cfg = MODEL[axis]
    zero = np.zeros(1)
    cmd = np.array([340.0 if axis == "z" else 0.0])
    pos = np.array([start_m * 1000.0])
    params = cfg["params"].copy()
    if slow:
        params["vmax_mm_s"] = 35.0
    init = TraceSegment(
        name="rolling",
        axis=axis,
        kind="pickup",
        payload="empty",
        posture_z_mm=0.0,
        posture_r_mm=r_m * 1000.0,
        stroke_mm=cfg["stroke_mm"],
        t=zero,
        pos_mm=pos,
        vel_mm_s=zero,
        aux_vel_si=zero,
        cmd_out=cmd,
        meas_effort_si=cmd * 0.001,
        target=pos,
        v_ref_mm_s=zero,
        integral=zero,
        ref_pos_mm=pos,
        v_bus_v=zero,
        mode=zero,
        lim=zero,
        params=params,
    )
    sim = stage3_steps(core, init, cfg["plant"], cfg["actuator"])
    next(sim)
    return sim


class ServoArm(Arm):
    """Velocity references from vision at 100 Hz. Z at 250 Hz, R at 1 kHz."""

    def __init__(self, *args, core, **kwargs):
        super().__init__(*args, **kwargs)
        self.slow = self.rmax == 0.035
        self.seat_shift = 0.0
        r = J505 - self.q[2]
        self.z = stream(core, "z", self.q[1] - J503, r, self.slow)
        self.r = stream(core, "r", r, r, self.slow)
        self.vz = 0.0

    def descent_time(self, height):
        # Forecast includes braking and settling near contact.
        return height / self.down + (0.45 if self.slow else 0.42)

    def advance(self, ref):
        omega, vr = self.rates(ref, gain=10.0)
        # Damp the transient as R catches up. Constant target velocity
        # must remain feedforward, not be damped toward zero.
        feed = self.rates(ref, gain=0.0)[1]
        vr = np.clip(vr + 1.25 * (feed - self.velocity[1]), -self.rmax, self.rmax)
        return self.drive_axes(omega, vr, ref.gap)

    def drive_axes(self, omega, vr, gap):
        """One interval with the same Z/R dynamics for staging and tracking."""
        q = self.q.copy()
        omega = self.velocity[0] + np.clip(omega - self.velocity[0], -8.0 * DT, 8.0 * DT)
        q[0] += (omega + self.velocity[0]) * DT / 2
        # Aim just above contact. The study's 0.5 mm band is not a measured
        # pickup window. No real current or velocity request is emitted.
        goal = self.robot.z_floor + self.seat_shift + max(gap, 0.00038 if self.slow else 0.00018)
        vz = 17.0 * (goal - q[1]) - 0.60 * self.vz
        z, speed, *_ = self.z.send((DT, VELOCITY_MODE, vz * 1000.0, None))
        r, radial, *_ = self.r.send((DT, VELOCITY_MODE, -vr * 1000.0, None))
        q[1], q[2] = J503 + z * 0.001, J505 - r * 0.001
        self.vz = speed * 0.001
        return q, np.array([omega, -radial * 0.001])
