"""Offline yaw6 family USB relay and G474 application/loader on Unicorn. No devices."""
import argparse
from pathlib import Path

from test_rotation_arm import Central, Rig, check_mixed, link
from test_v3_can_arm import Board, UID
from test_v3_can_integration import SimPort

from tools.firmware_v3 import images
from tools.firmware_v3.client import Relay


def pairing(build):
    data = (build / "central_v3_g474.bin").read_bytes()
    for relay, old, new in (
        (images.CENTRAL_YAW6_R7_FIFO_H10J4B, images.DRIVE_R7, images.DRIVE_R8),
        (images.CENTRAL_YAW6_R6, images.DRIVE_R6, images.DRIVE_R7),
        (images.CENTRAL_YAW6_R6_TX, images.DRIVE_R6, images.DRIVE_R7),
        (images.CENTRAL_YAW6_R6_FIFO, images.DRIVE_R6, images.DRIVE_R7),
        (images.CENTRAL_YAW6, images.DRIVE_20261221_R5, images.DRIVE_R6),
    ):
        central = images.read_image(relay)
        if data == central.data:
            return central, images.read_image(old), images.read_image(new)
    raise ValueError("unrecognized relay binary")


class DrivePort(SimPort):
    def __init__(self, build, chip, loader):
        self.unit, self.chip = chip.unit, chip
        self.us = 1000
        self.received = bytearray()
        self.in_loader = loader
        self.drop_data = True
        self.board = Central(build)
        central, _, _ = pairing(build)
        assert self.board.sym["__v3_tag"] == central.tag
        if loader:
            chip.run()
        else:
            self.start_app()

    def _central(self, bus=0, ident=0, data=b""):
        c = self.board
        c.set_time(self.us // 1000)
        if bus:
            assert bus == 3
            c.deliver(True, ident, data)
        else:
            c.rx.extend(data)
        c.poll()
        assert not c.coil and not c.maintenance
        for packet in c.usb:
            self.received.extend(link.encode(packet.type, packet.seq, packet.payload, packet.flags))
        c.usb.clear()
        frames, c.tx = c.tx, []
        for frame in frames:
            self._can(3, *frame)


def transition(build, chip, source, target, interrupt=False):
    port = DrivePort(build, chip, source is None)
    relay = Relay(port, chip.unit, port.board.sym["__v3_tag"], 1000, clock=port.clock)
    relay.open()
    if interrupt:
        # Lose power after 32 bytes. Recreate both CPUs with only Flash retained.
        original = relay.exchange

        def cutoff(op, *args, **kwargs):
            result = original(op, *args, **kwargs)
            if op == b"DATA" and args[2] == 16:
                raise InterruptedError
            return result

        relay.exchange = cutoff
    try:
        result = relay.install(target, UID, source, lambda *a, **kw: None)
    except InterruptedError:
        assert interrupt and port.in_loader and not port.board.coil
        return Board(chip.unit, port.chip.flash())
    relay.close()
    assert not interrupt and result.tag == target.tag and not port.in_loader
    assert relay.retries["DATA"] == 1 and not port.drop_data
    assert bytes(port.chip.u.mem_read(chip.base, len(target.data))) == target.data
    assert not port.board.coil and not port.board.decoder.drops
    return Board(chip.unit, port.chip.flash())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="original yaw6 family build with symbols")
    build = parser.parse_args().build
    central, old, new = pairing(build)
    check_mixed(Rig(build=build, release=central.release), new.release)
    for unit in (1, 2, 3):
        seed = Board(unit)
        seed.u.mem_write(seed.base, old.data.ljust(65536, b"\xff"))
        seed.u.mem_write(seed.meta, seed.record(old.data))
        chip = transition(build, Board(unit, seed.flash()), old, new)
        chip = transition(build, chip, new, old)
        if unit == 1:
            chip = transition(build, chip, old, new, interrupt=True)
            chip = transition(build, chip, None, new)
            chip = transition(build, chip, new, old)
            # A failed rollback also resumes through the candidate-only recovery path.
            chip = transition(build, chip, old, new)
            chip = transition(build, chip, new, old, interrupt=True)
            chip = transition(build, chip, None, new)
            chip = transition(build, chip, new, old)
        assert chip.flash()[:0x40000] == seed.flash()[:0x40000]
        assert chip.flash()[0x7f800:] == seed.flash()[0x7f800:]
    print(central.release, old.release, new.release,
          "IDs 1-3 roundtrip, ID 1 both interruptions recovered, coil off")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    main()
