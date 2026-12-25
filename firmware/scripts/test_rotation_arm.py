"""Five Cortex-M4 apps on virtual CAN buses. Never opens a serial/CAN device.

Run the linked central main loop with its real FIFO IRQs. USB endpoints, boot
journal result, clocks, registers and pins are simulated. The three drive apps
use their resident loaders, offset calibration, AMT22 SPI and C620 CAN paths.
F405 runs through its loader and real Compact sender. Feedback is synthetic,
not a model of torque, stopping distance, bus timing or supplied power.
"""
import io
import math
import struct
import sys
import tempfile
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M4,
)

from test_odom_tx_arm import ALST, CURRENT, OK, Sender
from test_v3_can_arm import Board, CAN, FLASH, RAM, SPI

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools import rotation_trial as trial
from tools.constants.robot_constants import CONSTANTS_HASH, DRIVE, ODOMETRY
from tools.dsd.telemetry import Telemetry
from tools.firmware_v3 import images
from tools.link import dsd_link as link

BUILD = ROOT / "firmware/build/canonical-relay"
R7_CENTRAL_TAGS = (0x9af64f34, 0x7eb7cb37, 0x34fda41c, 0x96a79b99, 0xf8d8338b)
RCC, GPIOC, MSGRAM = 0x40021000, 0x48000800, 0x4000A400
LENGTHS = [*range(9), 12, 16, 20, 24, 32, 48, 64]


def element(ident, data, fd):
    flags = LENGTHS.index(len(data)) << 16 | (0x300000 if fd else 0)
    return struct.pack("<II", ident << 18, flags) + data


