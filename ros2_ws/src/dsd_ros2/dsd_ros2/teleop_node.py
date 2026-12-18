"""DualSense to operator samples. Central alone grants motion."""

import math

from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import JointState
from std_msgs.msg import ByteMultiArray, Float32MultiArray, UInt8MultiArray, UInt64MultiArray

from tools.constants.robot_constants import SAFETY_LIMITS
from tools.link import dsd_link as link

from . import frames, octets, qos, run


class TeleopMapper:
    def __init__(self):
        self.seq = 0
        self.options = self.toggle = True  # require release after connect
        self.blocked = self.l1 = self.upper = False
        self.grip = 0

    def update(
        self,
        *,
        connected=True,
        options=False,
        circle=False,
        r1=False,
        l1=False,
        axes=(0.0, 0.0, 0.0),
        r_axis=None,
        stationary=False,
        feedback=None,
        toggle=False,
    ):
        """Axes after deadband, before R1. Feedback is firmware Z/R/theta and grip."""
        self.seq += 1
        r_cmd = axes[1] if r_axis is None else r_axis
        neutral = not any(axes) and (r_axis is None or r_axis == 0.0)
        action = goal = None
        if circle or not connected:
            action = link.STOP
        elif options and not self.options and neutral and not l1:
            action = link.ARM
        if l1 and not self.l1:
            self.upper = stationary and feedback is not None
            self.grip = 0
        if not l1 or not stationary or feedback is None or action == link.STOP:
            self.upper = False
        if self.upper:
            z, r, theta, grip = feedback
            if toggle and not self.toggle:
                self.grip = 1 if (self.grip or grip) == 2 else 2
            goal = [z + axes[0], r + r_cmd, theta, float(self.grip), 0.0]
        self.blocked = l1 or (self.blocked and not neutral) or action == link.STOP
        drive = r1 and not self.blocked
        self.l1, self.options, self.toggle = l1, options or not connected, toggle or not connected
        flags = (
            link.CONNECTED * connected
            | link.NEUTRAL * neutral
            | link.R1 * drive
            | link.L1 * l1
            | link.OPTIONS * options
            | link.CIRCLE * circle
        )
        payload = link.LAYOUT[link.TELEOP_INPUT].pack(self.seq, 0, flags, *(axes if drive else (0.0,) * 3))
        return payload, action, goal


class Teleop(Node):
    def __init__(self):
        super().__init__("dsd_teleop")
        from tools.linux.dualsense_control import find_dualsense

        self.device = find_dualsense()
        if not self.device:
            raise RuntimeError("DualSense unavailable")
        self.mapper = TeleopMapper()
        self.manual = self.declare_parameter("manual", True).value
        self.requested = False
        self.feedback = None
        self.still_at = self.upper_at = 0
        self.pad = self.create_publisher(ByteMultiArray, "/cmd/teleop_input", qos.QOS_CMD_STREAM)
        self.mode = self.create_publisher(UInt8MultiArray, "/cmd/mode_req", qos.QOS_EVENT)
        self.goal = self.create_publisher(Float32MultiArray, "/cmd/upper_goal", qos.QOS_CMD_STREAM)
        self.create_subscription(Odometry, "/odom", self.odom, qos.QOS_STATE)
        self.create_subscription(JointState, "/joint_states", self.joints, qos.QOS_STATE)
        self.create_subscription(UInt64MultiArray, "/central/state", self.state, qos.QOS_STATE)
        self.timer = self.create_timer(0.02, self.poll)

    def state(self, msg):
        if self.requested and msg.data[2] == 2:
            self.mode.publish(UInt8MultiArray(data=[link.RUN_TELEOP]))
            self.requested = False
        elif msg.data[2] in (4, 5):
            self.requested = False

    def odom(self, msg):
        v = msg.twist.twist
        still = math.hypot(v.linear.x, v.linear.y) < 0.01 and abs(v.angular.z) < 0.02
        self.still_at = Time.from_msg(msg.header.stamp).nanoseconds if still else 0

    def joints(self, msg):
        p = dict(zip(msg.name, msg.position))
        if all(k in p for k in ("z_link", "r_link", "link", "gripper_link")):
            z_m, r_m, theta_rad, grip = frames.upper_urdf_joints_to_si(
                p["z_link"], p["r_link"], p["link"], p["gripper_link"]
            )
            self.feedback = frames.upper_si_to_fw(z_m, r_m, theta_rad, grip)
            self.upper_at = Time.from_msg(msg.header.stamp).nanoseconds

    def poll(self):
        from evdev import ecodes as e

        from tools.linux.dualsense_control import normalize_centered

        try:
            keys = self.device.active_keys()
            # Also catch short stop presses between snapshots.
            try:
                circle = any(
                    ev.type == e.EV_KEY and ev.code == e.BTN_EAST and ev.value for ev in self.device.read()
                )
            except BlockingIOError:
                circle = False

            def axis(code):
                a = self.device.absinfo(code)
                value = -normalize_centered(a.value, a.min, a.max)
                return value if abs(value) > 0.1 else 0.0

            now = self.get_clock().now().nanoseconds
            fresh = all(
                0 <= now - t < SAFETY_LIMITS["teleop_timeout_ms"] * 10**6
                for t in (self.still_at, self.upper_at)
            )
            result = self.mapper.update(
                options=e.BTN_START in keys,
                circle=circle or e.BTN_EAST in keys,
                r1=e.BTN_TR in keys,
                l1=e.BTN_TL in keys,
                toggle=e.BTN_WEST in keys,
                stationary=self.manual and fresh,
                feedback=self.feedback,
                axes=(axis(e.ABS_Y), axis(e.ABS_X), axis(e.ABS_RX)),
                r_axis=axis(e.ABS_RY),
            )
        except OSError:
            self.timer.cancel()
            self.device.close()
            result = self.mapper.update(connected=False)
        payload, action, goal = result
        self.pad.publish(octets(payload))
        if action:
            self.mode.publish(UInt8MultiArray(data=[action]))
            self.requested = self.manual and action == link.ARM
        if goal:
            self.goal.publish(Float32MultiArray(data=goal))


def main():
    run(Teleop)


if __name__ == "__main__":
    main()
