"""Run the deployed UPD1 loaders and V3 apps on Unicorn 2, without opening a device.

The CPU executes the released binaries. Peripheral readiness and clock, SPI, Flash
and CAN transactions are simulated. No claim about physical timing or power cuts.
"""

import hashlib
import json
import struct
import zlib
from collections import deque
from pathlib import Path

from unicorn import (
    UC_ARCH_ARM,
    UC_HOOK_MEM_READ,
    UC_HOOK_MEM_WRITE,
    UC_MODE_MCLASS,
    UC_MODE_THUMB,
    Uc,
)
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_SP,
    UC_CPU_ARM_CORTEX_M4,
)

ROOT = Path(__file__).resolve().parents[1]
FLASH, RAM, CAN, SPI = 0x08000000, 0x20000000, 0x40006400, 0x40003C00
RCC_G4 = 0x40021000
RCC4, DWT, VTOR = 0x40023800, 0xE0001004, 0xE000ED08
MAGIC = [b"DSDAPP01", b"DSDODM01"]
UID = bytes(range(1, 13))  # synthetic
SESSION = 0x12345678


def request(op, arg=0, data=b"", session=SESSION):
    return struct.pack("<4sII16s4s", op, session, arg, data, b"UPD1")


def fragments(packet):
    raw = packet + struct.pack("<I", zlib.crc32(packet))[:3]
    return [bytes([0xE0 + i]) + raw[7 * i : 7 * i + 7] for i in range(5)]


def images(odom):
    folder, boot, old, new = (
        ("odom-can-dev14", "odom_boot_f405", "odom_can_f405", "odom_v3_can_f405")
        if odom
        else ("drive-can-maintenance-dev16", "drive_boot_g474", "drive_rc_g474", "drive_v3_can_g474")
    )
    release = ROOT / "releases" / folder
    manifest = json.loads((release / "manifest.json").read_text())

    def saved(name):
        key = "artifacts/" + name + ".bin"
        b = (release / key).read_bytes()
        assert hashlib.sha256(b).hexdigest() == manifest["artifacts"][key]["sha256"]
        return b

    return saved(boot), saved(old), (ROOT / "build/canonical-can" / (new + ".bin")).read_bytes()