class Central:
    def __init__(self, build=BUILD):
        self.u = u = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        for addr, size in [(FLASH, 0x80000), (RAM, 0x18000), (0x40000000, 0x30000),
                           (0x48000000, 0x2000), (0xE000E000, 0x2000)]:
            u.mem_map(addr, size)
        u.mem_write(FLASH, (build / "central_v3_g474.bin").read_bytes())
        self.sym = s = {}
        for line in (build / "central_v3_g474.symbols").read_text().splitlines():
            parts = line.split()
            if len(parts) == 3:
                s[parts[2]] = int(parts[0], 16)
        u.mem_write(s["_sdata"], bytes(u.mem_read(s["_sidata"], s["_edata"] - s["_sdata"])))
        u.reg_write(UC_ARM_REG_SP, self.word(FLASH))
        self.coil = False
        self.word(GPIOC + 16, 4)  # released E-stop loop, no USB fault
        self.rx = bytearray()
        self.usb = []
        self.tx = []
        self.maintenance = []
        self.decoder = link.Decoder()
        for name in ("dsd_usb_early_boot", "dsd_usb_init", "drive_jig_next_boot", "usb_read", "usb_write"):
            u.hook_add(UC_HOOK_CODE, self.endpoint, name, begin=s[name], end=s[name])
        if "usb_trace_write" in s:
            addr = s["usb_trace_write"]
            u.hook_add(UC_HOOK_CODE, self.endpoint, "usb_write", begin=addr, end=addr)
        self.delay_add = False
        self.word(CAN+0x4c4, 3)  # empty drive TX FIFO
        self.adds = []

        def read_bar(cpu, kind, addr, size, value, opaque):
            if not self.delay_add:
                self.word(addr, 0)  # immediate acceptance unless a scan is injected
        u.hook_add(UC_HOOK_MEM_READ, read_bar, begin=CAN+0x4CC, end=CAN+0x4CC)
        u.hook_add(UC_HOOK_MEM_READ, read_bar, begin=CAN+0x8CC, end=CAN+0x8CC)
        u.hook_add(UC_HOOK_MEM_READ, self.clock, begin=RCC, end=RCC + 8)
        for addr in (GPIOC + 24, CAN + 0x4CC, CAN + 0x8CC, CAN + 0x494, CAN + 0x894):
            u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=addr, end=addr)
        # Same 128 MHz startup conditions as test_central_boot_arm.
        u.mem_map(0xe0001000, 4096)
        self.word(RCC, 0x300)
        self.word(RCC + 8, 5)
        self.word(RCC + 0x98, 2)
        self.word(0x40007000, 0x200)
        self.word(0x400068d8, 7)
        self.word(0xE000E018, 15999)

        def startup_clock(cpu, kind, addr, size, value, opaque):
            if addr == 0xE000E018:
                self.word(addr, 15999)
            elif self.word(0xe0001000) & 1 and self.word(0xe0001004) < 1024000:
                self.word(addr, self.word(addr) + (512000 if addr == 0xe0001004 else 1))

        hooks = [u.hook_add(UC_HOOK_MEM_READ, startup_clock, begin=a, end=a)
                 for a in (s["milliseconds"], 0xe0001004, 0xE000E018)]
        self.poll(s["main"])
        for hook in hooks:
            u.hook_del(hook)
        self.origin_ms = self.word(s["milliseconds"])
        assert self.word(s["_ZL9hse_clock"]) & 1 and not self.coil

    def word(self, addr, value=None):
        if value is None:
            return struct.unpack("<I", self.u.mem_read(addr, 4))[0]
        self.u.mem_write(addr, struct.pack("<I", value))

    def endpoint(self, u, addr, size, name):
        ptr, n = u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1)
        result = 0
        if name == "drive_jig_next_boot":
            result = 9
            u.reg_write(UC_ARM_REG_R1, 0)
        elif name == "usb_read":
            data = self.rx[:n]
            del self.rx[:n]
            if data:
                u.mem_write(ptr, bytes(data))
            result = len(data)
        elif name == "usb_write":
            self.usb.extend(self.decoder.feed(bytes(u.mem_read(ptr, n))))
            assert not self.decoder.drops
            result = 1
        u.reg_write(UC_ARM_REG_R0, result)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def clock(self, u, kind, addr, size, value, opaque):
        raw = self.word(addr)
        if addr == RCC:
            self.word(addr, (raw & ~0x02020000) | ((raw & 0x01010000) << 1))
        elif addr == RCC + 8:
            self.word(addr, (raw & ~12) | ((raw & 3) << 2))

    def write(self, u, kind, addr, size, value, opaque):
        if addr == GPIOC + 24:
            self.coil = bool(value & 2)
            self.word(GPIOC + 20, value & 2)
            self.word(GPIOC + 16, (self.word(GPIOC + 16) & ~2) | (value & 2))
            return
        block = (addr - CAN) // 0x400
        if addr & 255 == 0x94:
            self.word(addr - 4, 0)
            return
        first = (self.word(addr - 8) >> 16) & 3
        count = value.bit_count()
        assert value == sum(1 << ((first+i) % 3) for i in range(count))
        self.word(addr + 8, self.word(addr + 8) | value)
        if block == 1:
            self.adds.append(value)
            self.word(addr - 8, 3 | (((first+count) % 3) << 16))
        for i in range(count):
            buf = MSGRAM + block * 0x350 + 158 * 4 + ((first+i) % 3)*72
            ident, header = self.word(buf) >> 18, self.word(buf + 4)
            n = LENGTHS[(header >> 16) & 15]
            data = bytes(u.mem_read(buf + 8, n))
            if block == 1:
                assert (header & 0x300000) == 0x300000
                self.tx.append((ident, data))
            elif ident == 0x380:
                assert not data[7] & 1, "upper actuator enabled"
            elif ident == 0x6B4:
                self.maintenance.append((ident, data))

    def set_time(self, ms):
        self.word(self.sym["milliseconds"], self.origin_ms + ms)
        self.word(0xE000E018, 15999)

    def deliver(self, drive, ident, data):
        block = 1 if drive else 2
        can = CAN + block * 0x400
        self.word(can + 0x90, 1)
        self.word(can + 0x50, 1)
        u = self.u
        u.mem_write(MSGRAM + block * 0x350 + 44 * 4, element(ident, data, drive))
        saved = u.context_save()
        u.reg_write(UC_ARM_REG_LR, FLASH + 5)
        vector = self.word(FLASH + 4 * (16 + (86 if drive else 88)))
        u.emu_start(vector, FLASH + 4, count=8000)
        assert u.reg_read(UC_ARM_REG_PC) == FLASH + 4 and not self.word(can + 0x90)
        u.context_restore(saved)

    def poll(self, entry=None):
        # Each iteration stops at the USB poll boundary, with all IRQs
        # drained on the following iteration just as in main().
        u = self.u
        stop = self.sym["dsd_usb_poll"]
        u.emu_start((entry or u.reg_read(UC_ARM_REG_LR)) | 1, stop, count=500000)
        assert u.reg_read(UC_ARM_REG_PC) == stop, hex(u.reg_read(UC_ARM_REG_PC))


