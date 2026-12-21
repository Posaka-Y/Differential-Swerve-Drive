"""Real trial callbacks and standard stepped Central, no device or ROS traffic."""
import json
import math
import subprocess
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
import rclpy
from rclpy.parameter import Parameter
from std_msgs.msg import String, UInt8MultiArray, UInt64MultiArray

from dsd_ros2 import octets
from dsd_ros2.central_bridge_node import CentralBridge
from dsd_ros2.polarity_probe import load_cache
from dsd_ros2.trial_runner_node import TrialRunner
from tools.constants.robot_constants import CONSTANTS_HASH
from tools.link import dsd_link as link

EXE = Path(__file__).resolve().parents[4] / "central_firmware/build/host/sil/sil_bridge_cli"


def fresh():
    return {"source_timestamp": time.time_ns()}


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    rclpy.init()
    r = TrialRunner(parameter_overrides=[
        Parameter("ground_trial", value=True), Parameter("multi_preset", value="hold"),
        Parameter("require_peers", value=False)])
    r.drive_fault = r.central_fault = False
    r.mode = Mock()
    r.chunks = Mock()
    r.status = Mock()
    r.set_mask = Mock()
    r.velocity = Mock()
    yield r
    r.destroy_node()
    rclpy.shutdown()


@pytest.mark.parametrize("mask", range(8))
def test_ground_handoff(runner, mask):
    run_sil(runner, mask, False)
    assert load_cache(1) == mask
    assert runner.probe.verify_omega * (3 - 2*mask.bit_count()) < 0


