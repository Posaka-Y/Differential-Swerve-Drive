"""Competition map and route launch wiring."""
import runpy
import sys
from pathlib import Path

import pytest
import rclpy
from rclpy.qos import DurabilityPolicy, ReliabilityPolicy

from dsd_ros2.field_map_node import FieldMap, field_grid
from launch import LaunchContext


def test_map():
    assert "pxr" not in sys.modules
    grid = field_grid()
    assert (grid.info.width, grid.info.height) == (467, 462)
    assert grid.header.frame_id == "map"
    assert grid.info.resolution == pytest.approx(.015)
    assert len(grid.data) == 467*462 and grid.data.count(100) == 11138
    rclpy.init(domain_id=93)
    try:
        node = FieldMap()
        try:
            assert node.publisher.topic_name == "/map"
            profile = node.publisher.qos_profile
            assert profile.reliability == ReliabilityPolicy.RELIABLE
            assert profile.durability == DurabilityPolicy.TRANSIENT_LOCAL
        finally:
            node.destroy_node()
    finally:
        rclpy.try_shutdown()


@pytest.mark.parametrize("mode,issuer", [("field", "dsd_planner"), ("trial", "dsd_trial")])
@pytest.mark.parametrize("route", ["trench_cycle", "trench_smooth", "trench_four_smooth", "return_home"])
def test_launch(mode, issuer, route):
    launch = runpy.run_path(str(Path(__file__).resolve().parents[1] / "launch/robot.launch.py"))
    ctx = LaunchContext()
    for action in launch["generate_launch_description"]().entities[:-1]:
        action.execute(ctx)
    ctx.launch_configurations.update(mode=mode, sim="false", route=route,
                                     team="red", trench_speed="1.0")
    if route == "return_home" and mode == "trial":
        with pytest.raises(ValueError, match="field"):
            launch["robot"](ctx)
        return
    nodes = [a.node_executable for a in launch["robot"](ctx)]
    assert issuer in nodes and "dsd_field_map" not in nodes
    ctx.launch_configurations.update(use_field_map="true")
    assert "dsd_field_map" in [a.node_executable for a in launch["robot"](ctx)]


@pytest.mark.parametrize("localized", [False, True])
def test_field_start_parameters(localized):
    from unittest.mock import patch

    path = Path(__file__).resolve().parents[1] / "launch/robot.launch.py"
    ctx = LaunchContext()
    with patch("launch_ros.actions.Node") as node:
        launch = runpy.run_path(str(path))
        for action in launch["generate_launch_description"]().entities[:-1]:
            action.execute(ctx)
        ctx.launch_configurations.update(mode="field", sim="false", route="trench_cycle")
        if localized:
            ctx.launch_configurations.update(use_map_localization="true", start_yaw_deg="90",
                                             start_x_m="6.4", start_y_m="3.6")
        launch["robot"](ctx)
    params, = [call.kwargs["parameters"][-1] for call in node.call_args_list
               if call.kwargs["executable"] == "dsd_planner"]
    assert params["soft_map_correction"] is True
    assert params["use_map_localization"] is localized
    assert params["start_yaw_deg"] == (90.0 if localized else 0.0)
    if localized:
        assert (params["start_x_m"], params["start_y_m"]) == (6.4, 3.6)


@pytest.mark.parametrize("team,expected_x,yaw_deg", [("blue", 6.452, 180.0), ("red", 0.548, 0.0)])
def test_field_map_localization_init(team, expected_x, yaw_deg):
    import math
    from unittest.mock import patch

    path = Path(__file__).resolve().parents[1] / "launch/robot.launch.py"
    ctx = LaunchContext()
    with patch("launch_ros.actions.Node") as node:
        launch = runpy.run_path(str(path))
        for action in launch["generate_launch_description"]().entities[:-1]:
            action.execute(ctx)
        ctx.launch_configurations.update(
            mode="field", sim="false", route="trench_four_smooth",
            team=team, trench_speed="2.0", start_yaw_deg=str(yaw_deg),
            use_field_map="true",
        )
        launch["robot"](ctx)
    loc_params, = [call.kwargs["parameters"][-1] for call in node.call_args_list
                   if call.kwargs["executable"] == "dsd_localization"]
    assert loc_params["init_x"] == pytest.approx(expected_x)
    assert loc_params["init_y"] == pytest.approx(3.462)
    assert loc_params["init_yaw"] == pytest.approx(math.radians(yaw_deg))


