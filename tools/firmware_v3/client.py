"""Single-node UPD1 client. No arbitrary CAN sender and no motion or power API."""

import secrets
import struct
import time
import zlib
from collections import Counter, deque
from dataclasses import dataclass

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.link import dsd_link as wire

from .images import ODOM_50HZ, Image, require

REQUEST = struct.Struct("<4sII16s4s")
REPLY = struct.Struct("<4sI4sII12s")
WAITS = (0.031, 0.043, 0.059, 0.073, 0.083, 0.097, 0.113, 0.137, 0.163)


def nonce():
    return secrets.randbelow(0xFFFFFFFF) + 1


@dataclass(frozen=True)
class Identity:
    tag: int
    boot: int
    version: int
    errors: int = 0


class Peer:
    """Only accept the two known field protocols. Validate fresh telemetry separately from IDENT."""

    def __init__(self, unit, *, failed_imu=False, allow_latched_fault=False):
        self.unit = unit
        require(not failed_imu or unit == 4, "IMU recovery is only for the odometry board")
        require(not allow_latched_fault or unit in (1, 2, 3), "drive recovery only")
        self.allow_latched_fault = allow_latched_fault
        self.errors = 0
        self.failed_imu = failed_imu
        self.config = None
        self.good_pairs = 0
        self.xy_ok = False
        self.yaw = self.imu = self.last_pair = None
        self.tag = self.boot = self.version = self.last_state = 0
        self.telemetry = set()

    def observe(self, ident, data):
        if self.unit != 4:
            if ident == 0x400 + self.unit and len(data) == 32:
                boot, tag, version, profile, unit, status, reserved, selftest, tail = struct.unpack(
                    "<QIIIBBHII", data
                )
                require(boot and unit == self.unit and not (selftest or reserved or tail), "drive HELLO")
                require(
                    (version, profile, status) == (3, CONSTANTS_HASH, 7)
                    or (not self.allow_latched_fault and (version, profile, status) == (2, 1, 0)),
                    "drive ID, calibration or idle flags",
                )
                require(not self.boot or self.boot == boot, "drive changed boot")
                require(not self.tag or self.tag == tag, "drive identity changed")
                self.boot, self.tag, self.version = boot, tag, version
            elif ident == 0x2B0 + self.unit and len(data) == 64:
                boot, seq = struct.unpack_from("<QI", data, 16)
                flags, valid, errors = struct.unpack_from("<HHI", data, 56)
                require(
                    boot and not (flags & 0xD9) and flags & 36 == 36 and valid & 1
                    and (self.allow_latched_fault or not errors),
                    "drive output, motor feedback, AMT, calibration or fault",
                )
                require(not self.boot or self.boot == boot, "inconsistent drive boot")
                self.errors = errors
                self.boot = boot
                if self.last_state and 0 < (seq - self.last_state) & 0xFFFFFFFF < 0x80000000:
                    self.telemetry.add(ident)
                self.last_state = seq
        elif ident == 0x6C4 and len(data) == 8:
            tag, version, config, who, test = struct.unpack("<IBBBB", data)
            if self.failed_imu:
                require(
                    version == 3 and config in (7, 8) and test == 1, "expected a failed V3 IMU startup"
                )
            else:
                require(
                    (version, config) in ((2, 6), (3, 7), (3, 8)) and who == 0x47 and not test,
                    "odometry identity or IMU self-test",
                )
            require(not self.tag or self.tag == tag, "odometry identity changed")
            require(self.config is None or self.config == config, "odometry config changed")
            self.config = config
            self.tag, self.version = tag, version
        elif ident == 0x6F4 and len(data) == 8:
            (boot,) = struct.unpack("<Q", data)
            require(boot and (not self.boot or self.boot == boot), "odometry boot changed")
            self.boot = boot
        elif ident == 0x304 and len(data) == 68:
            # The relay checked all 14 fragments. Verify the original CRC independently.
            require(not self.failed_imu, "legacy STATE during V3 fault recovery")
            if zlib.crc32(data[:64]) != int.from_bytes(data[64:], "little"):
                return
            major, kind, length, boot, _, _, _, config = struct.unpack_from("<BBHQIQII", data)
            require((major, kind, length, config) == (2, 1, 32, 6) and boot, "legacy odometry STATE")
            require(not self.boot or self.boot == boot, "odometry changed boot")
            self.boot = boot
            self.telemetry.add(ident)
        elif 0x300 <= ident <= 0x303 and len(data) == 8:
            require(not self.failed_imu, "unexpected live telemetry in fault recovery")
            self.compact(ident, data)

    def compact(self, ident, data):
        # The ODOM sends XY -> YAW -> IMU every 10 ms, and WHEELS on alternate groups.
        if ident == 0x300:
            self.xy_ok = -(1 << 31) not in struct.unpack("<ii", data)
            self.yaw = self.imu = None
        elif ident == 0x301:
            yaw, stamp, seq, flags = struct.unpack("<iHBB", data)
            self.yaw = (stamp, seq) if self.xy_ok and yaw != -(1 << 31) and flags & 7 == 5 else None
        elif ident == 0x303:
            *values, stamp = struct.unpack("<hhhH", data)
            self.imu = stamp if -32768 not in values else None
        elif ident == 0x302:
            *speeds, flags, seq = struct.unpack("<hhhBB", data)
            valid = (
                self.yaw is not None
                and self.imu is not None
                and seq == self.yaw[1]
                and -32768 not in speeds
                and flags & 7 == 5
                and (self.imu - self.yaw[0]) % 65536 < 10
            )
            if valid:
                stamp = self.yaw[0]
                prev = self.last_pair
                consecutive = (
                    prev
                    and self.config in (7, 8)
                    and (seq - prev[0]) % 256 == (1 if self.config == 8 else 2)
                    and 0 < (stamp - prev[1]) % 65536 <= 30
                    and 0 < (self.imu - prev[2]) % 65536 <= 30
                )
                self.good_pairs = self.good_pairs + 1 if consecutive else 1
                self.last_pair = seq, stamp, self.imu
            else:
                self.good_pairs = 0
                self.last_pair = None
            self.xy_ok = False
            self.yaw = self.imu = None

    def result(self):
        if not self.tag or not self.boot:
            return None
        if self.unit == 4 and self.version == 3:
            return (
                Identity(self.tag, self.boot, self.version)
                if self.failed_imu or self.good_pairs >= 2
                else None
            )
        wanted = {0x2B0 + self.unit} if self.unit != 4 else {0x304}
        if wanted <= self.telemetry:
            return Identity(self.tag, self.boot, self.version, self.errors)
        return None


