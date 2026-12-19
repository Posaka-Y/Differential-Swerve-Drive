"""The development runner takes the pad directly. Test its complete CLI on virtual ARM."""
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from test_development_arm import Manual
from tools import dev_drive as dev, ob_demo
from tools.link import dsd_link as link


def test_handoff():
    rig = Manual()
    data = bytearray()
    actions = []

    def publish(packet):
        data.extend(link.encode(packet.type, packet.seq, packet.payload, packet.flags))
        if packet.type == link.STATE_FAST:
            rig.state = link.LAYOUT[link.STATE_FAST].unpack(packet.payload)

    def write(raw):
        p = link.decode(raw)
        if p.type == link.TELEOP_INPUT:
            _, _, flags, *_ = link.LAYOUT[p.type].unpack(p.payload)
            if flags & link.OPTIONS:
                actions.append(rig.ms)
            if rig.ms < dev.INSPECT_MS:
                assert flags == link.NEUTRAL | link.CONNECTED
        rig.central.rx.extend(raw)
        return len(raw)

    def read(n):
        result = bytes(data[:n])
        del data[:n]
        return result

    def step(_):
        if rig.ms >= 3700:
            raise KeyboardInterrupt
        rig.advance(5)

    def pad(_):
        return rig.ms == 3000, 3200 <= rig.ms < 3380, False, (int(3240 <= rig.ms < 3380), 0, 0)

    rig.publish = publish
    serial = SimpleNamespace(SerialException=OSError, Serial=MagicMock())
    port = serial.Serial.return_value.__enter__.return_value
    port.write.side_effect, port.read.side_effect = write, read
    clock = SimpleNamespace(monotonic_ns=lambda: rig.ms * 10**6, sleep=step)
    with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, serial=serial), \
            patch.object(dev, "time", clock), patch.object(dev, "controls", pad), \
            patch.object(dev, "find_dualsense", return_value=Mock()):
        assert ob_demo.main(["dev", "--robot-root", folder]) == 130
        (log,) = Path(folder).glob(".local/firmware/tests/dev-*/samples.jsonl")
        assert any((json.loads(row)["state"][1] or [-1])[0] == 3 for row in log.read_text().splitlines()[1:])
    assert actions == [3000] and 3000 < rig.first_motion <= 3400 and not rig.central.coil
    print("CLI Options x1 at", actions[0], "motion", rig.first_motion, "ms, R1 stopped")


if __name__ == "__main__":
    test_handoff()
