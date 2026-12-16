#!/usr/bin/env python3
"""Execute the upper F405 loader and monitor in Unicorn 2 with simulated CAN/Flash.
Timing, electrical behaviour and power loss still need separate hardware tests.
"""

import struct
import sys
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
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M4

BASE, APP, META = 0x08000000, 0x08010000, 0x0800C000
RAM, RCC, FC = 0x20000000, 0x40023800, 0x40023C00
C1, C2 = 0x40006400, 0x40006800
A, B, C = 0x40020000, 0x40020400, 0x40020800
UID = bytes(range(1, 13))
DWT = 0xE0001004
if not __debug__:
    raise RuntimeError("run without -O")
build = Path(sys.argv[1])
loader = (build / "upper_boot_f405.bin").read_bytes()
image = (build / "upper_monitor_f405.bin").read_bytes()
tag = int((build / "upper_can_build_id.txt").read_text()[:8], 16)


def wire(data):
    return data + struct.pack("<I", zlib.crc32(data))[:3]


class Board:
    def __init__(self, flash=None):
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_MCLASS | UC_MODE_THUMB)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        for a, n in (
            (BASE, 0x100000),
            (RAM, 0x20000),
            (RCC & 0xFFFF0000, 0x10000),
            (0x40000000, 0x10000),
            (0x1FFF7000, 4096),
            (0xE0000000, 0x100000),
        ):
            u.mem_map(a, n)
        u.mem_write(
            BASE, flash if flash else loader.ljust(16384, b"\xff") + b"\xa5" * (0x100000 - 16384)
        )
        u.mem_write(0x1FFF7A10, UID)
        for a, v in (
            (0xE0042000, 0x413),
            (0x1FFF7A20, 1024 << 16),
            (FC + 20, 0x0FFFAAED),
            (RCC, 3),
            (C + 16, 4),
        ):
            self.put(a, v)
        self.rx = deque()
        self.tx = []
        self.motor = []
        self.erases = []
        self.cycles = 0
        self.now_step = 20
        self.idle = 0
        self.reset = False
        self.corrupt = False
        self.done = {C1: 0, C2: 0}
        u.hook_add(UC_HOOK_MEM_READ, self.read, begin=0x40000000, end=0x4002FFFF)
        u.hook_add(UC_HOOK_MEM_READ, self.read, begin=DWT, end=DWT)
        u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=0x40000000, end=0x4002FFFF)
        u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=BASE, end=BASE + 0xFFFFF)
        u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=0xE000ED0C, end=0xE000ED0C)
        u.reg_write(UC_ARM_REG_SP, self.get(BASE))
        u.reg_write(UC_ARM_REG_PC, self.get(BASE + 4))
        self.run()

    def put(self, a, v):
        self.u.mem_write(a, struct.pack("<I", v))

    def get(self, a):
        return struct.unpack("<I", self.u.mem_read(a, 4))[0]

    def read(self, u, k, a, n, v, ctx):
        if a == RCC:
            r = self.get(a)
            self.put(a, (r & ~0x2020002) | ((r & 0x1010001) << 1))
        elif a == RCC + 8:
            r = self.get(a)
            self.put(a, (r & ~12) | ((r & 3) << 2))
        elif a == DWT:
            self.cycles = (self.cycles + self.now_step * 48) & 0xFFFFFFFF
            self.put(a, self.cycles)
            if (
                getattr(self, "c610", False)
                and self.cycles >= self.next_c610
                and not self.get(C2 + 12) & 3
            ):
                pair = getattr(self, "pair", False)
                self.next_c610 = self.cycles + (24000 if pair else 48000)
                if pair and self.toggle and self.ids[8] == 1:
                    ident = self.ids[7]
                    frame = bytes.fromhex("0123247ff7ff1c18")
                    if self.enabled:
                        frame = bytes([0x11]) + frame[1:]
                else:
                    ident = 0x201
                    frame = bytes.fromhex("0ec40000fffe0000")
                self.toggle = not getattr(self, "toggle", False)
                self.u.mem_write(C2 + 0x1B0, struct.pack("<II8s", ident << 21, 8, frame))
                self.put(C2 + 12, 1)
        elif a in (C1 + 4, C2 + 4):
            self.put(a, self.get(a - 4) & 1)
        elif a in (C1 + 8, C2 + 8):
            self.put(a, (7 << 26) | self.done[a - 8])
        elif a == FC + 12:
            self.put(a, 0)
        elif a == C1 + 12:
            if self.rx:
                self.put(a, 1)
                u.mem_write(C1 + 0x1B0, self.rx[0])
            else:
                self.put(a, 0)
                if not self.idle:
                    self.wait = True
                    u.emu_stop()
                else:
                    self.idle -= 1

    def write(self, u, k, a, n, v, ctx):
        if a == 0xE000ED0C:
            assert v == 0x05FA0004
            self.reset = True
            u.emu_stop()
        elif a in (A, B, C):
            forbidden = {A: (6, 7, 8), B: (6,), C: tuple(range(6))}
            assert not any((v >> (2 * i)) & 3 for i in forbidden[a])
        elif a == C1 + 12 and v == 32:
            self.rx.popleft()
        elif a == C2 + 12 and v == 32:
            # RFOM is self clearing; bit 5 does not indicate queued data.
            pass
        elif a in (C1 + 8, C2 + 8) and v == 1:
            self.done[a - 8] = 0
        elif a in (C1 + 0x180, C2 + 0x180):
            base = a - 0x180
            self.done[base] = 3
            assert v & 7 == 1
            data = bytes(u.mem_read(a + 8, self.get(a + 4)))
            if base == C1:
                assert v >> 21 == 0x6D5 and len(data) == 8
                self.tx.append(data)
            else:
                if hasattr(self, "dm"):
                    assert v >> 21 == 0x7FF
                    self.dm(data)
                    return
                assert v >> 21 == 0x7FF and len(data) == 4
                assert data[1:3] == b"\0\x33" and data[3] in (7, 8) and 1 <= data[0] <= 15
                self.motor.append(data)
        elif a == FC + 16 and v & 0x10000:
            sector = (v >> 3) & 15
            start, length = {3: (META, 16384), 4: (APP, 65536)}[sector]
            self.erases.append(sector)
            u.mem_write(start, b"\xff" * length)
        elif BASE <= a < BASE + 0x100000:
            assert n == 4 and a % 4 == 0 and (META <= a < META + 16 or APP <= a < APP + 65536)
            assert self.get(a) == 0xFFFFFFFF and self.get(FC + 16) & 1
            if self.corrupt and a == APP + 16:
                self.put(APP + 12, 0)

    def run(self):
        self.wait = False
        self.u.emu_start(self.u.reg_read(UC_ARM_REG_PC) | 1, 0, count=4000000)
        assert self.wait or self.reset, hex(self.u.reg_read(UC_ARM_REG_PC))
        assert not self.get(RAM + 12)

    def advance(self, loops=15):
        self.idle = loops
        self.now_step = 1000
        self.run()
        self.now_step = 20

    def issue(self, op, arg=0, body=UID, token=77, bad=False, ident=0x6B5):
        pkt = wire(struct.pack("<4sII16s4s", op, token, arg, body, b"UPD1"))
        if bad:
            pkt = pkt[:-1] + bytes([pkt[-1] ^ 1])
        self.tx.clear()
        for i in range(5):
            self.rx.append(struct.pack("<IIB7s", ident << 21, 8, 0xE0 + i, pkt[7 * i : 7 * i + 7]))
        self.run()
        if not self.tx:
            return None
        assert [f[0] for f in self.tx] == list(range(0xE0, 0xE5))
        msg = b"".join(f[1:] for f in self.tx)
        assert msg == wire(msg[:32]) and msg[4:12] == struct.pack("<I4s", token, op)
        if msg[:4] == b"UPA1":
            assert msg[20:32] == UID
            return struct.unpack_from("<II", msg, 12)
        assert msg[:4] == b"UMN1"
        return struct.unpack_from("<5I", msg, 12)

    def install(self, app, crc=None):
        if crc is None:
            crc = zlib.crc32(app)
        assert self.issue(b"BEGN", len(app), UID + struct.pack("<I", crc)) == (0, 0)
        assert self.issue(b"DATA", 16, app[16:32])[0] == 5
        for i in range(0, len(app), 16):
            b = app[i : i + 16].ljust(16, b"\xff")
            assert self.issue(b"DATA", i, b) == (0, min(i + 16, len(app)))
            if i == 0:
                assert self.issue(b"DATA", 0, b) == (0, 16)
        return self.issue(b"DONE", len(app))[0]

    def flash(self):
        return bytes(self.u.mem_read(BASE, 0x100000))