class Board:
    def __init__(self, unit, previous=None):
        self.unit, self.odom = unit, unit == 4
        loader, self.old, self.app = images(self.odom)
        self.base = FLASH + (0x10000 if self.odom else 0x40000)
        self.meta = FLASH + (0xC000 if self.odom else 0x7E000)
        self.n = (1024 if self.odom else 512) * 1024
        self.journal = FLASH + (0xE0000 if self.odom else 0x7E800)
        self.fc = 0x40023C00 if self.odom else 0x40022000
        self.sr = self.fc + (12 if self.odom else 16)
        self.cr = self.sr + 4
        self.rxreg = CAN + (12 if self.odom else 0x90)
        self.ticks, self.spi, self.tx, self.rx = 0, [], [], deque()
        self.erased, self.writes = [], []
        self.reset = self.wait = False
        self.imu_ok = True
        self.tx_status = 0  # bxCAN mailbox 0: None while pending, RQCP/TXOK/ALST/TERR otherwise
        self.tx_outcomes = deque()
        self.tx_cancels = 0
        self.u = u = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        for address, size in [
            (FLASH, self.n),
            (RAM, 0x20000 if self.odom else 0x18000),
            (0x1FFF7000, 0x9000),
            (0xE0000000, 0x100000),
            (0x40000000, 0x30000),
            (0x48000000, 0x2000),
        ]:
            u.mem_map(address, size)
        if previous is None:
            u.mem_write(FLASH, bytes([0xA5]) * self.n)
            u.mem_write(FLASH, loader)
            u.mem_write(self.base, self.old.ljust(65536, b"\xff"))
            u.mem_write(self.meta, self.record(self.old))
            u.mem_write(self.journal, b"\xff" * (FLASH + self.n - self.journal))
            if self.odom:
                u.mem_write(self.journal, b"\x55" * (127 * 16))
            else:
                # Primary page full, valid generation on the second page.
                u.mem_write(FLASH + 0x7F000, b"\x55" * 2048)
                u.mem_write(self.journal, struct.pack("<QQ", 185, 2**64 - 186))
                raw = struct.pack("<IHHII", 0x414D5432, 1, 0, 5, 0xFFFFFFFF)
                u.mem_write(FLASH + 0x7F800, raw + struct.pack("<II", zlib.crc32(raw), 0x5A45524F))
        else:
            u.mem_write(FLASH, previous)
        self.start_image = self.flash()
        self.word(0xE0042000, 0x413 if self.odom else 0x469)
        self.word(0x1FFF7A22 if self.odom else 0x1FFF75E0, self.n // 1024)
        self.word(self.fc + (20 if self.odom else 32), 0x18AA20 if self.odom else 0x410000)
        u.mem_write(0x1FFF7A10 if self.odom else 0x1FFF7590, UID)
        self.word(0x48000810, ((~unit) & 7) << 6)
        self.clock_ticks = 0
        self.clock_samples = []
        if not self.odom:
            self.word(RCC_G4, 0x300)
            self.word(RCC_G4 + 8, 5)
            self.word(0x40007000, 0x200)
            u.hook_add(UC_HOOK_MEM_READ, self.read, begin=RCC_G4, end=RCC_G4 + 8)
            u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=DWT - 4, end=DWT - 4)
        for lo, hi in [
            (CAN, CAN + 0x7FF),
            (self.fc, self.fc + 0x40),
            (SPI, SPI + 16),
            (DWT, DWT),
            (RCC4, RCC4 + 8),
            (0xE000E018, 0xE000E018),
        ]:
            u.hook_add(UC_HOOK_MEM_READ, self.read, begin=lo, end=hi)
        for lo, hi in [
            (0x40000000, 0x4002FFFF),
            (0x48000000, 0x48001FFF),
            (FLASH, FLASH + self.n - 1),
            (0xE000ED08, 0xE000ED0C),
        ]:
            u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=lo, end=hi)
        u.reg_write(UC_ARM_REG_SP, self.word(FLASH))
        u.reg_write(UC_ARM_REG_PC, self.word(FLASH + 4))

    def word(self, addr, value=None):
        if value is None:
            return struct.unpack("<I", self.u.mem_read(addr, 4))[0]
        self.u.mem_write(addr, struct.pack("<I", value))

    def flash(self):
        return bytes(self.u.mem_read(FLASH, self.n))

    def record(self, image):
        return struct.pack("<II8s", len(image), zlib.crc32(image), MAGIC[self.odom])

    def read(self, u, kind, addr, size, value, opaque):
        if addr == self.rxreg:
            if self.rx:
                self.word(addr, 1)
                u.mem_write(CAN + 0x1B0 if self.odom else 0x4000A4B0, self.rx[0])
            elif self.polls:
                self.polls -= 1
                self.word(addr, 0)
            else:
                self.wait = True
                u.emu_stop()
        elif addr == DWT:
            if self.odom:
                self.ticks += 48 * 35
            elif len(self.clock_samples) < 2:
                self.clock_samples.append(self.ticks)
            self.word(addr, self.ticks & 0xFFFFFFFF)
        elif addr == self.sr or (not self.odom and addr == self.fc + 24):
            self.word(addr, 0)
        elif addr == RCC_G4:
            v = self.word(addr)
            self.word(addr, (v & ~0x2020000) | ((v & 0x1010000) << 1))
        elif addr == RCC4:
            v = self.word(addr)
            self.word(addr, (v & ~0x2020002) | ((v & 0x1010001) << 1))
        elif addr in (RCC4 + 8, RCC_G4 + 8):
            v = self.word(addr)
            self.word(addr, (v & ~12) | ((v & 3) << 2))
        elif self.odom and addr == CAN + 4:
            self.word(addr, self.word(CAN) & 1)
        elif self.odom and addr == CAN + 8:
            self.word(addr, 6 << 26 if self.tx_status is None else (7 << 26) | self.tx_status)
        elif addr == 0xE000E018:
            self.word(addr, (self.word(addr) - 64) % 16000)
        elif addr == SPI + 8:
            self.word(addr, 3)
        elif addr == SPI + 12:
            if self.odom:
                reply = {
                    0x75: b"\x47" if self.imu_ok else b"\0",
                    0x2D: b"\x08",
                    0x1D: struct.pack(">7h", 0, 0, 0, 2048, 0, 0, 0),
                }
                data = reply.get(self.spi[0] & 127, b"") if self.spi else b""
                i = len(self.spi) - 2
                self.word(addr, data[i] if 0 <= i < len(data) else 0)
            else:
                self.word(addr, 0xC0 if len(self.spi) == 1 else 0)

    def write(self, u, kind, addr, size, value, opaque):
        if addr == DWT - 4 and value & 1 and not self.word(addr) & 1:
            # Yield at CYCCNT enable to inject SysTick during run128's busy loops.
            self.clock_ticks = 5
            u.emu_stop()
        elif addr == 0xE000ED0C and value == 0x05FA0004:
            self.reset = True
            u.emu_stop()
        elif addr == self.cr and value & 2 and value & (1 << 16):
            if self.odom:
                sector = (value >> 3) & 15
                start, count = {3: (self.meta, 16384), 4: (self.base, 65536)}[sector]
            else:
                assert value & (1 << 11)
                start, count = self.base + ((value >> 3) & 127) * 2048, 2048
                assert (
                    start == self.meta
                    or self.base <= start < self.base + 65536
                    or (self.word(VTOR) == self.base and start in (self.journal, self.journal + 2048))
                )
            self.erased.append((start, count))
            u.mem_write(start, b"\xff" * count)
        elif FLASH <= addr < FLASH + self.n:
            if self.word(VTOR) == self.base:
                assert self.journal <= addr < FLASH + (self.n if self.odom else 0x7F800)
            else:
                assert self.base <= addr < self.base + 65536 or self.meta <= addr < self.meta + 16
            assert self.word(self.cr) & 1 and size == 4 and not addr % 4
            assert u.mem_read(addr, 4) == b"\xff" * 4
            self.writes.append(addr)
        elif addr == SPI + 12:
            self.spi.append(value)
        elif addr in (0x48000C18, 0x40020C18) and value == 1 << 18:
            self.spi.clear()
        elif self.odom and addr == CAN + 12 and value == 32 or not self.odom and addr == CAN + 0x94:
            self.rx.popleft()
        elif self.odom and addr == CAN + 8:
            if value & 1:
                self.tx_status = 0
            if value & 128 and self.tx_status is None:
                self.tx_cancels += 1
                self.tx_status = 1
        elif self.odom and addr == CAN + 0x180:
            assert self.word(CAN + 0x184) == 8 and value & 0x1FFFFF == 1
            assert self.tx_status is not None, "overwrote a pending frame"
            self.tx_status = 3
            if self.tx_outcomes and self.tx_outcomes[0][0] == value >> 21:
                self.tx_status = self.tx_outcomes.popleft()[1]
            self.tx.append((value >> 21, bytes(u.mem_read(CAN + 0x188, 8))))
        elif not self.odom and addr == CAN + 0xCC:
            assert value == 1
            ident = self.word(0x4000A678) >> 18
            header = self.word(0x4000A67C)
            assert header & 0x300000 == 0x300000
            n = [*range(9), 12, 16, 20, 24, 32, 48, 64][(header >> 16) & 15]
            self.tx.append((ident, bytes(u.mem_read(0x4000A680, n))))
        elif not self.odom and addr == CAN + 0x4CC:
            # dev16 publishes idle zeros. V3 must stay silent with no motor feedback.
            assert self.u.mem_read(self.base, len(self.old)) == self.old
            assert self.word(0x4000A9C8) == 0x200 << 18 and not any(u.mem_read(0x4000A9D0, 8))

    def time_ms(self, n):
        if self.odom:
            self.ticks += n * 48000
        else:
            # Execute the image's actual SysTick ISR. Restore interrupted CPU registers.
            self.ticks += n * 128000
            saved = self.u.context_save()
            for _ in range(n):
                self.u.reg_write(UC_ARM_REG_LR, FLASH + 5)
                self.u.emu_start(self.word((self.word(VTOR) or FLASH) + 60), FLASH + 4, count=100)
                assert self.u.reg_read(UC_ARM_REG_PC) == FLASH + 4
            self.u.context_restore(saved)

    def run(self, polls=0):
        self.wait = False
        self.polls = polls
        for _ in range(30):
            pc = self.u.reg_read(UC_ARM_REG_PC)
            stepping = self.clock_ticks > 0
            self.u.emu_start(pc | 1, 0, count=1000 if stepping else 20000000)
            if self.clock_ticks:
                if stepping:
                    self.time_ms(1)
                    self.clock_ticks -= 1
                continue
            if self.reset or self.wait:
                return
            pc = self.u.reg_read(UC_ARM_REG_PC)
            assert not self.odom and self.u.mem_read(pc - 2, 2) == b"\x30\xbf", hex(pc)
            self.time_ms(1)
        raise AssertionError("no RX poll")

    def send(self, p):
        before = len(self.tx)
        if self.odom:
            self.rx.extend(struct.pack("<II8s", 0x6B4 << 21, 8, f) for f in fragments(p))
        else:
            self.rx.append(struct.pack("<II32s", (0x410 + self.unit) << 18, 0x3D0000, p))
        self.run()
        assert not self.rx
        out = [v for i, v in self.tx[before:] if i == (0x6D4 if self.odom else 0x5D0 + self.unit)]
        if not out:
            return None
        if self.odom:
            data = b"".join(f[1:] for f in out)[:32]
            assert out == fragments(data)
        else:
            (data,) = out
        magic, session, op, rc, detail, uid = struct.unpack("<4sI4sII12s", data)
        assert magic == b"UPA1" and p[:8] == op + struct.pack("<I", session) and uid == UID
        return rc, detail

    def start_app(self):
        self.run()
        self.time_ms(1300)
        self.run(2)
        assert self.word(VTOR) == self.base

    def advance(self, ms):
        for _ in range(ms):
            self.time_ms(1)
            self.run(1)

    def transfer(self, image, crc=None):
        size = len(image)
        if crc is None:
            crc = zlib.crc32(image)
        assert self.send(request(b"BEGN", size, UID + struct.pack("<I", crc))) == (0, 0)
        for offset in range(0, size, 16):
            packet = request(b"DATA", offset, image[offset : offset + 16].ljust(16, b"\xff"))
            expected = 0, min(offset + 16, size)
            assert self.send(packet) == expected
            if offset == 16:
                assert self.send(packet) == expected
        return self.send(request(b"DONE", size))

    def legacy_subscription(self):
        if self.odom:
            self.rx.append(struct.pack("<II8s", 0x6B4 << 21, 8, b"OD2\x01"))
        else:
            self.rx.append(struct.pack("<II4sI", (0x6A0 + self.unit) << 18, 0x380000, b"JG1\x01", 2000))
        self.run(1)

    def verify_flash(self, image):
        readback = self.flash()
        start = self.base - FLASH
        meta = self.meta - FLASH
        assert readback[start : start + len(image)] == image and readback[
            meta : meta + 16
        ] == self.record(image)
        expected = bytearray(self.start_image)
        for addr, size in self.erased:
            expected[addr - FLASH : addr - FLASH + size] = b"\xff" * size
        expected[start : start + len(image)] = image
        expected[meta : meta + 16] = self.record(image)
        assert expected == readback
        assert self.writes[-4:] == list(range(self.meta, self.meta + 16, 4))
        assert self.erased[0][0] == self.meta
        assert self.send(request(b"DONE", len(image))) == (0, zlib.crc32(image))
        assert readback == self.flash()
        assert self.send(request(b"RUN!", len(image), UID)) is None and self.reset


