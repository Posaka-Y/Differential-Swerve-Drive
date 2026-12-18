"""One host-bin/3 owner. Only the transport changes between USB and SIL."""

import math
import os
import select
import subprocess
import time
from pathlib import Path

from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from geometry_msgs.msg import Quaternion, TwistStamped, Vector3
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from scipy.spatial.transform import Rotation
from sensor_msgs.msg import Imu, JointState
from std_msgs.msg import ByteMultiArray, Float32MultiArray, UInt8MultiArray, UInt64MultiArray
from tf2_ros import StaticTransformBroadcaster, TransformBroadcaster

from tools.constants.robot_constants import CONSTANTS_HASH, ODOMETRY, SAFETY_LIMITS, UPPER_BODY
from tools.link import dsd_link as link

from . import rotation, run, transform

JOINTS = [f"{kind}_link_{n}" for kind in ("steering", "wheel") for n in range(1, 4)]
JOINTS += ["z_link", "r_link", "link", "gripper_link"]
TIMEOUT = SAFETY_LIMITS["teleop_timeout_ms"]


class CentralBridge(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_central_bridge", **kwargs)
        self.decoder, self.sync = link.Decoder(), link.TimeSyncEstimator()
        self.seq = self.req = self.sample = self.epoch = self.boot = 0
        self.valid = False
        self.next_diag = 0
        self.power = {}
        self.wheels, self.last_drive, self.upper = [0.0] * 3, None, None
        self.odom = self.create_publisher(Odometry, "/odom", 10)
        self.imu = self.create_publisher(Imu, "/imu/data_raw", 10)
        self.joints = self.create_publisher(JointState, "/joint_states", 10)
        self.diag = self.create_publisher(DiagnosticArray, "/diagnostics", 10)
        self.state = self.create_publisher(UInt64MultiArray, "/central/state", 10)
        self.tf, self.static = TransformBroadcaster(self), StaticTransformBroadcaster(self)
        mounts = []
        for name in ("imu_link", "lidar_link"):
            mount = ODOMETRY[name]
            x, y, z, w = Rotation.from_matrix(mount["rotation_to_base"]).as_quat()
            mounts.append(
                transform(
                    self.get_clock().now().to_msg(),
                    "base_link",
                    name,
                    mount["xyz_m"],
                    Quaternion(x=x, y=y, z=z, w=w),
                )
            )
        self.static.sendTransform(mounts)
        self.create_subscription(ByteMultiArray, "/cmd/trajectory_chunk", self.chunk, 1)
        self.create_subscription(ByteMultiArray, "/cmd/teleop_input", self.teleop, 1)
        self.create_subscription(TwistStamped, "/cmd/teleop_twist", self.twist, 1)
        self.create_subscription(UInt8MultiArray, "/cmd/mode_req", self.mode, 5)
        self.create_subscription(Float32MultiArray, "/cmd/upper_goal", self.goal, 1)

        transport = self.declare_parameter("transport", "pipe").value
        self.stepped = self.declare_parameter("stepped", False).value
        self.child = None
        if transport == "pipe":
            root = Path(link.__file__).resolve().parents[2]
            exe = self.declare_parameter(
                "sil_path", str(root / "central_firmware/build/host/sil/sil_bridge_cli")
            ).value
            self.child = subprocess.Popen(
                [exe] + (["--stepped"] if self.stepped else []),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                bufsize=0,
            )
            self.reader, self.writer = self.child.stdout, self.child.stdin
        elif transport == "serial" and not self.stepped:
            import serial

            port = self.declare_parameter("port", "/dev/dsd-central").value
            self.reader = self.writer = serial.Serial(
                port, 115200, timeout=0, write_timeout=0.05, exclusive=True
            )
        else:
            raise ValueError("expected pipe or non-stepped serial")
        self.send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
        self.synchronize()
        if not self.stepped:
            self.create_timer(0.001, self.read_frames)
            self.create_timer(1.0, self.synchronize)

    def destroy_node(self):
        try:
            self.send_mode(link.STOP)
        finally:
            self.writer.close()
            if self.child:
                self.reader.close()
                self.child.wait(timeout=2)
            super().destroy_node()

    def send(self, kind, data):
        if (
            self.valid
            or kind in (link.HELLO, link.TIME_SYNC)
            or (kind == link.MODE_REQ and data[0] == link.STOP)
        ):
            self.seq = (self.seq + 1) & 65535
            self.writer.write(link.encode(kind, self.seq, data))

    def send_mode(self, action):
        self.req += 1
        self.send(link.MODE_REQ, link.LAYOUT[link.MODE_REQ].pack(action, self.req))

    def mode(self, msg, info):
        if len(msg.data) == 1 and (msg.data[0] == link.STOP or fresh(info)):
            self.send_mode(msg.data[0])

    def chunk(self, msg):
        if link.CHUNK.size <= len(msg.data) <= 240:
            self.send(link.TRAJECTORY_CHUNK, b"".join(msg.data))

    def teleop(self, msg, info):
        if len(msg.data) == link.LAYOUT[link.TELEOP_INPUT].size:
            payload = b"".join(msg.data)
            seq, age, *_ = link.LAYOUT[link.TELEOP_INPUT].unpack(payload)
            if not fresh(info, age):
                self.send_mode(link.STOP)
                return
            self.sample = max(self.sample, seq)
            self.send(link.TELEOP_INPUT, payload)

    def twist(self, msg):
        age = (self.get_clock().now().nanoseconds - Time.from_msg(msg.header.stamp).nanoseconds) // 10**6
        if not 0 <= age < TIMEOUT or msg.header.frame_id != "base_link":
            return
        v = msg.twist
        axes = v.linear.x, v.linear.y, v.angular.z
        if not all(math.isfinite(a) and abs(a) < 1e8 for a in axes):
            return
        self.sample += 1
        flags = link.CONNECTED | link.R1 | (0 if any(axes) else link.NEUTRAL)
        self.send(link.TELEOP_INPUT, link.LAYOUT[link.TELEOP_INPUT].pack(self.sample, age, flags, *axes))

    def goal(self, msg, info):
        if len(msg.data) == 5 and fresh(info):
            z, r, theta, grip, home = msg.data
            if grip in (0, 1, 2) and home in (0, 1):
                self.send(
                    link.UPPER_GOAL, link.LAYOUT[link.UPPER_GOAL].pack(z, r, theta, int(grip), int(home))
                )

    def synchronize(self):
        self.send(link.TIME_SYNC, link.SYNC_REQ.pack(time.monotonic_ns()))
        if self.stepped:
            while select.select([self.reader], [], [], 1)[0]:
                if self.read_frames():
                    return
            raise TimeoutError("SIL time barrier")

    def read_frames(self):
        if not select.select([self.reader], [], [], 0)[0]:
            return False
        data = os.read(self.reader.fileno(), 4096)
        if not data:
            raise EOFError("Central disconnected")
        barrier = False
        for p in self.decoder.feed(data):
            if p.type == link.TIME_SYNC and len(p.payload) == link.SYNC_RESP.size:
                if not self.stepped or not self.sync.samples:
                    now = time.monotonic_ns()
                    self.sync.update(*link.SYNC_RESP.unpack(p.payload), now)
                    self.ros_offset = self.get_clock().now().nanoseconds - now
                barrier = True
            elif p.type in link.LAYOUT and len(p.payload) == link.LAYOUT[p.type].size:
                values = link.LAYOUT[p.type].unpack(p.payload)
                if p.type == link.HELLO:
                    role, _, self.hash, self.boot, self.epoch = values
                    self.valid = role == 1 and self.hash == CONSTANTS_HASH and bool(self.boot)
                    if not self.valid:
                        self.get_logger().error("Central identity/constants mismatch")
                elif self.valid and self.sync.samples:
                    self.publish_frame(p.type, *values)
        return barrier

    def publish_frame(self, kind, us, *v):
        ns = self.sync.host_ns(us) + self.ros_offset
        stamp = Time(nanoseconds=ns).to_msg()
        if kind == link.STATE_FAST:
            x, y, yaw, vx, vy, w, state, reason, motor, flags, applied = v
            m = Odometry(child_frame_id="base_link")
            m.header.stamp, m.header.frame_id = stamp, "odom"
            m.pose.pose.position.x, m.pose.pose.position.y = x, y
            m.pose.pose.orientation = rotation(yaw)
            m.twist.twist.linear.x, m.twist.twist.linear.y, m.twist.twist.angular.z = vx, vy, w
            self.odom.publish(m)
            self.tf.sendTransform(transform(stamp, "odom", "base_link", (x, y, 0.0), m.pose.pose.orientation))
            self.state.publish(UInt64MultiArray(data=[us, self.epoch, state, applied, ns, self.boot]))
            if us >= self.next_diag or getattr(self, "last_state", None) != state:
                self.next_diag = us + 100000
                self.last_state = state
                status = DiagnosticStatus(
                    name="Central",
                    hardware_id=str(self.boot),
                    level=DiagnosticStatus.ERROR if state == 5 else DiagnosticStatus.OK,
                )
                fields = dict(
                    op_state=state,
                    op_reason=reason,
                    motor_en=motor,
                    degraded_flags=flags,
                    constants_hash=hex(self.hash),
                    drops=self.decoder.drops,
                    **self.power,
                )
                status.values = [KeyValue(key=k, value=str(value)) for k, value in fields.items()]
                self.diag.publish(DiagnosticArray(header=m.header, status=[status]))
        elif kind == link.POWER_DIAG:
            self.power = dict(zip(("battery_v", "aux_v", "battery_a", "aux_a", "usb_drops", "can_drops"), v))
        elif kind == link.IMU_ODOM_RAW:
            m = Imu()
            m.header.stamp, m.header.frame_id = stamp, "imu_link"
            m.orientation_covariance[0] = -1.0
            if self.child:
                m.linear_acceleration_covariance[0] = -1.0  # no SIL accelerometer
            m.linear_acceleration = Vector3(x=v[3], y=v[4], z=v[5])
            m.angular_velocity = Vector3(x=v[6], y=v[7], z=v[8])
            self.imu.publish(m)
        elif kind == link.UPPER_STATE:
            z, r, theta, _, grip, _ = v
            # Reflect about stroke midpoint: firmware min is URDF max.
            self.upper = [
                z / 1000,
                sum(UPPER_BODY["urdf_limits"]["r_m"]) - r / 1000,
                math.radians(theta),
                UPPER_BODY["gripper_open_m"] if grip == 2 else 0.0,
            ]
        elif kind == link.DRIVE_STATE:
            dt = (us - (self.last_drive if self.last_drive is not None else us)) * 1e-6
            self.last_drive = us
            rates = [rpm * math.tau / 60 for rpm in v[3:6]]
            self.wheels = [a + b * dt for a, b in zip(self.wheels, rates)]
            drive_pos = list(map(math.radians, v[:3])) + self.wheels
            m = JointState(
                name=JOINTS if self.upper else JOINTS[:6],
                position=drive_pos + (self.upper if self.upper else []),
            )
            m.header.stamp = stamp
            self.joints.publish(m)


def fresh(info, age=0):
    return 0 <= time.time_ns() - info["source_timestamp"] < (TIMEOUT - age) * 10**6


def main():
    run(CentralBridge)


if __name__ == "__main__":
    main()
