import math
import subprocess
from pathlib import Path

import pytest
from dsd_ros2.polarity_probe import TANGENTS, Probe, infer, load_cache, save_cache

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.link import dsd_link as link

EXE = (
    Path(__file__).resolve().parents[4]
    / "central_firmware/build/host/sil/sil_bridge_cli"
)


@pytest.mark.parametrize("mask", range(8))
def test_sil(mask):
    with subprocess.Popen(
        [EXE, "--stepped", "--reversed-mask", str(mask)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        seq = 0

        def send(kind, *values):
            nonlocal seq
            seq += 1
            payload = (
                link.SYNC_REQ if kind == link.TIME_SYNC else link.LAYOUT[kind]
            ).pack(*values)
            child.stdin.write(link.encode(kind, seq, payload))

        send(link.HELLO, 0, 0, CONSTANTS_HASH, 0, 0)
        decoder = link.Decoder()
        probe = Probe()
        omega = 0.0
        sent = []
        acks = []
        current_seen = False
        ack = None
        for n in range(1500):
            flags = link.CONNECTED | link.R1 | (0 if omega else link.NEUTRAL)
            send(link.TELEOP_INPUT, n + 1, 0, flags, 0, 0, omega)
            if n == 2:
                send(link.MODE_REQ, link.ARM, 1)
            if n == 10:
                send(link.MODE_REQ, link.RUN_TELEOP, 2)
            send(link.TIME_SYNC, n)
            child.stdin.flush()
            barrier = False
            while not barrier:
                data = child.stdout.read1(4096)
                assert data
                for p in decoder.feed(data):
                    if p.type == link.TIME_SYNC:
                        barrier = True
                        continue
                    vals = link.LAYOUT[p.type].unpack(p.payload)
                    if p.type == link.HELLO:
                        boot, epoch = vals[-2:]
                    if p.type == link.STATE_FAST:
                        us, x, y, yaw, _, _, rate, state, *_ = vals
                    if p.type == link.POLARITY_ACK:
                        assert vals == sent[-1]
                        acks.append(vals)
                        ack = vals[-1]
                    if p.type == link.DRIVE_STATE:
                        current_seen |= any(vals[6:12])
                        omega = probe.step(
                            us * 1e-6,
                            state,
                            True,
                            (x, y, yaw),
                            rate,
                            tuple(map(math.radians, vals[1:4])),
                            tuple(-v if probe.mask & 1 << i else v for i, v in enumerate(vals[4:7])),
                            ack,
                        )
                        ack = None
                        if probe.request is not None:
                            sent.append((boot, epoch, us, probe.request))
                            send(link.POLARITY_SET, *sent[-1])
                        assert probe.phase != "ABORT", (
                            probe.reason,
                            n,
                            yaw,
                            vals[:7],
                            sent,
                        )
            if probe.phase == "DONE":
                break
        assert probe.phase == "DONE" and probe.verified and probe.mask == mask
        assert current_seen
        assert acks == sent and acks[-1][-1] == mask
        assert abs(math.degrees(yaw - probe.origin[2])) <= 3


def sample(
    probe,
    t,
    *,
    state=2,
    held=True,
    pose=(0.0, 0.0, 0.0),
    rate=0.0,
    rpm=(0.0, 0.0, 0.0),
    ack=None,
    steer=TANGENTS,
):
    return probe.step(t, state, held, pose, rate, steer, rpm, ack)


@pytest.mark.parametrize("mask", range(8))
def test_rolling_constraint(mask):
    p = Probe()
    w = yaw = 0.0
    applied = 0
    ack = None
    for tick in range(600):
        signs = [-1 if (mask ^ applied) & (1 << i) else 1 for i in range(3)]
        rate = w * sum(signs) / 3
        yaw += rate * 0.02
        w = sample(
            p,
            tick * 0.02,
            state=3 if w else 2,
            pose=(0, 0, yaw),
            rate=rate,
            rpm=[s * rate * 73.46 for s in signs],
            ack=ack,
        )
        ack = p.request
        if ack is not None:
            applied = ack
        if p.phase == "DONE":
            break
    assert p.phase == "DONE" and p.verified and applied == mask
    assert p.inferred == (mask not in (0, 7))


def test_wrong_inference_falls_back():
    p = Probe()
    assert infer({1: 10, 2: -10, 3: 10}, 4) == 2
    assert infer({1: 10, 2: -10, 3: 10}, -4) == 5
    assert infer({1: 10, 2: -10, 3: 10}, 1) is None
    sample(p, 0)
    p.inferred = True
    p.mask = 2
    p.enter("VERIFY", 0.0)
    for tick in range(31):
        sample(p, tick * 0.02, state=3, rate=-0.55, rpm=(-40, 40, -40))
    assert p.phase == "BRAKE" and not p.inferred and p.mask == 1


def test_blocked():
    p = Probe()
    ack = None
    w = 0.0
    for tick in range(400):
        w = sample(p, tick * 0.02, state=3 if w else 2, ack=ack)
        ack = p.request
        if p.phase == "ABORT":
            break
    assert "blocked" in p.reason


@pytest.mark.parametrize(
    "change",
    [
        {"held": False},
        {"pose": (0.101, 0, 0)},
        {"pose": (0, 0, 0.79)},
        {"state": 4},
    ],
)
def test_abort(change):
    p = Probe()
    sample(p, 0)
    assert sample(p, 0.01, **change) == 0 and p.phase == "ABORT"
    assert sample(p, 0.5) == 0 and p.request is None


def test_ground_r4_body_angles_are_not_local_tangents():
    assert TANGENTS == (math.pi/2,) * 3
    probe = Probe()
    sample(probe, 0)
    probe.enter("TRIAL", 0)
    for i in range(1, 104):
        sample(probe, i*.02, state=3, rate=.55, rpm=(40,40,40),
               steer=tuple(map(math.radians, (240, 0, 120))))
    assert probe.phase == "ABORT" and "steering" in probe.reason


def test_steering_timeout():
    p = Probe()
    p.enter("TRIAL", 0)
    p.origin = (0, 0, 0)
    assert sample(p, 2.01, state=3, steer=(0, 0, 0)) == 0
    assert "steering" in p.reason


def test_cache(tmp_path):
    path = tmp_path / "cache.json"
    save_verified(11, 5, path)
    assert load_cache(12, path) is None
    p = Probe(load_cache(11, path))
    sample(p, 0, held=False)
    assert p.phase == "WAIT_READY"
    sample(p, 0.1)
    sample(p, 0.42)
    assert p.request == 5 and p.phase == "ACK"
    sample(p, 0.44, ack=3)
    assert p.request is None and p.phase == "ACK"
    sample(p, 0.48, ack=5)
    assert p.phase == "DONE"
    p = Probe(0)
    sample(p, 0)
    sample(p, 0.31)
    assert p.request == 0
    sample(p, 0.72)
    assert p.phase == "ABORT" and "ACK" in p.reason


@pytest.mark.parametrize("bad", ["8", "-1", "x", "1.5", "", "7junk"])
def test_cli_rejects_invalid_mask(bad):
    assert (
        subprocess.run(
            [EXE, "--reversed-mask", bad], check=False, input=b"", timeout=2
        ).returncode
        != 0
    )


def test_bridge_deadman_and_single_set():
    pytest.importorskip("rclpy")
    import time
    from unittest.mock import Mock

    from dsd_ros2 import octets
    from dsd_ros2.central_bridge_node import CentralBridge
    from geometry_msgs.msg import TwistStamped
    from std_msgs.msg import UInt8

    b = CentralBridge.__new__(CentralBridge)
    b.send = Mock()
    b.send_mode = Mock()
    b.source = "probe"
    b.boot, b.epoch, b.fast_us, b.fast_at = 3, 2, 10000, time.monotonic()
    b.last_state = (2, 1, 0)
    b.valid = True
    b.sample = b.pad_at = b.spin = b.spin_at = b.polarity_stamp = b.polarity_epoch = 0
    b.pending_polarity = None
    b.probe_stopped = False
    fmt = link.LAYOUT[link.TELEOP_INPUT]

    def pad(seq, flags):
        b.teleop(
            octets(fmt.pack(seq, 0, link.CONNECTED | flags, 1, 0, 0)),
            {"source_timestamp": time.time_ns()},
        )

    pad(1, link.R1)
    assert fmt.unpack(b.send.call_args.args[1])[-3:] == (0.0, 0.0, 0.0)
    b.send.reset_mock()
    for _ in range(2):
        b.polarity(UInt8(data=3), {"source_timestamp": time.time_ns()})
    b.send.assert_called_once_with(
        link.POLARITY_SET, link.LAYOUT[link.POLARITY_SET].pack(3, 2, 10000, 3)
    )
    b.pending_polarity = None
    b.polarity_epoch = 2
    msg = TwistStamped()
    msg.header.frame_id = "base_link"
    msg.twist.angular.z = 0.5
    b.probe_twist(msg, {"source_timestamp": time.time_ns()})
    pad(2, link.R1)
    assert fmt.unpack(b.send.call_args.args[1])[-3:] == (0.0, 0.0, 0.5)
    b.send.reset_mock()
    pad(3, 0)
    pad(4, link.R1)
    b.send_mode.assert_called_once_with(link.STOP)
    b.send.assert_not_called()
    assert b.spin == 0


def test_host_reboot_invalidates_cache(tmp_path, monkeypatch):
    from dsd_ros2 import polarity_probe
    path = tmp_path / "cache.json"
    save_verified(3, 7, path)
    monkeypatch.setattr(polarity_probe, "host_boot", lambda: "another-boot")
    assert load_cache(3, path) is None


@pytest.mark.parametrize("mask", range(8))
def test_trial_requires_current_ack(mask):
    pytest.importorskip("rclpy")
    import time
    from unittest.mock import Mock
    from dsd_ros2.central_bridge_node import CentralBridge
    from std_msgs.msg import UInt8MultiArray

    b = CentralBridge.__new__(CentralBridge)
    b.source, b.use_cache = "trial", True
    b.send, b.send_mode, b.get_logger = Mock(), Mock(), Mock()
    b.boot, b.epoch, b.trial_mask = 8, 3, mask
    b.pending_polarity = None
    b.polarity_epoch, b.polarity_mask = 0, 0
    b.restore_trial_mask(100)
    b.restore_trial_mask(120)
    b.send.assert_called_once_with(link.POLARITY_SET, link.LAYOUT[link.POLARITY_SET].pack(8, 3, 100, mask))
    run = UInt8MultiArray(data=[link.RUN_TRAJ])
    for epoch, applied, expected in [(2, mask, link.STOP), (3, mask ^ 1, link.STOP), (3, mask, link.RUN_TRAJ)]:
        b.polarity_epoch, b.polarity_mask = epoch, applied
        b.mode(run, {"source_timestamp": time.time_ns()})
        b.send_mode.assert_called_with(expected)


def save_verified(boot, mask, path):
    probe = Probe(mask)
    probe.phase, probe.verified = "DONE", True
    save_cache(boot, probe, path)


def test_legacy_manual_and_mount(tmp_path, monkeypatch):
    import json
    from dsd_ros2 import polarity_probe as pol
    path = tmp_path / "cache"
    with pytest.raises(ValueError):
        save_cache(1, Probe(3), path)
    save_verified(1, 3, path)
    data = json.loads(path.read_text())
    for change in ({"verified": False}, {"verified": 1}, {"provenance": "manual"},
                   {"fingerprint": "other"}, {"mask": True}):
        path.write_text(json.dumps(data | change))
        assert pol.GroundProbe(1, path).reused is False
    path.write_text(json.dumps(dict(mask=3, host_boot_id=pol.host_boot(), central_boot_id=1)))
    assert load_cache(1, path) is None
    save_verified(1, 3, path)
    monkeypatch.setattr(pol, "AZIMUTH_DEG", (0, 120, 240))
    assert load_cache(1, path) is None