@pytest.mark.parametrize("team,home,lane", [("blue", 6.612, 6.), ("red", .388, 1.)])
@pytest.mark.parametrize("on_lane", [False, True])
def test_pullout_and_dwell(team, home, lane, on_lane):
    from dsd_ros2.trajectory import TrenchCycle

    center = complex(lane, 3.462)
    box = complex(home, 3.462)
    plan = TrenchCycle(team=team, dwell_s=1.7, map_start=(center, 0.) if on_lane else None)
    points = [p if on_lane else box+p for p in plan.points]
    assert points[:2] == ([center, complex(lane, 2.481)] if on_lane else [box, center])
    assert points[-2:] == [center, box]
    ends = plan.starts[1:] + [plan.duration]
    stops = [3.5+2.481j, 3.5+4.443j, box]
    assert [p for p in points[1:] if p in stops] == stops
    for p, start, travel, end in zip(points[1:], plan.starts, plan.travel, ends, strict=True):
        assert end-start-travel == pytest.approx(1.7 if p in stops else .4)


@pytest.mark.parametrize("team", ["blue", "red"])
@pytest.mark.parametrize("speed", [.5, 1., 1.5])
def test_smooth_profile(team, speed):
    import math
    from dsd_ros2.field_map_node import rectangles
    from dsd_ros2.trajectory import TrenchCycle, TrenchSmooth
    from dsd_ros2.trial_scenarios import Scenario

    plan = TrenchSmooth(speed, team)
    trial = Scenario("trench_smooth", speed_m_s=speed, team=team)
    assert (trial.limit, trial.angle_limit) == (.060, math.radians(5))
    # The 0.80 m/s trench cap and gentle braking dominate at 1.5 m/s. Bound the full cycle to 29 s.
    assert plan.duration < (29. if speed == 1.5 else .9*TrenchCycle(speed, team).duration)
    _, walls = rectangles()
    assert len(walls) == 16
    # The east/west perimeter is only 350 mm from the nominal home.
    # Check those two walls separately, including on the return.
    timber = [w for w in walls if w[0] != 6.962 and w[2] != .038]
    assert len(timber) == 14
    stops = [3.5+2.481j, 3.5+4.443j, plan.home]
    previous = plan.home
    for t, h, stop in zip(plan.starts, plan.travel, stops, strict=True):
        assert plan.sample(t+h+.5).position+plan.home == pytest.approx(stop)
        assert plan.sample(t+h+.5) == trial.sample(t+h+.5)
        for k in range(round(h/.002)+1):
            ref = plan.sample(t+k*.002)
            p = plan.home+ref.position
            assert abs(p.real-3.5) <= 3.112+1e-12
            # Swept box between samples against the map rectangles.
            left, right = sorted((previous.real, p.real))
            bottom, top = sorted((previous.imag, p.imag))
            for x, y, r, b in timber:
                assert math.hypot(max(x-right, left-r, 0), max(y-top, bottom-b, 0)) >= .480
            previous = p
            v, a = ref.velocity, ref.acceleration
            if 2.0 <= p.real <= 5.0:
                assert abs(v) <= .80 + 1e-9
            if stop == plan.home and abs(p-plan.home) <= .45:
                assert abs(v) <= .21
                assert abs(a) <= .5 + 1e-9
            assert abs(v) <= speed and abs(a) <= 1.5
            if 0 < k < round(h/.002):
                assert abs(v) > 0
                assert abs((a/v).imag) < math.radians(240)
                assert abs((a/v).imag)*abs(v) <= 1.2
                assert abs((a/v).real)*abs(v) <= 1.2
        # Both sides of every polynomial join, including the holds.
        for k in range(round(h/.08)+1):
            at = t+k*.08
            before, after = plan.sample(at-1e-8), plan.sample(at+1e-8)
            assert abs(before.position-after.position) < 4e-8
            assert abs(before.velocity-after.velocity) < 4e-8
            assert abs(before.acceleration-after.acceleration) < 1e-6


