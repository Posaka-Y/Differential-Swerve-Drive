import math
import subprocess
from pathlib import Path

import pytest
from dsd_ros2.polarity_probe import TANGENTS, PolaritySession, Probe, infer, load_cache, save_cache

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
                send(link.MODE_REQ, link.RUN_PROBE, 2)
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
    from dsd_ros2.bridge_policy import BridgePolicy
    from geometry_msgs.msg import TwistStamped
    from std_msgs.msg import UInt8

    b = BridgePolicy()
    b.send = Mock()
    b.send_mode = Mock()
    b.configure_policy("probe")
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
def test_teleop_restore_retry(mask, tmp_path, monkeypatch):
    import time
    from unittest.mock import Mock
    from types import SimpleNamespace
    from dsd_ros2.bridge_policy import BridgePolicy
    from dsd_ros2.polarity_probe import DEFAULT_CACHE

    monkeypatch.setenv("HOME", str(tmp_path))
    save_verified(8, mask, DEFAULT_CACHE)
    b = BridgePolicy()
    b.configure_policy("teleop", cached=True)
    b.send, b.send_mode = Mock(), Mock()
    b.valid, b.boot, b.epoch, b.fast_us = True, 8, 2, 10
    b.last_state = (0, 0)
    def mode(action):
        b.mode(SimpleNamespace(data=[action]), {"source_timestamp": time.time_ns()})
    b.ready(50)
    b.send.assert_not_called()
    mode(link.ARM)
    b.epoch, b.last_state, b.fast_at, b.pad_at = 3, (2, 1), time.monotonic(), time.time_ns()
    b.ready(100)
    b.ready(120)
    b.send.assert_called_once_with(link.POLARITY_SET, link.LAYOUT[link.POLARITY_SET].pack(8, 3, 100, mask))
    mode(link.RUN_TELEOP)
    b.ready(50100)
    assert b.send.call_count == 2
    assert not b.acknowledge((8, 3, 100, mask))
    assert not b.acknowledge((8, 2, 50100, mask))
    assert not b.acknowledge((8, 3, 50100, mask ^ 1))
    b.send_mode.assert_called_once_with(link.ARM)
    assert b.acknowledge((8, 3, 50100, mask))
    assert [c.args[0] for c in b.send_mode.call_args_list] == [link.ARM, link.RUN_TELEOP]
    mode(link.STOP)
    b.ready(100100)
    mode(link.RUN_TELEOP)
    assert not b.acknowledge((8, 3, 50100, mask))
    b.send_mode.assert_called_with(link.STOP)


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
        assert pol.PolaritySession((1, 2), path).reused is False
    path.write_text(json.dumps(dict(mask=3, host_boot_id=pol.host_boot(), central_boot_id=1)))
    assert load_cache(1, path) is None
    save_verified(1, 3, path)
    monkeypatch.setattr(pol, "AZIMUTH_DEG", (0, 120, 240))
    assert load_cache(1, path) is None


