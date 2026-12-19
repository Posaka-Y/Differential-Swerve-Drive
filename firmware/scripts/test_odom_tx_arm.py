"""Run the F405 application with timed bxCAN outcomes, entirely in Unicorn.

The sequences are synthetic. Matching a cumulative counter tuple does not
reconstruct the individual events, bus voltages or timings of a field run.
"""
import hashlib
import struct
from collections import deque

from test_v3_can_arm import Board, CAN, DWT, RAM, ROOT

OLD = ROOT / "releases/odom-v3-can-100hz-20261219-r3/artifacts/odom_v3_can_f405.bin"
R4 = ROOT / "releases/odom-v3-can-100hz-20261219-r4/artifacts/odom_v3_can_f405.bin"
CURRENT = ROOT / "build/canonical-can/odom_v3_can_f405.bin"
OK, ALST, TERR = 3, 5, 9  # RQCP0 plus exactly one completion bit


class Sender(Board):
    def __init__(self, image, script, step_us=35):
        # Install a valid app in simulated Flash, preserving loader and journal.
        seed = Board(4)
        seed.u.mem_write(seed.base, image.ljust(65536, b"\xff"))
        seed.u.mem_write(seed.meta, seed.record(image))
        super().__init__(4, seed.flash())
        self.pending = None
        self.script = deque(script)
        self.attempts = []
        self.step_us = 35
        self.u.mem_write(RAM, b"\xa5" * 256)  # exercise startup clearing of .diagnostic
        self.start_app()
        self.step_us = step_us

    def write(self, u, kind, addr, size, value, opaque):
        super().write(u, kind, addr, size, value, opaque)
        if addr == CAN + 8 and value & 128:
            self.pending = None
        if addr == CAN + 0x180 and 0x300 <= value >> 21 <= 0x303:
            frame = self.tx[-1]
            if not self.attempts or self.attempts[-1][0][1][0] != frame[0]:
                self.attempts.append([])
                self.outcomes = deque(self.script.popleft() if self.script else [])
            self.attempts[-1].append((self.ticks // 48, frame))
            if self.outcomes:
                delay, result = self.outcomes.popleft()
                self.tx_status = None
                self.pending = (self.ticks + delay * 48, result)

    def read(self, u, kind, addr, size, value, opaque):
        if addr == DWT:
            self.ticks += (self.step_us - 35) * 48
        if addr == CAN + 8 and self.pending and self.ticks >= self.pending[0]:
            self.tx_status = self.pending[1]
            self.pending = None
        super().read(u, kind, addr, size, value, opaque)

    def counters(self):
        return struct.unpack("<4H", next(d for i, d in reversed(self.tx) if i == 0x374))

    def faults(self):
        return [struct.unpack("<H6B", d) for i, d in self.tx if i == 0x375]


def scenario(image, persistent=False):
    # Each poll advances DWT by 35 us. First faults are observed at 105 and 385 us.
    # The first five retry successfully. For the other 106, compare
    # assumed success on retry with continued failure of every attempt.
    burst = [(385, ALST)] + ([(35, ALST)] * 3 if persistent else [])
    s = Sender(image, [[(105, ALST)]] * 5 + [burst] * 106)
    s.run(16000)
    assert not s.script and len(s.attempts) >= 180
    assert all(group[0][1] == attempt[1] for group in s.attempts for attempt in group)
    assert bool(s.faults()) == (image != OLD.read_bytes() and bool(s.counters()[3]))
    return s.counters()


def boundaries(image):
    # Resolve the 350 us cutoffs and the 600 us abort to 1 us. DWT is
    # synthetic, so these are firmware branch tests, not measured CAN latency.
    for delay, status, retries in [(349, TERR, 1), (350, TERR, 0),
                                   (349, ALST, 1), (350, ALST, 0)]:
        s = Sender(image, [[(delay, status)]], step_us=1)
        s.run(8000)
        group = s.attempts[0]
        assert len(group) == 1 + retries and group[0][1] == group[-1][1]
        if retries:
            assert group[-1][0] - group[0][0] == delay
        s.step_us = 35
        s.run(8000)
        assert s.counters() == (int(status == ALST), int(status == TERR), retries, 1-retries)
        assert s.faults() == ([] if retries else [(delay, 1, 0x70, status, 0, 0, 0)] * 2)
    # A second failure consumes the slot, even before the deadline.
    for burst, expected, detail in (
        ([(105, ALST)] * 2, (2, 0, 1, 1), 0x64),
        ([(105, TERR), (105, ALST)], (1, 1, 1, 1), 0x64),
        ([(105, ALST), (105, TERR)], (1, 1, 1, 1), 0x64),
        ([(280, ALST), (175, ALST)], (2, 0, 1, 1), 0x64),
        ([(315, ALST), (420, OK)], (1, 0, 1, 1), 0x34),
    ):
        s = Sender(image, [burst])
        s.run(9000)
        assert s.counters() == expected and len(s.attempts[0]) == 1 + expected[2]
        assert all(f == s.attempts[0][0][1] for _, f in s.attempts[0])
        assert [f[2] for f in s.faults()] == ([detail] * 2 if detail else [])
        if detail == 0x34:
            assert s.tx_cancels == 1 and 600 <= s.faults()[0][0] < 670


def fault_retention(image):
    # The first lost frame is YAW. A later IMU timeout and a second failed
    # epoch must neither overwrite it nor cause a delayed replay.
    s = Sender(image, [[], [(455, ALST)], [(1000, OK)], [], [(455, ALST)]])
    s.run(16000)
    assert s.counters() == (2, 0, 0, 3)
    assert s.faults() == [(455, 1, 0x71, ALST, 0, 0, 0)] * 3
    assert all(len(group) == 1 for group in s.attempts)
    assert [group[0][1][0] for group in s.attempts[:8]] == [0x300, 0x301, 0x303, 0x302] * 2
    # Seed the SRAM counters near a wire wrap. No 65536 -> 0 false pass.
    for i in range(40, 44):
        s.word(RAM + i*4, 65536)
    s.run(8300)
    assert s.counters() == (65535,) * 4
    for state in (1, 2, 4):  # error warning, passive, bus off
        s = Sender(image, [[(105, ALST)]])
        s.word(CAN + 0x18, 0x51320030 | state)
        s.run(530)
        if state == 4:
            assert not s.attempts
        else:
            assert len(s.attempts[0]) == 1
        s.word(CAN + 0x18, 0)
        s.run(8500)
        assert s.counters()[3] and len(s.faults()) >= 2
        assert set(s.faults()) == {(0 if state == 4 else 105, 1, 0x20,
                                    0 if state == 4 else ALST, 0x30 | state, 0x32, 0x51)}
        assert s.attempts[-1][0][1][0] in range(0x300, 0x304)


def main():
    old = OLD.read_bytes()
    assert hashlib.sha256(old).hexdigest() == "a296b69fd494c20521a61578b1cb5387a0a47f85b7dcefaf3de244ebe102cc1e"
    image = CURRENT.read_bytes()
    for name, binary in (("r3", old), ("r4", R4.read_bytes()), ("source", image)):
        isolated = scenario(binary)
        continued = scenario(binary, persistent=True)
        print(name, "assumed next success", isolated, "continued failures", continued, flush=True)
        assert isolated == ((111, 0, 111, 0) if name == "r4" else (111, 0, 5, 106))
        assert continued[3] == 106
    boundaries(image)
    fault_retention(image)
    print("F405 bounded retries, abort, bus state, first loss and saturation OK")


if __name__ == "__main__":
    main()
