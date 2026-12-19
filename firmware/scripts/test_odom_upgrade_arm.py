"""Exercise the ID 4 migration with both MCUs in Unicorn, without hardware.

Provide the prior r7 build directory (bin + symbols) to exercise the forward
transition. The candidate-only check always exercises r10 identification and
the explicit rollback to r3. No application bytes are taken from a device.
"""
import argparse
from pathlib import Path

from test_odom_tx_arm import Sender
from test_rotation_arm import BUILD, Central, link
from test_v3_can_arm import UID
from test_v3_can_integration import SimPort

from tools.firmware_v3 import images
from tools.firmware_v3.client import Relay


class ArmPort(SimPort):
    def __init__(self, build, central, chip):
        self.unit = chip.unit
        self.us = 1000
        self.received = bytearray()
        self.chip = chip
        self.in_loader = False
        self.drop_data = True  # one lost DATA response per update
        assert (build / "central_v3_g474.bin").read_bytes() == central.data
        self.board = Central(build)
        assert self.board.sym["__v3_tag"] == central.tag

    def close(self):
        assert not self.board.coil and not self.board.tx and not self.board.maintenance
        assert not self.in_loader and not self.board.decoder.drops

    def _central(self, bus=0, ident=0, data=b""):
        c = self.board
        c.set_time(self.us // 1000)
        if bus:
            assert bus == (1 if self.unit == 4 else 3)
            c.deliver(bus == 3, ident, data)
        else:
            c.rx.extend(data)
        # One hardware-acknowledged Classic fragment per firmware pass.
        # Drain all five before the next virtual millisecond, like SimPort.
        for _ in range(6):
            c.poll()
            assert not c.coil
            assert not (c.tx if self.unit == 4 else c.maintenance)
            for p in c.usb:
                self.received.extend(link.encode(p.type, p.seq, p.payload, p.flags))
            c.usb.clear()
            if self.unit != 4:
                frames, c.tx = c.tx, []
                for msg in frames:
                    self._can(3, *msg)
                break
            if not c.maintenance:
                break
            frames, c.maintenance = c.maintenance, []
            for msg in frames:
                self._can(1, *msg)


def transition(build, central, chip, source, target):
    port = ArmPort(build, central, chip)
    before = chip.flash()
    # Start with a fresh HELLO and exact identity; exercise a second
    # maintenance session after the update just as on the mini PC.
    relay = Relay(port, 4, central.tag, 1000, clock=port.clock)
    relay.open()
    events = []
    result = relay.install(target, UID, source, lambda phase, **kw: events.append(phase))
    relay.close()
    assert events == ["old_hello", "loader_verified", "flash_verified", "application_hello"]
    assert relay.retries["DATA"] == 1 and not port.drop_data and result.tag == target.tag
    assert bytes(port.chip.u.mem_read(chip.base, len(target.data))) == target.data
    after = port.chip.flash()
    assert after[:0xC000] == before[:0xC000]  # sectors 0..2 including resident loader
    entry = 0xE0000 + (result.boot - 1) * 16
    assert after[0x20000:entry] == before[0x20000:entry]
    assert before[entry:entry+16] == bytes([255]) * 16 and after[entry:entry+16] != before[entry:entry+16]
    assert after[entry+16:] == before[entry+16:]
    again = Relay(port, 4, central.tag, 5000, clock=port.clock)
    again.open()
    observed = again.identify(target)
    again.close()
    assert (observed.tag, observed.boot) == (target.tag, result.boot)
    port.close()
    print(f"ARM central {central.tag:08x}, F405 {source.tag:08x} -> {target.tag:08x}, "
          f"boot {observed.boot}, repeated DATA and HELLO OK, coil off")
    return port.chip


def main():
    if not __debug__:
        raise RuntimeError("run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r7-build", type=Path)
    args = parser.parse_args()
    r3 = images.read_image(images.ODOM_100HZ_R3)
    r4 = images.read_image(images.ODOM_100HZ_R4)
    if args.r7_build:
        r7 = images.read_image(images.CENTRAL_R7)
        chip = transition(args.r7_build, r7, Sender(r3.data, []), r3, r4)
    else:
        chip = Sender(r4.data, [])
    transition(BUILD, images.read_image(images.CENTRAL_R10), chip, r4, r3)


if __name__ == "__main__":
    main()
