"""Five virtual boards. Synthetic motor feedback, rigid stall and F405 IMU."""
import math
import sys
from pathlib import Path
import tempfile

from test_development_arm import Manual, Session, Rig, link
from tools.dev_polarity import Calibration


class Floor(Manual):
    def __init__(self, flipped, path):
        Rig.__init__(self, local=True)
        self.central.rx.clear()
        self.events = []
        self.cal = Calibration(True, path=path, emit=self.events.append, boot_id="test")
        self.session = Session(.2, self.cal)
        self.armed = True
        self.first_motion = None
        self.drop = self.maintenance = False
        self.flipped = flipped
        self.vector = [0.] * 3
        self.spin = 0.
        self.rotating = True
        for d, angle in zip(self.drives, (-60., 60., 0.)):
            d.angle = angle
        motion = self.sensor.motion
        # Avoid infinite body acceleration at command transitions.
        self.sensor.motion = lambda _: motion(self.sensor.omega + (self.spin-self.sensor.omega)/55.)

    def route(self, ident, data):
        super().route(ident, data)
        if ident != 0x21:
            return
        for i, d in enumerate(self.drives):
            relative = d.angle + (-120, 120, 180)[i] - (60, 300, 180)[i]
            self.vector[i] = (d.rpm * math.sin(math.radians(relative))
                              * (-1 if self.flipped & (1 << i) else 1))
        if self.rotating and max(self.vector) - min(self.vector) > 2:
            for d in self.drives:
                d.rpm = 0.
            self.spin = 0.
        else:
            self.spin = sum(self.vector) / 3 * math.tau / 60 * .0325 / .25

    def arm(self):
        self.sample_pad(165)
        self.sample_pad(options=True)
        self.sample_pad(25)
        assert self.cal.phase == "WAIT", (self.events, self.state, self.session.peers)

    def calibrate(self):
        self.arm()
        for _ in range(700):
            self.sample_pad(r1=True)
            if self.cal.phase in ("ABORT", "MANUAL"):
                break
        assert self.cal.phase == "MANUAL", (self.events, self.state, self.session.imu_odom_raw)
        assert self.cal.mask == self.flipped
        assert abs(math.degrees(self.sensor.yaw)) <= 3
        self.rotating = False
        self.sample_pad(40, r1=True, x=1)
        for i, d in enumerate(self.drives):
            angle = math.radians(d.angle + (-120, 120, 180)[i])
            speed = d.rpm * math.tau / 60 * .0325 * (-1 if self.flipped & (1 << i) else 1)
            assert abs(speed * math.cos(angle) - .2) < .002 and abs(speed * math.sin(angle)) < .002, (i, d.angle, d.rpm, self.state)
        # A fresh, well-formed request is still rejected in motion.
        ack = self.session.polarity_ack
        self.send(link.POLARITY_SET, link.LAYOUT[link.POLARITY_SET].pack(
            self.boot, self.epoch, self.state[0], self.flipped ^ 1))
        self.sample_pad(3, r1=True, x=1)
        assert self.session.polarity_ack == ack
        self.sample_pad(65)
        assert not self.central.coil
        # Same central and drive boots: new arm epoch, no probe motion.
        self.sample_pad(options=True)
        self.sample_pad(25)
        assert self.cal.phase == "MANUAL" and self.cal.mask == self.flipped
        assert self.session.polarity_ack[1] == self.epoch
        assert all(d.rpm == 0 for d in self.drives)
        assert any(e["event"] == "polarity_cache_loaded" for e in self.events)
        self.sample_pad(circle=True)
        self.sample_pad(65)
        assert not self.central.coil
        print("corrected, verified, forward and stopped:", self.flipped, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        for mask in (map(int, sys.argv[1:]) if sys.argv[1:] else range(8)):
            Floor(mask, Path(tmp)/str(mask)).calibrate()