def run_sil(r, mask, reuse):
    with subprocess.Popen([EXE, "--stepped", "--reversed-mask", str(mask)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        b = CentralBridge.__new__(CentralBridge)
        b.source, b.ground, b.use_cache, b.valid = "trial", True, True, True
        b.ground_arm = None
        b.probe_stopped = b.probing = False
        b.spin = b.pad_at = b.req = b.polarity_stamp = b.polarity_epoch = 0
        b.pending_polarity = None
        b.boot = b.epoch = b.sample = seq = 0
        sent, acks, phases = [], [], set()

        def send(kind, payload):
            nonlocal seq
            seq += 1
            child.stdin.write(link.encode(kind, seq, payload))
            if kind == link.POLARITY_SET:
                sent.append(link.LAYOUT[kind].unpack(payload))

        b.send = send
        r.mode.publish.side_effect = lambda m: b.mode(m, fresh())
        r.chunks.publish.side_effect = b.chunk
        r.set_mask.publish.side_effect = lambda m: b.polarity(m, fresh())
        r.velocity.publish.side_effect = lambda m: b.probe_twist(m, fresh())
        send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
        decoder = link.Decoder()
        state = 0
        for n in range(1500):
            flags = link.CONNECTED | link.NEUTRAL | (link.R1 if state in (2, 3) else 0)
            pad = octets(link.LAYOUT[link.TELEOP_INPUT].pack(n+1, 0, flags, 0, 0, 0))
            b.teleop(pad, fresh())
            r.pad(pad, fresh())
            if n == 3:
                arm = UInt8MultiArray(data=[link.ARM])
                r.on_mode(arm)
                b.mode(arm, fresh())
            send(link.TIME_SYNC, link.SYNC_REQ.pack(n))
            child.stdin.flush()
            barrier = False
            while not barrier:
                data = child.stdout.read1(4096)
                assert data
                for packet in decoder.feed(data):
                    kind = packet.type
                    if kind == link.TIME_SYNC:
                        barrier = True
                        continue
                    vals = link.LAYOUT[kind].unpack(packet.payload)
                    if kind == link.HELLO:
                        b.boot, b.epoch = vals[-2:]
                    if kind == link.STATE_FAST:
                        us, x, y, yaw, vx, vy, rate, state, _, motor, _, applied = vals
                        b.fast_us, b.fast_at = us, time.monotonic()
                        b.last_state = state, motor, 0
                        r.pose, r.twist = (complex(x, y), yaw), (vx, vy, rate)
                    if kind == link.DRIVE_STATE:
                        r.drive_us = vals[0]
                        r.steer = tuple(map(math.radians, vals[1:4]))
                        r.wheels = vals[4:7]
                    if kind == link.POLARITY_ACK:
                        assert vals == b.pending_polarity
                        b.pending_polarity = None
                        b.polarity_epoch, b.polarity_mask = vals[1], vals[3]
                        acks.append(vals)
                        r.receive_ack(String(data=json.dumps(dict(zip(
                            ("boot", "epoch", "state_us", "mask"), vals)))))
            ns = r.pose_ns = r.diag_ns = time.time_ns()
            primed = r.start is not None
            r.update(UInt64MultiArray(data=[us, b.epoch, state, applied, ns, b.boot]))
            assert not r.done, r.status.publish.call_args
            if r.probe:
                phases.add(r.probe.phase)
            if r.start is not None and not primed:
                assert (r.origin, r.heading) == r.pose
                assert acks == sent and acks[-1][-1] == mask
                assert load_cache(b.boot) == mask
            if r.sent and state == 3 and applied:
                assert r.probe.reused == reuse
                if reuse:
                    assert len(sent) == 1 and not r.velocity.publish.called
                else:
                    assert {"VERIFY", "RETURN", "SETTLE", "DONE"} <= phases
                    assert sent[-1][2] > sent[-2][2]
                    assert abs(math.degrees(yaw-r.probe.origin[2])) <= 3
                return
        pytest.fail(str(phases))


def test_reuse_single_trial(runner):
    from dsd_ros2.polarity_probe import Probe, save_cache
    from dsd_ros2.trial_scenarios import load_scenario
    runner.multi = ""
    runner.plan = load_scenario({"scenario": "hold", "stops_m": [0, .15]})
    probe = Probe(3)
    probe.phase, probe.verified = "DONE", True
    save_cache(1, probe)
    run_sil(runner, 3, True)


@pytest.mark.parametrize("event", ["disconnect", "stick", "circle", "options", "timeout", "reboot"])
def test_no_resume(runner, event):
    r = runner
    def state(op, boot=1):
        ns = r.pose_ns = r.diag_ns = time.time_ns()
        r.drive_us = 100_000
        r.update(UInt64MultiArray(data=[100_000, int(bool(op)), op, 0, ns, boot]))
    state(0)
    r.on_mode(UInt8MultiArray(data=[link.ARM]))
    r.pose = 0j, 0.
    r.twist = r.steer = r.wheels = (0., 0., 0.)
    r.pad_at = time.time_ns()
    state(2)
    assert r.probe and not r.done
    if event == "timeout":
        r.last -= 1
        r.watchdog()
    elif event == "reboot":
        state(2, 2)
    else:
        flags = link.CONNECTED | link.NEUTRAL | link.R1
        flags |= {"circle": link.CIRCLE, "options": link.OPTIONS}.get(event, 0)
        data = link.LAYOUT[link.TELEOP_INPUT].pack(
            2, 0, 0 if event == "disconnect" else flags, float(event == "stick"), 0, 0)
        r.pad(octets(data), fresh())
    state(0)
    state(2)
    assert r.done and not r.chunks.publish.called
    assert [list(call.args[0].data) for call in r.mode.publish.call_args_list] == [
        [link.RUN_PROBE], [link.STOP]]


@pytest.mark.parametrize("source", ["teleop", "auto_exclusive", "mission", "probe"])
def test_non_ground_rejects_probe(source):
    b = CentralBridge.__new__(CentralBridge)
    b.source = source
    b.send_mode = Mock()
    b.mode(UInt8MultiArray(data=[link.RUN_PROBE]), fresh())
    b.send_mode.assert_not_called()


def test_ready_without_options_stops(runner):
    for op in (0, 2, 0, 2):
        runner.update(UInt64MultiArray(data=[1000, 1, op, 0, time.time_ns(), 1]))
    assert runner.done and runner.probe is None
    assert not runner.velocity.publish.called and not runner.chunks.publish.called
    runner.mode.publish.assert_called_once_with(UInt8MultiArray(data=[link.STOP]))


def test_lift_transport_blocks_probe():
    b = CentralBridge.__new__(CentralBridge)
    b.ob_mode, b.ob_ready, b.valid = "rotation", True, True
    b.writer = Mock()
    b.send(link.MODE_REQ, link.LAYOUT[link.MODE_REQ].pack(link.RUN_PROBE, 1))
    b.writer.write.assert_not_called()