b = Board()
assert b.get(RAM) == 0x55424F54 and not b.get(RCC + 0x40) & (1 << 26)
assert b.issue(b"INFO") == (0, 1)
assert b.issue(b"INFO", bad=True) is None and b.issue(b"INFO", ident=0x6B4) is None
assert b.issue(b"BEGN", len(image), b"X" * 16)[0] == 2
assert b.issue(b"BEGN", 65537)[0] == 3
assert b.install(image, 0) == 6 and not b.erases
other = (build / "odom_can_f405.bin").read_bytes()
b = Board()
assert b.install(other) == 7 and not b.erases
b = Board()
b.corrupt = True
assert b.install(image) == 8 and b.flash()[0xC008:0xC010] == b"\xff" * 8
b = Board(b.flash())
b.advance(800)
assert b.get(RAM) == 0x55424F54
print("PASS invalid UID/length/CRC/ODOM/fragment, failed readback stays in loader")
before = b.flash()
assert b.install(image) == 0
assert b.issue(b"DONE", len(image)) == (0, zlib.crc32(image)) and b.erases == [3, 4]
assert b.issue(b"RUN!", len(image), bytes(12)) is None and not b.reset
b.issue(b"RUN!", len(image))
assert b.reset and not b.motor
flash = b.flash()
meta = struct.pack("<II8s", len(image), zlib.crc32(image), b"DSDUPR01")
assert (
    flash
    == before[:0xC000] + meta.ljust(16384, b"\xff") + image.ljust(65536, b"\xff") + before[0x20000:]
)
print("PASS upload, repeated DATA/DONE, RUN UID, sectors 3+4 only")
b = Board(flash)
b.advance(800)
assert b.get(RAM) == 0x554D4F4E and b.get(0xE000ED08) == APP
assert b.issue(b"PING")[0] == tag and b.issue(b"PING", body=bytes(12)) is None
assert b.issue(b"LIMT", 2) == (4, 4, 0, 0, 2)
assert b.issue(b"ZPOS")[4] == 0x44 and not b.motor
b.put(C + 16, 0)
b.advance()
assert b.issue(b"LIMT", 2) == (0, 0, 0, 1, 2)
b.put(C + 16, 4)
b.advance()
assert b.issue(b"LIMT", 2) == (4, 4, 1, 1, 2)
b.u.mem_write(C2 + 0x1B0, struct.pack("<II8s", 0x201 << 21, 8, b"12345678"))
b.put(C2 + 12, 1)
b.advance()
assert b.issue(b"STAT")[1] == 1 and b.issue(b"SLOT")[0] == 0x80201
assert b.issue(b"DMRD", (9 << 16) | 1)[0] == 0 and not b.motor
b.advance(200)
assert b.issue(b"DMRD", (7 << 16) | 1)[0] == 1
assert b.issue(b"DMRD", (8 << 16) | 1)[0] == 0 and b.motor == [bytes.fromhex("01003307")]
b.issue(b"BOOT", body=bytes(12))
assert not b.reset
b.issue(b"BOOT")
assert b.reset
print("PASS app boot, PING, GPIO, J401 RX, only requested DM read, reset to loader")