def odom_tx_test(b):
    # Run the real main loop between requests. One simulated DWT read costs 35 us.
    # Lose the first YAW at arbitration, then fail the IMU twice, hold WHEELS
    # until cancellation and lose an IDENT. Only current sensor frames can retry.
    b.tx_outcomes.extend([(0x301, 5), (0x303, 9), (0x303, 9), (0x302, None), (0x6C4, 5)])
    start = len(b.tx)
    b.run(560)
    sent = b.tx[start:]
    i = next(n for n, (ident, _) in enumerate(sent) if ident == 0x301)
    assert [j for j, _ in sent[i:i+5]] == [0x301, 0x301, 0x303, 0x303, 0x302]
    assert sent[i] == sent[i+1] and sent[i+2] == sent[i+3]
    assert b.tx_cancels == 1
    # A stale failed XY must not be resubmitted on the following tick.
    b.tx_outcomes.appendleft((0x300, None))
    for _ in range(32):
        b.advance(1)
        if b.tx[-1][0] == 0x300 and b.tx_outcomes[0][0] != 0x300:
            break
    assert b.tx[-1][0] == 0x300 and b.tx_status is None
    b.tx_status = 5  # RQCP0 + ALST0 first observed after advancing a whole ms
    n = len(b.tx)
    b.advance(2)
    assert b.tx[n][0] == 0x301
    b.advance(280)
    assert not b.tx_outcomes
    assert sum(ident == 0x6C4 for ident, _ in b.tx[start:]) == 1
    diag = next(data for ident, data in reversed(b.tx) if ident == 0x374)
    assert struct.unpack("<4H", diag) == (2, 2, 2, 3), diag
    # A disconnected bus cannot accumulate work for a later reconnection.
    b.word(CAN + 0x18, 4)  # BOFF
    n = len(b.tx)
    b.run(400)
    assert len(b.tx) == n
    b.word(CAN + 0x18, 0)
    b.run(800)
    assert len(b.tx) > n
    assert len({data[7] for ident, data in b.tx[n:] if ident == 0x302}) >= 2