@pytest.mark.parametrize("team", ["blue", "red"])
@pytest.mark.parametrize("speed", [.5, 1., 1.5, 2.])
def test_four_smooth_profile(team, speed):
    import math
    from dsd_ros2.field_map_node import rectangles
    from dsd_ros2.trajectory import TrenchFourSmooth
    from dsd_ros2.trial_scenarios import Scenario

    plan = TrenchFourSmooth(speed, team)
    trial = Scenario("trench_four_smooth", speed_m_s=speed, team=team)
    assert (trial.limit, trial.angle_limit) == (.060, math.radians(5))
    assert len(plan.legs) == 5
    _, walls = rectangles()
    assert len(walls) == 16
    timber = [w for w in walls if w[0] != 6.962 and w[2] != .038]
    assert len(timber) == 14
    stops = [3.5+2.481j, 3.5+0.519j, 3.5+4.443j, 3.5+6.405j, plan.home]
    previous = plan.home
    trench_cap = 1.00 if speed > 1.5 else .80
    accel_cap = 2.0 if speed > 1.5 else 1.5
    lat_cap = 1.6 if speed > 1.5 else 1.2
    tan_cap = 1.6 if speed > 1.5 else 1.2
    for t, h, stop in zip(plan.starts, plan.travel, stops, strict=True):
        assert plan.sample(t+h+.5).position+plan.home == pytest.approx(stop)
        assert plan.sample(t+h+.5) == trial.sample(t+h+.5)
        for k in range(round(h/.002)+1):
            ref = plan.sample(t+k*.002)
            p = plan.home+ref.position
            assert abs(p.real-3.5) <= 3.112+1e-12
            left, right = sorted((previous.real, p.real))
            bottom, top = sorted((previous.imag, p.imag))
            for x, y, r, b in timber:
                assert math.hypot(max(x-right, left-r, 0), max(y-top, bottom-b, 0)) >= .480
            previous = p
            v, a = ref.velocity, ref.acceleration
            if 2.0 <= p.real <= 5.0:
                assert abs(v) <= trench_cap + 1e-9
            if stop == plan.home and abs(p-plan.home) <= .45:
                assert abs(v) <= .21
                assert abs(a) <= .5 + 1e-9
            assert abs(v) <= speed and abs(a) <= accel_cap
            if 0 < k < round(h/.002):
                assert abs(v) > 0
                assert abs((a/v).imag) < math.radians(240)
                assert abs((a/v).imag)*abs(v) <= lat_cap
                assert abs((a/v).real)*abs(v) <= tan_cap
        for k in range(round(h/.08)+1):
            at = t+k*.08
            before, after = plan.sample(at-1e-8), plan.sample(at+1e-8)
            assert abs(before.position-after.position) < 4e-8
            assert abs(before.velocity-after.velocity) < 4e-8
            assert abs(before.acceleration-after.acceleration) < 1e-6


