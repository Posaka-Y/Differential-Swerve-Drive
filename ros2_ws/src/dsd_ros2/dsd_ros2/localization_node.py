"""Shadow map correction. Transforms lidar_link scan angles via robot_constants mount."""

import math
from dataclasses import replace

import numpy as np
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import LaserScan
from tf2_ros import TransformBroadcaster

from tools.constants.robot_constants import ODOMETRY
from tools.localization.adapters import laser_scan
from tools.localization.core import GridMatcher, Localizer, Odom, Pose

from . import contract_msgs as cm
from . import frames, qos, rotation, run, transform


def _status_mode(status: str) -> int:
    if status == "localized":
        return cm.MODE_FULL
    if status == "partially_localized":
        return cm.MODE_PARTIAL_WALL
    if status in ("degraded", "lost"):
        return cm.MODE_LOST
    return cm.MODE_ODOM_ONLY


class Localization(Node):
    def __init__(self):
        super().__init__("dsd_localization")
        self.publish_tf = bool(self.declare_parameter("publish_tf", False).value)
        self.tf = TransformBroadcaster(self) if self.publish_tf else None
        self.pub = self.create_publisher(PoseStamped, "/localization/shadow_pose", qos.QOS_EVENT)
        self.pose_pub = self.create_publisher(
            PoseWithCovarianceStamped, "/localization/pose", qos.QOS_EVENT
        )
        self.status_pub = self.create_publisher(
            cm.localization_status_ros_type(), "/localization/status", qos.QOS_EVENT
        )
        self.core = Localizer(None, Pose(*ODOMETRY["lidar_link"]["xyz_m"][:2], 0.0))
        self.pending = None
        self.last_match_result = None
        self.create_subscription(Odometry, "/odom", self.odom, qos.QOS_STATE)
        self.create_subscription(LaserScan, "/scan", self.scan, qos.QOS_SENSOR)
        self.create_subscription(OccupancyGrid, "/map", self.grid, qos.QOS_LATCHED)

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
            angle_min, angle_increment = frames.lidar_scan_angles_to_base(s.angle_min, s.angle_increment)
            self.pending = replace(s, angle_min=angle_min, angle_increment=angle_increment)
        except ValueError as exc:
            self.get_logger().warning(str(exc))

    def odom(self, msg):
        stamp_ns = Time.from_msg(msg.header.stamp).nanoseconds
        t = stamp_ns * 1e-9
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        sample = Odom(t, (0, 0, 0), Pose(p.x, p.y, 2 * math.atan2(q.z, q.w)))
        if self.core.generation is None:
            self.core.initialize(sample, sample.pose)
        elif not self.core.add_odom(sample):
            return
        if self.pending and self.pending.end <= t:
            self.last_match_result = self.core.match_scan(self.pending, t)
            self.pending = None
        estimate = self.core.estimate(t)
        pose = estimate.map_T_base
        out = PoseStamped()
        out.header.stamp, out.header.frame_id = msg.header.stamp, "map"
        out.pose.position.x, out.pose.position.y = pose.x, pose.y
        out.pose.orientation = rotation(pose.yaw)
        self.pub.publish(out)

        cov_out = PoseWithCovarianceStamped()
        cov_out.header = out.header
        cov_out.pose.pose = out.pose
        mode = _status_mode(estimate.status)
        rms = float(self.last_match_result.rms_m) if (self.last_match_result and self.last_match_result.rms_m is not None) else 0.0
        var_xy = max(rms**2, 1e-4) if mode == cm.MODE_FULL else (0.01 if mode == cm.MODE_PARTIAL_WALL else 0.25)
        var_yaw = 1e-4 if mode in (cm.MODE_FULL, cm.MODE_PARTIAL_WALL) else 0.05
        cov_out.pose.covariance[0] = var_xy
        cov_out.pose.covariance[7] = var_xy
        cov_out.pose.covariance[35] = var_yaw
        self.pose_pub.publish(cov_out)

        self.status_pub.publish(
            cm.encode_localization_status(
                cm.LocalizationStatusData(
                    stamp_ns=stamp_ns,
                    frame_id="map",
                    mode=mode,
                    constrained_x=mode == cm.MODE_FULL,
                    constrained_y=mode in (cm.MODE_FULL, cm.MODE_PARTIAL_WALL),
                    constrained_yaw=mode in (cm.MODE_FULL, cm.MODE_PARTIAL_WALL),
                    residual_m=rms,
                    matched_points=int(self.last_match_result.inliers) if self.last_match_result else 0,
                    tf_published=bool(self.tf and mode in (cm.MODE_FULL, cm.MODE_PARTIAL_WALL)),
                )
            )
        )

        if self.tf and estimate.status in ("localized", "partially_localized"):
            delta = estimate.map_T_odom
            self.tf.sendTransform(
                transform(out.header.stamp, "map", "odom", (delta.x, delta.y, 0.0), rotation(delta.yaw))
            )


def main():
    run(Localization)


if __name__ == "__main__":
    main()
