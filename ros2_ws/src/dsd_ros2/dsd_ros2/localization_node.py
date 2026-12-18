"""Shadow map correction. Input scans use native inverted Hokuyo angles."""

import math
from dataclasses import replace

import numpy as np
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import LaserScan
from tf2_ros import TransformBroadcaster

from tools.constants.robot_constants import ODOMETRY
from tools.localization.adapters import laser_scan
from tools.localization.core import GridMatcher, Localizer, Odom, Pose

from . import rotation, run, transform


class Localization(Node):
    def __init__(self):
        super().__init__("dsd_localization")
        self.tf = TransformBroadcaster(self) if self.declare_parameter("publish_tf", False).value else None
        self.pub = self.create_publisher(PoseStamped, "/localization/shadow_pose", 10)
        self.core = Localizer(None, Pose(*ODOMETRY["lidar_link"]["xyz_m"][:2], 0.0))
        self.pending = None
        self.create_subscription(Odometry, "/odom", self.odom, 50)
        self.create_subscription(LaserScan, "/scan", self.scan, qos_profile_sensor_data)
        self.create_subscription(
            OccupancyGrid, "/map", self.grid, QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        )

    def grid(self, msg):
        info, p = msg.info, msg.info.origin
        if msg.header.frame_id != "map" or abs(p.orientation.w) < 0.999999:
            self.get_logger().error("Expected an axis-aligned grid in map")
            return
        cells = np.asarray(msg.data).reshape(info.height, info.width)
        self.core.matcher = GridMatcher(
            cells >= 65, (cells >= 0) & (cells <= 25), (p.position.x, p.position.y), info.resolution
        )

    def scan(self, msg):
        if self.core.matcher is None:
            return
        try:
            s = laser_scan(
                msg, frame_id="lidar_link", capture_s=Time.from_msg(msg.header.stamp).nanoseconds * 1e-9
            )
            self.pending = replace(s, angle_min=-s.angle_min, angle_increment=-s.angle_increment)
        except ValueError as exc:
            self.get_logger().warning(str(exc))

    def odom(self, msg):
        t = Time.from_msg(msg.header.stamp).nanoseconds * 1e-9
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        sample = Odom(t, (0, 0, 0), Pose(p.x, p.y, 2 * math.atan2(q.z, q.w)))
        if self.core.generation is None:
            self.core.initialize(sample, sample.pose)
        elif not self.core.add_odom(sample):
            return
        if self.pending and self.pending.end <= t:
            self.core.match_scan(self.pending, t)
            self.pending = None
        estimate = self.core.estimate(t)
        pose = estimate.map_T_base
        out = PoseStamped()
        out.header.stamp, out.header.frame_id = msg.header.stamp, "map"
        out.pose.position.x, out.pose.position.y = pose.x, pose.y
        out.pose.orientation = rotation(pose.yaw)
        self.pub.publish(out)
        if self.tf and estimate.status in ("localized", "partially_localized"):
            delta = estimate.map_T_odom
            self.tf.sendTransform(
                transform(out.header.stamp, "map", "odom", (delta.x, delta.y, 0.0), rotation(delta.yaw))
            )


def main():
    run(Localization)


if __name__ == "__main__":
    main()