@pytest.mark.parametrize("event", ["retry", "stop", "disconnect", "manual_cache"])
def test_cached_manual_sil(tmp_path, monkeypatch, event):
    """Drop an ACK on the real V3 wire. A delayed reply cannot undo a stop."""
    import time
    from types import SimpleNamespace
    from dsd_ros2.bridge_policy import BridgePolicy
    from dsd_ros2.polarity_probe import DEFAULT_CACHE

    monkeypatch.setenv("HOME", str(tmp_path))
    save_verified(1, 3, DEFAULT_CACHE)
    if event == "manual_cache":
        Path(DEFAULT_CACHE).expanduser().write_text('{"mask":3}')
    policy = BridgePolicy()
    policy.configure_policy("teleop", cached=True)
    policy.valid = True
    modes, replies = [], []
    seq = 0
    with subprocess.Popen([EXE, "--stepped", "--reversed-mask", "3"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        def send(kind, payload):
            nonlocal seq
            if kind == link.MODE_REQ:
                modes.append(payload[0])
            seq += 1
            child.stdin.write(link.encode(kind, seq, payload))

        def mode(action):
            policy.mode(SimpleNamespace(data=[action]), {"source_timestamp": time.time_ns()})

        policy.send = send
        send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
        decoder = link.Decoder()
        requested = False
        for n in range(40):
            flags = link.CONNECTED | link.NEUTRAL
            if event == "disconnect" and replies:
                flags = 0
            data = link.LAYOUT[link.TELEOP_INPUT].pack(n+1, 0, flags, 0, 0, 0)
            policy.teleop(SimpleNamespace(data=[bytes([v]) for v in data]), {"source_timestamp": time.time_ns()})
            if n == 3:
                mode(link.ARM)
            send(link.TIME_SYNC, link.SYNC_REQ.pack(n))
            child.stdin.flush()
            barrier = False
            while not barrier:
                data = child.stdout.read1(4096)
                assert data
                for packet in decoder.feed(data):
                    if packet.type == link.TIME_SYNC:
                        barrier = True
                        continue
                    vals = link.LAYOUT[packet.type].unpack(packet.payload)
                    if packet.type == link.HELLO:
                        policy.bind(*vals[-2:])
                    elif packet.type == link.STATE_FAST:
                        us, x, y, yaw, _, _, _, state, _, motor, bits, _ = vals
                        assert (x, y, yaw) == (0., 0., 0.)
                        policy.observe_state(us, state, motor, bits)
                        if state == 2 and not requested:
                            requested = True
                            mode(link.RUN_TELEOP)
                    elif packet.type == link.POLARITY_ACK:
                        replies.append(vals)
                        assert vals[-1] == 3
                        if event == "stop":
                            mode(link.STOP)
                        if len(replies) == 2:
                            assert event == "retry" and policy.acknowledge(vals)
        assert requested
        if event == "retry":
            assert len(replies) == 2
            assert modes == [link.ARM, link.RUN_TELEOP]
        else:
            assert modes[0] == link.ARM and set(modes[1:]) == {link.STOP}
            if event == "manual_cache":
                assert not replies
            else:
                assert not policy.acknowledge(replies[0])


@pytest.mark.parametrize("settles", [True, False])
def test_ack_waits_for_still_wheels(settles):
    """Field 181307: the only ACK landed at 3.11 rpm, 70 ms before the wheels stopped."""
    import dsd_ros2.polarity_probe as pol
    probe = pol.PolaritySession((152, 2), None)
    us, rpm = 1_000_000, (0., 0., 0.)

    def advance():
        nonlocal us
        us += 20_000
        probe.advance(us, us, 2, (0., 0., 0.), 0., (0., 0., 0.), rpm)

    while probe.request is None:
        advance()
    probe.accept(152, 1, us, probe.mask)  # Another epoch never counts.
    assert probe.ack is None
    probe.accept(152, 2, us, probe.mask)
    rpm = (.53, 0., 3.11)
    for _ in range(4):
        advance()
        assert probe.phase == "ACK"
    if settles:
        rpm = (0., 0., 0.)
        advance()
        assert probe.phase == "TRIAL" and probe.ack is None
    else:
        for _ in range(20):
            advance()
        assert (probe.phase, probe.reason) == ("ABORT", "POLARITY_ACK timeout")


def test_brake_rebound_delays_set():
    """Field 184446: wheel 2 read 2.05 rpm, then rebounded to 10.8 and Central refused SET."""
    import dsd_ros2.polarity_probe as pol
    probe = pol.PolaritySession((153, 2), None)
    us = 1_000_000
    tail = [11.59, 2.05, 5.68, 10.83, 5.45, 4.32, 4.77, 2.12, 4.32, 9.24, 1.29, .53, 4.77, 2.12,
            -.91, -.15]
    wheel = [30.]*14 + tail + [0.]*20  # 20 ms reports; the first slow one is past 0.3 s.
    for i, rpm in enumerate(wheel):
        us += 20_000
        probe.advance(us, us, 2, (0., 0., 0.), 0., (0., 0., 0.), (0., rpm, 0.))
        if probe.request is not None:
            break
    assert probe.phase == "ACK" and all(abs(v) <= 3 for v in wheel[i-5:i+1])
    assert i >= 14+len(tail)-1

    moving = pol.PolaritySession((153, 2), None)
    for i in range(80):
        us += 20_000
        moving.advance(us, us, 2, (0., 0., 0.), 0., (0., 0., 0.), (0., 5. if i % 4 else 0., 0.))
        assert moving.request is None
    assert (moving.phase, moving.reason) == ("ABORT", "brake timeout")


@pytest.mark.parametrize("start_ms, duration_ms, peak", [
    (385, 25, 6.287),  # 203000
    (400, 40, 7.272),  # 211920
    (475, 25, -6.287),  # Rebound during the hold resets the clock.
])
def test_settle_rebound_delays_final_set(tmp_path, start_ms, duration_ms, peak):
    path = tmp_path / "cache"
    p = PolaritySession((162, 1), path)
    p.mask, p.verified, p.next_phase = 2, True, "RETURN"
    p.origin = (0., 0., 0.)
    p.enter("RETURN", 0.)
    pose = (.0045, 0., math.radians(.82))
    end_ms = start_ms + duration_ms
    for ms in range(0, end_ms + 111, 5):
        rpm = peak if start_ms <= ms < end_ms else 0.
        us = ms * 1000
        assert p.advance(us, us, 2, pose, 0., TANGENTS, (0., rpm, 0.)) == 0
        if p.request is not None:
            break
        assert p.phase == "SETTLE" and not path.exists()
    assert end_ms + 100 <= ms <= end_ms + 105
    assert (p.phase, p.request, load_cache(162, path)) == ("ACK", 2, 2)
    p.accept(162, 1, us, 2)
    p.advance(us + 5000, us + 5000, 2, pose, 0., TANGENTS, (0., 0., 0.))
    assert p.phase == "DONE" and p.request is None


@pytest.mark.parametrize("period_ms", [20, 80])
def test_settle_timeout_with_sustained_or_intermittent_motion(period_ms):
    p = Probe()
    sample(p, 0)
    p.enter("SETTLE", 0)
    for ms in range(0, 1240, 20):
        rpm = -3.01 if ms % period_ms == 0 else 0.
        assert sample(p, ms / 1000, rpm=(0., 0., rpm)) == 0
        assert p.request is None
        if p.phase == "ABORT":
            break
        assert p.phase == "SETTLE"
    assert 1200 <= ms <= 1220 and p.reason == "settle timeout"
    assert sample(p, 1.5) == 0 and p.phase == "ABORT"


@pytest.mark.parametrize("rpm", [0., 6.287])
def test_settle_rejects_yaw_residual_even_while_waiting(rpm):
    p = Probe()
    sample(p, 0)
    p.enter("SETTLE", 0)
    sample(p, .4, rpm=(0., rpm, 0.), pose=(0., 0., math.radians(-3.01)))
    assert (p.phase, p.reason, p.request) == ("ABORT", "return residual", None)
