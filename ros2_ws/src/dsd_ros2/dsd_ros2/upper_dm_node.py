"""Upper body on its own DM-USB2FDCAN link (J301), not through the central.

Teleop /cmd/upper_goal [z_mm, r_mm, theta, grip, home] (firmware frame) -> tools.upper_dm
controller -> RZS requests to upper_rzs_drive_f405 6e8ee084. Publishes /state/upper,
upper /joint_states and /upper/drive_ok; teleop withholds R1 until drive_ok.
Motion only while the central is Ready and the base has been still for 100 ms.
"""

import math
import time
from pathlib import Path

from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import JointState
from std_msgs.msg import Bool, Float32MultiArray, UInt64MultiArray

from tools.constants.robot_constants import UPPER_BODY
from tools.upper_dm.client import UpperClient
from tools.upper_dm.controller import Inputs, UpperController
from tools.upper_dm.link import Direct, load_uid

from . import contract_msgs as cm
from . import frames, qos, run

POWERED, READY = (1, 2, 3, 4), 2
STILL_NS = 100_000_000
FRESH_NS = 150_000_000  # teleop/central input timeout


class UpperDm(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_upper_dm", **kwargs)
        sdk = Path(self.declare_parameter("sdk_path", "").value).expanduser()
        uid_dir = Path(self.declare_parameter("uid_dir", "").value).expanduser()
        clear = float(self.declare_parameter("z_clear_below_top_mm", 25.0).value)
        self.bus = Direct(sdk).__enter__()
        client = UpperClient(self.bus, load_uid(uid_dir))
        lim = UPPER_BODY["urdf_limits"]
        self.ctl = UpperController(client, lim["z_m"][0] * 1e3, lim["r_m"][0] * 1e3, clear)
        self.state = None
        self.goal = None
        self.still_since = None
        self.odom_at = 0
        self.state_pub = self.create_publisher(cm.upper_state_ros_type(), "/state/upper", qos.QOS_STATE)
        self.joints = self.create_publisher(JointState, "/joint_states", qos.QOS_STATE)
        self.drive_ok = self.create_publisher(Bool, "/upper/drive_ok", qos.QOS_STATE)
        self.create_subscription(Float32MultiArray, "/cmd/upper_goal", self.on_goal, qos.QOS_CMD_STREAM)
        self.create_subscription(UInt64MultiArray, "/central/state", self.on_state, qos.QOS_STATE)
        self.create_subscription(Odometry, "/odom", self.on_odom, qos.QOS_STATE)
        self.timer = self.create_timer(0.02, self.tick)

    def destroy_node(self):
        try:
            self.ctl.c.stop()
        except (RuntimeError, TimeoutError):
            pass
        finally:
            self.bus.__exit__(None, None, None)
        return super().destroy_node()

    def on_goal(self, msg):
        if len(msg.data) == 5 and all(map(math.isfinite, msg.data)):
            z, r, _, grip, home = msg.data
            if grip in (0, 1, 2) and home in (0, 1):
                self.goal = {"t": time.monotonic(), "z_fw": z, "r_fw": r, "grip": int(grip), "home": int(home)}

    def on_state(self, msg):
        # data: [central us, epoch, op state, applied chunk, ROS ns of the sample, boot id]
        self.state = (int(msg.data[4]), int(msg.data[2]))

    def on_odom(self, msg):
        v = msg.twist.twist
        stamp = Time.from_msg(msg.header.stamp).nanoseconds
        still = math.hypot(v.linear.x, v.linear.y) < 0.01 and abs(v.angular.z) < 0.02
        self.odom_at = stamp
        self.still_since = (self.still_since or stamp) if still else None

    def tick(self):
        now = time.monotonic()
        ros_now = self.get_clock().now().nanoseconds
        # Freshness by the samples' own time stamps, not by when DDS delivered them.
        link_ok = self.state is not None and 0 <= ros_now - self.state[0] < FRESH_NS
        op = self.state[1] if link_ok else 0
        odom_ok = 0 <= ros_now - self.odom_at < FRESH_NS
        if not odom_ok:
            self.still_since = None
        still = odom_ok and self.still_since is not None and self.odom_at - self.still_since >= STILL_NS
        st = self.ctl.step(Inputs(now, link_ok, op in POWERED, op == READY, still, self.goal))
        self.drive_ok.publish(Bool(data=bool(st.drive_ok)))
        stamp = self.get_clock().now()
        # Unknown origins (unhomed, interrupted, FAULT) report the minimum, with homed=false.
        z_fw = st.z_fw if st.z_fw is not None else self.ctl.z_lo
        r_fw = st.r_fw if st.r_fw is not None else self.ctl.r_lo
        z_m, r_m, theta, grip = frames.upper_fw_to_si(z_fw, r_fw, 0.0, st.grip)
        self.state_pub.publish(cm.encode_upper_state(cm.UpperStateData(
            stamp_ns=stamp.nanoseconds, central_time_us=0, z_m=z_m, r_m=r_m, theta_rad=theta,
            limit_flags=int(st.tel.get("z_lim", 0)) | int(st.tel.get("r_lim", 0)) << 2,
            gripper_state=grip, homed=st.homed, guard_active=st.guard)))
        joints = JointState(name=["z_link", "r_link", "link", "gripper_link"],
                            position=frames.upper_si_to_urdf_joints(z_m, r_m, theta, grip))
        joints.header.stamp = stamp.to_msg()
        self.joints.publish(joints)
        if st.error:
            self.get_logger().error(f"upper {st.state}: {st.error}", throttle_duration_sec=2.0)


def main():
    run(UpperDm)


if __name__ == "__main__":
    main()
