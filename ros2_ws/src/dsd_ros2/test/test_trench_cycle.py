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
@pytest.mark.parametrize("route", ["trench_cycle", "trench_smooth"])
def test_launch(mode, issuer, route):
    launch = runpy.run_path(str(Path(__file__).resolve().parents[1] / "launch/robot.launch.py"))
    ctx = LaunchContext()
    for action in launch["generate_launch_description"]().entities[:-1]:
        action.execute(ctx)
    ctx.launch_configurations.update(mode=mode, sim="false", route=route,
                                     team="red", trench_speed="1.0")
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
    # The fixed-speed docking interval costs proportionally more at 1.5 m/s.
    assert plan.duration < (.95 if speed == 1.5 else .9)*TrenchCycle(speed, team).duration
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
