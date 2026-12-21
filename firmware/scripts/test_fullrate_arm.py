"""No devices. Real 3-drive ARM -> FR01 -> Central ARM -> raw USB -> decoder."""
import contextlib
import io
import json
import tempfile
from pathlib import Path

from test_rotation_arm import Rig, link, stage
from tools.fullrate.capture import Capture
from tools.fullrate.decode import analyze


def main():
    rig = Rig()
    rig.advance(3000)
    stage(rig, "turn-power")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        capture = Capture(folder)
        publish = rig.publish
        send = rig.send
        frames = []

        def record(packet):
            capture.feed(link.encode(packet.type, packet.seq, packet.payload, packet.flags))
            if packet.type == link.TRACE_CAN:
                frames.append(packet)
            else:
                publish(packet)

        def request(kind, data):
            if kind == link.ROTATION_SETUP:
                capture.binding = (rig.boot, rig.epoch + 1)
                send(link.TRACE_FULL, link.FULL_REQUEST.pack(*capture.binding))
            send(kind, data)

        rig.publish = record
        rig.send = request
        try:
            stage(rig, "turn-lift")
            rig.advance(200)
        finally:
            capture.close()
        assert not rig.central.coil and rig.grants == 3 and frames
        with contextlib.redirect_stdout(io.StringIO()):
            ok = analyze(folder)
        report = json.loads((folder / "fullrate.json").read_text())
        print(report["units"])
        assert ok and all(u["records"] > 800 and not u["not_enqueued"] for u in report["units"])
        assert not capture.dropped
        print("Full-rate ARM round trip OK")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    main()
