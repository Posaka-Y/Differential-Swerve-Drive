"""Offline only. Exercise freshly built central + three drives + F405 in Unicorn."""
from test_rotation_arm import Rig, link

rig = Rig(local=True)
rig.ordinary = True
for board in rig.drives:
    board.angle = 0
rig.advance(3000)


def pad(flags, speed=0):
    rig.sample += 1
    rig.send(link.TELEOP_INPUT, link.LAYOUT[link.TELEOP_INPUT].pack(
        rig.sample, 0, link.CONNECTED | flags, speed, 0, 0))


pad(link.NEUTRAL)
rig.advance(20)
pad(link.NEUTRAL | link.OPTIONS)
rig.send_mode(link.ARM)
for _ in range(20):
    rig.advance(20)
    pad(link.NEUTRAL | link.R1)
    if rig.state[7] == 2:
        break
assert rig.state[7] == 2, rig.state
rig.send_mode(link.RUN_TELEOP)
rig.advance(20)
pad(link.R1, .01)
rig.advance(20)
assert rig.state[7] == 3 and rig.turns
print("running ms", rig.ms, "grants", rig.grants, flush=True)
route, deliver = rig.route, rig.central.deliver
lost = set()


def tx(ident, data):
    if ident == 0x231 and ident not in lost:
        lost.add(ident)
        return
    route(ident, data)


def rx(drive, ident, data):
    if ident == omit and ident not in lost:
        lost.add(ident)
        return
    deliver(drive, ident, data)


rig.route = tx
rig.central.deliver = rx
for omit in (0x300, 0x301, 0x302, 0x303, 0x2B2, 0x401, 0x6C4):
    for _ in range(15):
        pad(link.R1, .01)
        rig.advance(20)
        assert rig.state[7] == 3 and rig.central.coil, (hex(omit), rig.state)
    assert omit in lost
assert len(lost) == 8
rig.advance(350)
assert not rig.central.coil
pad(link.R1, .01)
rig.advance(100)
assert not rig.central.coil
print("8 omissions, input timeout and no restart OK")
