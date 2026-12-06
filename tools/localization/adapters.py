"""SI and clock adapters for decoded sensor-v2 and ROS LaserScan inputs."""

import math

import numpy as np

from .core import Odom, Pose, Scan


def f405_pose(record, *, capture_s):
    """Convert a sensor_v2.Decoder record with an externally mapped capture time."""
    if record["id"] != "0x304":
        raise ValueError("Expected a F405 ODOM_STATE record")
    if capture_s is None or not math.isfinite(capture_s):
        raise ValueError("F405 requires a synchronized capture timestamp")
    value = record["value"]
    pose = None
    if value["validity"] & 0x07 == 0x07:
        pose = Pose(value["x_mm"] / 1000, value["y_mm"] / 1000, math.radians(value["yaw_deg"]))
    twist = None
    if pose is not None and value["validity"] & 0x38 == 0x38:
        twist = (value["vx_mps"], value["vy_mps"], math.radians(value["yaw_degps"]))
    return Odom(capture_s, (record["boot"], record["frame_epoch"], record["config_revision"]), pose, twist)


def laser_scan(message, *, frame_id, capture_s):
    """Convert LaserScan using its first-beam timestamp mapped to the common clock."""
    if message.header.frame_id != frame_id:
        raise ValueError(f"Expected laser frame {frame_id!r}, received {message.header.frame_id!r}")
    if capture_s is None:
        raise ValueError("LaserScan requires a synchronized capture timestamp")
    return Scan(capture_s, message.angle_min, message.angle_increment, message.time_increment,
                message.range_min, message.range_max, np.array(message.ranges, dtype=float))