class Drive(Board):
    def __init__(self, unit, angle, archived=None):
        seed = Board(unit)
        if archived is not None:
            seed.app = archived.data
        seed.u.mem_write(seed.base, seed.app.ljust(65536, b"\xff"))
        seed.u.mem_write(seed.meta, seed.record(seed.app))
        super().__init__(unit, seed.flash())
        self.feedback = deque()
        self.angle = angle
        self.rpm = 0
        self.currents = []
        self.start_app()

    def read(self, u, kind, addr, size, value, opaque):
        if addr == CAN + 0x490:
            self.word(addr, int(bool(self.feedback)))
            if self.feedback:
                u.mem_write(MSGRAM + 0x350 + 44 * 4, self.feedback[0])
        elif addr == SPI + 12:
            code = (round(self.angle * 4096 / 360) & 4095) << 2
            for bit in (0, 1):
                code |= (1 ^ ((code & (0x1555 << bit)).bit_count() & 1)) << (14 + bit)
            self.word(addr, (code >> 8) if len(self.spi) == 1 else code & 255)
        else:
            super().read(u, kind, addr, size, value, opaque)

    def write(self, u, kind, addr, size, value, opaque):
        if addr == CAN + 0x494:
            self.feedback.popleft()
        elif addr == CAN + 0x4CC:
            assert self.word(0x4000A9C8) == 0x200 << 18
            self.currents.append(struct.unpack(">hh", u.mem_read(0x4000A9D0, 4)))
        else:
            super().write(u, kind, addr, size, value, opaque)

    def advance_motors(self, respond):
        if respond:
            rpm = round(self.rpm * 19 / DRIVE["drive_ratio"])
            for i, v in enumerate((rpm, -rpm)):
                self.feedback.append(element(0x201 + i, struct.pack(">HhhBB", 0, v, 0, 25, 0), False))
        self.time_ms(1)
        self.run(2)
        assert not self.feedback and not self.reset


class Sensor(Sender):
    """Feed the F405 timer and IMU registers from synthetic chassis motion."""
    def __init__(self):
        self.yaw = self.omega = 0.0
        self.raw = bytes(14)
        self.data_ready = True
        super().__init__(CURRENT.read_bytes(), [])

    def motion(self, omega):
        self.yaw += .001 * omega
        radius = ODOMETRY["imu_link"]["xyz_m"][0]
        accel = radius * (omega - self.omega) * 1000
        self.omega = omega
        self.raw = struct.pack(">7h", 0, round(accel*2048/9.80665), round(-radius*omega**2*2048/9.80665),
                               2048, 0, 0, round(-math.degrees(omega)*32768/2000))
        for i, name in enumerate(("j4", "j5", "j6")):
            wheel = ODOMETRY[name]
            arm = wheel["x_m"] if i == 0 else -wheel["y_m"]
            travel = arm * self.yaw * wheel["count_sign"]
            counts = travel * ODOMETRY["counts_per_rev"] / (math.pi * ODOMETRY["wheel_diameter_m"])
            self.word(0x40000024 + 0x400*i, round(counts) & 65535)

    def read(self, u, kind, addr, size, value, opaque):
        if addr == SPI + 12 and len(self.spi) >= 2 and self.spi[0] & 127 == 0x1D:
            self.word(addr, self.raw[len(self.spi) - 2])
        elif addr == SPI + 12 and self.spi and self.spi[0] & 127 == 0x2D and not self.data_ready:
            self.word(addr, 0)
        else:
            super().read(u, kind, addr, size, value, opaque)

    def write(self, u, kind, addr, size, value, opaque):
        super().write(u, kind, addr, size, value, opaque)
        if addr == CAN + 0x180 and self.tx_status != OK:
            self.tx.pop()  # failed attempts do not reach the receiving board


