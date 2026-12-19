"""Actual development pad codec + local ARM images, no device or ROS."""
import math
import struct

from test_rotation_arm import CAN, GPIOC, Rig, element, link
from tools.dev_drive import Session, CONSTANTS_HASH


class Manual(Rig):
    def __init__(self):
        super().__init__(local=True)
        self.central.rx.clear()
        # PSR.BO on FDCAN3 (optional sensor bus) must not affect the three
        # drives on FDCAN2, even with no other node acknowledging CAN1.
        self.central.word(CAN + 0x800 + 0x44, 1 << 7)
        self.session = Session(.3)
        self.drop = False
        self.first_motion = None
        self.armed = True
        self.maintenance = False
        for d in self.drives:
            d.angle = 0
        deliver = self.central.deliver

        def chassis(drive, ident, data):
            if drive:
                if 0x401 <= ident <= 0x403:
                    # Different firmware tags on compatible drives.
                    data = data[:8] + struct.pack("<I", ident) + data[12:]
                deliver(drive, ident, data)

        self.central.deliver = chassis  # disconnected odometry, upper and LiDAR

    def publish(self, packet):
        if packet.type == link.CAN_MAINT_RX:
            _, key, req, ident, unit, n = link.MAINT_EVENT.unpack_from(packet.payload)
            self.maintenance |= (key, req, ident, unit, n) == (1, 1, 0, 1, 0)
            return
        super().publish(packet)
        self.session.receive(self.ms, link.encode(packet.type, packet.seq, packet.payload))

    def route(self, ident, data):
        for d in self.drives:
            if self.drop and ident == 0x230+d.unit and d.unit == 1:
                continue
            if ident in (0x10, 0x21, 0x230+d.unit, 0x410+d.unit, 0x430+d.unit):
                d.rx.append(element(ident, data, True))
            if ident == 0x230+d.unit:
                steer, _, _, wheel, slope = struct.unpack_from("<5i", data, 24)
                assert max(abs(wheel), abs(wheel + slope*.005)) <= 88150, (wheel, slope)
                d.angle, d.rpm = steer*.001, wheel*.001
                if wheel and self.first_motion is None:
                    self.first_motion = self.ms

    def sample_pad(self, n=1, options=False, r1=False, x=0., circle=False, missing=False, *, y=0., turn=0.):
        for _ in range(n):
            reading = None if missing else (options, r1, circle, (x, y, turn))
            self.central.rx.extend(self.session.poll(self.ms, reading))
            self.advance(20)

    def start_once(self):
        self.sample_pad()
        self.sample_pad(options=True)
        for _ in range(20):
            self.sample_pad()
            if self.state[7] == 2:
                break
        assert self.state[7] == 2, (self.ms, self.state)
        self.sample_pad(r1=True)
        self.sample_pad(4, r1=True, x=1)
        assert self.state[7] == 3 and self.central.coil, self.state


def main():
    r = Manual()
    r.sample_pad(150)
    assert not r.central.coil and not r.cmd_count and r.session.peer_mask == 7
    r.start_once()
    print("Motion at", r.first_motion, "ms, Options x1", flush=True)
    assert 3000 < r.first_motion < 15000
    # Independent physical layout and measured 12/18 wheel-vector offsets.
    # Check the serialized drive commands, including any 180 degree flip.
    for x,y,turn in [(1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1),(1,0,0)]:
        if y:
            r.sample_pad(40, r1=True, y=y)
            assert all(d.rpm == 0 for d in r.drives)
            for d,front in zip(r.drives,(-60,60,0)):
                assert abs(math.remainder(d.angle-front-90*y,180)) < .01
        r.sample_pad(50, r1=True, x=x or abs(y), y=y, turn=turn)
        assert r.state[7] == 3
        for d,az,offset in zip(r.drives,(60,300,180),(-120,120,180)):
            angle=math.radians(d.angle+offset)
            speed=d.rpm*math.tau*.0325/60
            vx=.3*(x-turn*math.sin(math.radians(az)))
            vy=.3*(y+turn*math.cos(math.radians(az)))
            error=math.hypot(speed*math.cos(angle)-vx,speed*math.sin(angle)-vy)
            assert error<.002, (d.unit,x,y,turn,d.angle,d.rpm,error)
    print("Installed CAN order: +/-X, +/-Y, +/-yaw OK", flush=True)
    # Pause only the central main loop. Drive clocks, sensor IRQs and
    # the 1 kHz local braking paths continue through the disturbance.
    poll = r.central.poll
    r.central.poll = lambda: None
    r.sample_pad(2, r1=True, x=1)
    r.central.poll = poll
    r.sample_pad(4, r1=True, x=1)
    assert r.state[7] == 3 and r.central.coil, ("40 ms central pause", r.state)
    print("40 ms central pause recovered", flush=True)
    for reason in ("R1", "Circle", "operator", "commit", "estop", "drive bus off"):
        epoch = r.epoch
        if reason == "estop":
            r.central.word(GPIOC + 16, 7)
            r.advance(5)
            assert not r.central.coil
            r.central.word(GPIOC + 16, 4)
        elif reason == "drive bus off":
            r.central.word(CAN + 0x400 + 0x44, 1 << 7)
            r.advance(5)
            assert not r.central.coil
            r.central.word(CAN + 0x400 + 0x44, 0)
        elif reason == "commit":
            r.drop = True
            r.sample_pad(4, r1=True, x=1)
            r.drop = False
        elif reason == "operator":
            r.sample_pad(9, missing=True)
        else:
            r.sample_pad(r1=reason != "R1", circle=reason == "Circle")
        r.sample_pad(70, r1=True, x=1)
        assert not r.central.coil and r.epoch == epoch, (reason, r.state)
        r.sample_pad(4)
        r.start_once()
        assert r.epoch == epoch + 1
        print(reason, "latched, single-press restart OK", flush=True)
    r.sample_pad(20)
    assert not r.central.coil
    # C620 TEC can remain high after the receivers lose power. The old
    # firmware invalidated PREPARE every tick, so power could never return.
    for d in r.drives:
        d.word(CAN + 0x440, 128)
        d.word(CAN + 0x444, 1 << 5)
        d.currents.clear()
    r.sample_pad(5)
    assert not r.central.coil and not any(d.currents for d in r.drives)
    r.sample_pad(options=True)
    r.sample_pad(10)
    assert r.central.coil and r.state[7] == 1, r.state
    for d in r.drives:
        assert d.currents and all(pair == (0, 0) for pair in d.currents)
        d.word(CAN + 0x440, 0)
        d.word(CAN + 0x444, 0)
    r.sample_pad(4)
    assert r.state[7] == 2
    r.sample_pad(r1=True)
    r.sample_pad(5, r1=True, x=1)
    assert r.state[7] == 3
    r.sample_pad(60)
    assert not r.central.coil
    print("C620 passive at power-off: zero-only recovery and restart OK", flush=True)
    r.central.word(CAN + 0x800 + 0x44, 0)
    r.send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
    r.advance(20)
    r.send(link.CAN_MAINT, link.MAINT_REQ.pack(r.boot, 1, 1, 0, 1, link.MAINT_OPEN, bytes(32)))
    r.advance(20)
    assert r.maintenance and not r.central.coil


if __name__ == "__main__":
    main()
