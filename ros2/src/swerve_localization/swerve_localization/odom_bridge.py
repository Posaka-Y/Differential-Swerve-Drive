"""Opt-in, loopback UDP input for decoded ODOM_STATE records. No USB access."""
import json
import math
import socket

import rclpy
from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from swerve_interfaces.msg import WheelOdometryState
from tf2_ros import TransformBroadcaster


def convert(record, stamp, received):
    if record['id'] != '0x304':
        raise ValueError('expected ODOM_STATE')
    v = record['value']
    validity = v['validity']
    fields = (v['x_mm'], v['y_mm'], v['yaw_deg'], v['vx_mps'], v['vy_mps'], v['yaw_degps'])
    if (not isinstance(validity, int)
            or any(validity & (1 << i) and (x is None or not math.isfinite(x)) for i, x in enumerate(fields))):
        raise ValueError('invalid ODOM_STATE values')
    x, y, yaw, vx, vy, yaw_rate = (val if validity & (1 << i) else 0. for i, val in enumerate(fields))
    pose = Odometry()
    pose.header.stamp, pose.header.frame_id, pose.child_frame_id = stamp, 'odom', 'base_link'
    pose.pose.pose.position.x, pose.pose.pose.position.y = x / 1000., y / 1000.
    half_yaw = math.radians(yaw) / 2.
    pose.pose.pose.orientation.z = math.sin(half_yaw)
    pose.pose.pose.orientation.w = math.cos(half_yaw)
    pose.twist.twist.linear.x, pose.twist.twist.linear.y = float(vx), float(vy)
    pose.twist.twist.angular.z = math.radians(yaw_rate)
    pose.pose.covariance = pose.twist.covariance = [1e6 if i % 7 == 0 else 0. for i in range(36)]
    result = WheelOdometryState()
    result.odometry = pose
    result.boot, result.frame_epoch, result.config_revision = (
        record['boot'], record['frame_epoch'], record['config_revision'])
    result.sequence, result.capture_us = record['sequence'], record['capture_us']
    result.validity, result.estimator_flags = validity, v['flags']
    result.received = received
    return result


class OdomBridge(Node):
    def __init__(self):
        super().__init__('swerve_odom_bridge')
        port = self.declare_parameter('udp_port', 47812).value
        latency = self.declare_parameter('fixed_latency_s', -1.).value
        if not 0 <= latency <= .1:
            raise ValueError('set calibrated fixed_latency_s within [0, 0.1]')
        self.latency = round(latency * 1e9)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', port))
        self.sock.setblocking(False)
        self.state_pub = self.create_publisher(WheelOdometryState, '/odom/wheel_state', 50)
        self.pose_pub = self.create_publisher(Odometry, '/odom/wheel', 50)
        self.tf = TransformBroadcaster(self) if self.declare_parameter('publish_tf', False).value else None
        self.last_stamp = -1
        self.create_timer(.005, self.poll)

    def poll(self):
        for _ in range(32):
            try:
                packet = self.sock.recv(4097)
            except BlockingIOError:
                return
            if len(packet) > 4096:
                continue
            # Sender stamps the datagram with host ROS/system time at the
            # reception boundary. Queue-drain time is never a sample stamp.
            now = self.get_clock().now().nanoseconds
            try:
                envelope = json.loads(packet)
                received = envelope['received_ns']
                if not isinstance(received, int) or not now - 250_000_000 <= received <= now:
                    continue
                stamp = received - self.latency
                if stamp <= self.last_stamp or stamp < 0:
                    continue
                msg = convert(envelope['odom_rec'], Time(nanoseconds=stamp).to_msg(),
                              Time(nanoseconds=received).to_msg())
            except (KeyError, TypeError, ValueError, AssertionError):
                continue
            self.last_stamp = stamp
            self.state_pub.publish(msg)
            if msg.validity & 7 != 7:
                continue
            self.pose_pub.publish(msg.odometry)
            if self.tf is not None:
                tf = TransformStamped()
                pose = msg.odometry.pose.pose
                tf.header, tf.child_frame_id = msg.odometry.header, 'base_link'
                tf.transform.translation.x, tf.transform.translation.y = pose.position.x, pose.position.y
                tf.transform.rotation = pose.orientation
                self.tf.sendTransform(tf)


def main():
    rclpy.init()
    node = None
    try:
        node = OdomBridge()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            node.sock.close()
            node.destroy_node()
        rclpy.try_shutdown()