@pytest.mark.parametrize("team,lane,x", [("blue", 6., 6.612), ("red", 1., .388)])
@pytest.mark.parametrize("start,degrees", [
    (3.83+2.47j, -179.4), (3.60+4.44j, 180), (3.60+0.52j, 180), (3.60+6.403j, 180), (6+4j, 90),
])
def test_return_home_profile(team, lane, x, start, degrees):
    import math
    from dsd_ros2.trajectory import ReturnHome
    from dsd_ros2.field_map_node import rectangles

    heading = math.radians(degrees)
    plan = ReturnHome(team, map_start=(start, heading))
    home = complex(x, 3.462)
    assert plan.points[0] == start and plan.points[-2:] == (complex(lane, 3.462), home)
    if start.real < 5:
        assert plan.points[1] == complex(lane, start.imag)
    _, walls = rectangles()
    assert len(walls) == 16
    for a, b in zip(plan.points, plan.points[1:]):
        assert a.real == b.real or a.imag == b.imag
        for left, bottom, right, top in walls:
            gap = math.hypot(max(left-max(a.real, b.real), min(a.real, b.real)-right, 0),
                             max(bottom-max(a.imag, b.imag), min(a.imag, b.imag)-top, 0))
            # Center distance. Perimeter at home is 350 mm. South and
            # north departures have 470 and 478 mm respectively.
            minimum = .350 if left == 6.962 or right == .038 else .480
            if a == start and start.real < 5:
                minimum = min(minimum, .470 if degrees < 0 else .478)
            assert gap >= minimum-1e-12
    for i in range(math.ceil(plan.duration*100)):
        t = i*.01
        ref = plan.sample(t)
        assert ref.yaw == heading and abs(ref.acceleration) <= .5
        assert abs(ref.velocity) <= (.20 if t >= plan.starts[-1] else .35) + 1e-12
    assert plan.duration-plan.starts[-1]-plan.travel[-1] == pytest.approx(1.)
    assert plan.sample(plan.duration-.99).position == home


@pytest.mark.parametrize("start", [.29+3j, 6.71+3j, 6+.39j, 6+6.53j, 3.5+3.46j])
def test_return_home_invalid(start):
    from dsd_ros2.trajectory import ReturnHome
    with pytest.raises(ValueError):
        ReturnHome("blue", map_start=(start, 0.))


def test_return_home_scan_one_revolution_then_hold():
    import math
    from dsd_ros2.trajectory import ReturnScan
    scan = ReturnScan(6+1j, math.pi)
    refs = [scan.sample(t*.01) for t in range(round(scan.duration*100)+1)]
    assert all(r.position == 6+1j and r.velocity == 0j for r in refs)
    assert all(0 <= r.omega < .75 for r in refs)
    assert sum(r.omega*.01 for r in refs) == pytest.approx(math.tau)
    assert refs[0].yaw == math.pi
    for t in (scan.turn_s, scan.duration, scan.duration+1):
        r = scan.sample(t)
        assert (r.yaw, r.omega, r.alpha) == (3*math.pi, 0., 0.)


@pytest.mark.parametrize("team,x", [("blue", 6.452), ("red", .548)])
def test_field_margin_shared_endpoint(team, x):
    from dsd_ros2.trajectory import ReturnHome, TrenchFourSmooth, field_home
    home=field_home(team)
    assert home.real == pytest.approx(x)
    assert min(x-.038,6.962-x)-.400-.060 == pytest.approx(.050)
    for route in [ReturnHome(team,map_start=(6+.831j,3.14),field_margin=True),
                  TrenchFourSmooth(1.5,team,map_start=(home,3.14),field_margin=True)]:
        assert route.sample(route.duration).position == pytest.approx(home)


@pytest.mark.parametrize("caps", ["1.00", "1.20", "1.00,1.20,1.20"])
@pytest.mark.parametrize("corridor", ["standard", "gentle"])
def test_launch_caps_string(caps, corridor):
    from dsd_ros2.planner_node import Planner
    from launch.utilities import perform_substitutions

    launch = runpy.run_path(str(Path(__file__).resolve().parents[1] / "launch/robot.launch.py"))
    ctx = LaunchContext()
    for action in launch["generate_launch_description"]().entities[:-1]:
        action.execute(ctx)
    ctx.launch_configurations.update(mode="field", sim="false", route="trench_four_smooth",
                                     team="blue", trench_speed="2.0", trench_caps=caps, trench_corridor=corridor)
    planner = next(a for a in launch["robot"](ctx) if a.node_executable == "dsd_planner")
    # Let launch_ros write its actual YAML, then have rclpy parse both parameter files.
    planner._perform_substitutions(ctx)
    args = [perform_substitutions(ctx, arg) for arg in planner.cmd[1:]]
    rclpy.init()
    try:
        node = Planner(cli_args=args)
        try:
            assert node.get_parameter("trench_caps").value == caps
            assert node.gentle == (corridor == "gentle")
            assert node.caps == tuple(map(float, caps.split(",")))
        finally:
            node.destroy_node()
    finally:
        rclpy.try_shutdown()


