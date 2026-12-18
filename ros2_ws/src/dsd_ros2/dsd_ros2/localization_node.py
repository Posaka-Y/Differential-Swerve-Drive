"""Shadow map correction. Transforms lidar_link scan angles via robot_constants mount."""

import math
from dataclasses import replace

import numpy as np
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import LaserScan
from std_msgs.msg import UInt64MultiArray
from tf2_ros import TransformBroadcaster

from tools.constants.robot_constants import ODOMETRY
from tools.localization.ekf import EkfConfig
from tools.localization.adapters import laser_scan
from tools.localization.core import GridMatcher, Localizer, LossLimits, Odom, Pose

from . import contract_msgs as cm
from . import frames, qos, rotation, run, transform


def _status_mode(status: str) -> int:
    if status == "localized":
        return cm.MODE_FULL
    if status == "partially_localized":
        return cm.MODE_PARTIAL_WALL
    if status in ("degraded", "odom_only"):
        return cm.MODE_ODOM_ONLY
    return cm.MODE_LOST


def _set_xy_covariance(cov, mode, match):
    """Return axis flags and rotate wall-normal/tangent variances into map XY."""
    if mode == cm.MODE_FULL:
        cov[0] = cov[7] = max((match.rms_m or 0.0) ** 2, 1e-4)
        return True, True
    if mode == cm.MODE_PARTIAL_WALL and match and match.wall_normal_xy is not None:
        nx, ny = match.wall_normal_xy
        normal, tangent = 0.01, 0.25
        cov[0] = normal * nx**2 + tangent * ny**2
        cov[7] = normal * ny**2 + tangent * nx**2
        cov[1] = cov[6] = (normal - tangent) * nx * ny
        # Report both components when neither has twice the other's information.
        return nx**2 >= ny**2 / 2, ny**2 >= nx**2 / 2
    cov[0] = cov[7] = 0.25
    return False, False


def _set_planar_covariance(cov, estimate, match, constrained_sigma_m):
    mode = _status_mode(estimate.status)
    localized = mode in (cm.MODE_FULL, cm.MODE_PARTIAL_WALL)
    p = estimate.covariance
    if p is None:  # Legacy fixed-gain comparison.
        cov[35] = 1e-4 if localized else 0.05
        return _set_xy_covariance(cov, mode, match)
    for i, row in enumerate((0, 1, 5)):
        for j, col in enumerate((0, 1, 5)):
            cov[6*row + col] = float(p[i, j])
    return tuple(localized and bool(p[i, i] <= constrained_sigma_m**2) for i in (0, 1))


