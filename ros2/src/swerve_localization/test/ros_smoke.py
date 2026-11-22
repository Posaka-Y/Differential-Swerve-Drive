"""Run the actual ROS publications, service, scan extraction and TF in one process."""
import math
import sys
import time
from pathlib import Path

import numpy as np
import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from swerve_interfaces.msg import LocalizationStatus, WheelOdometryState
from swerve_interfaces.srv import SetOrigin

from swerve_localization.node import Localizer


def main():
    course = Path(__file__).resolve().parents[1] / 'config/course.example.json'
    metadata = '--metadata' in sys.argv
    rclpy.init(args=['--ros-args', '-p', f'course_file:={course}',
                     '-p', f'odom_input:={"metadata" if metadata else "odometry"}',
                     '-p', f'require_odom_meta:={str(metadata).lower()}', '-p', 'laser_extrinsics:=[0.0,0.0,0.0]',
                     '-p', 'publish_tf:=true'])
    localizer = Localizer()
    source = Node('localization_synthetic', use_global_arguments=False)
    executor = SingleThreadedExecutor()
    executor.add_node(localizer)
    executor.add_node(source)
    odom_pub = (source.create_publisher(WheelOdometryState, '/odom/wheel_state', 50)
                if metadata else source.create_publisher(Odometry, '/odom/wheel', qos_profile_sensor_data))
    sequence = 0
    boot = 1
    scan_pub = source.create_publisher(LaserScan, '/scan', qos_profile_sensor_data)
    statuses, poses = [], []
    source.create_subscription(LocalizationStatus, '/localization/status', statuses.append, 10)
    source.create_subscription(PoseWithCovarianceStamped, '/localization/pose', poses.append, 10)
    client = source.create_client(SetOrigin, '/course_localizer/set_origin')
    angles = np.linspace(-math.radians(135), math.radians(135), 1081)
    dx, dy = np.cos(angles), np.sin(angles)

    def send(x, v):
        nonlocal sequence
        msg = Odometry()
        msg.header.stamp = source.get_clock().now().to_msg()
        msg.header.frame_id, msg.child_frame_id = 'odom', 'base_link'
        msg.pose.pose.position.x = 1.008 * x
        msg.pose.pose.orientation.w = 1.
        msg.twist.twist.linear.x = v
        if metadata:
            state = WheelOdometryState()
            state.odometry, state.boot, state.validity = msg, boot, 0x3f
            sequence += 1
            state.sequence = sequence
            odom_pub.publish(state)
        else:
            odom_pub.publish(msg)
        right = np.divide(-1.65, dy, out=np.full_like(dy, np.inf), where=dy < -1e-10)
        front = np.divide(7 - x, dx, out=np.full_like(dx, np.inf), where=dx > 1e-10)
        right[(x + right * dx < -1) | (x + right * dx > 7)] = np.inf
        front[(front * dy < -2) | (front * dy > 2)] = np.inf
        scan = LaserScan()
        scan.header.stamp, scan.header.frame_id = msg.header.stamp, 'laser'
        scan.angle_min, scan.angle_max = map(float, angles[[0, -1]])
        scan.angle_increment = float(angles[1] - angles[0])
        scan.range_min, scan.range_max, scan.scan_time = .03, 30., .025
        scan.ranges = np.minimum(right, front).tolist()
        scan_pub.publish(scan)
        until = time.monotonic() + .012
        while time.monotonic() < until:
            executor.spin_once(timeout_sec=.001)

    try:
        for _ in range(80):
            send(0., 0.)
        future = client.call_async(SetOrigin.Request())
        for _ in range(40):
            send(0., 0.)
            if future.done():
                break
        assert future.done() and future.result().success, future.result()
        for i in range(1, 61):
            send(i * .002, .15)
        for _ in range(32):
            send(.12, 0.)
        assert statuses[-1].status == 'OK', statuses[-1]
        assert statuses[-1].longitudinal_observed
        assert abs(poses[-1].pose.pose.position.x - .12) < .005
        print(f'ROS 2 smoke: {statuses[-1].status}, x={poses[-1].pose.pose.position.x:.6f} m')
        if metadata:
            boot = 2
            for _ in range(25):
                send(.12, 0.)
            assert statuses[-1].status == 'LOST', statuses[-1]
            count = len(poses)
            for _ in range(10):
                send(.12, 0.)
            assert len(poses) == count
            print('ROS 2 smoke: ODOM generation change latched LOST, pose output stopped')
    finally:
        executor.shutdown()
        source.destroy_node()
        localizer.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
