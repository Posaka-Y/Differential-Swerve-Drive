#!/usr/bin/env python3
"""Run the servo image and bootloader as ARM instructions. TIM1, CAN and time are modelled."""

import itertools
import runpy
import struct
import zlib
from pathlib import Path

from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE

m = runpy.run_path(str(Path(__file__).with_name("test-upper-arm.py")))
Board = m["Board"]
build = m["build"]
UID = m["UID"]
DWT = m["DWT"]
A = m["A"]
C2 = m["C2"]
RCC = m["RCC"]
TIM = 0x40010000
image = (build / "upper_servo_f405.bin").read_bytes()
tag = int((build / "upper_servo_build_id.txt").read_text()[:8], 16)
meta = struct.pack("<II8s", len(image), zlib.crc32(image), b"DSDUPR01")
flash = (
    m["flash"][:0xC000] + meta.ljust(16384, b"\xff") + image.ljust(65536, b"\xff") + m["flash"][0x20000:]
)
KEY = UID + b"SV01"


class Servo(Board):
    def __init__(self):
        self.bursts = []
        self.finish = None
        self.broken = False
        super().__init__(flash)
        self.u.mem_map(TIM, 4096)
        self.u.hook_add(UC_HOOK_MEM_READ, self.timer, begin=TIM, end=TIM + 0x48)
        self.u.hook_add(UC_HOOK_MEM_READ, self.timer, begin=A + 16, end=A + 16)
        self.u.hook_add(UC_HOOK_MEM_WRITE, self.program, begin=TIM, end=TIM + 0x48)
        self.advance(800)
        assert self.issue(b"PING")[0] == tag and self.report()[0] == 0
        assert not self.bursts and not self.motor

    def write(self, u, k, a, n, v, ctx):
        if a == A and v >> 16 & 3:
            assert (v >> 16) & 3 == 2 and self.get(A + 36) & 15 == 1
            assert (self.get(TIM) & 9) == 8 and self.get(TIM + 0x44) == 32768
            v &= ~(3 << 16)
        super().write(u, k, a, n, v, ctx)

    def program(self, u, k, a, n, v, ctx):
        if a == TIM and v & 1:
            assert self.get(RCC + 0x44) & 1
            assert v == 9 and self.get(TIM + 0x28) == 47 and self.get(TIM + 0x2C) == 9999
            assert self.get(TIM + 0x30) == 0 and self.get(TIM + 0x18) == 7 << 4
            assert self.get(TIM + 0x20) == 1 and self.get(TIM + 0x44) == 1 << 15
            assert self.get(A) >> 16 & 3 == 2
            width = 10000 - self.get(TIM + 0x34)
            assert 1400 <= width <= 1600
            assert self.finish is None
            self.bursts.append((self.cycles, width))
            self.finish = self.cycles + 480000
        if a == TIM + 0x44 and not v:
            assert self.finish is None

    def timer(self, u, k, a, n, v, ctx):
        level = 0
        if self.finish is not None:
            if self.cycles >= self.finish:
                self.finish = None
                self.put(TIM, 8)
                self.put(TIM + 0x24, 0)
            else:
                cnt = 10000 - (self.finish - self.cycles) // 48
                self.put(TIM + 0x24, cnt)
                level = int(cnt >= self.get(TIM + 0x34) and not self.broken)
        self.put(A + 16, level << 8)

    def report(self):
        return self.issue(b"SOBS", body=KEY)

    def arm(self, profile=2):
        r = self.issue(b"SARM", profile, body=KEY)
        assert r[0] and r[1:3] == (1, profile)
        return r[0]

    def step(self, count):
        self.idle = count
        self.now_step = 100
        self.run()
        self.now_step = 20

    def stopped(self, expected):
        assert not self.get(TIM) & 1 and not self.get(TIM + 0x44)
        assert not self.get(A) >> 16 & 3 and not self.get(A + 16) & 256
        assert self.report()[0] == expected and not self.motor
        old = len(self.bursts)
        assert not self.issue(b"SARM", 2, body=KEY)[0]
        self.issue(b"SGO!", 1, body=KEY)
        self.step(200)
        assert len(self.bursts) == old


for profile in [1, 2]:
    s = Servo()
    assert not s.issue(b"SARM", 3, body=KEY)[0]
    assert s.issue(b"SARM", 1, body=bytes(12) + b"SV01") is None
    assert s.issue(b"SARM", 1, body=UID) is None
    key = s.arm(profile)
    s.issue(b"SGO!", key, body=KEY, token=78)
    s.issue(b"SGO!", key ^ 1, body=KEY)
    assert not s.bursts
    s.issue(b"SGO!", key, body=KEY)
    for i in range(1, 85):
        s.step(160)
        s.issue(b"SKEY", i, token=key, body=KEY)
        if s.finish is None:
            break
    s.stopped(3)
    widths = [b[1] for b in s.bursts]
    assert len(widths) == (45 if profile == 1 else 240)
    assert s.report()[2] == len(widths) * 65537
    assert widths[0] == widths[-1] == 1500
    if profile == 2:
        assert (min(widths), max(widths)) == (1400, 1600)
        assert max(abs(a - b) for a, b in itertools.pairwise(widths)) == 4
    else:
        assert set(widths) == {1500}
    print("PASS finite waveform", len(widths), "pulse width", min(widths), max(widths))
for mode in ("expired", "lost", "stop", "stale", "reboot", "motor", "pin", "wrong-uid", "disarm"):
    s = Servo()
    key = s.arm()
    if mode == "expired":
        s.step(3200)
        s.issue(b"SGO!", key, body=KEY)
        assert not s.bursts
        s.stopped(5)
        continue
    if mode == "disarm":
        s.issue(b"SOFF", body=KEY)
        s.issue(b"SGO!", key, body=KEY)
        assert not s.bursts
        s.stopped(4)
        continue
    if mode == "pin":
        s.broken = True
    s.issue(b"SGO!", key, body=KEY)
    s.step(45)
    if mode == "stop":
        s.issue(b"SOFF", body=KEY)
        s.stopped(4)
    elif mode == "reboot":
        s.issue(b"BOOT")
        assert s.reset and not s.get(TIM + 0x44) and not s.get(TIM) & 1
    elif mode == "motor":
        s.u.mem_write(C2 + 0x1B0, struct.pack("<II8s", 0x201 << 21, 8, bytes(8)))
        s.put(C2 + 12, 1)
        s.step(20)
        s.stopped(6)
    elif mode == "pin":
        s.step(30)
        s.stopped(6)
    else:
        for _ in range(7):
            if mode == "stale":
                s.issue(b"SKEY", 1, token=key, body=KEY)
            if mode == "wrong-uid":
                s.issue(b"SKEY", 1, token=key, body=bytes(12) + b"SV01")
            s.step(150)
        s.stopped(5)
        assert len(s.bursts) <= 14
    print("PASS", mode, len(s.bursts))