def field_cycle(unit):
    b = Board(unit)
    boot = 128 if b.odom else 186
    # Start with the actual old application, ask it to return to the resident loader.
    b.start_app()
    b.legacy_subscription()
    b.advance(290)

    def identity(board):
        return next(v for i, v in reversed(board.tx) if i == (0x6C4 if board.odom else 0x400 + unit))

    def check_old(board, expected):
        if board.odom:
            assert identity(board) == struct.pack("<IBBBB", 0x378CF82F, 2, 6, 0x47, 0)
        else:
            assert identity(board) == struct.pack("<QIIIB11x", expected, 0xCBC11E52, 2, 1, unit)

    check_old(b, boot)
    assert b.send(request(b"BOOT", 0, bytes(12))) is None and not b.reset
    assert b.send(request(b"BOOT", 0, UID)) is None and b.reset
    for attempt in (1, 2):
        # A duplicate DATA and a repeated DONE model lost replies.
        b = Board(unit, b.flash())
        b.run()
        assert b.send(request(b"INFO")) == (0, 1)
        assert b.send(request(b"BEGN", len(b.app), bytes(16)))[0] == 2
        assert b.send(request(b"BEGN", 65537, UID))[0] == 3
        assert b.transfer(b.app) == (0, zlib.crc32(b.app))
        b.verify_flash(b.app)
        b = Board(unit, b.flash())
        b.start_app()
        b.advance(525)
        (tag,) = struct.unpack_from("<I", b.app, 0x21C)
        assert b.writes == list(
            range(
                b.journal + 16 * (boot + attempt - 1 if b.odom else attempt + 1),
                b.journal + 16 * (boot + attempt if b.odom else attempt + 2),
                4,
            )
        )
        if b.odom:
            assert identity(b) == struct.pack("<IBBBB", tag, 3, 8, 0x47, 0)
            assert next(v for i, v in b.tx if i == 0x6F4) == struct.pack("<Q", boot + attempt)
            assert {0x300, 0x301, 0x302, 0x303} <= {i for i, _ in b.tx}
            odom_tx_test(b)
            # Omit one Classic CAN fragment. A broken group cannot cause a reset.
            for index, f in enumerate(fragments(request(b"BOOT", 0, UID))):
                if index != 2:
                    b.rx.append(struct.pack("<II8s", 0x6B4 << 21, 8, f))
            b.run()
            assert not b.reset
        else:
            start, end = b.clock_samples
            assert end - start == 512000 and b.word(RCC_G4 + 8) & 0x3fff == 0x360f
            assert identity(b) == struct.pack("<QIIIBB10x", boot + attempt, tag, 3, 0xCC9BA9FA, unit, 7)
            assert all(
                (struct.unpack_from("<H", v, 56)[0] & 37) == 36 for i, v in b.tx if i == 0x2B0 + unit
            )
            assert any(i == 0x2B0 + unit for i, _ in b.tx)
            # Filter setup, current control interlock and shared PREPARE/UPD1 address.
            ids = set()
            for i in range(4):
                f = b.word(0x4000A400 + i * 4)
                assert f >> 27 == 9
                ids.update(((f >> 16) & 2047, f & 2047))
            assert ids == {
                0x10,
                0x21,
                0x230 + unit,
                0x410 + unit,
                0x430 + unit,
                0x680 + unit,
                0x6A0 + unit,
                0x5C0,  # R5 full-rate capture request
            }
            p = struct.pack("<QQQII", 1, 1, boot + attempt, 1, 0)
            assert b.send(p) is None and any(i == 0x420 + unit for i, _ in b.tx)
            assert b.send(request(b"BOOT", 0, UID)) is None and not b.reset
            b.rx.append(struct.pack("<II32s", (0x430 + unit) << 18, 0x3D0000, p))
            b.run()
        assert b.send(request(b"BOOT", 0, UID, 0)) is None and not b.reset
        assert b.send(request(b"BOOT", 0, bytes(12))) is None and not b.reset
        assert b.send(request(b"BOOT", 0, UID)) is None and b.reset
    b = Board(unit, b.flash())
    b.run()
    assert b.transfer(b.old) == (0, zlib.crc32(b.old))
    b.verify_flash(b.old)
    b = Board(unit, b.flash())
    b.start_app()
    b.legacy_subscription()
    b.advance(290)
    check_old(b, boot + 3)
    print(f"ID {unit}: legacy -> V3 -> V3 -> legacy, UID, boot, reserved pages and telemetry OK")


