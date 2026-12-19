"""Upper J301 ROS node for the OB DualSense demo. Observe mode has no actuator API."""

import json
import math
import time
from pathlib import Path

from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import JointState
from std_msgs.msg import Bool, Float32MultiArray, String, UInt64MultiArray

from tools.constants.robot_constants import UPPER_BODY
from tools.upper_dm.client import UpperClient, limit_flags
from tools.upper_dm.controller import GOAL_TIMEOUT_S, HOMING, HOMING_STEPS, Inputs, UpperController
from tools.upper_dm.link import load_uid
from tools.upper_dm.transport import J301

from . import contract_msgs as cm
from . import frames, qos, run

POWERED, READY = (1, 2, 3, 4), 2
STILL_NS = 100_000_000
FRESH_NS = 150_000_000


class UpperDm(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_upper_dm", **kwargs)
        sdk = Path(self.declare_parameter("sdk_path", "").value).expanduser()
        uid_dir = Path(self.declare_parameter("uid_dir", "").value).expanduser()
        clear = float(self.declare_parameter("z_clear_below_top_mm", 25.0).value)
        self.inspect = self.declare_parameter("observe_only", False).value
        if not math.isfinite(clear) or clear != 25:
            raise ValueError("OB requires the verified 25 mm clearance")
        uid = load_uid(uid_dir)
        self.bus = J301(sdk, uid, control=not self.inspect).__enter__()
        client = UpperClient(self.bus, uid)
        lim = UPPER_BODY["urdf_limits"]
        self.ctl = UpperController(client, lim["z_m"][0] * 1e3, lim["r_m"][0] * 1e3, clear)
        self.state = self.goal = self.still_since = self.wheel_since = None
        self.odom_at = self.wheel_at = 0
        self.prev_angles = None
        self.observed_off = False
        self.ob_ready = not self.inspect
        self.idle = {}
        self.last_idle_at = None
        self.state_pub = self.create_publisher(cm.upper_state_ros_type(), "/state/upper", qos.QOS_STATE)
        self.joints = self.create_publisher(JointState, "/joint_states", qos.QOS_STATE)
        self.drive_ok = self.create_publisher(Bool, "/upper/drive_ok", qos.QOS_CMD_STREAM)
        self.status_pub = self.create_publisher(String, "/upper/ob_status", qos.QOS_CMD_STREAM)
        if not self.inspect:
            self.create_subscription(
                Float32MultiArray, "/cmd/upper_goal", self.on_goal, qos.QOS_CMD_STREAM
            )
        self.create_subscription(UInt64MultiArray, "/central/state", self.on_state, qos.QOS_STATE)
        self.create_subscription(Odometry, "/odom", self.on_odom, qos.QOS_STATE)
        self.create_subscription(cm.drive_state_ros_type(), "/state/drive", self.on_drive, qos.QOS_STATE)
        self.timer = self.create_timer(0.02, self.poll)

    def destroy_node(self):
        try:
            if not self.inspect and self.ctl.st.state != "off":
                self.ctl.c.stop()
        except (RuntimeError, TimeoutError):
            self.get_logger().error("Upper STOP was not acknowledged")
        finally:
            self.bus.__exit__(None, None, None)
        return super().destroy_node()

    def on_goal(self, msg, info):
        self.goal = None
        age = (time.time_ns() - info["source_timestamp"]) * 1e-9
        if not 0 <= age < GOAL_TIMEOUT_S or len(msg.data) != 5 or not all(map(math.isfinite, msg.data)):
            return
        z, r, _, grip, home = msg.data
        if grip in (0, 1, 2) and home in (0, 1):
            self.goal = dict(t=time.monotonic() - age, z_fw=z, r_fw=r, grip=int(grip), home=int(home))

    def on_state(self, msg):
        # [central us, epoch, op state, applied chunk, ROS ns of the sample, boot id]
        if len(msg.data) != 6 or not msg.data[5] or msg.data[2] > 5:
            self.state = None
            return
        stamp, op, boot = int(msg.data[4]), int(msg.data[2]), int(msg.data[5])
        if self.state and (boot != self.state[2] or stamp <= self.state[0]):
            self.goal = None
            self.observed_off = False
            self.still_since = self.wheel_since = None
        self.state = stamp, op, boot

    def on_odom(self, msg):
        v = msg.twist.twist
        stamp = Time.from_msg(msg.header.stamp).nanoseconds
        still = math.hypot(v.linear.x, v.linear.y) < 0.01 and abs(v.angular.z) < 0.02
        if not 0 < stamp - self.odom_at < FRESH_NS:
            self.still_since = None
        self.odom_at = stamp
        self.still_since = (self.still_since or stamp) if still else None

    def on_drive(self, msg):
        if isinstance(msg, String):
            d = json.loads(msg.data)
            stamp = d["stamp_ns"]
            speeds, angles, states, faults = (
                d[k] for k in ("wheel_rad_s", "steer_rad", "unit_state", "fault_code")
            )
        else:
            stamp = Time.from_msg(msg.header.stamp).nanoseconds
            speeds, angles, states, faults = (
                msg.wheel_rad_s,
                msg.steer_rad,
                msg.unit_state,
                msg.fault_code,
            )
        dt = stamp - self.wheel_at
        ok = (
            self.prev_angles is not None
            and 0 < dt < FRESH_NS
            and all(len(a) == 3 for a in (speeds, angles, states, faults))
            and not any(faults)
            and all((s & 0xFC) == 60 for s in states)
            and all(abs(v) <= math.tau * 12 / 60 for v in speeds)
            and all(abs(a - b) <= math.radians(6) * dt * 1e-9 for a, b in zip(angles, self.prev_angles))
        )
        self.prev_angles = tuple(angles) if len(angles) == 3 else None
        self.wheel_at = stamp
        self.wheel_since = (self.wheel_since or stamp) if ok else None

    def poll(self):
        try:
            self.tick()
        except (RuntimeError, OSError, ValueError) as exc:
            self.observed_off = False
            self.last_idle_at = None
            self.goal = None
            self.get_logger().warning(f"Upper unavailable: {exc}", throttle_duration_sec=1.0)

    def tick(self):
        now = time.monotonic()
        ros_now = self.get_clock().now().nanoseconds
        link_ok = self.state is not None and 0 <= ros_now - self.state[0] < FRESH_NS
        op = self.state[1] if link_ok else 0
        if not 0 <= ros_now - self.odom_at < FRESH_NS:
            self.still_since = None
        if not 0 <= ros_now - self.wheel_at < FRESH_NS:
            self.wheel_since = None
        still = self.still_since is not None and self.odom_at - self.still_since >= STILL_NS
        still &= self.wheel_since is not None and self.wheel_at - self.wheel_since >= STILL_NS

        if (self.inspect or not self.ob_ready) and link_ok and op != 0:
            raise RuntimeError("observation requires central Off")
        if not link_ok or op != READY or not still:
            self.goal = None
        if not self.inspect and self.ob_ready:
            if link_ok and op in POWERED and not self.observed_off:
                raise RuntimeError("upper start requires a fresh idle inspection before power")
            st = self.ctl.step(Inputs(now, link_ok, op in POWERED, op == READY, still, self.goal))
        else:
            st = self.ctl.st
        idle_verified = False
        if link_ok and op == 0:
            # The OFF state has no RZS replies. Never replace missing switch samples with zeros.
            if self.last_idle_at is not None and now - self.last_idle_at < 0.038:
                return
            try:
                status = self.ctl.c.inspect_idle()
            except TimeoutError:
                # A lost idle query is not evidence of a reset. Let the
                # timestamp age out and never publish invented positions.
                self.idle_misses = getattr(self, "idle_misses", 0) + 1
                return
            if self.idle and self.last_idle_at is not None:
                delta = (status["ms"] - self.idle["ms"]) & 0xFFFFFFFF
                if not 0 < delta < 0x80000000 or self.idle["motor_rx"] != status["motor_rx"]:
                    raise RuntimeError("upper restarted or motor bus traffic while Off")
            self.idle = status
            self.last_idle_at = now
            idle_verified = self.observed_off = True
            limits = status["limits"]
        else:
            self.last_idle_at = None
            limits = limit_flags(int(st.tel.get("z_lim", 0)), int(st.tel.get("r_lim", 0)))
        allowed = bool(not self.inspect and link_ok and op in POWERED and st.drive_ok)
        self.drive_ok.publish(Bool(data=allowed))
        stamp = self.get_clock().now()
        detail = dict(
            self.idle,
            stamp_ns=stamp.nanoseconds,
            state=st.state,
            rzs_misses=self.ctl.rzs.failures,
            limits=limits,
            idle_verified=idle_verified,
            drive_ok=allowed,
            homed=st.homed,
            guard=st.guard,
            base_still=still,
            error=st.error,
            phase=HOMING_STEPS[self.ctl.homing_step] if st.state == HOMING else "",
        )
        self.status_pub.publish(String(data=json.dumps(detail, separators=(",", ":"))))
        if self.inspect and not idle_verified:
            return
        z_fw = st.z_fw if st.z_fw is not None else self.ctl.z_lo
        r_fw = st.r_fw if st.r_fw is not None else self.ctl.r_lo
        z_m, r_m, theta, grip = frames.upper_fw_to_si(z_fw, r_fw, 0.0, st.grip)
        self.state_pub.publish(
            cm.encode_upper_state(
                cm.UpperStateData(
                    stamp_ns=stamp.nanoseconds,
                    central_time_us=0,
                    z_m=z_m,
                    r_m=r_m,
                    theta_rad=theta,
                    limit_flags=limits,
                    gripper_state=grip,
                    homed=st.homed,
                    guard_active=st.guard,
                )
            )
        )
        joints = JointState(
            name=["z_link", "r_link", "link", "gripper_link"],
            position=frames.upper_si_to_urdf_joints(z_m, r_m, theta, grip),
        )
        joints.header.stamp = stamp.to_msg()
        self.joints.publish(joints)
        if st.error:
            self.get_logger().error(f"upper {st.state}: {st.error}", throttle_duration_sec=2.0)


def main():
    run(UpperDm)


if __name__ == "__main__":
    main()