@pytest.mark.parametrize("overrides", [
    {"trench_caps": s} for s in ("", "1", "1.2", "1.35", "1.00,", "1.00,"*5+"1.00")
] + [dict(team="red"), dict(trench_speed="1.5"), dict(route="trench_cycle"),
     dict(mode="trial"), dict(route="return_home")])
def test_reject_caps(overrides):
    launch = runpy.run_path(str(Path(__file__).resolve().parents[1] / "launch/robot.launch.py"))
    ctx = LaunchContext()
    for action in launch["generate_launch_description"]().entities[:-1]:
        action.execute(ctx)
    ctx.launch_configurations.update(mode="field", sim="false", route="trench_four_smooth",
                                     team="blue", trench_speed="2.0", trench_caps="1.20")
    ctx.launch_configurations.update(overrides)
    with pytest.raises(ValueError, match="trench_caps"):
        launch["robot"](ctx)


def test_cap_profile_and_lap_join():
    import math
    from dsd_ros2.trajectory import FieldBrakeFour, FieldLaps, field_home

    home = field_home("blue")
    plan = FieldLaps((1., 1.2, 1.2), (home, math.pi))
    assert plan.duration == pytest.approx(151.76)
    for lap, cap in zip(plan.laps, (1., 1.2, 1.2), strict=True):
        samples = (lap.sample(k*.002) for k in range(round(lap.duration/.002)))
        peak = max(abs(r.velocity) for r in samples if r.position.real <= 5.)
        assert cap-.01 < peak <= cap+1e-9
    for t in plan.starts[1:]:
        for dt in (-2.09, -1., -1e-8, 0., 1e-8):
            ref = plan.sample(t+dt)
            assert ref.position == pytest.approx(home)
            assert abs(ref.velocity) < 1e-8 and abs(ref.acceleration) < 1e-6
            assert ref.yaw == math.pi
    assert FieldBrakeFour(2., field_margin=True).duration == pytest.approx(50.44)


@pytest.mark.parametrize("cap", [1., 1.2])
def test_gentle_limits(cap):
    from dsd_ros2.trajectory import FieldLaps, field_home

    start = 6.4096493773686465+3.4641874572929074j
    plan = FieldLaps((cap,), (start, -3.127), gentle=True)
    samples = [plan.sample(k*.002) for k in range(round(plan.duration/.002))]
    assert samples[0].position == pytest.approx(start)
    assert samples[-1].position == pytest.approx(field_home("blue"))
    assert max(abs(r.velocity.imag) for r in samples) <= 1.2
    assert max(abs(r.jerk) for r in samples) < 3.
    inside = max(abs(r.velocity) for r in samples if r.position.real <= 5.)
    assert cap-.04 < inside <= cap
    remaining = 0.
    for r in reversed(samples):
        remaining += abs(r.velocity)*.002
        if remaining > .65:
            break
        assert abs(r.velocity) <= .20


def test_corridor_rejected_outside_field():
    from dsd_ros2.trajectory import parse_trench_caps
    with pytest.raises(ValueError, match="corridor"):
        parse_trench_caps("1.00", enabled=False, corridor="gentle")


