"""Single-scan circle detections in the original sensor frame."""

import numpy as np
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from visualization_msgs.msg import Marker, MarkerArray

from tools.localization.lidar_objects import BALL_D, BASKET_D, detect

from . import run


def markers(scan):
    ranges = np.array(scan.ranges, dtype=float)
    ranges[(ranges < scan.range_min) | (ranges > scan.range_max)] = np.nan
    rays = scan.angle_min + np.arange(len(ranges)) * scan.angle_increment
    result = [Marker(header=scan.header, action=Marker.DELETEALL)]
    for obj in detect(rays, [ranges], np.full_like(ranges, np.nan)):
        if obj["kind"] not in ("ball", "basket"):
            continue
        ball = obj["kind"] == "ball"
        m = Marker(
            header=scan.header,
            ns=obj["kind"],
            id=len(result),
            type=Marker.SPHERE if ball else Marker.CYLINDER,
        )
        m.pose.position.x, m.pose.position.y = obj["cx"], obj["cy"]
        m.pose.orientation.w = 1.0
        m.scale.x = m.scale.y = BALL_D if ball else BASKET_D
        m.scale.z = BALL_D if ball else 0.01
        m.color.r, m.color.g, m.color.b, m.color.a = (1.0, 0.5, 0.0, 1.0) if ball else (0.0, 0.8, 1.0, 0.8)
        m.lifetime.nanosec = 300000000
        result.append(m)
    return MarkerArray(markers=result)


class Perception(Node):
    def __init__(self):
        super().__init__("dsd_perception")
        self.pub = self.create_publisher(MarkerArray, "/perception/objects", 1)
        self.create_subscription(
            LaserScan, "/scan", lambda s: self.pub.publish(markers(s)), qos_profile_sensor_data
        )


def main():
    run(Perception)


if __name__ == "__main__":
    main()
