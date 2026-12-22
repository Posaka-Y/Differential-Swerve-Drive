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
def test_launch(mode, issuer):
    launch = runpy.run_path(str(Path(__file__).resolve().parents[1] / "launch/robot.launch.py"))
    ctx = LaunchContext()
    for action in launch["generate_launch_description"]().entities[:-1]:
        action.execute(ctx)
    ctx.launch_configurations.update(mode=mode, sim="false", route="trench_cycle",
                                     team="red", trench_speed="1.0")
    nodes = [a.node_executable for a in launch["robot"](ctx)]
    assert issuer in nodes and "dsd_field_map" not in nodes
    ctx.launch_configurations.update(use_field_map="true")
    assert "dsd_field_map" in [a.node_executable for a in launch["robot"](ctx)]
