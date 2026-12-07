"""Run the actual ROS publications, service, scan extraction and TF in one process."""
import math
import sys
import time
from pathlib import Path

import numpy as np
import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped, TransformStamped
from nav_msgs.msg import Odometry
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from swerve_interfaces.msg import LocalizationStatus, WheelOdometryState
from swerve_interfaces.srv import SetOrigin
from tf2_ros import StaticTransformBroadcaster

from swerve_localization.node import Localizer


def main():
    course = Path(__file__).resolve().parents[1] / 'config/course.example.json'
    metadata = '--metadata' in sys.argv
    inverted = '--inverted' in sys.argv
    tf_mount = inverted or '--tf-mount' in sys.argv
    mount_x, mount_y, mount_yaw = (.12, -.26, .10) if tf_mount else (0., 0., 0.)
    body_yaw = .12 if tf_mount else 0.
    laser_x0 = math.cos(body_yaw) * mount_x - math.sin(body_yaw) * mount_y
    laser_y0 = math.sin(body_yaw) * mount_x + math.cos(body_yaw) * mount_y
    laser_yaw = body_yaw + mount_yaw
    rclpy.init(args=['--ros-args', '-p', f'course_file:={course}',
                     '-p', f'odom_input:={"metadata" if metadata else "odometry"}',
                     '-p', f'require_odom_meta:={str(metadata).lower()}', '-p', 'laser_extrinsics:=[0.0,0.0,0.0]',
                     '-p', f'laser_extrinsics_from_tf:={str(tf_mount).lower()}',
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
    service = 'set_laser_origin' if tf_mount else 'set_origin'
    client = source.create_client(SetOrigin, f'/course_localizer/{service}')
    angles = np.linspace(-math.radians(135), math.radians(135), 1081)
    bearings = laser_yaw - angles if inverted else laser_yaw + angles
    dx, dy = np.cos(bearings), np.sin(bearings)

    def send(x, v):
        nonlocal sequence
        msg = Odometry()
        msg.header.stamp = source.get_clock().now().to_msg()
        msg.header.frame_id, msg.child_frame_id = 'odom', 'base_link'
        msg.pose.pose.position.x = 1.008 * x
        msg.pose.pose.orientation.z = math.sin(body_yaw / 2)
        msg.pose.pose.orientation.w = math.cos(body_yaw / 2)
        msg.twist.twist.linear.x = v
        if metadata:
            state = WheelOdometryState()
            state.odometry, state.boot, state.validity = msg, boot, 0x3f
            sequence += 1
            state.sequence = sequence
            odom_pub.publish(state)
        else:
            odom_pub.publish(msg)
        laser_x = x + laser_x0
        right = np.divide(-1.65 - laser_y0, dy, out=np.full_like(dy, np.inf), where=dy < -1e-10)
        front = np.divide(7 - laser_x, dx, out=np.full_like(dx, np.inf), where=dx > 1e-10)
        right[(laser_x + right * dx < -1) | (laser_x + right * dx > 7)] = np.inf
        front[(laser_y0 + front * dy < -2) | (laser_y0 + front * dy > 2)] = np.inf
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
        if tf_mount:
            for _ in range(15):
                send(0., 0.)
            assert statuses[-1].status == 'UNINIT' and not poses
            static_tf = StaticTransformBroadcaster(source)
            tf = TransformStamped()
            tf.header.frame_id, tf.child_frame_id = 'base_link', 'laser'
            tf.transform.translation.x, tf.transform.translation.y = mount_x, mount_y
            q = tf.transform.rotation
            if inverted:
                q.w = 0.
                q.x, q.y = math.cos(mount_yaw/2), math.sin(mount_yaw/2)
            else:
                q.z, q.w = math.sin(mount_yaw/2), math.cos(mount_yaw/2)
            static_tf.sendTransform(tf)
        for _ in range(80):
            send(0., 0.)
        future = client.call_async(SetOrigin.Request(x=laser_x0, y=laser_y0, yaw=laser_yaw))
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
        assert abs(poses[-1].pose.pose.position.y) < .005
        assert abs(poses[-1].pose.pose.orientation.z - math.sin(body_yaw / 2)) < .005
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