def test_z_setup():
    setup = (build / "upper_z_setup_f405.bin").read_bytes()
    z_tag = int((build / "upper_z_build_id.txt").read_text()[:8], 16)
    meta = struct.pack("<II8s", len(setup), zlib.crc32(setup), b"DSDUPR01")
    trial = flash[:0xC000] + meta.ljust(0x4000, b"\xff") + setup.ljust(65536, b"\xff") + flash[0x20000:]
    for case in (
        "normal",
        "c610",
        "pair",
        "active",
        "arbitration",
        "no_ack",
        "moving",
        "unknown",
        "boot_announcement",
        "recent_frame",
        "no_echo",
        "collision",
        "absent",
        "wrong_master",
        "wrong_target",
        "late",
        "reject",
        "no_save_ack",
        "wrong_token",
    ):
        z = Board(trial)
        z.advance(850)
        assert z.issue(b"PING")[0] == z_tag and not z.motor
        cfg = {7: 5 if case == "wrong_master" else 0, 8: 1}
        stored = []

        def dm(data, z=z, case=case, cfg=cfg, stored=stored):
            address, _, op, reg = data[:4]
            if case == "arbitration" and not hasattr(z, "lost_once"):
                z.lost_once = True
                z.done[C2] = 5
                return
            if case == "no_ack":
                z.done[C2] = 9
                return
            z.motor.append(data)
            if case == "absent" or (cfg[8] != address and case != "collision"):
                return
            if op == 0x55:
                assert data in (bytes.fromhex("0100550712000000"), bytes.fromhex("0100550802000000"))
                if case != "reject":
                    cfg[reg] = data[4]
                if case == "no_echo":
                    return
            if op == 0xAA:
                assert data == bytes.fromhex("0200aa01") and cfg == {7: 18, 8: 2} and not stored
                stored.append(cfg.copy())
                if case == "no_save_ack":
                    return
                payload = data
            else:
                assert op in (0x33, 0x55) and reg in (7, 8)
                payload = struct.pack("<BBBBI", cfg[8], 0, 0x33, reg, cfg[reg])
            z.u.mem_write(C2 + 0x1B0, struct.pack("<II8s", cfg[7] << 21, len(payload), payload))
            z.put(C2 + 12, 1)

        z.dm = dm
        key = UID + b"Z012"
        assert z.issue(b"ZREP", body=key)[:4] == (0, 0, 0, 0) and not z.motor
        assert z.issue(b"ZCHK", 0x120002, body=UID) is None and not z.motor
        if case == "wrong_target":
            assert z.issue(b"ZCHK", 0x120002, body=bytes(12) + b"Z012") is None and not z.motor
            continue
        if case in ("c610", "pair", "active"):
            z.pair = case in ("pair", "active")
            z.toggle = False
            z.ids = cfg
            z.enabled = case == "active"
            z.c610 = True
            z.next_c610 = 0
            z.advance(25)
        if case in ("moving", "unknown"):
            z.u.mem_write(
                C2 + 0x1B0,
                struct.pack(
                    "<II8s",
                    (0x201 if case == "moving" else 0x125) << 21,
                    8,
                    bytes.fromhex("0100010000000000"),
                ),
            )
            z.put(C2 + 12, 1)
            z.advance(40)
        if case in ("boot_announcement", "recent_frame"):
            z.u.mem_write(C2 + 0x1B0, struct.pack("<II8s", 0, 8, bytes.fromhex("0100000000000000")))
            z.put(C2 + 12, 1)
            z.advance()
            assert z.issue(b"STAT")[1] == 1
            assert z.issue(b"SLOT", 0)[0] == 0x80000
            if case == "boot_announcement":
                z.advance(1200)
        challenge = z.issue(b"ZCHK", 0x120002, body=key)[0]
        if case in ("recent_frame", "moving", "unknown", "active", "no_ack"):
            assert not challenge and not z.motor
            continue
        if case in ("absent", "wrong_master", "collision"):
            assert not challenge and all(d[2] == 0x33 for d in z.motor)
            continue
        assert challenge and not stored
        if case == "late":
            z.advance(2300)
        response = z.issue(b"ZSET", challenge + (case == "wrong_token"), body=key)
        if case in ("normal", "no_echo", "boot_announcement", "c610", "pair", "arbitration"):
            assert response[:4] == (1, 12, 14, 4 if case == "no_echo" else 7), response
            assert len(stored) == 1 and stored[0] == {7: 18, 8: 2}
        elif case == "no_save_ack":
            assert not response[0] and response[1] == 9 and len(stored) == 1
        else:
            assert not response[0] and not stored and cfg[8] == 1, (case, response)
        if case == "c610":
            assert z.issue(b"STAT")[1] > 250
        count = len(z.motor)
        assert not z.issue(b"ZSET", challenge, body=key)[0]
        assert not z.issue(b"ZCHK", 0x120002, body=key)[0]
        assert len(z.motor) == count and not z.erases
        assert z.issue(b"ZREP", body=key) == response
        z.issue(b"BOOT")
        assert z.reset
    print("PASS Z only: 19 cases, ID 1/0 to 2/18, challenge, single save, guarded failures")


if (build / "upper_z_setup_f405.bin").exists():
    test_z_setup()
