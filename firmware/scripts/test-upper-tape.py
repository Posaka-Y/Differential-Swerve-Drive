#!/usr/bin/env python3
"""Run actual upper J801 code with simulated timer, pin sampling and DMA completion."""

import runpy
import struct
import zlib
from pathlib import Path

from unicorn import UC_HOOK_MEM_READ

m = runpy.run_path(str(Path(__file__).with_name("test-upper-arm.py")))
Board = m["Board"]
build = m["build"]
UID = m["UID"]
A = m["A"]
B = m["B"]
RCC = m["RCC"]
TIM = 0x40000400
DMA = 0x40026000
S2 = DMA + 0x40
image = (build / "upper_tape_f405.bin").read_bytes()
tag = int((build / "upper_tape_build_id.txt").read_text()[:8], 16)
meta = struct.pack("<II8s", len(image), zlib.crc32(image), b"DSDUPR01")
flash = (
    m["flash"][:0xC000] + meta.ljust(16384, b"\xff") + image.ljust(65536, b"\xff") + m["flash"][0x20000:]
)
KEY = UID + b"LT01"


class Tape(Board):
    def __init__(self, mode):
        self.mode = mode
        self.txframes = []
        self.pending = None
        self.samples = 0
        self.enable = False
        self.was_enabled = False
        super().__init__(flash)
        self.u.hook_add(UC_HOOK_MEM_READ, self.dma, begin=DMA, end=DMA + 0x60)
        self.u.hook_add(UC_HOOK_MEM_READ, self.pins, begin=A + 16, end=A + 16)
        self.advance(850)
        assert self.issue(b"PING")[0] == tag
        assert self.report() == (0, 0, 0, 0, 0)
        assert not self.motor and not self.enable and not self.txframes

    def write(self, u, k, a, n, v, ctx):
        if a == A:
            assert not (v >> 16) & 3
            v &= ~(15 << 12)
        elif a == A + 24:
            if v & 128:
                assert self.get(A) >> 12 & 15 == 6
                assert self.get(A + 32) >> 24 & 15 == 2
                self.enable = self.was_enabled = True
            if v & (128 << 16):
                self.enable = False
        elif a == B:
            assert not (v >> 12) & 3
        elif a == DMA + 8:
            self.put(DMA, 0)
        elif a == TIM and v & 1:
            assert self.enable and not self.pending
            assert self.get(RCC + 0x30) & (1 << 21) and self.get(RCC + 0x40) & 2
            assert self.get(TIM + 0x28) == 0 and self.get(TIM + 0x2C) == 59 and self.get(TIM + 0x20) == 1
            assert self.get(TIM + 0x18) == 0x68 and self.get(TIM + 12) == 256
            assert self.get(S2) == (
                (5 << 25) | (3 << 16) | (1 << 13) | (1 << 11) | (1 << 10) | (1 << 6) | 1
            )
            assert self.get(S2 + 4) == 16000 and self.get(S2 + 8) == TIM + 0x34
            stream = struct.unpack("<16000H", u.mem_read(self.get(S2 + 12), 32000))
            assert set(stream[:1536]) <= {15, 30}
            assert not any(stream[1536:14208]) and not any(stream[-256:])
            assert set(stream[14208:-256]) == {15}
            data = bytes(sum((stream[8 * i + b] == 30) << (7 - b) for b in range(8)) for i in range(192))
            assert sum(data) <= 12 and len([x for x in data if x]) <= 1
            self.txframes.append(data)
            self.pending = self.cycles + 960000
        super().write(u, k, a, n, v, ctx)

    def dma(self, u, k, a, n, v, ctx):
        if not self.pending:
            return
        if self.mode == "dma_error":
            self.put(DMA, 1 << 19)
        if self.cycles >= self.pending and self.mode != "timeout":
            self.put(DMA, 1 << 21)
            self.put(S2 + 4, 0)
            self.pending = None

    def pins(self, u, k, a, n, v, ctx):
        level = self.enable and self.pending and self.samples % 2 == 1
        self.samples += 1
        self.put(A + 16, (128 if self.enable else 0) | (64 if level else 0))

    def report(self):
        return self.issue(b"LOBS", body=KEY)

    def step(self, n):
        self.now_step = 100
        self.idle = n
        self.run()
        self.now_step = 20


for mode in ("normal", "loss", "cancel", "armed_timeout", "dma_error", "timeout", "motor", "duplicate"):
    b = Tape(mode)
    assert b.issue(b"LARM", 1, body=bytes(12) + b"LT01") is None
    assert b.issue(b"LARM", 1, body=UID + b"SV01") is None
    key = b.issue(b"LARM", 1, body=KEY)[0]
    assert key and not b.enable
    b.issue(b"LGO!", key ^ 1, body=KEY)
    assert not b.enable
    if mode == "armed_timeout":
        b.step(3300)
    b.issue(b"LGO!", key, body=KEY)
    if mode == "motor":
        b.u.mem_write(m["C2"] + 0x1B0, struct.pack("<II8s", 0x201 << 21, 8, bytes(8)))
        b.put(m["C2"] + 12, 1)
    if mode == "normal":
        for seq in range(1, 180):
            b.step(165)
            if not b.enable:
                break
            b.issue(b"LKEY", seq, token=key, body=KEY)
        assert len(b.txframes) == 250
        for i, frame in enumerate(b.txframes):
            expect = bytearray(192)
            if 3 <= i < 153 and (i - 3) % 50 < 40:
                expect[(i - 3) // 50] = 12
            if 153 <= i < 249:
                expect[3 * ((i - 153) // 8) + 1] = 8
            assert frame == expect
        assert b.report()[:4] == (3, 250, 216, 13)
    elif mode == "cancel":
        b.step(495)
        b.issue(b"LOFF", body=KEY)
        b.step(180)
        assert b.report()[0] == 4
    else:
        if mode == "duplicate":
            for _ in range(5):
                b.step(140)
                b.issue(b"LKEY", 1, token=key, body=KEY)
        b.step(1150)
        assert b.report()[0] == (6 if mode in ("dma_error", "timeout", "motor") else 5), b.report()
        assert len(b.txframes) <= 10
    assert not b.enable and not b.motor and not b.get(TIM) & 1 and not b.get(S2) & 1
    assert not b.issue(b"LARM", 1, body=KEY)[0]
    print("PASS tape", mode, b.report())
