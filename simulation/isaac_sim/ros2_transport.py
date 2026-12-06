"""ROS 2 transport for the simulated drivetrain."""

import math
import time

import rclpy
from geometry_msgs.msg import TransformStamped, Twist
from nav_msgs.msg import Odometry
from pxr import Gf
from rosgraph_msgs.msg import Clock
from rclpy.context import Context
from rclpy.executors import ExternalShutdownException, SingleThreadedExecutor
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import StaticTransformBroadcaster, TransformBroadcaster

from robot_tf import rotation_xyzw

ZERO_TWIST = (0.0, 0.0, 0.0)
COMMAND_TIMEOUT_S = 0.25
FRAME_PREFIX = "dsd_sim/"


def planar_yaw(quaternion):
    x, y, z, w = quaternion
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def transform_message(stamp, parent, child, translation, orientation):
    msg = TransformStamped()
    msg.header.stamp = stamp
    msg.header.frame_id = FRAME_PREFIX + parent
    msg.child_frame_id = FRAME_PREFIX + child
    msg.transform.translation.x, msg.transform.translation.y, msg.transform.translation.z = translation
    quaternion = msg.transform.rotation
    quaternion.x, quaternion.y, quaternion.z = orientation.GetImaginary()
    quaternion.w = orientation.GetReal()
    return msg


class Ros2Transport:
    def __init__(self, initial_pose, frames):
        self.context = Context()
        rclpy.init(args=[], context=self.context)
        self.node = Node("isaac_swerve", namespace="dsd_sim", context=self.context)
        self.executor = SingleThreadedExecutor(context=self.context)
        self.executor.add_node(self.node)
        self.tf = TransformBroadcaster(self.node)
        self.tf_static = StaticTransformBroadcaster(self.node)
        self.frames = frames
        self.odom = self.node.create_publisher(Odometry, "odom", 10)
        self.clock = self.node.create_publisher(Clock, "clock", 10)
        self.subscription = self.node.create_subscription(Twist, "cmd_vel", self.on_command, 1)
        self.latest_command = ZERO_TWIST
        self.received_at = None
        self.origin_x, self.origin_y, _ = initial_pose["position"]
        self.world_to_odom = Gf.Rotation(
            Gf.Vec3d(0, 0, 1), -math.degrees(planar_yaw(initial_pose["rotation"]))
        ).GetQuat()
        self.tf_static.sendTransform([
            transform_message(Time().to_msg(), *frame) for frame in frames.fixed
        ])

    def on_command(self, message):
        command = (message.linear.x, message.linear.y, message.angular.z)
        if not all(math.isfinite(value) for value in command):
            self.latest_command = ZERO_TWIST
            self.received_at = None
            return
        self.latest_command = command
        self.received_at = time.monotonic()

    def poll(self):
        try:
            self.executor.spin_once(timeout_sec=0)
        except ExternalShutdownException:
            pass

    def command(self):
        if self.received_at is None or time.monotonic() - self.received_at >= COMMAND_TIMEOUT_S:
            return ZERO_TWIST
        return self.latest_command

    def publish(self, time_s, pose, velocity):
        stamp = Time(nanoseconds=round(time_s * 1e9)).to_msg()
        self.clock.publish(Clock(clock=stamp))

        body_to_world = rotation_xyzw(pose["rotation"])
        world_to_body = body_to_world.GetInverse()
        x, y, z = pose["position"]
        body_in_odom = self.world_to_odom.Transform(Gf.Vec3d(x - self.origin_x, y - self.origin_y, z))
        root = transform_message(stamp, "odom", self.frames.root, body_in_odom,
                                 self.world_to_odom * body_to_world)

        msg = Odometry(header=root.header, child_frame_id=root.child_frame_id)
        msg.pose.pose.position.x, msg.pose.pose.position.y, msg.pose.pose.position.z = body_in_odom
        msg.pose.pose.orientation = root.transform.rotation
        linear = world_to_body.Transform(Gf.Vec3d(*velocity[:3]))
        angular = world_to_body.Transform(Gf.Vec3d(*velocity[3:]))
        msg.twist.twist.linear.x, msg.twist.twist.linear.y, msg.twist.twist.linear.z = linear
        msg.twist.twist.angular.x, msg.twist.twist.angular.y, msg.twist.twist.angular.z = angular
        self.odom.publish(msg)
        self.tf.sendTransform([root, *(transform_message(stamp, *frame) for frame in self.frames.sample())])

    def ok(self):
        return self.context.ok()

    def close(self):
        self.executor.shutdown()
        self.node.destroy_node()
        rclpy.try_shutdown(context=self.context)
