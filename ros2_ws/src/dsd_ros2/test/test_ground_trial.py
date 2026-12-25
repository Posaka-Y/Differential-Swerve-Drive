"""Real trial callbacks and standard stepped Central, no device or ROS traffic."""
import cmath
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
from dsd_ros2.field_map_node import field_grid, rectangles
from dsd_ros2.trajectory import TRENCH_ROUTES, TrenchCycle
from dsd_ros2.session_node import SessionNode
from dsd_ros2.trial_scenarios import Scenario
from tools.constants.control_gains import GAINS_HASH, GAINS, YAW6_HASH, YAW6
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


def run_sil(r, mask, reuse, trace=None, options=(), diagnostics=None, drift=0j, departure=None, interrupt=None):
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
            child.stdin.write(link.encode(kind, seq & 0xffff, payload))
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
            if departure:
                initial, heading = departure
                r.get_clock = Mock()  # Scan freshness uses the stepped simulation clock.
                from dsd_ros2.trajectory import field_home
                home = field_home(r.team) if r.field_margin else complex(6.612 if r.team == "blue" else .388, 3.462)
                lost_modes = set()
            else:
                home = r.route_plan.home
                initial = 6.493785694467013+3.4632624415748663j if r.measured_departure else home
                if r.route == "trench_four_fast":
                    initial = home
                heading = math.pi/2 if r.use_map_localization else math.radians(r.start_yaw_deg)
            walls = bay_timber()
            anchor, axis = 0j, cmath.exp(1j*heading)
            previous = initial
            margin = math.inf
            peak = 0.
            r.motion_state = Mock()
        for n in range(1500 + math.ceil(duration*100)):
            flags = link.CONNECTED | link.NEUTRAL | (link.R1 if state in (2, 3) else 0)
            if interrupt == "circle" and r.lap == 2 and us-r.start_us > 60_000_000:
                flags |= link.CIRCLE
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
                        tag, gains = (YAW6_HASH, YAW6) if "--yaw6" in options else (GAINS_HASH, GAINS)
                        assert vals[1] == tag and vals[2:] == pytest.approx(tuple(gains.values()))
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
            if departure:
                ns = 1_000_000_000 + us*1000
                r.get_clock.return_value.now.return_value = Time(nanoseconds=ns)
            odom = Odometry()
            odom.header.frame_id = "odom"
            odom.header.stamp = Time(nanoseconds=ns).to_msg()
            odom.pose.pose.position.x, odom.pose.pose.position.y = x, y
            odom.pose.pose.orientation = rotation(yaw)
            odom.twist.twist.linear.x, odom.twist.twist.linear.y = vx, vy
            odom.twist.twist.angular.z = rate
            if interrupt == "moving" and r.start and us-r.start > 51_000_000:
                odom.twist.twist.linear.x = .03
            r.odom(odom)
            if n % 10 == 0:
                r.diag(DiagnosticArray(header=odom.header, status=[DiagnosticStatus(name="Central")]))
            if field:
                current = initial + drift + axis*(complex(x, y)-anchor)
                if r.start is not None and not r.use_map_localization:
                    ref = r.route_plan.sample((us-r.start)*1e-6).position
                    commanded = r.origin + cmath.exp(1j*r.yaw)*ref
                    peak = max(peak, abs(complex(x, y)-commanded))
                if r.field_margin:
                    assert .488 <= current.real <= 6.512
                margin = min(margin, clearance(previous, current, walls))
                previous = current
                assert not r.drive_fault
                if departure:
                    distance = abs(current-home)
                    mode = (cm.MODE_FULL if distance > .55 else
                            cm.MODE_ODOM_ONLY if distance > .30 else cm.MODE_LOST)
                    full = mode == cm.MODE_FULL
                    if full:
                        r.pair_pose(ns, "map", (current, yaw+heading))
                    else:
                        lost_modes.add(mode)
                    r.health(cm.encode_localization_status(cm.LocalizationStatusData(
                        ns, "map", mode, full, full, full, 0., 10, False)))
                if r.measured_departure:
                    full = not r.start or us-r.start < 500000
                    if len(r.caps) > 1:
                        full = interrupt != "lost" or not r.start or us-r.start < 50_000_000
                    if full:
                        p, angle = current, yaw+heading
                        if r.start and us-r.start > 51_800_000:
                            if interrupt == "offset":
                                p += .07
                            if interrupt == "turn":
                                angle += math.radians(6)
                        r.pair_pose(ns, "map", (p, angle))
                    r.health(cm.encode_localization_status(cm.LocalizationStatusData(
                        ns, "map", cm.MODE_FULL if full else cm.MODE_PARTIAL_WALL,
                        full, True, True, .01, 100, False)))
                if drift:
                    # Only the middle traversal has a map fix. The plant's
                    # ideal odometry is expressed in a displaced field frame.
                    elapsed = (us-r.start)*1e-6 if r.start else -1.
                    full = r.route_plan.starts[1]+1 < elapsed < r.route_plan.starts[1]+2.5
                    mode = cm.MODE_LOST if elapsed >= r.route_plan.starts[2] else cm.MODE_ODOM_ONLY
                    if full:
                        r.pair_pose(ns, "map", (current, yaw+cmath.phase(axis)))
                        mode = cm.MODE_FULL
                    r.health(cm.encode_localization_status(cm.LocalizationStatusData(
                        ns, "map", mode, full, full, full, 0., 10, False)))
                if r.use_map_localization:
                    pose = PoseWithCovarianceStamped()
                    pose.header.frame_id = "map"
                    pose.header.stamp = odom.header.stamp
                    # North in map at zero odometry yaw, with a small live correction.
                    pose.pose.pose.orientation = rotation(yaw + math.pi/2)
                    pose.pose.pose.position.x = current.real + (.001 if r.start else 0.)
                    pose.pose.pose.position.y = current.imag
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
            if field and r.start and len(r.caps) > 1 and n % 100 == 0:
                # Bound mock history during the long runs, like the live streams.
                r.motion_state.reset_mock()
                r.chunks.reset_mock()
            if field and r.done:
                if interrupt:
                    assert list(r.mode.publish.call_args.args[0].data) == [link.STOP]
                    return
                assert (us-r.start)*1e-6 >= r.route_duration
                print(f"SIL {r.team=} {heading=} {departure=} "
                      f"peak={peak*1000:.3f} mm timber margin={margin*1000:.3f} mm")
                assert peak < .060
                # Off-center departures already have only 70/78 mm at rest.
                required = min(.080, clearance(initial, initial, walls)-.0001) if departure else .080
                # The 1.20 candidate has a separate 50 mm timber criterion
                # (trench-ramp-20261223). Retain 80 mm for all baseline runs.
                if r.route == "trench_four_fast":
                    assert peak <= .045
                    required = .075
                if r.measured_departure and 1.2 in r.caps:
                    required = .050
                assert margin >= required
                assert not decoder.drops and state == 3 and applied
                if departure:
                    assert r.route_plan.leg is not None
                    assert yaw-r.probe.origin[2] == pytest.approx(math.tau, abs=math.radians(3))
                    assert lost_modes == {cm.MODE_ODOM_ONLY, cm.MODE_LOST}
                if drift:
                    assert peak < .035
                if drift or departure or r.measured_departure:
                    print(f"physical home error={abs(current-home)*1000:.3f} mm")
                    assert abs(current-home) < .005
                else:
                    assert abs(complex(x, y)) < .005
                assert [list(c.args[0].data) for c in r.mode.publish.call_args_list] == [
                    *([] if reuse else [[link.RUN_PROBE]]), [link.RUN_TRAJ], [link.STOP]]
                return
            assert not r.done, r.status.publish.call_args
            if r.probe:
                phases.add(r.probe.phase)
            if r.start is not None and not primed:
                if departure or (field and r.measured_departure):
                    assert r.route_plan.sample(0).position == pytest.approx(current)
                elif field and not r.use_map_localization:
                    # The known heading applies at ARMED, after any probe rotation.
                    anchor = complex(x, y)
                    axis = cmath.exp(1j*(heading-yaw))
                    assert r.yaw == pytest.approx(math.remainder(yaw-heading, math.tau))
                elif field:
                    assert (r.origin, r.yaw) == pytest.approx((1j*home, -math.pi/2))
                elif r.multi or r.plan.name not in TRENCH_ROUTES:
                    assert (r.origin, r.heading) == r.pose
                else:
                    assert (r.origin, r.heading) == (0j, 0.)
                assert acks == sent and acks[-1][-1] == mask
                assert load_cache(b.boot) == mask
            if r.start and (r.started if field else r.sent) and state == 3 and applied:
                if field and r.use_map_localization:
                    assert r.origin == pytest.approx(1j*(home+.001))

                assert r.probe.reused == reuse
                if reuse:
                    assert len(sent) == 1 and not r.velocity.publish.called
                else:
                    assert {"VERIFY", "RETURN", "SETTLE", "DONE"} <= phases
                    assert sent[-1][2] > sent[-2][2]
                    expected = r.probe.origin[2]
                    if departure:
                        expected += r.route_plan.sample((us-r.start)*1e-6).yaw-r.route_plan.heading
                    assert abs(math.degrees(yaw-expected)) <= 3
                if field and r.mpc:
                    assert r.mpc_stats is not None
                    if r.route not in ("trench_smooth", "trench_four_smooth"):
                        return
                if not field and trace is None:
                    return
        pytest.fail(str(phases))


