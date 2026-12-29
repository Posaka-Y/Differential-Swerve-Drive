"""Offline field updater -> host-bin/3 -> real CentralApp -> emulated STM32 binaries."""

import struct
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from test_v3_can_arm import UID, VTOR, Board

from tools.firmware_v3 import images
from tools.firmware_v3.client import Relay


class SimPort:
    """An in-process serial endpoint. The test binary uses stdin/stdout only."""

    def __init__(self, unit, central_tag, initial=None):
        self.unit = unit
        self.us = 0
        self.received = bytearray()
        self.chip = Board(unit)
        if initial:
            self.chip.run()
            assert self.chip.transfer(initial.data) == (0, zlib.crc32(initial.data))
            self.chip = Board(unit, self.chip.flash())
        self.start_app()
        self.in_loader = False
        self.drop_data = True
        self.p = subprocess.Popen(
            [
                str(ROOT / "central_firmware/build/host/central_service_test"),
                "--pipe",
                f"{central_tag:08x}",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )

    def start_app(self):
        self.chip.start_app()
        self.app_us = self.us
        self.app_ticks = self.chip.ticks
        self.learning = False
        self.ready = False

    def close(self):
        self.p.stdin.close()
        self.p.stdout.close()
        assert self.p.wait(timeout=3) == 0

    def clock(self):
        return self.us * 1e-6

    @property
    def in_waiting(self):
        return len(self.received)

    def _central(self, bus=0, ident=0, data=b""):
        self.p.stdin.write(struct.pack("<QBHH", self.us, bus, ident, len(data)) + data)
        self.p.stdin.flush()
        out = []
        while True:
            kind = self.p.stdout.read(1)
            if kind == b"\xff":
                break
            assert kind
            i, n = struct.unpack("<HH", self.p.stdout.read(4))
            payload = self.p.stdout.read(n)
            assert len(payload) == n
            if kind == b"\0":
                self.received.extend(payload)
            else:
                out.append((kind[0], i, payload))
        for item in out:
            self._can(*item)

    def _can(self, bus, ident, data):
        b = self.chip
        if bus == 1 and ident in (0x380, 0x626):
            if ident == 0x380:
                assert not data[7] & 1
            return
        if b.odom:
            assert bus == 1 and ident == 0x6B4 and len(data) == 8
            b.rx.append(struct.pack("<II8s", ident << 21, 8, data))
        else:
            assert bus == 3 and ident in (0x410 + self.unit, 0x6A0 + self.unit)
            b.rx.append(
                struct.pack("<II", ident << 18, 0x300000 | ({8: 8, 32: 13}[len(data)] << 16)) + data
            )
        b.run()
        if b.reset:
            self.in_loader = not self.in_loader
            self.chip = Board(self.unit, b.flash())
            if self.in_loader:
                self.chip.run()
            else:
                self.start_app()
        self.deliver()

    def deliver(self):
        b = self.chip
        tx, b.tx = b.tx, []
        if self.drop_data and self.in_loader:
            raw = b"".join(d[1:] if b.odom else d for _, d in tx)
            if raw[8:12] == b"DATA":
                self.drop_data = False
                return
        for ident, payload in tx:
            if b.odom and ident == 0x302:
                self.learning |= not payload[6] & 4
                self.ready |= payload[6] == 13  # valid, bias learned, stationary
            self._central(1 if b.odom else 3, ident, payload)

    def write(self, data):
        self._central(data=data)
        return len(data)

    def read(self, n):
        self.us += 1000
        self._central()
        if self.in_loader:
            self.chip.time_ms(1)
            self.chip.run(1)
            if self.chip.word(VTOR) == self.chip.base:
                self.in_loader = False
                self.auto_boot_us = self.us
        elif self.chip.odom:
            # The legacy fragmented stream polls the TX mailbox between samples.
            deadline = self.app_ticks + (self.us - self.app_us) * 48
            for _ in range(32):  # DWT advances at least 35 us per poll
                if self.chip.ticks >= deadline:
                    break
                self.chip.run(1)
            assert self.chip.ticks >= deadline
        else:
            self.chip.advance(1)
        self.deliver()
        data = bytes(self.received[:n])
        del self.received[:n]
        return data


def imu_recovery(candidate, relay_id):
    central = images.read_image(relay_id)
    old = images.read_image(images.LEGACY_ODOM)
    new = images.read_image(candidate)
    port = SimPort(4, central.tag)
    try:
        loader = Board(4)
        loader.run()
        assert loader.transfer(new.data)[0] == 0
        port.chip = Board(4, loader.flash())
        port.chip.imu_ok = False
        port.start_app()
        relay = Relay(port, 4, central.tag, 1000, clock=port.clock)
        relay.open()
        try:
            relay.identify(new)
        except ValueError as exc:
            assert "IMU self-test" in str(exc)
        else:
            raise AssertionError("faulted IMU passed ordinary identification")
        result = relay.install(old, UID, new, lambda *_args, **_kwargs: None, failed_imu=True)
        assert result.tag == old.tag
        relay.close()
        print("ID 4: failed V3 IMU rejected by normal path, explicit legacy recovery OK")
    finally:
        port.close()


class TracedRelay(Relay):
    def send(self, op, *args, **kwargs):
        if op == b"RUN!":
            self.runs.append(self.clock())
        return super().send(op, *args, **kwargs)


def reboot_drive(port, relay, expected):
    chip = port.chip
    chip.advance(525)
    boot = next(struct.unpack_from("<Q", d)[0] for i, d in chip.tx if i == 0x401)
    # Let a PREPARE expire without ever granting motor permission.
    chip.send(struct.pack("<QQQII", 1, 1, boot, 1, 0))
    chip.advance(5100)
    chip.tx.clear()
    before = chip.flash()
    writes = chip.writes.copy()
    events = {}

    def log(phase, **fields):
        events[phase] = port.us, fields

    result = relay.reboot_drive(expected, UID, log)
    assert events["old_hello"][1] == dict(tag="ec29cbb6", boot=boot, errors=1 << 10)
    elapsed = port.auto_boot_us - events["boot_sent"][0]
    assert 0 < elapsed <= 1600000 and not relay.runs
    assert result.tag == expected.tag and result.boot == boot + 1 and not result.errors
    assert chip.reset and not chip.erased and chip.writes == writes
    # Board checks VTOR on every write. Only the restarted app appends a boot record.
    new = port.chip
    start = writes[-1] + 4
    assert not new.erased and new.writes == list(range(start, start + 16, 4))
    assert new.start_image == before
    print(f"ID 1: ec29cbb6 timeout cleared, boot {boot} -> {result.boot}, "
          f"auto-boot {elapsed / 1000:g} ms, no erase, only 16-byte app boot journal written")


def run(unit, relay_id=images.CENTRAL_R8):
    dated = relay_id != images.CENTRAL_R8
    central = images.read_image(relay_id)
    previous = images.read_image(images.LEGACY_ODOM if unit == 4 else images.LEGACY_DRIVE)
    candidate = images.read_image(images.ODOM_100HZ_R4 if unit == 4 else images.DRIVE)
    if dated:
        previous = images.read_image(images.ODOM_DEV2 if unit == 4 else images.DRIVE_DEV7_A)
        candidate = images.read_image(images.ODOM_20261221 if unit == 4 else images.DRIVE_20261221)
    if relay_id == images.CENTRAL_20261221_R3:
        previous = images.read_image(images.DRIVE_20261221)
        candidate = images.read_image(images.DRIVE_20261221_R2)
    if relay_id == images.CENTRAL_20261221_R8:
        previous = images.read_image(images.DRIVE_20261221_R2)
        candidate = images.read_image(images.DRIVE_20261221_R3)
    if relay_id == images.CENTRAL_20261221_R10:
        previous = images.read_image(images.DRIVE_20261221_R3)
        candidate = images.read_image(images.DRIVE_20261221_R4)
    if relay_id == images.CENTRAL_20261221_R11:
        previous = images.read_image(images.DRIVE_20261221_R4)
        candidate = images.read_image(images.DRIVE_20261221_R5)
    if relay_id != images.CENTRAL_DEV9:
        assert struct.pack("<I", candidate.tag) in central.data
    print(f"relay {central.tag:08x}, ID {unit}")
    port = SimPort(unit, central.tag, previous if dated else None)
    try:
        if dated:
            if unit == 4 or relay_id == images.CENTRAL_20261221_R11:
                assert candidate.data == port.chip.app, "build differs from packaged candidate"
            steps = ((previous, candidate), (candidate, previous), (previous, candidate))
        elif unit == 4:
            prior = images.read_image(images.ODOM_50HZ)
            first = images.read_image(images.ODOM_100HZ_R1)
            second = images.read_image(images.ODOM_100HZ_R2)
            installed = images.read_image(images.ODOM_100HZ_R3)
            steps = (
                (previous, prior),
                (prior, first),
                (first, second),
                (second, installed),
                (installed, candidate),
                (candidate, installed),
                (installed, second),
                (second, first),
                (first, prior),
                (prior, previous),
            )
        else:
            steps = ((previous, candidate), (candidate, previous))
        for i, (source, target) in enumerate(steps):
            relay = TracedRelay(port, unit, central.tag, 1000 + i * 2000, clock=port.clock)
            relay.runs = []
            events = []
            relay.open()
            if not i and unit == 1 and relay_id == images.CENTRAL_20261221_R3:
                reboot_drive(port, relay, source)
            result = relay.install(
                target, UID, source, lambda phase, log=events, **kwargs: log.append(phase)
            )
            relay.close()
            assert events == ["old_hello", "loader_verified", "flash_verified", "application_hello"]
            assert result.tag == target.tag and port.chip.word(VTOR) == port.chip.base
            assert port.chip.u.mem_read(port.chip.base, len(target.data)) == target.data
            if target.release == images.ODOM_20261221:
                elapsed = port.clock() - relay.runs[0]
                print("ODOM RUN! offsets", [round(t-relay.runs[0], 3) for t in relay.runs],
                      "ready", round(elapsed, 3))
                assert port.learning and port.ready and len(relay.runs) == 2
                assert 1750 <= round(1000 * (relay.runs[1] - relay.runs[0])) <= 1752
                assert 2 <= elapsed < 8
            if not i:
                assert relay.retries["DATA"] == 1
            print(
                f"ID {unit}: {source.tag:08x} -> {result.tag:08x}, boot {result.boot}, retries {dict(relay.retries)}"
            )
    finally:
        port.close()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    for node in (1, 2, 3, 4):
        run(node)
        run(node, images.CENTRAL_DEV9)
        run(node, images.CENTRAL_20261221)
        if node != 4:
            run(node, images.CENTRAL_20261221_R3)
            run(node, images.CENTRAL_20261221_R8)
            run(node, images.CENTRAL_20261221_R10)
            run(node, images.CENTRAL_20261221_R11)
    imu_recovery(images.ODOM_100HZ_R4, images.CENTRAL_R8)
    imu_recovery(images.ODOM_20261221, images.CENTRAL_20261221)
