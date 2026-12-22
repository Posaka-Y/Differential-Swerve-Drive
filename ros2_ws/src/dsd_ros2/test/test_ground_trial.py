"""Real trial callbacks and standard stepped Central, no device or ROS traffic."""
import json
from itertools import groupby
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
from dsd_ros2.bridge_policy import BridgePolicy
from dsd_ros2.planner_node import Planner
from dsd_ros2 import contract_msgs as cm, rotation
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus
from rclpy.time import Time
from dsd_ros2.polarity_probe import load_cache
from dsd_ros2.trial_runner_node import TrialRunner
from dsd_ros2.field_map_node import rectangles
from dsd_ros2.trajectory import TrenchCycle
from dsd_ros2.trial_scenarios import Scenario
from tools.constants.control_gains import GAINS_HASH, GAINS
from tools.constants.robot_constants import CONSTANTS_HASH
from tools.link import dsd_link as link

EXE = Path(__file__).resolve().parents[4] / "central_firmware/build/host/sil/sil_bridge_cli"


def fresh():
    return {"source_timestamp": time.time_ns()}


@pytest.fixture
def runner(tmp_path, monkeypatch, request):
    monkeypatch.setenv("HOME", str(tmp_path))
    rclpy.init()
    preset = getattr(request, "param", {"multi_preset": "hold"})
    node = Planner if "planner_mode" in preset else TrialRunner
    r = node(parameter_overrides=[
        Parameter("ground_trial", value=True),
        *(Parameter(k, value=v) for k, v in preset.items()),
        Parameter("require_peers", value=False)])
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