@pytest.mark.parametrize("runner", [
    dict(route="trench_cycle", planner_mode="feedforward", start_yaw_deg=heading,
         trench_speed=speed, use_map_localization=False)
    for heading in (90., 180.) for speed in (.5, 1.)
], indirect=True)
def test_field_odometry_sil(runner):
    assert not runner.use_map_localization
    run_sil(runner, 0, False)


@pytest.mark.parametrize("runner", [dict(route="trench_cycle", planner_mode="feedforward", use_map_localization=True)], indirect=True)
@pytest.mark.parametrize("mask", range(8))
def test_field_localized_handoff(runner, mask):
    run_sil(runner, mask, False)


@pytest.mark.parametrize("runner", [
    dict(multi_preset="hold"), dict(multi_preset="repeat30"), dict(multi_preset="speeds"),
    dict(route="trench_cycle"), dict(route="trench_cycle", planner_mode="mpc", use_map_localization=True),
    dict(route="trench_cycle", planner_mode="feedforward", start_yaw_deg=90.0),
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


def bay_timber():
    # The provisional 400 mm disc overlaps the perimeter at home (350 mm).
    # Measure trench clearance separately from the start-box wall distance.
    _, walls = rectangles()
    return [wall for wall in walls if 1.962 <= wall[0] and wall[2] <= 5.038]


def clearance(a, b, walls):
    """Exact distance for axis-aligned legs. Conservative bounding box for SIL steps."""
    return min(math.hypot(max(x-max(a.real, b.real), min(a.real, b.real)-r, 0),
                          max(y-max(a.imag, b.imag), min(a.imag, b.imag)-t, 0))
               for x, y, r, t in walls) - RADIUS


@pytest.mark.parametrize("team", ["blue", "red"])
def test_clearance(team):
    walls = bay_timber()
    for speed in (0.5, 1., 1.5):
        plan = TrenchCycle(speed, team)
        trial = Scenario("trench_cycle", speed_m_s=speed, team=team)
        points = [plan.home+p for p in plan.points]
        assert points[1] == complex(plan.lane, 3.462)
        assert points[3] == pytest.approx(3.5+2.481j)
        assert points[6] == pytest.approx(3.5+4.443j)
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
    walls = bay_timber()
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


@pytest.mark.parametrize("runner", [dict(route="trench_cycle", planner_mode="feedforward", use_map_localization=True)], indirect=True)
@pytest.mark.parametrize("event", ["odom", "partial", "timeout", "lost", "position", "yaw", "no_lock", "stale_odom", "stale_status"])
def test_field_map_guard(runner, event):
    r = runner
    r.session = (1, 1)
    r.survey = (0j, 0.)
    r.report = Mock()

    def frame(ms, mode, offset=0j, yaw=0.):
        ns = (1000+ms)*1_000_000
        r.pose_ns = ns
        p = (r.route_plan.sample((ms-60)/1000).position-r.route_plan.home if ms else 0j) + offset
        r.pose = p, yaw
        r.pair_pose(ns, "odom", r.pose)
        r.pair_pose(ns, "map", (p+r.route_plan.home, yaw))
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
        elif event == "stale_status":
            r.pose_ns = 1_560_000_000
            r.plan_state(UInt64MultiArray(data=[1_560_000, 1, 3, 0, r.pose_ns, 1]))
            r.report.assert_called_once_with("aborted", "localization stale")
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


ODOM_START, ODOM_YAW = .3-.7j, .42


def field_tick(r, start, heading, ms=0, stale=None, mode=cm.MODE_FULL):
    """Pair a stationary odom origin with an arbitrary field pose, then follow the plan."""
    ns = (1000+ms)*1_000_000
    position = r.route_plan.sample((ms-60)/1000).position if ms else start
    r.pose_ns = ns
    r.pose = ODOM_START + (position-start)*cmath.exp(1j*(ODOM_YAW-heading)), ODOM_YAW
    r.pair_pose(ns, "odom", r.pose)
    if mode is not None:
        full = mode == cm.MODE_FULL
        r.pair_pose(ns, "map", (position if r.use_map_localization or r.returning or r.measured_departure else position+1j*(1+ms/1000), heading))
        r.health(cm.encode_localization_status(cm.LocalizationStatusData(
            ns, "map", mode, full, full, full, 0., 10, False)))
    if stale:
        setattr(r, stale, 0)
    r.plan_state(UInt64MultiArray(data=[ns//1000, 1, 3 if ms >= 60 else 2, 0, ns, 1]))


@pytest.mark.parametrize("runner", [
    dict(route="trench_cycle", planner_mode="feedforward", team=team,
         use_map_localization=True) for team in ("blue", "red")
], indirect=True)
@pytest.mark.parametrize("degrees", [90, -90, 180, 0])
@pytest.mark.parametrize("off_center", [False, True])
def test_field_map_chunks(runner, degrees, off_center):
    check_field_chunks(runner, math.radians(degrees), off_center, cm.MODE_FULL)


@pytest.mark.parametrize("runner", [
    dict(route="trench_cycle", planner_mode="feedforward", team=team, start_yaw_deg=degrees)
    for team in ("blue", "red") for degrees in (90., -90., 180., 0.)
], indirect=True)
@pytest.mark.parametrize("mode", [None, cm.MODE_ODOM_ONLY, cm.MODE_LOST, cm.MODE_PARTIAL_WALL, cm.MODE_FULL])
def test_field_odometry_chunks(runner, mode):
    assert not runner.use_map_localization
    check_field_chunks(runner, math.radians(runner.start_yaw_deg), False, mode)


@pytest.mark.parametrize("runner", [
    dict(route="trench_cycle", planner_mode="feedforward", start_x_m=6.45, start_y_m=3.60)
], indirect=True)
def test_field_odometry_off_center(runner):
    check_field_chunks(runner, 0., True, None)


@pytest.mark.parametrize("runner", [
    dict(route="trench_cycle", planner_mode="feedforward", start_x_m=6.661),
    dict(route="trench_cycle", planner_mode="feedforward", start_x_m=5.849),
    dict(route="trench_cycle", planner_mode="feedforward", team="red", start_x_m=.339),
    dict(route="trench_cycle", planner_mode="feedforward", team="red", start_x_m=1.151),
    dict(route="trench_cycle", planner_mode="feedforward", start_y_m=2.561),
], indirect=True)
def test_field_odometry_reject_start(runner):
    runner.report = Mock()
    field_tick(runner, runner.known_start, 0., mode=None)
    runner.report.assert_called_once_with("aborted", "start pose outside safe home zone")
    runner.chunks.publish.assert_not_called()


@pytest.mark.parametrize("runner", [
    dict(route="trench_cycle", planner_mode="feedforward", start_x_m=6.66, start_y_m=4.362)
], indirect=True)
@pytest.mark.parametrize("dp,dyaw", [(.061, 0.), (0., math.radians(5.1))])
def test_field_odometry_tracking_limit(runner, dp, dyaw):
    runner.report = Mock()
    field_tick(runner, runner.known_start, 0., mode=None)
    assert runner.active
    runner.pose = ODOM_START+dp, ODOM_YAW+dyaw
    runner.pose_ns = 1_020_000_000
    runner.plan_state(UInt64MultiArray(data=[1_020_000, 1, 2, 0, runner.pose_ns, 1]))
    runner.report.assert_called_once_with("aborted", "tracking safety limit")
    runner.mode.publish.assert_called_once_with(UInt8MultiArray(data=[link.STOP]))


@pytest.mark.parametrize("runner", [
    dict(route="trench_cycle", planner_mode="feedforward", start_x_m=6.66, start_y_m=4.362)
], indirect=True)
def test_field_chunks_keep_period_with_early_state(runner):
    runner.report = Mock()
    # STATE_FAST slightly under 10 ms: every second sample must still carry a chunk.
    for ms in (0, 10, 19, 29, 38, 48, 57):
        field_tick(runner, runner.known_start, 0., ms, mode=None)
    assert runner.active
    assert runner.chunks.publish.call_count == 4


@pytest.mark.parametrize("runner", [
    dict(route="trench_cycle", planner_mode="feedforward", start_x_m=6.66, start_y_m=4.362)
], indirect=True)
@pytest.mark.parametrize("events,stop_ms", [
    ([(0, 1), (10, 0)], None),               # 224238: one sample, then clear
    ([(0, 1), (20, 0)], None),
    ([(0, 1)], 30),                          # no further diagnostics needed
    ([(0, 1), (10, 0), (60, 1)], 60),        # comes back within 100 ms
    ([(0, 1), (10, 0), (150, 1), (160, 0)], None),
    ([(0, 2)], 0), ([(0, 3)], 0), ([(0, 0x8000)], 0), ([(0, 0x4000)], 0),
    ([(0, 1), (10, 3)], 10),
    ([(0, 0, 2)], 0),                        # ERROR level
    ([(0, 5), (30, 0)], None),                # 195733
    ([(0, 5), (60, 0)], None),                # 200330
    ([(0, 5), (100, 5), (200, 5), (230, 0)], None),
    ([(0, 5)], 300),                           # no clear, even without new diagnostics
    ([(0, 5), (60, 0), (140, 5)], 140),
    ([(0, 5), (10, 1)], 10), ([(0, 1), (10, 5)], 10),
    ([(0, 4)], 0), ([(0, 7)], 0), ([(0, 0x8005)], 0),
    ([(0, 5, 2)], 0), ([(0, 5, 0, 2)], 0),
])
def test_j4_mismatch_hold(runner, events, stop_ms):
    from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
    r = runner
    r.probe = None
    r.execute = Mock()
    r.drive_fault = r.central_fault = False
    r.approved = r.session = (1, 1)
    r.previous = 3
    r.start = r.ready_at = 1
    base = r.get_clock().now().nanoseconds-100_000_000
    stopped = None
    r.report = Mock()
    for ms in range(0, 330, 10):
        ns = base+ms*1_000_000
        r.get_clock = Mock(return_value=Mock(now=lambda: Time(nanoseconds=ns)))
        for at, flags, *level in events:
            if at == ms:
                m = DiagnosticArray()
                m.header.stamp.sec, m.header.stamp.nanosec = divmod(ns, 10**9)
                m.status = [DiagnosticStatus(name="Central", level=bytes([level[0] if level else 0]),
                                             values=[KeyValue(key="degraded_flags", value=str(flags)),
                                                     KeyValue(key="op_state", value=str(level[1] if len(level)>1 else 3))])]
                r.diag(m)
        r.approved, r.probe = (1, 1), None
        r.pose_ns = r.diag_ns = ns
        r.drive_us = ns//1000
        r.pad_at = time.time_ns()
        r.last = time.monotonic()
        if not r.done:
            # State 2 keeps the ground gate happy without a polarity probe.
            r.previous = 2
            SessionNode.update(r, UInt64MultiArray(data=[ns//1000, 1, 2, 0, ns, 1]))
        if r.done and stopped is None:
            stopped = ms
    assert stopped == stop_ms
    if stop_ms is not None:
        r.report.assert_called_once_with("aborted", "central fault")


def check_field_chunks(r, heading, off_center, mode):
    x, wall, timber = (6., 6.962, 5.038) if r.team == "blue" else (1., .038, 1.962)
    home = complex(6.612 if r.team == "blue" else .388, 3.462)
    assert abs(home.real-wall) == pytest.approx(.350)
    assert (abs(x-wall), abs(x-timber)) == pytest.approx((.962, .962))
    start = complex(6.45 if r.team == "blue" else .55, 3.60) if off_center else home
    low, high = complex(x, 2.481), complex(x, 4.443)
    points = [start, complex(x, start.imag)]
    points += [low, 3.5+2.481j, low, high, 3.5+4.443j, high, complex(x, home.imag), home]
    field_tick(r, start, heading, mode=mode)
    assert r.active and not r.done
    assert r.route_duration == r.route_plan.duration
    assert len(r.route_plan.starts) == len(points)-1
    walls = bay_timber()
    for i, (a, b) in enumerate(zip(points, points[1:])):
        assert clearance(a, b, walls) >= .080
        t, h = r.route_plan.starts[i], r.route_plan.travel[i]
        for fraction in (0, .5, 1):
            # First segment starts 40 ms after the state timestamp.
            ms = round(1000*(t+h*fraction))+20
            # A conflicting full fix, followed by silence, must never shift the odometry anchor.
            status = None if not r.use_map_localization and mode == cm.MODE_FULL and i else mode
            field_tick(r, start, heading, ms, mode=status)
            assert not r.done
            packet = b"".join(r.chunks.publish.call_args.args[0].data)
            assert link.CHUNK.unpack_from(packet)[2] == (1000+ms+40)*1000
            angle = ODOM_YAW-heading
            offset = ODOM_START-cmath.exp(1j*angle)*start
            assert r.tracking_frame == pytest.approx((offset, math.remainder(angle, math.tau)))
            inverse = complex(math.cos(angle), -math.sin(angle))
            _, px, vx, _, _, py, vy, _, _, yaw, omega, alpha = link.SEGMENT.unpack_from(
                packet, link.CHUNK.size)
            assert (complex(px, py)-offset)*inverse == pytest.approx(a+(b-a)*fraction, abs=.0003)
            assert math.remainder(yaw-angle-heading, math.tau) == pytest.approx(0., abs=1e-6)
            assert omega == alpha == 0.
            if fraction == .5:
                assert complex(vx, vy)*inverse == pytest.approx((b-a)*1.875/h, abs=1e-6)


@pytest.mark.parametrize("runner", [dict(route="trench_cycle", planner_mode="feedforward", use_map_localization=True)], indirect=True)
@pytest.mark.parametrize("start, stale", [
    (6.75+3.46j, None), (3+3.46j, None), (6.32+4.4j, None),
    (6.32+3.462j, "health_ns"), (6.32+3.462j, "map_ns"),
])
def test_field_reject_start(runner, start, stale):
    runner.report = Mock()
    field_tick(runner, start, math.pi/2, stale=stale)
    assert runner.done and not runner.active and runner.start_us is None
    runner.chunks.publish.assert_not_called()
    runner.mode.publish.assert_called_once_with(UInt8MultiArray(data=[link.STOP]))
    reason = "fresh full localization required" if stale else "start pose outside safe home zone"
    runner.report.assert_called_once_with("aborted", reason)


@pytest.mark.parametrize("team", ["blue", "red"])
def test_field_occupied_cell_clearance(team):
    grid = field_grid()
    step = grid.info.resolution
    cells = []
    for index, value in enumerate(grid.data):
        if value == 100:
            row, col = divmod(index, grid.info.width)
            x = grid.info.origin.position.x + col*step
            y = grid.info.origin.position.y + row*step
            cells.append((x, y, x+step, y+step))
    home = TrenchCycle(team=team).home
    xmin, xmax = (5.85, 6.66) if team == "blue" else (.34, 1.15)
    # Rasterization extends the outer wall by at most one cell.
    assert clearance(complex(xmin, 2.562), complex(xmax, 4.362), cells) + RADIUS >= .302-step
    plan = TrenchCycle(team=team, map_start=(home, math.pi/2))
    # 15 mm cells extend beyond the USDA timber. The upper trench's
    # y=3.962 face occupies cells up to y=3.975, leaving 4.443-3.975-.400.
    margin = min(clearance(a, b, cells) for a, b in zip(plan.points[1:-2], plan.points[2:-1]))
    assert margin == pytest.approx(.068)


@pytest.mark.parametrize("runner", [
    dict(route="trench_smooth", team=team, trench_speed=speed, planner_mode=mode,
         start_yaw_deg=yaw, use_map_localization=False)
    for speed in (.5, 1., 1.5) for team in ("blue", "red") for yaw in (180., 90.)
    for mode in ("feedforward", "mpc") if speed < 1.5 or mode == "feedforward"
], indirect=True)
def test_ground_trench_smooth(runner):
    run_sil(runner, 0, False)


@pytest.mark.parametrize("runner", [
    dict(route="trench_four_smooth", team=team, trench_speed=speed, planner_mode="feedforward",
         start_yaw_deg=180., use_map_localization=False)
    for speed in (.5, 1., 1.5, 2.) for team in ("blue", "red")
], indirect=True)
def test_ground_trench_four_smooth(runner):
    run_sil(runner, 0, False)


@pytest.mark.parametrize("runner", [
    dict(route="trench_four_smooth", team="blue", trench_speed=speed, planner_mode="feedforward",
         start_yaw_deg=180., use_map_localization=False, soft_map_correction=True)
    for speed in (1.5, 2.)
], indirect=True)
def test_four_smooth_soft_map_sil(runner):
    run_sil(runner, 0, False, drift=-.100+0j)


@pytest.mark.parametrize("runner", [
    dict(route="trench_smooth", planner_mode="feedforward", start_yaw_deg=yaw,
         start_x_m=6.45, start_y_m=3.60, use_map_localization=localized)
    for localized in (True, False) for yaw in (90., -90., 180., 0.)
], indirect=True)
def test_smooth_anchor(runner):
    start = 6.45+3.60j
    heading = math.radians(runner.start_yaw_deg)
    field_tick(runner, start, heading, mode=cm.MODE_FULL if runner.use_map_localization else None)
    assert runner.active
    assert runner.route_plan.sample(0).position == pytest.approx(start)
    assert math.remainder(runner.route_plan.heading-heading, math.tau) == pytest.approx(0.)
    assert runner.route_plan.sample(runner.route_duration).position == runner.route_plan.home


@pytest.mark.parametrize("runner", [
    dict(route="trench_smooth", team="blue", trench_speed=speed, planner_mode="feedforward",
         start_yaw_deg=180., use_map_localization=False, soft_map_correction=True)
    for speed in (.5, 1.)
], indirect=True)
def test_soft_map_sil(runner):
    run_sil(runner, 0, False, drift=-.100+0j)


@pytest.mark.parametrize("runner", [
    dict(route="trench_smooth", team="blue", trench_speed=1., planner_mode="feedforward",
         start_yaw_deg=180., use_map_localization=False, soft_map_correction=True)
], indirect=True)
def test_soft_map_placement(runner):
    r = runner
    home = r.route_plan.home
    field_tick(r, home, math.pi, mode=cm.MODE_ODOM_ONLY)
    assert r.active and not r.done
    plan = r.route_plan
    true_start = home + complex(-.08, .06)
    rotation_to_map = cmath.exp(1j*(math.pi+math.radians(1.5)-ODOM_YAW))
    for ms in range(20, round(plan.duration*1000)+60, 20):
        ns = (1000+ms)*1_000_000
        t = (ms-60)/1000
        offset, angle = r.tracking_frame
        # Ideal tracking of the previous command, independent fixed map truth.
        pos = offset + cmath.exp(1j*angle)*plan.sample(t).position
        r.pose_ns, r.pose = ns, (pos, angle+math.pi)
        physical = true_start + rotation_to_map*(pos-ODOM_START)
        full = plan.starts[1]+1 < t < plan.starts[1]+2.5
        mode = cm.MODE_LOST if t >= plan.starts[2] else cm.MODE_ODOM_ONLY
        if full:
            mode = cm.MODE_FULL
            r.pair_pose(ns, "odom", r.pose)
            r.pair_pose(ns, "map", (physical, r.pose[1]+cmath.phase(rotation_to_map)))
        r.health(cm.encode_localization_status(cm.LocalizationStatusData(
            ns, "map", mode, full, full, full, 0., 10, False)))
        r.plan_state(UInt64MultiArray(data=[ns//1000, 1, 3 if ms >= 60 else 2, 0, ns, 1]))
        assert not r.done and r.tracking_frame == (r.origin, r.yaw)
        if full:
            pivot = plan.sample(t+.04).position
            shift = r.origin-offset + (cmath.exp(1j*r.yaw)-cmath.exp(1j*angle))*pivot
            assert abs(shift) <= .002+1e-12 and abs(r.yaw-angle) <= .002+1e-12
        else:
            assert r.tracking_frame == (offset, angle)
    assert abs(physical-home) < .010
    assert abs(math.remainder(r.yaw+cmath.phase(rotation_to_map), math.tau)) < 1e-6


@pytest.mark.parametrize("runner", [
    dict(route=route, planner_mode="feedforward", start_yaw_deg=180.)
    for route in ("trench_cycle", "trench_smooth")
], indirect=True)
@pytest.mark.parametrize("jump,turn,block", [
    (1., 0., None), (0., .26, None), (.1, 0., "map_ns"),
    (.1, 0., "health_ns"), (.1, 0., "disabled"),
])
def test_soft_map_ignored_fix(runner, jump, turn, block):
    r = runner
    home = r.route_plan.home
    field_tick(r, home, math.pi, mode=cm.MODE_ODOM_ONLY)
    initial = r.tracking_frame
    ns = 1_020_000_000
    r.pose_ns = ns
    r.pair_pose(ns, "odom", r.pose)
    r.pair_pose(ns, "map", (home+jump, math.pi+turn))
    r.health(cm.encode_localization_status(cm.LocalizationStatusData(
        ns, "map", cm.MODE_FULL, True, True, True, 0., 10, False)))
    assert r.localized and r.map_transform is not None
    if block == "disabled":
        r.soft_map_correction = False
    elif block:
        setattr(r, block, 0)
    r.plan_state(UInt64MultiArray(data=[ns//1000, 1, 2, 0, ns, 1]))
    assert not r.done and (r.origin, r.yaw) == initial


@pytest.mark.parametrize("runner", [
    dict(route="return_home", team=team, planner_mode="feedforward", use_map_localization=True)
    for team in ("blue", "red")
], indirect=True)
@pytest.mark.parametrize("start,degrees", [
    (3.83+2.47j, -179.4), (3.60+4.44j, 180), (6+4j, 90),
    (6+.831j, 179.7), (6.012+6.032j, 176.5),
])
def test_return_home_sil(runner, start, degrees):
    run_sil(runner, 0, False, departure=(start, math.radians(degrees)))


@pytest.mark.parametrize("runner", [dict(route="return_home", planner_mode="feedforward")], indirect=True)
@pytest.mark.parametrize("mode,stale", [
    (None, None), (cm.MODE_ODOM_ONLY, None), (cm.MODE_LOST, None),
    (cm.MODE_FULL, "map_ns"), (cm.MODE_FULL, "health_ns"),
])
def test_return_home_reject(runner, mode, stale):
    runner.report = Mock()
    field_tick(runner, 3.83+2.47j, math.pi, mode=mode, stale=stale)
    runner.report.assert_called_once_with("aborted", "fresh full localization required")
    runner.chunks.publish.assert_not_called()
    runner.mode.publish.assert_called_once_with(UInt8MultiArray(data=[link.STOP]))


@pytest.mark.parametrize("runner", [dict(route="return_home", planner_mode="feedforward")], indirect=True)
def test_return_home_no_probe_without_fix(runner):
    ns = time.time_ns()
    runner.pose_ns, runner.pose = ns, (0j, 0.)
    runner.report = Mock()
    runner.update(UInt64MultiArray(data=[10000, 1, 0, 0, ns, 1]))
    runner.on_mode(UInt8MultiArray(data=[link.ARM]))
    runner.update(UInt64MultiArray(data=[20000, 2, 2, 0, ns, 1]))
    runner.report.assert_called_once_with("aborted", "fresh full localization required")
    runner.chunks.publish.assert_not_called()
    runner.velocity.publish.assert_not_called()
    runner.mode.publish.assert_called_once_with(UInt8MultiArray(data=[link.STOP]))


@pytest.mark.parametrize("runner", [dict(route="return_home", planner_mode="feedforward")], indirect=True)
@pytest.mark.parametrize("fix", ["fresh", "partial", "expired", "moving"])
def test_return_home_scan_fix(runner, fix):
    r = runner
    r.report = Mock()
    start = 6+1j
    field_tick(r, start, math.pi)
    scan = r.route_plan
    r.twist = (0., 0., 0.)
    r.pose = (ODOM_START, ODOM_YAW + math.tau)
    # Feed a corrected position with unchanged odometry after the revolution.
    updated = start + .015j

    def observe(seconds, mode=cm.MODE_FULL):
        now = r.start_us + round((scan.turn_s+seconds)*1e6)
        ns = now*1000
        r.pose_ns = ns
        if mode is not None:
            r.pair_pose(ns, "odom", r.pose)
            r.pair_pose(ns, "map", (updated, math.pi))
            full = mode == cm.MODE_FULL
            r.health(cm.encode_localization_status(cm.LocalizationStatusData(
                ns, "map", mode, full, full, full, 0., 10, False)))
        r.plan_state(UInt64MultiArray(data=[now, 1, 3, 0, ns, 1]))

    observe(0.)
    observe(.30)
    assert scan.leg is None and not r.done
    if fix == "moving":
        r.twist = (0., 0., .1)
    mode = {"partial": cm.MODE_PARTIAL_WALL, "expired": None}.get(fix, cm.MODE_FULL)
    observe(.42, mode)
    if fix == "fresh":
        assert scan.leg.points[0] == pytest.approx(updated)
        assert scan.leg.home == 6.612+3.462j
        assert scan.sample(scan.duration).yaw == pytest.approx(scan.heading+math.tau)
        assert not r.done
    else:
        assert scan.leg is None
        observe(scan.timeout_s, mode)
        assert r.done and scan.leg is None
        r.report.assert_called_once_with("aborted", "no fresh full localization after return scan")


@pytest.mark.parametrize("runner", [dict(route="return_home", planner_mode="feedforward")], indirect=True)
def test_return_home_no_spin_at_perimeter(runner):
    runner.report = Mock()
    field_tick(runner, 6.576+3.462j, math.pi)
    runner.report.assert_called_once_with("aborted", "insufficient clearance for return scan")
    runner.chunks.publish.assert_not_called()

@pytest.mark.parametrize("runner", [
    dict(route="trench_four_smooth", team="blue", trench_speed=speed,
         planner_mode="feedforward", field_margin=True, start_yaw_deg=180.)
    for speed in (1.,1.5)
], indirect=True)
@pytest.mark.parametrize("preview", [0,20,40])
def test_field_margin_four(runner, preview):
    run_sil(runner, 0, False, options=("--preview-ms",str(preview)) if preview else ())


@pytest.mark.parametrize("runner", [
    dict(route="return_home", team="blue", planner_mode="feedforward", field_margin=True)
], indirect=True)
@pytest.mark.parametrize("preview", [0,20,40])
def test_field_margin_return(runner, preview):
    run_sil(runner, 0, False, departure=(6+.831j, math.radians(179.7)),
            options=("--preview-ms",str(preview)) if preview else ())


@pytest.mark.parametrize("runner", [dict(route="trench_four_smooth", planner_mode="feedforward",
                                          field_margin=True, team="blue")], indirect=True)
def test_field_margin_abort_event(runner):
    from tools.linux.trench_field import return_requested
    runner.result_pub = Mock()
    runner.session = (145, 7)
    runner.seq = 12
    runner.finish("tracking safety limit")
    runner.finish("operator stop")
    runner.result_pub.publish.assert_called_once()
    event = json.loads(runner.result_pub.publish.call_args.args[0].data)
    assert return_requested(event, (145,7))
    fast = dict(event, scenario="trench_four_fast")
    assert return_requested(fast, (145,7), "trench_four_fast")
    assert not return_requested(fast, (145,7))
    assert not return_requested(event, (145,7), "trench_four_fast")
    assert not return_requested(event, (145,8))
    assert not return_requested(event, (146,7))
    assert not return_requested(dict(event, phase="complete"), (145,7))
    assert not return_requested(dict(event, scenario="return_home"), (145,7))
    assert not return_requested(dict(event, seq=0), (145,7))
    assert not return_requested(event, None)
    assert list(runner.mode.publish.call_args.args[0].data) == [link.STOP]


def test_field_margin_return_gate(monkeypatch):
    from tools.linux.trench_field import Watch
    from types import SimpleNamespace
    callbacks = {}
    node = Mock()
    node.create_subscription.side_effect = lambda typ, name, fn, qos: callbacks.update({name: fn})
    w = Watch(node, "trench_four_smooth")
    now = 2_000_000_000
    monkeypatch.setattr(time, "time_ns", lambda: now)

    def state(stamp, state, boot=145):
        w.state(SimpleNamespace(data=[0, 7, state, 1, stamp, boot]))

    state(now-900_000_000,3)
    callbacks["/trial/status"](String(data=json.dumps(dict(
        scenario=w.route, session=w.session, phase="lap_start", lap=2))))
    assert w.result is None
    state(now-700_000_000,4)
    assert not w.ready()
    state(now-600_000_000,0)
    state(now,0)
    assert not w.ready()
    for i in range(12):
        ns = now - (11-i)*10_000_000
        callbacks["/localization/status"](cm.encode_localization_status(cm.LocalizationStatusData(
            ns, "map", cm.MODE_FULL, True, True, True, .01, 100, False)))
        msg=PoseWithCovarianceStamped()
        msg.header.frame_id="map"
        msg.header.stamp=Time(nanoseconds=ns).to_msg()
        msg.pose.pose.position.x=6.
        msg.pose.pose.position.y=.83
        msg.pose.pose.orientation=rotation(math.pi)
        callbacks["/localization/pose"](msg)
    assert w.ready() and w.fix()==pytest.approx((6.,.83,180.))
    state(now,0,146)
    assert not w.ready()

@pytest.mark.parametrize("runner", [dict(route="trench_four_smooth", planner_mode="feedforward",
                                          field_margin=True, team="blue")], indirect=True)
@pytest.mark.parametrize("start,angle", [(6.493785694467013+3.4632624415748663j,179.70485537),
                                         (6.404587417091664+3.465067342492524j,179.41718586)])
def test_field_margin_bind_once(runner,start,angle):
    heading=math.radians(angle)
    field_tick(runner,start,heading)
    plan=runner.route_plan
    assert plan.sample(0).position == pytest.approx(start)
    assert plan.sample(0).yaw == pytest.approx(heading)
    assert plan.sample(plan.duration).position == pytest.approx(6.452+3.462j)
    assert runner.origin+start*cmath.exp(1j*runner.yaw) == pytest.approx(ODOM_START)
    field_tick(runner,start,heading,100,mode=cm.MODE_PARTIAL_WALL)
    assert not runner.done and runner.route_plan is plan


@pytest.mark.parametrize("runner", [dict(route="trench_four_smooth", planner_mode="feedforward",
                                          field_margin=True, team="blue")], indirect=True)
@pytest.mark.parametrize("mode,stale", [(cm.MODE_FULL,"map_ns"),(cm.MODE_ODOM_ONLY,None),
                                         (cm.MODE_PARTIAL_WALL,None)])
def test_field_margin_no_assumed_departure(runner,mode,stale):
    field_tick(runner,6.45+3.462j,math.pi,stale=stale,mode=mode)
    assert runner.done
    runner.chunks.publish.assert_not_called()
    assert list(runner.mode.publish.call_args.args[0].data)==[link.STOP]


@pytest.mark.parametrize("runner", [dict(route="trench_four_smooth", team="blue",
    trench_speed=2., planner_mode="feedforward", field_margin=True, start_yaw_deg=180.)], indirect=True)
@pytest.mark.parametrize("preview", [0, 40, "ff40", "yaw6"])
def test_field_margin_brake_candidate(runner, preview):
    from dsd_ros2.trajectory import FieldBrakeFour
    assert isinstance(runner.route_plan, FieldBrakeFour)
    assert runner.route_plan.duration == pytest.approx(50.44)
    run_sil(runner, 0, False, options=("--"+preview,) if isinstance(preview, str) else ("--preview-ms", "40") if preview else ())
    assert isinstance(runner.route_plan, FieldBrakeFour)
    assert runner.route_plan.leg_type.high_speed_brake_max == .65
    assert runner.route_plan.leg_type.high_speed_tan_max == .95


FIELD_CAPS = dict(route="trench_four_smooth", team="blue", trench_speed=2.,
                  planner_mode="feedforward", field_margin=True, start_yaw_deg=180.)


@pytest.mark.parametrize("runner,interrupt,count,reason", [
    (dict(FIELD_CAPS, trench_caps="1.00,1.20,1.20"), None, 3, None),
    (dict(FIELD_CAPS, trench_caps="1.00,1.20,1.20", trench_corridor="gentle"), None, 3, None),
    (dict(FIELD_CAPS, trench_caps="1.00,1.00,1.00,1.00,1.00"), None, 5, None),
    (dict(FIELD_CAPS, trench_caps="1.00,1.20,1.20"), "lost", 1, "fresh full localization required"),
    (dict(FIELD_CAPS, trench_caps="1.00,1.20"), "offset", 1, "lap home safety limit"),
    (dict(FIELD_CAPS, trench_caps="1.00,1.20"), "turn", 1, "lap home safety limit"),
    (dict(FIELD_CAPS, trench_caps="1.00,1.20"), "moving", 1, "lap home not stationary for 2 s"),
    (dict(FIELD_CAPS, trench_caps="1.00,1.20,1.20"), "circle", 2, "operator stop"),
], indirect=["runner"])
@pytest.mark.parametrize("preview", [0, 40, "ff40", "yaw6"])
def test_laps_sil(runner, interrupt, count, reason, preview):
    from tools.linux.trench_field import return_requested
    runner.result_pub = Mock()
    run_sil(runner, 2, False, interrupt=interrupt, options=("--"+preview,) if isinstance(preview, str) else ("--preview-ms", "40") if preview else ())
    *events, result = [json.loads(c.args[0].data) for c in runner.result_pub.publish.call_args_list]
    assert len(events) == count
    for i, event in enumerate(events):
        assert event["phase"] == "lap_start" and event["lap"] == i+1
        assert event["cap"] == runner.caps[i]
        assert event["start_us"] == runner.start_us + round(runner.route_plan.starts[i]*1e6)
        assert not return_requested(event, runner.session)
    assert result["phase"] == ("aborted" if reason else "complete")
    assert result["reason"] == reason
    assert return_requested(result, runner.session) == bool(reason)
    assert [list(c.args[0].data) for c in runner.mode.publish.call_args_list] == [
        [link.RUN_PROBE], [link.RUN_TRAJ], [link.STOP]]


@pytest.mark.parametrize("runner", [dict(FIELD_CAPS, trench_caps="1.00")], indirect=True)
def test_default_cap_chunks(runner):
    from dsd_ros2.trajectory import FieldBrakeFour, chunk
    start = 6.493785694467013+3.4632624415748663j
    field_tick(runner, start, math.pi)
    old = FieldBrakeFour(2., "blue", field_margin=True, map_start=runner.map_start(runner.pose_ns))
    assert runner.route_duration == old.duration
    for i in range(round(old.duration*50)+10):
        args = i+1, 1, runner.start_us-20000+i*20000, runner.start_us, runner.origin, runner.yaw
        assert runner.make_chunk(runner.route_plan, *args) == chunk(old, *args)


@pytest.mark.parametrize("profile", [
    "r15", "b40", "b20", "ff40", "yaw6", "yaw6r6", "yaw6r6tx", "yaw6r6fifo",
    "yaw6r7", "yaw6r7fifo", "yaw6r7fifo_h10", "yaw6r7fifo_h10j4", "yaw6r7fifo_h10j4b", "yaw6r8fifo_h10j4b",
])
@pytest.mark.parametrize("corridor", ["standard", "gentle"])
def test_field_brake_profiles(monkeypatch, tmp_path, profile, corridor):
    from tools.linux import trench_field as field

    monkeypatch.setenv("ROS_AUTOMATIC_DISCOVERY_RANGE", "LOCALHOST")
    monkeypatch.setenv("ROS_DOMAIN_ID", "96")
    monkeypatch.setattr("sys.argv", ["trench_field", "--profile", profile, "--speed", "2.0",
                                     "--caps", "1.20", "--logs", str(tmp_path), "--check-only"]
                                    + (["--corridor", corridor] if corridor == "gentle" else []))
    monkeypatch.setattr(rclpy, "init", Mock())
    monkeypatch.setattr(rclpy, "try_shutdown", Mock())
    monkeypatch.setattr(field, "session", Mock(return_value=None))
    if profile == "b20":
        with pytest.raises(SystemExit) as exc:
            field.main()
        assert exc.value.code == 2
        field.session.assert_not_called()
    else:
        field.main()
        field.session.assert_called_once()
        assert field.session.call_args.args[0].profile == profile
        assert field.session.call_args.args[0].corridor == corridor
        assert field.session.call_args.args[1] == "trench_four_smooth"


@pytest.mark.parametrize("profile,tag", [
    ("yaw6r7fifo_h10", "34fda41c"), ("yaw6r7fifo_h10j4", "96a79b99"),
    ("yaw6r7fifo_h10j4b", "f8d8338b"), ("yaw6r8fifo_h10j4b", "53ebb5b6"),
])
def test_field_fast_profile(monkeypatch, tmp_path, profile, tag):
    from tools.linux import trench_field as field

    monkeypatch.setenv("ROS_AUTOMATIC_DISCOVERY_RANGE", "LOCALHOST")
    monkeypatch.setenv("ROS_DOMAIN_ID", "96")
    monkeypatch.setattr("sys.argv", ["trench_field", "--profile", profile, "--speed", "3.0",
                                     "--logs", str(tmp_path), "--check-only"])
    monkeypatch.setattr(rclpy, "init", Mock())
    monkeypatch.setattr(rclpy, "try_shutdown", Mock())
    monkeypatch.setattr(field, "session", Mock(return_value=None))
    field.main()
    field.session.assert_called_once()
    assert field.TAGS[field.session.call_args.args[0].profile] == tag
    assert field.session.call_args.args[1] == "trench_four_fast"


@pytest.mark.parametrize("runner", [dict(FIELD_CAPS, trench_corridor="gentle")], indirect=True)
@pytest.mark.parametrize("preview", [0, 40])
def test_gentle_single(runner, preview):
    from dsd_ros2.trajectory import GentleFour
    run_sil(runner, 0, False, options=("--preview-ms", "40") if preview else ())
    assert isinstance(runner.route_plan, GentleFour)


@pytest.mark.parametrize("runner", [
    dict(route="trench_four_fast", team=team, trench_speed=3., planner_mode="feedforward",
         field_margin=True, start_yaw_deg=180.)
    for team in ("blue", "red")
], indirect=True)
def test_ground_trench_four_fast(runner):
    assert runner.measured_departure
    run_sil(runner, 0, False, options=("--yaw6",))
