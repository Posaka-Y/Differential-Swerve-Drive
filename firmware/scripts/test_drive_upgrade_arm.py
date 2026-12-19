"""Exercise mixed fleets and explicit rollback using archived r7 and candidate ARM code."""
import argparse
from pathlib import Path
from types import SimpleNamespace

from unicorn import UC_HOOK_MEM_WRITE

from test_odom_tx_arm import Sender
from test_odom_upgrade_arm import ArmPort
from test_rotation_arm import BUILD, Rig, link
from test_v3_can_arm import Board, UID, VTOR
from tools.firmware_v3 import __main__ as cli, images
from tools.firmware_v3.client import Relay


def check_mask(build, relay, new_mask):
    rig = Rig(build, relay, new_mask)
    rig.advance(900)
    matched = 8 | (new_mask if relay == images.CENTRAL_R11 else 7 ^ new_mask)
    assert rig.valid and not rig.epoch and not rig.central.coil
    assert rig.telemetry.peers[1][-1] == matched, rig.telemetry.peers
    # Use exactly the same fresh operator input for matching and mismatching sets.
    for i in range(9):
        flags = link.CONNECTED | link.NEUTRAL | (link.OPTIONS if i == 1 else 0)
        rig.send(link.TELEOP_INPUT, link.LAYOUT[link.TELEOP_INPUT].pack(i+1, 0, flags, 0, 0, 0))
        if i == 1:
            rig.send_mode(link.ARM)
        rig.advance(20)
        if matched == 15 and rig.central.coil:
            break  # Positive control ends at power enable, before motor feedback.
        assert not (rig.epoch or rig.central.coil or rig.state[9] or rig.grants or rig.cmd_count)
    if matched == 15:
        assert rig.epoch == 1 and rig.central.coil  # positive control
    else:
        assert not any(d.currents for d in rig.drives)
    print(f"{relay} new={new_mask:03b} matched={matched:x} ARM epoch={rig.epoch} coil={rig.central.coil}")


def existing(unit, image):
    seed = Board(unit)
    seed.u.mem_write(seed.base, image.data.ljust(65536, b"\xff"))
    seed.u.mem_write(seed.meta, seed.record(image.data))
    chip = Board(unit, seed.flash())
    chip.start_app()
    return chip


class InterruptedPort(ArmPort):
    """Keep the Flash contents at an actual loader store, discarding all RAM."""
    cut = None
    no_data_ack = False

    def _can(self, bus, ident, data):
        if self.in_loader and data[:4] == b"DONE" and not self.cut:
            chip = self.chip
            at = chip.base + 4096

            def capture(*_):
                self.cut = chip.flash()

            chip.u.hook_add(UC_HOOK_MEM_WRITE, capture, begin=at, end=at)
        super()._can(bus, ident, data)

    def deliver(self):
        if self.no_data_ack:
            self.drop_data = True
        super().deliver()


def update(port, catalog, action, source, target):
    args = SimpleNamespace(action=action, unit=port.unit, via_r4=False, via_r8=False, via_r10=False, via_r11=False,
                           expected=source.tag if source else None, confirm_sha256=images.digest(target.data))
    central = cli.select_relay(args, catalog)
    expected, image = cli.select_images(args, catalog)
    assert central.release == images.CENTRAL_R7 and image == target
    relay = Relay(port, port.unit, central.tag, 1000, clock=port.clock)
    relay.open()
    events = []
    before = port.chip.flash()
    try:
        result = relay.install(image, UID, expected if source else None,
                               lambda phase, **kw: events.append(phase))
    finally:
        relay.close()
    assert events == (["old_hello"] if source else []) + [
        "loader_verified", "flash_verified", "application_hello"]
    assert relay.retries["DATA"] == 1 and not port.drop_data
    after = port.chip.flash()
    assert after[:0x40000] == before[:0x40000] and after[0x7f800:] == before[0x7f800:]
    assert after[0x40000:0x40000+len(image.data)] == image.data
    again = Relay(port, port.unit, central.tag, 5000, clock=port.clock)
    again.open()
    assert again.identify(image) == result and result.tag == image.tag
    again.close()
    port.close()
    print(f"r7 ID {port.unit} {action} -> {result.tag:08x} boot {result.boot}, DATA retry, coil off")
    return port.chip