@pytest.mark.parametrize("team", ["blue", "red"])
def test_four_fast_profile(team):
    import math
    from dsd_ros2.field_map_node import rectangles
    from dsd_ros2.trajectory import TrenchFourFast, field_home
    from dsd_ros2.trial_scenarios import Scenario

    home = field_home(team)
    plan = TrenchFourFast(team=team, map_start=(home, 0.))
    trial = Scenario("trench_four_fast", team=team, speed_m_s=3.)
    assert plan.duration == pytest.approx(43.10223, abs=.00001)
    assert trial.duration == pytest.approx(plan.duration)
    slower = TrenchFourFast(2., team=team, map_start=(home, 0.))
    assert slower.duration == pytest.approx(44.67270, abs=.00001)
    timber = [w for w in rectangles()[1] if w[0] != 6.962 and w[2] != .038]
    assert len(timber) == 14
    stops = [3.5+2.481j, 3.5+.519j, 3.5+6.405j, 3.5+4.443j, home]
    ends = [*plan.starts[1:], plan.duration]
    for i, (leg, start, end, stop) in enumerate(zip(plan.legs, plan.starts, ends, stops, strict=True)):
        assert end-start-leg.duration == pytest.approx(1.)
        assert leg.step <= (.01 if i == 2 else .08)
        if i != 2:
            assert leg.controls == slower.legs[i].controls
            assert leg.step == slower.legs[i].step
        for t in (end-1., end-.5, end):
            ref = plan.sample(t)
            assert ref.position == pytest.approx(stop)
            assert abs(ref.velocity) < 1e-10 and abs(ref.acceleration) < 1e-10
            assert trial.sample(t).position+home == pytest.approx(stop)
        for k in range(len(leg.controls)-2):
            t = start+k*leg.step
            a, b = plan.sample(t-1e-9), plan.sample(t+1e-9)
            assert abs(a.position-b.position) < 1e-8
            assert abs(a.velocity-b.velocity) < 1e-8
            assert abs(a.acceleration-b.acceleration) < 1e-6
        # Bound each quarter span by the convex hull of its cubic Bézier
        # controls, including between samples near the timber corners.
        h = leg.step/4
        for k in range(4*(len(leg.controls)-3)):
            a, b = plan.sample(start+k*h), plan.sample(start+(k+1)*h)
            controls = (a.position, a.position+a.velocity*h/3,
                        b.position-b.velocity*h/3, b.position)
            xs = [p.real for p in controls]
            ys = [p.imag for p in controls]
            for x, y, r, b in timber:
                dx = max(x-max(xs), min(xs)-r, 0.)
                dy = max(y-max(ys), min(ys)-b, 0.)
                assert math.hypot(dx, dy) >= .400+.075

    top_ticks = []
    trench_peaks = [0., 0.]  # Exiting trench 4 and entering trench 1.
    for tick in range(math.ceil(plan.duration/.005)):
        ref, leg_index, _, _ = plan.reference(tick*.005)
        speed = abs(ref.velocity)
        assert speed <= 3.+1e-9
        if 2. <= ref.position.real <= 5.:
            if leg_index == 2:
                direction = int(ref.position.imag > home.imag)
                trench_peaks[direction] = max(trench_peaks[direction], speed)
            else:
                assert speed <= 1.2+1e-9
        if speed >= 2.5:
            assert leg_index == 2
            assert ref.position.real == pytest.approx(plan.lane)
            assert ref.velocity.imag > 0
        if speed >= 3.-1e-9:
            top_ticks.append(tick)
    assert len(top_ticks) >= 4
    assert any(tick % 4 == 0 for tick in top_ticks)  # A 20 ms trajectory knot reaches 3 m/s.
    assert trench_peaks == pytest.approx([1.6, 1.6], abs=1e-9)


@pytest.mark.parametrize("team", ["blue", "red"])
@pytest.mark.parametrize("mode,issuer", [("field", "dsd_planner"), ("trial", "dsd_trial")])
def test_launch_fast(team, mode, issuer):
    from unittest.mock import patch

    ctx = LaunchContext()
    with patch("launch_ros.actions.Node") as node:
        launch = runpy.run_path(str(Path(__file__).resolve().parents[1] / "launch/robot.launch.py"))
        for action in launch["generate_launch_description"]().entities[:-1]:
            action.execute(ctx)
        ctx.launch_configurations.update(mode=mode, route="trench_four_fast", team=team,
                                         sim="true", trench_speed="3.0")
        launch["robot"](ctx)
        params, = [c.kwargs["parameters"][-1] for c in node.call_args_list
                   if c.kwargs["executable"] == issuer]
        assert params["team"] == team and params["trench_speed"] == 3.
        if mode == "field":
            assert params["field_margin"]
        ctx.launch_configurations.update(route="trench_four_smooth")
        with pytest.raises(ValueError, match="trench_speed"):
            launch["robot"](ctx)
