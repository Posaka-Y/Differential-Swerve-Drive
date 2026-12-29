"""Standard ROS messages at the host-bin/3 boundary."""

import math


def octets(payload):
    from std_msgs.msg import ByteMultiArray
    return ByteMultiArray(data=[bytes([b]) for b in payload])


def rotation(yaw):
    from geometry_msgs.msg import Quaternion
    return Quaternion(z=math.sin(yaw / 2), w=math.cos(yaw / 2))


def transform(stamp, parent, child, xyz, quaternion):
    from geometry_msgs.msg import TransformStamped, Vector3
    tf = TransformStamped(child_frame_id=child)
    tf.header.stamp, tf.header.frame_id = stamp, parent
    tf.transform.translation = Vector3(x=xyz[0], y=xyz[1], z=xyz[2])
    tf.transform.rotation = quaternion
    return tf


def run(node_type):
    import rclpy
    rclpy.init()
    node = node_type()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