def round_trip(r7, catalog):
    """Reuse one r7 boot for three independent sessions, then switch central BINs."""
    central, old, new = (catalog[k] for k in (images.CENTRAL_R7, images.DRIVE, images.DRIVE_R2))
    chips = [existing(i, old) for i in range(1, 4)]
    for build, tag, action, source, target in (
        (r7, central, "install-drive-r2", old, new),
        (BUILD, catalog[images.CENTRAL_R11], "identify", new, new),
        (r7, central, "restore-drive-r1", new, old),
    ):
        port = ArmPort(build, tag, chips[0])
        for idx, chip in enumerate(chips):
            port.unit, port.chip, port.drop_data = chip.unit, chip, True
            if action == "identify":
                identify(port, catalog, new)
            else:
                chips[idx] = update(port, catalog, action, source, target)
        if action == "identify":
            odom = catalog[images.ODOM_100HZ_R3]
            port.unit, port.chip = 4, Sender(odom.data, [])
            identify(port, catalog, odom)


def identify(port, catalog, image):
    args = SimpleNamespace(action="identify", unit=port.unit, via_r10=False, via_r11=True, expected=image.tag)
    central = cli.select_relay(args, catalog)
    current, _ = cli.select_images(args, catalog)
    relay = Relay(port, port.unit, central.tag, 1000, clock=port.clock)
    relay.open()
    assert relay.identify(current).tag == image.tag
    relay.close()
    port.close()
    print(f"r11 ID {port.unit} identified {image.tag:08x}, coil off")


def transitions(r7, catalog):
    central, old, new = (catalog[k] for k in (images.CENTRAL_R7, images.DRIVE, images.DRIVE_R2))
    # Each independently restored ID is the rollback step for every subset containing it.
    for unit in (1, 2, 3):
        port = InterruptedPort(r7, central, existing(unit, old))
        chip = update(port, catalog, "install-drive-r2", old, new)
        assert port.cut and port.cut[0x40000:0x41000] == new.data[:4096]
        # Power cycled after one completed install, even before any other ID was updated.
        restarted = Board(unit, chip.flash())
        restarted.start_app()
        update(ArmPort(r7, central, restarted), catalog, "restore-drive-r1", new, old)
        # Power lost during DONE. The real loader must stay put with invalid metadata.
        torn = Board(unit, port.cut)
        torn.run()
        torn.time_ms(2000)
        torn.run(2)
        assert torn.word(VTOR) != torn.base and not torn.reset
        recovery = ArmPort(r7, central, torn)
        recovery.in_loader = True
        update(recovery, catalog, "recover-v3", None, old)

    port = InterruptedPort(r7, central, existing(1, old))
    port.no_data_ack = True
    before = port.chip.flash()
    try:
        update(port, catalog, "install-drive-r2", old, new)
    except TimeoutError as error:
        assert "DATA ACK timeout" in str(error)
    else:
        raise AssertionError("lost all DATA replies but update succeeded")
    assert port.in_loader and not port.board.coil and port.chip.flash() == before
    restarted = Board(1, port.chip.flash())
    restarted.start_app()
    assert bytes(restarted.u.mem_read(restarted.base, len(old.data))) == old.data
    print("No DATA ACK: stopped before DONE, original drive rebooted unchanged")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r7-build", type=Path, required=True)
    r7 = parser.parse_args().r7_build
    catalog = cli.audit(None)
    round_trip(r7, catalog)
    transitions(r7, catalog)
    for build, relay in ((r7, images.CENTRAL_R7), (BUILD, images.CENTRAL_R11)):
        for mask in range(8):
            check_mask(build, relay, mask)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    main()
