"""Replay telemetry from five emulated ARM applications to the real ROS 2 OFF check.

The serial endpoint is an in-memory socket pair. Only the time-sync timestamps
come from the replay clock. J301 is a test double. The OFF check needs no gamepad. This does not
measure physical USB timing, or connect to a controller or a robot.
"""
import argparse
import json
import socket
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


from test_rotation_arm import Rig, link
from dsd_ros2 import upper_dm_node
from tools import ob_demo
from tools.upper_dm.test_controller import FakeUpper


class IdleUpper(FakeUpper):
    def inspect_idle(self):
        # The stand was observed with only the Z lower contact asserted.
        return dict(super().inspect_idle(), limits=4)


def recording(seconds):
    rig = Rig(local=True)
    frames = []

    def collect(packet):
        frames.append((rig.ms, link.encode(packet.type, packet.seq, packet.payload, packet.flags)))

    rig.publish = collect
    for i in range(seconds):
        rig.advance(1000)
        if (i + 1) % 30 == 0:
            print("Virtual OFF capture", i + 1, "s,", len(frames), "packets", flush=True)
    rig.advance(700)
    assert not rig.central.coil and not rig.cmd_count and not rig.grants
    return frames


class Replay:
    def __init__(self, frames):
        self.reader, self.writer = socket.socketpair()
        self.frames = frames
        self.stop = threading.Event()
        self.thread = None
        self.commands = []

    def fileno(self):
        return self.reader.fileno()

    def write(self, raw):
        packet = link.decode(raw)
        self.commands.append(packet.type)
        if packet.type == link.HELLO:
            assert self.thread is None
            self.start_ns = time.monotonic_ns()
            self.thread = threading.Thread(target=self.play)
            self.thread.start()
        else:
            assert packet.type == link.TIME_SYNC, "OFF inspection issued an actuator/session command"
            (stamp,) = link.SYNC_REQ.unpack(packet.payload)
            us = (time.monotonic_ns() - self.start_ns) // 1000 + 1
            self.writer.sendall(link.encode(link.TIME_SYNC, packet.seq, link.SYNC_RESP.pack(stamp, us, us)))
        return len(raw)

    def play(self):
        for ms, frame in self.frames:
            due = self.start_ns + (ms - 1)*1000000
            if self.stop.wait(max(0, (due - time.monotonic_ns()) / 1e9)):
                break
            self.writer.sendall(frame)

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=1)
            assert not self.thread.is_alive()
        self.reader.close()
        self.writer.close()


def main():
    if not __debug__:
        raise RuntimeError("run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=10)
    seconds = parser.parse_args().seconds
    if not 4 <= seconds <= 180:
        parser.error("--seconds must be in 4..180")
    frames = recording(seconds)
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        serial = Replay(frames)
        stack.callback(serial.close)
        upper = IdleUpper()
        bus = MagicMock()
        bus.__enter__.return_value = bus

        def adapter(*args, **kwargs):
            assert kwargs == {"control": False}
            return bus

        stack.enter_context(patch.dict(sys.modules, serial=SimpleNamespace(Serial=lambda *a, **kw: serial)))
        stack.enter_context(patch.object(upper_dm_node, "load_uid", return_value=bytes(range(12))))
        stack.enter_context(patch.object(upper_dm_node, "J301", adapter))
        stack.enter_context(patch.object(upper_dm_node, "UpperClient", return_value=upper))
        stack.enter_context(patch.object(ob_demo, "paths", return_value=(folder, folder)))
        stack.enter_context(patch("tools.dsd.report.tty_path", return_value=True))
        result = ob_demo.main(["check", "--seconds", str(seconds),
                               "--robot-root", str(folder), "--api-port", "0"])
        bus.__exit__.assert_called_once()
        assert not upper.enabled and not upper.calls
        assert serial.commands.count(link.HELLO) == 1 and serial.commands.count(link.TIME_SYNC) >= 4
        assert result == 0
        (path,) = (folder / ".local/firmware/tests").glob("ob-check-*/preflight.json")
        report = json.loads((path.parent / "preflight.json").read_text())
        results = Counter(check["result"] for check in report["checks"])
        assert not results["FAIL"] and results["PASS"] >= 12
        assert next(node["limits"] for node in report["nodes"] if node["node"] == "upper") == 4
        diagnostics = []
        for sample in (path.parent / "samples.jsonl").read_text().splitlines():
            for status in json.loads(sample)["diagnostics"].get("status", []):
                if status["name"] == "Central" and "sync_us" in status["values"]:
                    diagnostics.append(status["values"])
        assert diagnostics and all(row["motor_en"] == "0" and row["control_epoch"] == "0"
                                   for row in diagnostics)
        print("OFF check", seconds, "s,", dict(results), "diagnostic snapshots", len(diagnostics),
              "max residual us", max(float(row["sync_us"]) for row in diagnostics))


if __name__ == "__main__":
    main()