class Localization(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_localization", **kwargs)
        names = ("init_x", "init_y", "init_yaw")
        values = [self.declare_parameter(name, 0.0).value for name in names]
        if not all(map(math.isfinite, values)):
            raise ValueError("Expected finite init_x, init_y, init_yaw")
        # Distinguish an explicit map origin (all zeros) from the legacy odom start.
        self.initial_pose = Pose(*values) if any(n in self._parameter_overrides for n in names) else None
        self.boot_id = 0
        self.publish_tf = bool(self.declare_parameter("publish_tf", False).value)
        self.tf = TransformBroadcaster(self) if self.publish_tf else None
        self.pub = self.create_publisher(PoseStamped, "/localization/shadow_pose", qos.QOS_EVENT)
        self.pose_pub = self.create_publisher(
            PoseWithCovarianceStamped, "/localization/pose", qos.QOS_EVENT
        )
        self.status_pub = self.create_publisher(
            cm.localization_status_ros_type(), "/localization/status", qos.QOS_EVENT
        )
        limits = LossLimits(**{
            key: self.declare_parameter(key, default).value
            for key, default in vars(LossLimits()).items()
        })
        ekf = EkfConfig(**{
            key: self.declare_parameter(key, default).value
            for key, default in vars(EkfConfig()).items()
        })
        # Provisional per-axis precision threshold for the status flags.
        self.constrained_sigma_m = self.declare_parameter("constrained_sigma_m", .005).value
        if not 0 < self.constrained_sigma_m < math.inf:
            raise ValueError("Expected positive finite constrained_sigma_m")
        self.core = Localizer(None, Pose(*ODOMETRY["lidar_link"]["xyz_m"][:2], 0.0), limits,
                              filter=self.declare_parameter("filter", "ekf").value, ekf=ekf)
        self.create_timer(.05, self.publish_status)
        self.pending = None
        self.last_match_result = None
        self.create_subscription(UInt64MultiArray, "/central/state", self.central_state, qos.QOS_STATE)
        self.create_subscription(PoseWithCovarianceStamped, "/initialpose", self.initialpose, qos.QOS_EVENT)
        self.create_subscription(Odometry, "/odom", self.odom, qos.QOS_STATE)
        self.create_subscription(LaserScan, "/scan", self.scan, qos.QOS_SENSOR)
        self.create_subscription(OccupancyGrid, "/map", self.grid, qos.QOS_LATCHED)

    def central_state(self, msg):
        if len(msg.data) == 6 and msg.data[5]:
            if self.boot_id and self.boot_id != msg.data[5]:
                self.core.generation_changed = True
                self.pending = self.last_match_result = self.initial_pose = None
            self.boot_id = int(msg.data[5])

    def initialpose(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        norm = math.hypot(q.x, q.y, q.z, q.w)
        if (msg.header.frame_id != "map" or norm < 1e-9
                or not all(map(math.isfinite, (p.x, p.y, p.z, norm, *msg.pose.covariance)))):
            self.get_logger().warning("Expected a finite initial pose in map with a valid quaternion")
            return
        x, y, z, w = (v / norm for v in (q.x, q.y, q.z, q.w))
        yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
        # Bind to the next valid odom, including after a central restart.
        self.initial_pose = Pose(p.x, p.y, yaw)
        self.pending = self.last_match_result = None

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
        twist = msg.twist.twist
        sample = Odom(t, (self.boot_id, 0, 0), Pose(p.x, p.y, 2 * math.atan2(q.z, q.w)),
                      body_twist=(twist.linear.x, twist.linear.y, twist.angular.z))
        try:
            if self.initial_pose is not None or self.core.generation is None:
                self.core.initialize(sample, self.initial_pose or sample.pose)
                self.initial_pose = None
            elif self.core.generation[0] == 0 and self.boot_id:
                # The bridge can publish odom before its first state. Preserve the map alignment.
                self.core.generation = sample.generation
                if not self.core.add_odom(sample):
                    return
            elif not self.core.add_odom(sample):
                if self.core.generation_changed:
                    self.pending = self.last_match_result = None
                return
        except ValueError as exc:
            self.get_logger().warning(str(exc))
            return
        if self.core.last_match is None:
            self.last_match_result = None
        if self.pending and self.pending.end <= t:
            match = self.core.match_scan(self.pending, t)
            if match.correction is not None:
                self.last_match_result = match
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
        localized = mode in (cm.MODE_FULL, cm.MODE_PARTIAL_WALL)
        match = self.last_match_result if localized else None
        _set_planar_covariance(cov_out.pose.covariance, estimate, match, self.constrained_sigma_m)
        self.pose_pub.publish(cov_out)

        if self.tf and localized:
            delta = estimate.map_T_odom
            self.tf.sendTransform(
                transform(out.header.stamp, "map", "odom", (delta.x, delta.y, 0.0), rotation(delta.yaw))
            )

    def publish_status(self):
        stamp_ns = self.get_clock().now().nanoseconds
        estimate = self.core.estimate(stamp_ns * 1e-9)
        mode = cm.MODE_LOST if self.initial_pose is not None else _status_mode(estimate.status)
        localized = mode in (cm.MODE_FULL, cm.MODE_PARTIAL_WALL)
        match = self.last_match_result if localized else None
        constrained_x, constrained_y = (False, False)
        if localized:
            constrained_x, constrained_y = _set_planar_covariance(
                [0.] * 36, estimate, match, self.constrained_sigma_m)
        self.status_pub.publish(
            cm.encode_localization_status(
                cm.LocalizationStatusData(
                    stamp_ns=stamp_ns,
                    frame_id="map",
                    mode=mode,
                    constrained_x=constrained_x,
                    constrained_y=constrained_y,
                    constrained_yaw=localized,
                    residual_m=float(match.rms_m or 0.0) if match else 0.0,
                    matched_points=match.inliers if match else 0,
                    tf_published=bool(self.tf and localized),
                )
            )
        )


def main():
    run(Localization)


if __name__ == "__main__":
    main()
