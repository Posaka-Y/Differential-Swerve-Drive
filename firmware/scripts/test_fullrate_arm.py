"""No devices. Real 3-drive ARM -> FR01 -> Central ARM -> raw USB -> decoder."""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

from test_rotation_arm import Rig, images, link, stage
from tools.fullrate.capture import Capture
from tools.fullrate.decode import analyze


def main(mode, candidate=False):
    release = None if candidate else images.CENTRAL_20261221_R11
    rig = Rig(release=release)
    rig.advance(3000)
    stage(rig, "turn-power")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        capture = Capture(folder,mode)
        capture.central_tag = f"{rig.central.sym['__v3_tag']:08x}" if candidate else "e70bf3c6"
        publish = rig.publish
        send = rig.send
        frames = []

        def record(packet):
            capture.feed(link.encode(packet.type, packet.seq, packet.payload, packet.flags))
            if packet.type in (link.TRACE_TX, link.TRACE_CAN, link.TRACE_POWER, link.TRACE_GROUP, link.TRACE_TICK, link.TRACE_SHORT, link.TRACE_STATUS):
                frames.append(packet)
            else:
                publish(packet)

        def request(kind, data):
            if kind == link.ROTATION_SETUP:
                capture.binding = (rig.boot, rig.epoch + 1)
                send(link.TRACE_FULL if mode=="full" else link.TRACE_STARTS, link.FULL_REQUEST.pack(*capture.binding))
            send(kind, data)

        # One implausible 256 rpm jump at rest. The drive STATE must not
        # follow it, but FR01 and the once-latched devA diagnostic must.
        motor = rig.drives[0]
        advance = motor.advance_motors
        injected = False

        def spike(respond):
            nonlocal injected
            if respond and not injected and rig.grants and rig.rotation_status[3] == 4:
                saved = motor.rpm
                motor.rpm = 256*32/11/19
                advance(respond)
                motor.rpm = saved
                injected = True
                return
            advance(respond)

        motor.advance_motors = spike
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
        a = report["alignment"]
        print(a)
        assert injected and a["rpm_events"] == 1
        assert ok and a["commands"] and min(a["diagnostics"]) and report["last_status"]
        assert any(p.type==link.TRACE_GROUP for p in frames)
        if mode=="full":
            assert all(u["records"] > 800 and not u["not_enqueued"] for u in report["units"])
            assert report["units"][0]["max_abs_rpm"] == [256,256]
            assert a["matched"] == [u["blocks"] for u in report["units"]]
        else:
            assert a["burst_rows"]>0
        assert not capture.dropped
        # Re-read the exported legacy CDR topic without the sidecar.
        from tools.fullrate.usb_mcap import export
        export(folder)
        (folder/"fullrate.usb").rename(folder/"saved.usb")
        with contextlib.redirect_stdout(io.StringIO()):
            assert analyze(folder)
        assert json.loads((folder/"fullrate.json").read_text())["alignment"] == a
        print("Full-rate ARM round trip OK")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    candidate = "--candidate" in sys.argv
    main("full", candidate=candidate)
    main("burst", candidate=candidate)
