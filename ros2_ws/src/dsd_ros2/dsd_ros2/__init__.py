"""Standard ROS messages at the host-bin/3 boundary."""

import math

import rclpy
from geometry_msgs.msg import Quaternion, TransformStamped, Vector3
from std_msgs.msg import ByteMultiArray


def octets(payload):
    return ByteMultiArray(data=[bytes([b]) for b in payload])


def rotation(yaw):
    return Quaternion(z=math.sin(yaw / 2), w=math.cos(yaw / 2))


def transform(stamp, parent, child, xyz, quaternion):
    tf = TransformStamped(child_frame_id=child)
    tf.header.stamp, tf.header.frame_id = stamp, parent
    tf.transform.translation = Vector3(x=xyz[0], y=xyz[1], z=xyz[2])
    tf.transform.rotation = quaternion
    return tf


def run(node_type):
    rclpy.init()
    node = node_type()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