def drive_roundtrip(unit):
    """Real R6 -> local CAN application -> R6 via the resident loader."""
    folder = ROOT / "releases/drive-v3-can-20261223-r6"
    key = "artifacts/drive_v3_can_g474.bin"
    old = (folder / key).read_bytes()
    manifest = json.loads((folder / "manifest.json").read_text())
    assert hashlib.sha256(old).hexdigest() == manifest["artifacts"][key]["sha256"]
    seed = Board(unit)
    seed.u.mem_write(seed.base, old.ljust(65536, b"\xff"))
    seed.u.mem_write(seed.meta, seed.record(old))
    b = Board(unit, seed.flash())
    for boot, image in enumerate((old, seed.app, old), 186):
        if boot > 186:
            b.run()
            assert b.transfer(image) == (0, zlib.crc32(image))
            b.verify_flash(image)
            b = Board(unit, b.flash())
        b.start_app()
        b.advance(525)
        ident = next(v for i, v in reversed(b.tx) if i == 0x400 + unit)
        assert struct.unpack_from("<QI", ident) == (boot, struct.unpack_from("<I", image, 0x21c)[0])
        if boot < 188:
            assert b.send(request(b"BOOT", 0, UID)) is None and b.reset
            b = Board(unit, b.flash())
    print(f"ID {unit}: R6 -> candidate -> R6 OK")


