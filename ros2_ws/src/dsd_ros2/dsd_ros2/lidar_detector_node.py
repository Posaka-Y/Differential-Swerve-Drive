"""LiDAR ball and basket circle detector publishing base_link detections (with SE(2) deskew)."""

from __future__ import annotations

import numpy as np
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import LaserScan

from tools.localization.lidar_deskew import detect_objects_deskewed
from tools.localization.lidar_objects import BALL_D, BASKET_D, detect

from . import contract_msgs as cm
from . import frames, qos, run


def detect_scan_in_base(
    scan: LaserScan, *, twist: tuple[float, float, float] = (0.0, 0.0, 0.0)
) -> cm.DetectedObjectArrayData:
    """Detect balls and baskets from a raw lidar_link LaserScan and express them in base_link.

    Uses SE(2) per-beam deskew when scan.time_increment > 0 and body twist is nonzero.
    """
    ranges = np.array(scan.ranges, dtype=float)
    ranges[(ranges < scan.range_min) | (ranges > scan.range_max)] = np.nan
    vx, vy, omega = twist
    use_deskew = scan.time_increment > 0.0 and (abs(vx) > 1e-3 or abs(vy) > 1e-3 or abs(omega) > 1e-3)

    objects: list[cm.DetectedObjectData] = []
    if use_deskew:
        xyz, rot = frames.lidar_mount()
        raw_objs = detect_objects_deskewed(
            ranges,
            scan.angle_min,
            scan.angle_increment,
            scan.time_increment,
            vx,
            vy,
            omega,
            lidar_xyz=tuple(xyz),
            lidar_rot=rot,
        )
        for obj in raw_objs:
            is_ball = obj["kind"] == "ball"
            rms = float(obj["rms"])
            sigma = max(rms, 0.005 if is_ball else 0.015)
            objects.append(
                cm.DetectedObjectData(
                    kind=cm.KIND_BALL if is_ball else cm.KIND_BASKET,
                    color=cm.COLOR_UNKNOWN,
                    source=cm.SOURCE_LIDAR,
                    x=float(obj["cx"]),
                    y=float(obj["cy"]),
                    z=BALL_D / 2.0 if is_ball else 0.04,
                    radius_m=float(obj["R"]),
                    fit_rms_m=rms,
                    confidence=float(np.clip(1.0 - rms / 0.03, 0.2, 1.0)),
                    support_count=int(obj["support_count"]),
                    xy_covariance=(sigma**2, 0.0, 0.0, sigma**2),
                )
            )
    else:
        rays = scan.angle_min + np.arange(len(ranges)) * scan.angle_increment
        raw_objs = detect(rays, [ranges], np.full_like(ranges, np.nan))
        for obj in raw_objs:
            kind_name = obj.get("kind")
            if kind_name not in ("ball", "basket"):
                continue
            bx, by = frames.lidar_points_to_base_xy(np.array([obj["cx"]]), np.array([obj["cy"]]))
            is_ball = kind_name == "ball"
            rms = float(obj.get("rms", 0.0))
            sigma = max(rms, 0.005 if is_ball else 0.015)
            objects.append(
                cm.DetectedObjectData(
                    kind=cm.KIND_BALL if is_ball else cm.KIND_BASKET,
                    color=cm.COLOR_UNKNOWN,
                    source=cm.SOURCE_LIDAR,
                    x=float(bx[0]),
                    y=float(by[0]),
                    z=BALL_D / 2.0 if is_ball else 0.04,
                    radius_m=float(obj.get("r", BALL_D / 2.0 if is_ball else BASKET_D / 2.0)),
                    fit_rms_m=rms,
                    confidence=float(np.clip(1.0 - rms / 0.03, 0.2, 1.0)),
                    support_count=int(obj.get("n", 0)),
                    xy_covariance=(sigma**2, 0.0, 0.0, sigma**2),
                )
            )

    return cm.DetectedObjectArrayData(
        stamp_ns=Time.from_msg(scan.header.stamp).nanoseconds,
        frame_id="base_link",
        objects=objects,
    )


class LidarDetector(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_lidar_detector", **kwargs)
        self.twist = (0.0, 0.0, 0.0)
        self.pub = self.create_publisher(
            cm.detected_array_ros_type(), "/perception/lidar_detections", qos.QOS_EVENT
        )
        self.create_subscription(Odometry, "/odom", self._on_odom, qos.QOS_STATE)
        self.create_subscription(LaserScan, "/scan", self._on_scan, qos.QOS_SENSOR)

    def _on_odom(self, msg: Odometry) -> None:
        t = msg.twist.twist
        self.twist = (float(t.linear.x), float(t.linear.y), float(t.angular.z))

    def _on_scan(self, msg: LaserScan) -> None:
        self.pub.publish(cm.encode_detected_array(detect_scan_in_base(msg, twist=self.twist)))


def main():
    run(LidarDetector)


if __name__ == "__main__":
    main()