class Rig:
    """Synchronous virtual time. Only the local operator and sensors are synthetic."""
    def __init__(self, build=BUILD, release=images.CENTRAL_20261221_R11, sensor_delay_ms=0):
        self.central = Central(build)
        self.sensor = Sensor()
        assert 0 <= sensor_delay_ms < 5
        self.origin = self.sensor.ticks // 48 - 1000 * sensor_delay_ms
        archived = None
        if release in (images.CENTRAL_YAW6_R6, images.CENTRAL_YAW6_R6_TX, images.CENTRAL_YAW6_R6_FIFO) or (
                release is None and self.central.sym["__v3_tag"] in (0x6c341bc2, 0x5d8efb4a, 0x7f64ec67)):
            archived = images.read_image(images.DRIVE_R6)
        elif release == images.CENTRAL_YAW6_R7_FIFO_H10J4B:
            archived = images.read_image(images.DRIVE_R7)
        elif release == images.CENTRAL_YAW6:
            archived = images.read_image(images.DRIVE_20261221_R5)
        elif release == images.CENTRAL_20261221_R10:
            archived = images.read_image(images.DRIVE_20261221_R4)
        elif release is not None and release != images.CENTRAL_20261221_R11:
            archived = images.read_image(images.DRIVE_20261221_R3 if release in (
                images.CENTRAL_20261221_R8, images.CENTRAL_20261221_R9) else images.DRIVE_20261221_R2)
        self.drives = [Drive(i + 1, a, archived) for i, a in enumerate((-17.2, -179.9, 165.4))]
        # Check all executable bytes, not just the simulated HELLO tags.
        if release is not None:
            central = images.read_image(release)
            assert bytes(self.central.u.mem_read(FLASH, len(central.data))) == central.data
        drive_release = images.DRIVE_20261221_R5
        if release is None and self.central.sym["__v3_tag"] == 0x6c341bc2:
            drive_release = images.DRIVE_R6
        elif release is None and self.central.sym["__v3_tag"] in R7_CENTRAL_TAGS:
            drive_release = images.DRIVE_R7
        elif release is None and self.central.sym["__v3_tag"] == 0x53ebb5b6:
            drive_release = images.DRIVE_R8
            assert (build / "central_v3_g474.bin").read_bytes() == images.read_image(
                images.CENTRAL_YAW6_R8_FIFO_H10J4B).data
        for board in [self.sensor, *self.drives]:
            image = (images.read_image(images.ODOM_20261221) if board.odom
                     else archived or images.read_image(drive_release))
            assert bytes(board.u.mem_read(board.base, len(image.data))) == image.data
        self.telemetry = Telemetry("serial")
        self.ms = self.seq = self.req = self.sample = 0
        self.valid = self.ob_ready = False
        self.decoder = self.central.decoder
        self.sync = self.store = self
        self.ob_mode = "rotation"
        self.rotation_status = self.coil_at = None
        self.boot = self.epoch = self.cmd_count = self.grants = self.turns = 0
        self.profile = None
        self.phases = []
        self.motor_units = set()
        self.state = self.drive = self.diag = None
        self.missing = set()
        self.armed = False
        self.send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))

    def monotonic(self):
        return self.ms / 1000

    def monotonic_ns(self):
        return self.ms * 1000000

    def central_us(self, ns):
        return ns // 1000

    def send(self, kind, data):
        if kind == link.ROTATION_SETUP:
            self.profile = link.LAYOUT[kind].unpack(data)[-2]
        self.seq += 1
        self.central.rx.extend(link.encode(kind, self.seq, data))

    def send_rotation_arm(self, data):
        self.send(link.TELEOP_INPUT, data)
        self.send_mode(link.ARM)

    def send_mode(self, action):
        if action == link.ARM:
            assert not self.armed
            self.armed = True
        self.req += 1
        self.send(link.MODE_REQ, link.LAYOUT[link.MODE_REQ].pack(action, self.req))

    def route(self, ident, data):
        if ident == 0x21 or 0x231 <= ident <= 0x233:
            assert self.central.coil and self.profile in (link.LIFTED, link.GROUND)
            self.cmd_count += 1
        if 0x431 <= ident <= 0x433 and struct.unpack_from("<I", data, 28)[0]:
            assert self.central.coil and self.profile != link.MOTOR_CHECK
            self.grants += 1
        for d in self.drives:
            if ident in (0x10, 0x21, 0x5c0, 0x230 + d.unit, 0x410 + d.unit, 0x430 + d.unit):
                d.rx.append(element(ident, data, True))
            if ident == 0x230 + d.unit:
                steering, _, _, wheel = struct.unpack_from("<4i", data, 24)
                max_wheel = 36730 if self.profile == link.LIFTED else 18365
                assert abs(steering * .001 - d.angle) < .55 and abs(wheel) <= max_wheel
                d.angle, d.rpm = steering * .001, wheel * .001
                self.turns += bool(wheel)

    def publish(self, packet):
        kind = packet.type
        values = link.LAYOUT[kind].unpack(packet.payload)
        if kind == link.HELLO:
            role, tag, constants, self.boot, self.epoch = values
            assert (role, tag, constants) == (1, self.central.sym["__v3_tag"], CONSTANTS_HASH)
            self.valid = True
            return
        self.telemetry.observe(kind, *values)
        if kind == link.ROTATION_STATUS:
            if not self.phases or self.phases[-1] != values[3]:
                self.phases.append(values[3])
            self.rotation_status = values
        elif kind == link.MOTOR_FEEDBACK:
            for i in range(3):
                rx, boot, drive_us, *_ = values[1+i*9:10+i*9]
                if boot:
                    assert 0 <= values[0]-rx < 30000
                    assert drive_us%20000 == 12000
                    self.motor_units.add(i+1)
        elif kind == link.STATE_FAST:
            last = self.state
            self.state = values
            if not self.diag or values[0] - self.diag[0] >= 100000 or last[7:11] != values[7:11]:
                fields = self.telemetry.fields(values[0], None)
                # Host sync itself is exercised separately over socket pairs.
                fields.update(motor_en=str(values[9]), degraded_flags=values[10],
                              drops=self.decoder.drops, sync_us=0, sync_age_ms=0)
                self.diag = values[0], fields
        elif kind == link.DRIVE_STATE:
            self.drive = values

    def spin_once(self, timeout_sec=0):
        self.ms += 1
        c = self.central
        c.set_time(self.ms)
        for d in self.drives:
            respond = (self.coil_at is not None and self.ms - self.coil_at >= 40 + 10*d.unit
                       and d.unit not in self.missing)
            d.advance_motors(respond)
            for ident, data in d.tx:
                c.deliver(True, ident, data)
            d.tx.clear()
        s = self.sensor
        # Ideal rolling on the floor, zero chassis motion on the stand.
        # Mounting polarities are invented for this rig, never saved to a robot.
        omega = 0.
        if self.profile == link.GROUND and c.coil:
            radial = sum(d.rpm * sign * math.sin(math.radians(d.angle))
                         for d, sign in zip(self.drives, (1, -1, -1))) / 3
            omega = radial * (2 * math.pi / 60) * DRIVE["wheel_radius_m"] / DRIVE["module_radius_m"]
        s.motion(omega)
        remaining = self.origin + self.ms*1000 - s.ticks // 48
        s.run(max(1, remaining // 35))
        for ident, data in s.tx:
            c.deliver(False, ident, data)
        s.tx.clear()
        # Drain single frames and FIFO groups at the same virtual time.
        c.poll()
        while c.tx and len(c.tx) < 8:
            before = len(c.tx)
            c.poll()
            if len(c.tx) == before:
                break
        assert not c.maintenance, "control issued an odometer maintenance command"
        assert not c.coil or self.armed
        if c.coil and self.coil_at is None:
            self.coil_at = self.ms
        if not c.coil:
            self.coil_at = None
        for frame in c.tx:
            self.route(*frame)
        c.tx.clear()
        for packet in c.usb:
            self.publish(packet)
        c.usb.clear()

    def advance(self, ms):
        for _ in range(ms):
            self.spin_once()

    def snapshot(self):
        us = self.central_us(self.monotonic_ns())

        def age(at):
            return dict(fresh=0 <= us - at < 100000, age_ms=(us - at)//1000, central_time_us=at)

        v = self.drive
        wheels = [dict(unit_state=v[13+i], fault_code=v[16+i], steer_rad=v[1+i]*.01745329252,
                       wheel_rad_s=v[4+i]*.104719755) for i in range(3)]
        return dict(central=dict(age(self.state[0]), boot_id=self.boot, control_epoch=self.epoch,
                                 op_state=self.state[7]), wheels=wheels, drive=age(v[0]),
                    odom=age(self.state[0]),
                    diagnostics=dict(age(self.diag[0]), status=[dict(name="Central", values=self.diag[1])]))


def stage(rig, mode, signs=None, release=False):
    opts = SimpleNamespace(mode=mode, wheel_signs=signs, rotation_authorized=True)
    rig.armed = False
    rig.phases.clear()
    rig.rotation_status = None
    rig.send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
    rig.advance(180)
    samples = {}

    def buttons(_, *, left_held):
        phase = rig.rotation_status[3]
        samples[phase] = samples.get(phase, 0) + 1
        if phase == trial.WAIT:
            return dict(options=samples[phase] == 6)
        if release and phase == trial.SPIN and samples[phase] == 12:
            assert left_held and rig.central.coil and rig.rotation_status[-1] > 10
            return dict(r1=False, left=False)
        if mode != "turn-power" and phase in (trial.READY, trial.ALIGN, trial.SPIN):
            held = phase != trial.READY
            return dict(r1=held or samples[phase] >= 4, left=held or samples[phase] >= 7)
        return {}

    with patch.object(trial, "time", rig), patch.object(trial, "buttons", buttons), \
            tempfile.TemporaryDirectory() as out:
        try:
            assert trial.run_trial(opts, rig, rig, rig, io.StringIO(), Path(out), object()) == 0
        except RuntimeError:
            assert not (Path(out) / "result.json").exists()
            if not release or samples.get(trial.SPIN) != 12:
                raise
        else:
            assert not release and (Path(out) / "result.json").exists()
    assert not rig.central.coil and all(w["unit_state"] == 36 for w in rig.snapshot()["wheels"])
    print(mode, "phases", rig.phases, "epoch", rig.epoch, "grants", rig.grants, "nonzero", rig.turns)


def power_trial(**kwargs):
    r = Rig(**kwargs)
    r.advance(3030)
    peers = trial.trial_baseline(r.snapshot())
    r.send(link.ROTATION_SETUP, link.LAYOUT[link.ROTATION_SETUP].pack(
        r.boot, r.epoch, *peers, 44, link.MOTOR_CHECK, 0))
    r.advance(25)
    assert r.phases == [trial.WAIT] and not r.central.coil
    for i in range(9):
        flags = link.CONNECTED | link.NEUTRAL | (link.OPTIONS if i == 1 else 0)
        r.send(link.TELEOP_INPUT, link.LAYOUT[link.TELEOP_INPUT].pack(i+1, 0, flags, 0, 0, 0))
        if i == 1:
            r.send_mode(link.ARM)
        r.advance(20)
    assert r.central.coil and r.phases[-1] == trial.READY and r.epoch == 1
    return r


def failures(release=images.CENTRAL_20261221_R11):
    # Give a single drive no C620 replies, then restore the replies after
    # timeout. An incomplete check cannot unlock Lifted or restart itself.
    r = Rig(release=release)
    r.advance(3000)
    r.missing.add(2)
    try:
        stage(r, "turn-power")
    except RuntimeError:
        assert r.phases == [trial.WAIT, trial.PREPARE, trial.ABORT]
    else:
        raise AssertionError("accepted missing motor feedback")
    assert not r.drives[1].currents and all(d.currents for d in (r.drives[0], r.drives[2]))
    r.missing.clear()
    r.advance(500)
    assert not r.central.coil and r.state[7] == 0 and not (r.cmd_count or r.grants)

    late = {}
    for fault in ("arbitration", "spi", "estop", "input"):
        r = power_trial(release=release)
        if fault == "arbitration":
            r.sensor.tx_outcomes.extend([(0x303, ALST)] * 3)
        elif fault == "spi":
            r.sensor.data_ready = False
        elif fault == "estop":
            r.central.word(GPIOC + 16, 7)
        # For the other cases the injected fault must stop the coil long
        # before the 100 ms operator timeout. Loss of input brakes to rest.
        # SPI DRDY loss takes up to 10 ms to age out, then the next
        # 100 Hz group reports it. Fusion trips on the third bad group.
        # Check both the injection bound and the first-invalid-group bound.
        injected = r.ms
        deadline = 250 if fault == "input" else 35
        # Continue observing after a miss to report actual latency and
        # exercise the remaining fault cases. Keep the original deadline.
        limit = deadline + 20
        while r.central.coil and r.ms-injected < limit:
            r.advance(1)
        off_ms = r.ms
        if off_ms-injected > deadline:
            late[fault] = (off_ms-injected, deadline)
        assert not r.central.coil, (fault, r.phases, r.state)
        # ROTATION_STATUS runs at 50 Hz, independently of the coil deadline.
        for _ in range(20):
            if r.phases[-1] == trial.ABORT:
                break
            r.advance(1)
            assert not r.central.coil
        assert r.phases[-1] == trial.ABORT, (fault, r.phases, r.state)
        r.sensor.data_ready = True
        r.central.word(GPIOC + 16, 4)
        r.advance(1200)
        assert not r.central.coil and r.epoch == 1 and not (r.cmd_count or r.grants)
        assert all(set(d.currents) == {(0, 0)} for d in r.drives)
        fields = r.diag[1]
        if fault in ("arbitration", "spi"):
            # The missing DRDY also ages the wheel quality out; losing only
            # the IMU frame on CAN leaves that quality bit intact.
            expected = 3 if fault == "spi" else 2
            assert fields["odom_fault_cause"] == expected
            assert r.state[7:10] == (5, 5, 0)  # latched SensorLost, coil off
            if fault == "spi":
                assert fields["degraded_flags"] & 0x8000
                assert 0 <= off_ms*1000-fields["odom_fault_at_us"] <= 35000
            else:
                # One dropped group is not three consecutive invalid samples.
                assert not fields["degraded_flags"] & 0x8000
        if fault == "arbitration":
            assert fields["odom_tx_drops"] == 1 and fields["odom_tx_alst"] == 3
            assert fields["odom_tx_fault_id"] == 0x303 and fields["odom_tx_fault_reason"] == 6
            assert fields["odom_tx_fault_retries"] == 2 and fields["can1_rx_loss_events"] == 0
        else:
            assert fields["odom_tx_drops"] == 0 and "odom_tx_fault_reason" not in fields
        print("Simulated", fault, "coil off after", off_ms-injected, "ms, no restart, grants", r.grants)
        if fault == "estop":
            # Verify explicit CLEAR_FAULT recovery after HELLO without hardware RESET.
            assert r.state[7] == 5 and not r.central.coil
            r.send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
            r.advance(60)
            r.send_mode(link.CLEAR_FAULT)
            r.advance(60)
            assert r.state[7] == 0 and not r.central.coil and r.epoch == 1
            if release is None:
                # CLEAR_FAULT consumes the session. A new trial opens its own HELLO.
                r.send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
                r.advance(60)
                peers = tuple(int(r.diag[1][name + "_boot"]) for name in ("drive1", "drive2", "drive3", "odom"))
                r.send(link.ROTATION_SETUP, link.LAYOUT[link.ROTATION_SETUP].pack(
                    r.boot, r.epoch, *peers, 45, link.MOTOR_CHECK, 0))
                r.advance(5)
                assert r.rotation_status[1] == 45 and r.phases[-1] == trial.WAIT and not r.central.coil
                # R5 still reports V2_STOPPED. Verify the independent guard after setup.
                r.advance(40)
                assert r.phases[-1] == trial.ABORT and not r.central.coil and r.epoch == 1
                print("Fresh MotorCheck accepted, then blocked by stopped drives, no ARM")
            print("Simulated estop -> HELLO -> CLEAR_FAULT -> Off OK (no hardware RESET)")
    assert not late, ("coil off ms vs deadline", late)


def check_mixed(mixed, wrong_drive):
    mixed.drives[0] = Drive(1, -17.2, images.read_image(wrong_drive))
    mixed.advance(3000)
    assert mixed.diag[1]["peer_mask"] == 14 and mixed.diag[1]["drive1_mismatch"] == 4
    try:
        stage(mixed, "turn-power")
    except RuntimeError as error:
        assert "peer_mask=14" in str(error)
    else:
        raise AssertionError("accepted mixed drive versions")
    assert not (mixed.central.coil or mixed.armed or mixed.cmd_count or mixed.grants)
    print("Mixed drive versions blocked before ARM")


def main():
    if not __debug__:
        raise RuntimeError("run without -O")
    release = None if "--candidate" in sys.argv else images.CENTRAL_20261221_R11
    r = Rig(release=release)
    if release is None and r.central.sym["__v3_tag"] in (0x6c341bc2, 0x5d8efb4a, 0x7f64ec67):
        check_mixed(Rig(release=None), images.DRIVE_20261221_R5)
    if release is None and r.central.sym["__v3_tag"] in R7_CENTRAL_TAGS:
        check_mixed(Rig(release=None), images.DRIVE_R6)
    if release is None and r.central.sym["__v3_tag"] == 0x53ebb5b6:
        check_mixed(Rig(release=None), images.DRIVE_R7)
    r.sensor.tx_outcomes.extend([(0x301, ALST), (0x301, ALST)])
    r.advance(3000)
    assert r.diag[1]["odom_tx_retries"] == 2 and r.diag[1]["odom_tx_drops"] == 0
    stage(r, "turn-power")
    assert r.epoch == 1 and r.phases == [1, 2, 3, 6, 7] and not (r.grants or r.cmd_count)
    assert all(d.currents and set(d.currents) == {(0, 0)} for d in r.drives)
    stage(r, "turn-lift")
    assert r.epoch == 2 and r.phases == list(range(1, 8)) and r.grants == 3 and r.turns > 0
    assert abs(r.state[3]) < .001
    assert r.motor_units == {1,2,3}
    turns = r.turns
    stage(r, "turn-ground", "-+-")
    assert r.epoch == 3 and r.phases == list(range(1, 8)) and r.grants == 6 and r.turns > turns
    assert .18 < r.state[3] < .22 and abs(r.state[3] - r.sensor.yaw) < .005
    print("Simulated yaw %.4f rad, central %.4f rad" % (r.sensor.yaw, r.state[3]))
    r.advance(400)
    assert not r.central.coil and r.epoch == 3 and r.state[7] == 0
    # Release the deadman in the middle of an actual simulated pulse.
    # The stopped run cannot serve as proof for the ground stage, and turn-lift
    # can be re-run directly without repeating turn-power.
    turns = r.turns
    stage(r, "turn-lift", release=True)
    assert r.phases[-3:] == [trial.SPIN, trial.BRAKE, trial.ABORT] and r.turns > turns
    before = r.turns, r.grants, r.epoch
    try:
        stage(r, "turn-ground", "-+-")
    except RuntimeError:
        assert not r.armed and not r.phases
    else:
        raise AssertionError("aborted lift incorrectly qualified the ground stage")
    assert not r.central.coil and (r.turns, r.grants, r.epoch) == before
    failures(release=release)


if __name__ == "__main__":
    main()
