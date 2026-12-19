"""Offline field updater -> host-bin/3 -> real CentralApp -> emulated STM32 binaries."""

import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from test_v3_can_arm import UID, VTOR, Board

from tools.firmware_v3 import images
from tools.firmware_v3.__main__ import local_application
from tools.firmware_v3.client import Relay


class SimPort:
    """An in-process serial endpoint. The test binary uses stdin/stdout only."""

    def __init__(self, unit, central_tag):
        self.unit = unit
        self.us = 0
        self.received = bytearray()
        self.chip = Board(unit)
        self.chip.start_app()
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
                self.chip.start_app()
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
        elif self.chip.odom:
            # The legacy fragmented stream polls the TX mailbox between samples.
            self.chip.run(20)
        else:
            self.chip.advance(1)
        self.deliver()
        data = bytes(self.received[:n])
        del self.received[:n]
        return data


def imu_recovery():
    central = images.read_image(images.CENTRAL_R11)
    old = images.read_image(images.LEGACY_ODOM)
    new = images.read_image(images.ODOM_100HZ_R3)
    port = SimPort(4, central.tag)
    try:
        loader = Board(4)
        loader.run()
        assert loader.transfer(new.data)[0] == 0
        port.chip = Board(4, loader.flash())
        port.chip.imu_ok = False
        port.chip.start_app()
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


def run(unit):
    central = images.read_image(images.CENTRAL_R11)
    previous = images.read_image(images.LEGACY_ODOM if unit == 4 else images.LEGACY_DRIVE)
    candidate = images.read_image(images.ODOM_100HZ_R3 if unit == 4 else images.DRIVE_R2)
    assert struct.pack("<I", candidate.tag) in central.data
    port = SimPort(unit, central.tag)
    try:
        filename = "odom_v3_can_f405.bin" if unit == 4 else "drive_v3_can_g474.bin"
        local = local_application(unit, ROOT / "firmware/build/canonical-can" / filename)
        assert local.data == port.chip.app
        if unit == 4:
            prior = images.read_image(images.ODOM_50HZ)
            first = images.read_image(images.ODOM_100HZ_R1)
            second = images.read_image(images.ODOM_100HZ_R2)
            withdrawn = images.read_image(images.ODOM_100HZ_R4)
            steps = (
                (previous, prior),
                (prior, first),
                (first, second),
                (second, candidate),
                (candidate, local),
                (local, candidate),
                (candidate, withdrawn),
                (withdrawn, candidate),
                (candidate, second),
                (second, first),
                (first, prior),
                (prior, previous),
            )
        else:
            steps = ((previous, candidate), (candidate, local), (local, candidate), (candidate, previous))
        for i, (source, target) in enumerate(steps):
            relay = Relay(port, unit, central.tag, 1000 + i * 2000, clock=port.clock)
            events = []
            relay.open()
            result = relay.install(
                target, UID, source, lambda phase, log=events, **kwargs: log.append(phase)
            )
            relay.close()
            assert events == ["old_hello", "loader_verified", "flash_verified", "application_hello"]
            assert result.tag == target.tag and port.chip.word(VTOR) == port.chip.base
            assert port.chip.u.mem_read(port.chip.base, len(target.data)) == target.data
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
    imu_recovery()
