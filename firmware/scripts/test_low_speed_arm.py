"""Offline r10/r2/r3 rig. Synthetic motor lag, encoders and LaserScan ranges."""

import io
import json
import math
import struct
import tempfile
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from test_rotation_arm import DRIVE, ODOMETRY, Inspection, Rig, element, link

from tools import low_speed as base
from tools import low_speed_can as can
from tools import rotation_trial
from tools.low_speed_ground import BEAMS, RoundTrip, Shadow


class BaseRig(Rig):
    def __init__(self, ground, fault):
        super().__init__()
        self.ob_mode = "low_speed"
        self.build_id = 0x33BB37FB
        self.trial_observer = self.started = None
        self.ground, self.fault = ground, fault
        self.rx = deque()
        self.x = 0.0
        self.last_scan = 0
        self.trial = RoundTrip(Shadow(io.StringIO())) if ground else can.Reversal(self, io.StringIO())
        self.deliver = self.central.deliver
        self.central.deliver = self.capture
        self.stationary = self.sensor.motion
        self.sensor.motion = self.motion
        for d in self.drives:
            d.angle = 0.0
            d.goal = 0.0

    def get_clock(self):
        return SimpleNamespace(now=lambda: SimpleNamespace(nanoseconds=self.monotonic_ns()))

    def motion(self, omega):
        self.stationary(0.0)
        if not self.ground:
            return
        self.x += sum(d.rpm for d in self.drives) / 3 * math.tau * DRIVE["wheel_radius_m"] / 60000
        for i, name in enumerate(("j5", "j6"), 1):
            n = self.x * ODOMETRY["counts_per_rev"] / (math.pi * ODOMETRY["wheel_diameter_m"])
            self.sensor.word(0x40000024 + 0x400 * i, round(n) * ODOMETRY[name]["count_sign"] & 65535)
        if self.ms - self.last_scan >= 50:
            self.last_scan = self.ms
            # Rectangle, known +X direction. Origin 1.45 m ahead of centre.
            with np.errstate(divide="ignore"):
                x = 1.45 + self.x + 0.275
                ranges = np.minimum(
                    (3.4895 - np.sign(np.cos(BEAMS)) * x) / abs(np.cos(BEAMS)),
                    1.752 / abs(np.sin(BEAMS)),
                )
            self.trial.shadow.add(self.monotonic(), ranges, self.monotonic())

    def capture(self, drive, ident, data):
        if drive and ident in can.IDS:
            self.record(ident, data)
        self.deliver(drive, ident, data)

    def record(self, ident, data):
        if self.trial_observer and not self.ground:
            self.rx.append(struct.pack("=IBB2x64s", ident, len(data), 1, data))

    def recv(self, size):
        if not self.rx:
            raise BlockingIOError
        return self.rx.popleft()

    def route(self, ident, data):
        if ident in can.IDS:
            assert self.central.coil
            self.record(ident, data)
        for d in self.drives:
            if ident in (0x10, 0x21, 0x230 + d.unit, 0x410 + d.unit, 0x430 + d.unit):
                d.rx.append(element(ident, data, True))
            if ident == 0x230 + d.unit:
                t = can.TARGET.unpack(data)
                d.angle, d.goal = t[4] * 0.001, t[7] * 0.001
                assert abs(d.goal) * math.tau * DRIVE["wheel_radius_m"] / 60 < (
                    0.251 if self.ground else 0.201
                )
                if d.goal and self.started is None:
                    self.started = self.ms

    def spin_once(self, timeout_sec=0):
        for d in self.drives:
            d.rpm += (0.05 if self.ground else 0.008) * (d.goal - d.rpm)
        super().spin_once()

    def publish(self, packet):
        if self.fault == "link" and self.started and 100 <= self.ms - self.started < 450:
            return
        super().publish(packet)
        if self.trial_observer and packet.type != link.HELLO:
            stamp, *v = link.LAYOUT[packet.type].unpack(packet.payload)
            self.trial_observer(packet.type, stamp, v)

    def snapshot(self):
        snap = super().snapshot()
        snap["odom"].update(
            zip(
                ("x_m", "y_m", "yaw_rad", "vx_mps", "vy_mps", "omega_rad_s"),
                self.state[1:7],
            )
        )
        return snap


def exercise(ground, fault=None):
    r = BaseRig(ground, fault)
    r.advance(900)
    inspection = Inspection()
    for _ in range(4):
        inspection.sample(r.snapshot())
        r.advance(100)
    start = r.ms

    def pad(*args, **kwargs):
        t = r.ms - start
        held = t >= 450
        if r.started and r.ms - r.started >= 120:
            if fault == "release":
                return {"r1": False}
            if fault == "circle":
                return {"r1": True, "cancel": True}
            if fault == "interrupt":
                raise KeyboardInterrupt
        v = 0 if ground or t < 600 or t >= 2200 else (1 if t < 1400 else -1)
        return {"options": 190 <= t < 240, "r1": held, "forward": v}

    mode = "base-ground" if ground else "base-lift"
    args = SimpleNamespace(mode=mode, base_authorized=True)
    with (
        tempfile.TemporaryDirectory() as directory,
        patch.object(base, "time", r),
        patch.object(can, "time", r),
        patch.object(rotation_trial, "time", r),
        patch.object(base, "buttons", pad),
    ):
        out = Path(directory)
        try:
            rc = base.run(args, r, r, r, io.StringIO(), out, object(), inspection, r.trial)
        except (RuntimeError, KeyboardInterrupt) as exc:
            if not fault:
                raise
            print(mode, fault, repr(exc))
        else:
            assert not fault and rc == 0
        report = json.loads((out / "result.json").read_text())
        if not fault:
            print(mode, "peak m/s", report["max_speed"], "frames", report.get("cycles", report.get("scans")))
        if fault:
            expected = {
                "release": "R1",
                "circle": "停止入力",
                "link": "期限超過",
                "interrupt": "KeyboardInterrupt",
            }
            assert expected[fault] in report["error"]
        assert report["off"] and report["verdict"] == ("FAIL" if fault else "PASS")
        assert r.armed and r.started and r.epoch == 1 and not r.central.coil
        r.advance(250)
        assert not r.central.coil and r.epoch == 1


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    for floor in (False, True):
        for case in (None, "release", "circle", "link", "interrupt"):
            exercise(floor, case)