def failures(unit):
    b = Board(unit)
    b.run()
    assert b.transfer(b.app, crc=1)[0] == 6 and b.flash() == b.start_image
    b = Board(unit)
    b.run()
    bad = b.app[:512] + bytes(16) + b.app[528:]
    assert b.transfer(bad)[0] == 7 and b.flash() == b.start_image
    b = Board(unit)
    b.run()
    # Disconnect before DONE. Old image and metadata are still bootable.
    assert b.send(request(b"BEGN", len(b.app), UID)) == (0, 0)
    assert b.send(request(b"DATA", 16, b.app[16:32]))[0] == 5
    assert b.send(request(b"DATA", 0, b.app[:16])) == (0, 16)
    assert b.flash() == b.start_image
    # Missing valid marker after an interrupted install: no jump even after 2 s.
    b = Board(unit)
    b.u.mem_write(b.meta + 8, b"\xff" * 8)
    b.run()
    b.time_ms(2000)
    b.run(2)
    assert b.word(VTOR) != b.base and b.send(request(b"INFO")) == (0, 1)
    assert b.transfer(b.app) == (0, zlib.crc32(b.app))
    b.verify_flash(b.app)
    if b.odom:
        b = Board(unit, b.flash())
        b.imu_ok = False
        b.start_app()
        b.advance(320)
        assert any(i == 0x6C4 and v[-1] != 0 for i, v in b.tx)
        assert not any(i in range(0x300, 0x304) for i, _ in b.tx)
        assert b.send(request(b"BOOT", 0, UID)) is None and b.reset
    print(f"ID {unit}: CRC, target marker, interruption and loader recovery OK")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    for target in (1, 2, 3, 4):
        field_cycle(target)
        if target <= 3:
            drive_roundtrip(target)
    failures(1)
    failures(4)