def run_sil(r, mask, reuse, trace=None, options=(), diagnostics=None):
    with subprocess.Popen([EXE, "--stepped", "--reversed-mask", str(mask), *options], stderr=diagnostics,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        field = isinstance(r, Planner)
        b = BridgePolicy()
        b.configure_policy("mission" if field else "trial", ground=True)
        b.valid = True
        seq = 0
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
        controls = []
        duration = r.route_duration if field else 0
        if not field and trace is not None:
            duration = r.plan.deadline if r.multi else r.plan.duration
        if field:
            r.motion_state = Mock()
        for n in range(1500 + math.ceil(duration*100)):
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
                    if kind == link.CONTROL_DIAG:
                        controls.append(vals[0])
                        assert vals[1] == GAINS_HASH and vals[2:] == pytest.approx(tuple(GAINS.values()))
                    if kind == link.HELLO:
                        b.bind(*vals[-2:])
                    if kind == link.STATE_FAST:
                        us, x, y, yaw, vx, vy, rate, state, _, motor, _, applied = vals
                        b.observe_state(us, state, motor, 0)
                    if kind == link.DRIVE_STATE:
                        r.drive(cm.encode_drive_state(cm.DriveStateData(
                            time.time_ns(), vals[0], list(map(math.radians, vals[1:4])),
                            [v*math.tau/60 for v in vals[4:7]], [0.]*3, list(vals[13:16]),
                            list(vals[16:19]), list(vals[19:22]), list(vals[22:25]))))
                    if kind == link.POLARITY_ACK:
                        assert vals == b.pending_polarity
                        assert b.acknowledge(vals)
                        acks.append(vals)
                        r.receive_ack(String(data=json.dumps(dict(zip(
                            ("boot", "epoch", "state_us", "mask"), vals)))))
            ns = time.time_ns()
            odom = Odometry()
            odom.header.frame_id = "odom"
            odom.header.stamp = Time(nanoseconds=ns).to_msg()
            odom.pose.pose.position.x, odom.pose.pose.position.y = x, y
            odom.pose.pose.orientation = rotation(yaw)
            odom.twist.twist.linear.x, odom.twist.twist.linear.y = vx, vy
            odom.twist.twist.angular.z = rate
            r.odom(odom)
            if n % 10 == 0:
                r.diag(DiagnosticArray(header=odom.header, status=[DiagnosticStatus(name="Central")]))
            if field:
                pose = PoseWithCovarianceStamped()
                pose.header.frame_id = "map"
                pose.header.stamp = odom.header.stamp
                pose.pose.pose.orientation = rotation(yaw)
                pose.pose.pose.position.x = x + 2. + (.001 if r.start else 0.)
                pose.pose.pose.position.y = y
                r.localization(pose)
                r.health(cm.encode_localization_status(cm.LocalizationStatusData(
                    ns, "map", cm.MODE_FULL, True, True, True, 0., 10, False)))
            primed = r.start is not None
            r.update(UInt64MultiArray(data=[us, b.epoch, state, applied, ns, b.boot]))
            if trace is not None and r.start is not None:
                trace.append(((us-r.start)*1e-6, r.pose[0], r.twist))
                if r.done:
                    assert json.loads(r.status.publish.call_args.args[0].data)["phase"] == "complete"
                    assert len(controls) > 1 and all(b-a == 500000 for a, b in zip(controls, controls[1:]))
                    assert not decoder.drops
                    assert state == 3 and applied and r.sent
                    assert list(r.mode.publish.call_args.args[0].data) == [link.STOP]
                    return
            if field and not r.start:
                r.motion_state.publish.assert_not_called()
                r.chunks.publish.assert_not_called()
            if field and r.done:
                assert (us-r.start)*1e-6 >= duration
                assert not decoder.drops and state == 3 and applied
                assert abs(complex(x, y)) < .005
                assert [list(c.args[0].data) for c in r.mode.publish.call_args_list] == [
                    *([] if reuse else [[link.RUN_PROBE]]), [link.RUN_TRAJ], [link.STOP]]
                return
            assert not r.done, r.status.publish.call_args
            if r.probe:
                phases.add(r.probe.phase)
            if r.start is not None and not primed:
                if field:
                    assert (r.origin, r.yaw) == pytest.approx((0j, 0.))
                elif r.multi or r.plan.name != "trench_cycle":
                    assert (r.origin, r.heading) == r.pose
                else:
                    assert (r.origin, r.heading) == (0j, 0.)
                assert acks == sent and acks[-1][-1] == mask
                assert load_cache(b.boot) == mask
            if r.start and (r.started if field else r.sent) and state == 3 and applied:
                if field:
                    assert r.origin == pytest.approx(-.001+0j)

                assert r.probe.reused == reuse
                if reuse:
                    assert len(sent) == 1 and not r.velocity.publish.called
                else:
                    assert {"VERIFY", "RETURN", "SETTLE", "DONE"} <= phases
                    assert sent[-1][2] > sent[-2][2]
                    assert abs(math.degrees(yaw-r.probe.origin[2])) <= 3
                if field and r.mpc:
                    assert r.mpc_stats is not None
                    return
                if not field and trace is None:
                    return
        pytest.fail(str(phases))


@pytest.mark.parametrize("runner", [dict(route="trench_cycle", planner_mode="feedforward")], indirect=True)
@pytest.mark.parametrize("mask", range(8))
def test_field_localized_handoff(runner, mask):
    run_sil(runner, mask, False)


@pytest.mark.parametrize("runner", [
    dict(multi_preset="hold"), dict(multi_preset="repeat30"), dict(multi_preset="speeds"),
    dict(route="trench_cycle"), dict(route="trench_cycle", planner_mode="mpc"),
], indirect=True)
def test_ground_reuse(runner):
    from dsd_ros2.polarity_probe import Probe, save_cache
    probe = Probe(5)
    probe.phase, probe.verified = "DONE", True
    save_cache(1, probe)
    run_sil(runner, 5, True)


@pytest.mark.parametrize("runner", [dict(trial_config=str(
    Path(__file__).resolve().parents[1] / "config/trials/hold.yaml"))], indirect=True)
def test_reuse_single_trial(runner):
    from dsd_ros2.polarity_probe import Probe, save_cache
    probe = Probe(3)
    probe.phase, probe.verified = "DONE", True
    save_cache(1, probe)
    run_sil(runner, 3, True)


@pytest.mark.parametrize("event", ["disconnect", "stick", "circle", "options", "timeout", "reboot"])
def test_no_resume(runner, event):
    r = runner
    r.drive_fault = r.central_fault = False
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
    b = BridgePolicy()
    b.configure_policy(source)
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
    b = BridgePolicy()
    b.ob_mode, b.ob_ready, b.valid = "rotation", True, True
    assert not b.allows(link.MODE_REQ, link.LAYOUT[link.MODE_REQ].pack(link.RUN_PROBE, 1))


RADIUS = 0.400  # provisional footprint from simulation/map_route/README.md


def clearance(a, b, walls):
    """Exact distance for axis-aligned legs. Conservative bounding box for SIL steps."""
    return min(math.hypot(max(x-max(a.real, b.real), min(a.real, b.real)-r, 0),
                          max(y-max(a.imag, b.imag), min(a.imag, b.imag)-t, 0))
               for x, y, r, t in walls) - RADIUS


@pytest.mark.parametrize("team", ["blue", "red"])
def test_clearance(team):
    _, walls = rectangles()
    for speed in (0.5, 1., 1.5):
        plan = TrenchCycle(speed, team)
        trial = Scenario("trench_cycle", speed_m_s=speed, team=team)
        points = [plan.home+p for p in plan.points]
        assert points[2] == pytest.approx(3.5+2.481j)
        assert points[5] == pytest.approx(3.5+4.443j)
        assert points[0] == points[-1]
        assert min(clearance(a, b, walls) for a, b in zip(points, points[1:])) == pytest.approx(.081)
        for i, (start, h) in enumerate(zip(plan.starts, plan.travel)):
            mid = start + h/2
            assert abs(plan.sample(mid).velocity) <= speed + 1e-12
            assert trial.sample(mid) == plan.sample(mid)
            assert trial.sample(start+h+.2).position == plan.points[i+1]


@pytest.mark.parametrize("runner", [
    dict(route="trench_cycle", team=team, trench_speed=speed)
    for team in ("blue", "red") for speed in (0.5, 1.0)
], indirect=True)
def test_ground_trench_cycle(runner):
    trace = []
    run_sil(runner, 0, False, trace)
    _, walls = rectangles()
    plan = runner.plan
    home = plan.cycle.home
    arrival = plan.duration - 1.
    worst = settled = 0.
    margin = math.inf
    previous = home
    for t, pos, (vx, vy, omega) in trace:
        margin = min(margin, clearance(previous, home+pos, walls))
        previous = home+pos
        worst = max(worst, abs(pos-plan.sample(t).position))
        if t >= arrival and (abs(pos) > .005 or math.hypot(vx, vy) > .005 or abs(omega) > .02):
            settled = t-arrival+.01
    print(f"{runner.trial_config} peak={worst*1000:.3f} mm margin={margin*1000:.3f} mm "
          f"return={abs(pos)*1000:.3f} mm settle={settled:.3f} s")
    assert t >= plan.duration and margin > 0 and worst < .081 and abs(pos) < .005 and settled < .8


@pytest.mark.parametrize("mission", [True, False])
def test_field_hardware_launch(mission):
    import runpy
    from launch import LaunchContext
    from unittest.mock import patch

    path = Path(__file__).resolve().parents[1] / "launch/robot.launch.py"
    launch = runpy.run_path(str(path))
    ctx = LaunchContext()
    for action in launch["generate_launch_description"]().entities[:-1]:
        action.execute(ctx)
    ctx.launch_configurations.update(mode="field", sim="false", use_field_map="true",
                                     planner_mode="mpc", bag_profile="off",
                                     route="" if mission else "trench_cycle",
                                     use_mission="true" if mission else "false")
    nodes = {}

    def record(executable, parameters, **kwargs):
        nodes[executable] = parameters[-1]

    with patch("launch_ros.actions.Node", record):
        runpy.run_path(str(path))["robot"](ctx)
    assert nodes["dsd_central_bridge"]["control_source"] == "mission"
    assert nodes["dsd_central_bridge"]["use_polarity_cache"]
    assert nodes["dsd_planner"]["ground_trial"]
    assert nodes["dsd_planner"]["planner_mode"] == "mpc"
    assert nodes["dsd_teleop"]["multi_trial"] and not nodes["dsd_teleop"]["manual"]
    assert "dsd_trial" not in nodes and "dsd_field_map" in nodes
    if mission:
        assert nodes["dsd_mission"]["ground_trial"]


def test_hold_drift(runner, tmp_path):
    log = tmp_path / "hold.txt"
    with log.open("w") as stream:
        run_sil(runner, 0, False, [], ("--curvature", "-0.24", "--lateral-slip", "-0.05",
                                       "--trace-hold"), stream)
    rows = [list(map(float, line.split())) for line in log.read_text().splitlines()]
    windows = [list(group) for stop, group in groupby(rows, key=lambda row: row[1]) if stop]
    windows = [w for w in windows if len(w) > 40][1:]  # omit the initial dwell
    assert len(windows) == 10
    lateral = max(abs(w[-1][2]) for w in windows)
    yaw = max(abs(math.degrees(w[-1][3])) for w in windows)
    commands = max(sum(row[4] for row in w)/len(w) for w in windows)
    holding = min(sum(bool(int(row[5]) & bit) for row in w)/len(w)
                  for w in windows for bit in (1, 2, 4))
    swing = max(max(axis)-min(axis) for w in windows for axis in list(zip(*w))[6:])
    print(f"{lateral=} {yaw=} {commands=} {holding=} {swing=}")
    assert lateral <= .010 and yaw <= 1
    assert commands < .01 and holding >= .9 and swing <= 2


@pytest.mark.parametrize("runner", [dict(route="trench_cycle", planner_mode="feedforward")], indirect=True)
@pytest.mark.parametrize("event", ["odom", "partial", "timeout", "lost", "position", "yaw", "no_lock", "stale_odom"])
def test_field_map_guard(runner, event):
    r = runner
    r.session = (1, 1)
    r.survey = (0j, 0.)
    r.report = Mock()

    def frame(ms, mode, offset=0j, yaw=0.):
        ns = (1000+ms)*1_000_000
        r.pose_ns = ns
        p = r.route_plan.sample((ms-60)/1000).position + offset
        r.pose = p, yaw
        r.pair_pose(ns, "odom", r.pose)
        r.pair_pose(ns, "map", r.pose)
        full = mode == cm.MODE_FULL
        r.health(cm.encode_localization_status(cm.LocalizationStatusData(
            ns, "map", mode, full, full, full, 0., 10, False)))
        if not r.done:
            r.plan_state(UInt64MultiArray(data=[ns//1000, 1, 3 if ms >= 60 else 2, 0, ns, 1]))

    frame(0, cm.MODE_ODOM_ONLY if event == "no_lock" else cm.MODE_FULL)
    if event != "no_lock":
        for ms in (20, 40, 60):
            frame(ms, cm.MODE_FULL)
        assert not r.done and r.started
        if event in ("odom", "partial", "timeout"):
            mode = cm.MODE_PARTIAL_WALL if event == "partial" else cm.MODE_ODOM_ONLY
            length = 2000 if event == "timeout" else 1000
            for ms in range(80, 80+length, 20):
                frame(ms, mode)
                assert not r.done
            if event != "timeout":
                frame(1080, cm.MODE_FULL)
                assert not r.done and r.bridge_since_ns is None
                assert r.chunks.publish.call_count == 55
                return
            frame(2080, mode)
            assert not r.done
            frame(2100, mode)
        elif event == "stale_odom":
            frame(80, cm.MODE_ODOM_ONLY)
            r.approved = r.session
            r.probe = Mock(phase="DONE")
            r.start, r.previous, r.last = r.start_us, 3, time.monotonic()
            r.drive_fault = r.central_fault = False
            r.drive_us = 1_140_000
            r.diag_ns = r.pad_at = time.time_ns()
            r.pose_ns = r.diag_ns - 60_000_000
            r.update(UInt64MultiArray(data=[r.drive_us, 1, 3, 0, r.diag_ns, 1]))
            r.report.assert_called_once_with("aborted", "fault or stale feedback")
        elif event == "lost":
            frame(80, cm.MODE_LOST)
        else:
            offset, yaw = (.061+0j, 0.) if event == "position" else (0j, math.radians(5.1))
            frame(80, cm.MODE_FULL, offset, yaw)
            assert Scenario("trench_cycle").evaluate(.02, r.pose[0], yaw)["safety_fault"]
            r.report.assert_called_once_with("aborted", "tracking safety limit")
    assert r.done and list(r.mode.publish.call_args.args[0].data) == [link.STOP]