class Relay:
    def __init__(self, port, unit, central_tag, subscription, clock=time.monotonic):
        require(
            unit in (1, 2, 3, 4) and 0 < subscription < 0xFFFFFFFF - 1000, "target or subscription range"
        )
        self.port, self.clock, self.unit, self.subscription = port, clock, unit, subscription
        self.tag = central_tag
        self.key = nonce()
        self.rx = wire.Decoder()
        self.events = deque()
        self.boot = self.seq = self.request = 0
        self.state_at = self.heartbeat_at = -1e6
        self.active = False
        self.keep_at = 0
        self.retries = Counter()

    def write(self, kind, data):
        self.seq = (self.seq + 1) & 0xFFFF
        packet = wire.encode(kind, self.seq, data)
        require(self.port.write(packet) == len(packet), "short USB write")

    def command(self, op, data=b"", counter=0):
        self.request += 1
        self.write(
            wire.CAN_MAINT,
            wire.MAINT_REQ.pack(self.boot, self.key, self.request, counter, self.unit, op, data),
        )

    def check(self):
        now = self.clock()
        require(
            self.active and now - self.state_at < 0.5 and now - self.heartbeat_at < 0.65,
            "no fresh central motor-off state and relay heartbeat",
        )

    def poll(self):
        if self.active:
            self.check()
            if self.clock() >= self.keep_at:
                self.command(wire.MAINT_KEEP)
                self.keep_at = self.clock() + 0.2
        raw = self.port.read(max(1, min(4096, self.port.in_waiting)))
        for packet in self.rx.feed(raw):
            require(not packet.flags, "USB header flags")
            p = packet.payload
            if packet.type == wire.HELLO:
                role, tag, constants, boot, epoch = wire.LAYOUT[wire.HELLO].unpack(p)
                require(
                    not self.boot
                    and role == 1
                    and boot
                    and not epoch
                    and tag == self.tag
                    and constants == CONSTANTS_HASH,
                    "wrong central, build, boot or epoch",
                )
                self.boot = boot
            elif packet.type == wire.STATE_FAST and self.boot:
                v = wire.LAYOUT[wire.STATE_FAST].unpack(p)
                require(
                    v[7] == 0 and v[9] == 0 and not (v[10] & 0x4000), "central not Off or degraded clock"
                )
                self.state_at = self.clock()
            elif packet.type == wire.CAN_MAINT_RX:
                _, key, req, ident, unit, n = wire.MAINT_EVENT.unpack_from(p)
                require(
                    key == self.key
                    and unit == self.unit
                    and 0 < req <= self.request
                    and len(p) == wire.MAINT_EVENT.size + n
                    and (n <= 64 or (unit == 4 and ident == 0x304 and n == 68)),
                    "wrong maintenance session or event",
                )
                if not ident:
                    require(not n, "invalid heartbeat")
                    self.heartbeat_at = self.clock()
                else:
                    self.events.append((req, ident, p[wire.MAINT_EVENT.size :]))
        require(not self.rx.drops, "USB framing/CRC loss")

    def open(self):
        self.write(wire.HELLO, wire.LAYOUT[wire.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
        deadline = self.clock() + 2
        while (not self.boot or self.state_at < 0) and self.clock() < deadline:
            self.poll()
        require(
            self.boot and self.clock() - self.state_at < 0.5, "no compatible V3 HELLO / motor-off state"
        )
        self.command(wire.MAINT_OPEN)
        deadline = self.clock() + 0.6
        while self.heartbeat_at < 0 and self.clock() < deadline:
            self.poll()
        self.active = True
        self.keep_at = self.clock() + 0.2
        self.check()

    def close(self):
        if self.active:
            self.active = False
            self.command(wire.MAINT_CLOSE)

    def identify(
        self, expected: Image, timeout=4.0, run=None, *, failed_imu=False, quiet=0.0,
        allow_latched_fault=False,
    ):
        self.check()
        self.events.clear()
        first = self.request + 1
        peer = Peer(self.unit, failed_imu=failed_imu, allow_latched_fault=allow_latched_fault)
        first_good = None
        previous_state = None
        end = self.clock() + timeout
        next_query = 0
        next_run = self.clock() + 1.5
        while self.clock() < end:
            if run is not None and self.clock() >= next_run:
                self.send(*run)
                next_run = self.clock() + 1.5
                next_query = self.clock() + 0.2
            if self.clock() >= next_query:
                self.subscription += 1
                self.command(wire.MAINT_IDENTIFY, counter=self.subscription)
                next_query = self.clock() + 0.18
            self.poll()
            while self.events:
                req, ident, data = self.events.popleft()
                if req < first:
                    continue
                peer.observe(ident, data)
                result = peer.result()
                if result:
                    require(
                        result.tag == expected.tag and result.version == (2 if expected.legacy else 3),
                        "unexpected application version",
                    )
                    if self.unit == 4 and not expected.legacy:
                        require(
                            peer.config == (7 if expected.release == ODOM_50HZ else 8),
                            "unexpected odometry config",
                        )
                    if quiet:
                        if ident != 0x2B0 + self.unit:
                            continue
                        if previous_state is not None and self.clock() - previous_state >= 0.1:
                            first_good = None
                        previous_state = self.clock()
                    if first_good is None:
                        first_good = self.clock()
                    if self.clock() - first_good >= quiet:
                        self.check()
                        return result
        raise TimeoutError("no matching application identity, boot and telemetry")

    def send(self, op, session, arg=0, payload=b""):
        self.check()
        self.command(wire.MAINT_TRANSFER, REQUEST.pack(op, session, arg, payload, b"UPD1"))

    def exchange(self, op, session, uid, arg=0, payload=b"", expected=0, waits=(0.18,) * 4):
        first = self.request + 1
        for attempt, wait in enumerate(waits):
            if attempt:
                self.retries[op.decode()] += 1
            self.send(op, session, arg, payload)
            deadline = self.clock() + wait
            while self.clock() < deadline:
                self.poll()
                while self.events:
                    req, ident, reply = self.events.popleft()
                    if req < first or ident != (0x6D4 if self.unit == 4 else 0x5D0 + self.unit):
                        continue
                    magic, token, echo, status, detail, identity = REPLY.unpack(reply)
                    if magic != b"UPA1" or token != session or echo != op:
                        continue
                    require(identity == uid, "loader UID mismatch")
                    require(status == 0, f"{op.decode()} rejected by resident loader (code {status})")
                    if detail == expected:
                        return
                    if op != b"DATA" or detail > expected:
                        raise ValueError(f"unexpected {op.decode()} response")
        raise TimeoutError(f"{op.decode()} ACK timeout at {arg}")

    def wait(self, seconds):
        end = self.clock() + seconds
        while self.clock() < end:
            self.poll()

    def reboot_drive(self, expected: Image, uid: bytes, log):
        require(
            self.unit in (1, 2, 3) and expected.role == "drive" and not expected.legacy
            and len(uid) == 12,
            "reboot requires a V3 drive and its enrolled UID",
        )
        old = self.identify(expected, quiet=0.55, allow_latched_fault=True)
        log("old_hello", tag=f"{old.tag:08x}", boot=old.boot, errors=old.errors)
        self.send(b"BOOT", nonce(), 0, uid)
        log("boot_sent", unit=self.unit)
        # Leave UPD1 idle to boot the verified app, which records its own boot journal.
        self.wait(1.6)
        new = self.identify(expected, timeout=8.0, quiet=0.2)
        require(new.boot > old.boot, "boot counter did not advance")
        log("rebooted", unit=self.unit, tag=f"{new.tag:08x}", old_boot=old.boot, new_boot=new.boot)
        return new

    def install(self, image: Image, uid, current: Image | None, log, *, failed_imu=False):
        require(
            image.role == ("odometry" if self.unit == 4 else "drive") and len(uid) == 12,
            "wrong destination",
        )
        require(
            not failed_imu or (self.unit == 4 and current and not current.legacy and image.legacy),
            "fault recovery requires the V3 odometer and its recorded legacy image",
        )
        session = nonce()
        old = None
        if current is not None:
            old = self.identify(current, failed_imu=failed_imu, quiet=0.55 if self.unit != 4 else 0)
            log("old_hello", tag=f"{old.tag:08x}", boot=old.boot)
            self.send(b"BOOT", session, 0, uid)
            self.wait(0.25)
        # Recovery only talks to a waiting loader. No blind BOOT or fallback to another unit.
        self.exchange(b"INFO", session, uid, expected=1, waits=(0.12,) * 12)
        log("loader_verified", unit=self.unit)
        size = len(image.data)
        crc = zlib.crc32(image.data)
        self.exchange(b"BEGN", session, uid, size, uid + struct.pack("<I", crc))
        for offset in range(0, size, 16):
            part = image.data[offset : offset + 16].ljust(16, b"\xff")
            self.exchange(b"DATA", session, uid, offset, part, min(offset + 16, size), WAITS)
        self.exchange(b"DONE", session, uid, size, expected=crc, waits=(6.0,) * 2)
        log("flash_verified", crc=f"{crc:08x}", size=size)
        run = (b"RUN!", session, size, uid)
        self.send(*run)
        self.wait(0.25)
        new = self.identify(image, timeout=8.0, run=run)
        require(old is None or new.boot > old.boot, "boot counter did not advance")
        log("application_hello", tag=f"{new.tag:08x}", boot=new.boot, retries=dict(self.retries))
        return new
