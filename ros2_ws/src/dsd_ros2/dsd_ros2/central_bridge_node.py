"""One host-bin/3 owner. Only the transport changes between USB and SIL."""

import json
import math
import os
import select
import subprocess
import time
from collections import deque
from pathlib import Path

from diagnostic_msgs.msg import DiagnosticArray
from geometry_msgs.msg import TwistStamped
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import Imu, JointState
from std_msgs.msg import (
    Bool,
    ByteMultiArray,
    Float32MultiArray,
    String,
    UInt8,
    UInt8MultiArray,
    UInt64MultiArray,
)
from tf2_ros import StaticTransformBroadcaster, TransformBroadcaster

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.dsd.telemetry import Telemetry
from tools.firmware_v3.images import fullrate_tags
from tools.link import dsd_link as link

from . import contract_msgs as cm
from . import frames, qos, run
from .bridge_policy import BridgePolicy, TIMEOUT, fresh
from .bridge_telemetry import BridgeTelemetry, CLOCK_DEGRADED as CLOCK_DEGRADED, JOINTS as JOINTS


class CentralBridge(BridgePolicy, BridgeTelemetry, Node):

    def __init__(self, **kwargs):
        super().__init__("dsd_central_bridge", **kwargs)
        self.decoder, self.sync = link.Decoder(), link.TimeSyncEstimator()
        self.clock_degraded = False
        self.seq = 0
        self.ob_mode = self.declare_parameter("ob_mode", "off").value
        if self.ob_mode not in ("off", "inspect", "manual", "rotation", "clear_fault"):
            raise ValueError("invalid OB bridge mode")
        source = self.declare_parameter("control_source", "auto_exclusive").value
        transport = self.declare_parameter("transport", "pipe").value
        cached = self.declare_parameter("use_polarity_cache", False).value
        ground = transport == "serial" and (source == "trial" or (source == "mission" and cached))
        if cached and (transport != "serial" or source not in ("trial", "mission", "teleop") or self.ob_mode != "off"):
            raise ValueError("cached polarity requires a hardware ground or teleop session")
        self.configure_policy(source, ground, cached)
        self.polarity_ack = self.create_publisher(
            String, "/state/polarity_ack", qos.QOS_EVENT
        )
        if (self.source == "probe" or self.ground) and self.ob_mode == "off":
            self.create_subscription(
                UInt8, "/cmd/polarity_mask", self.polarity, qos.QOS_EVENT
            )
            self.create_subscription(
                TwistStamped, "/cmd/probe_twist", self.probe_twist, qos.QOS_CMD_STREAM
            )
        self.upper_ok_ns = None
        self.require_upper = self.declare_parameter(
            "require_upper_drive_ok", False
        ).value
        if self.require_upper:
            self.create_subscription(
                Bool, "/upper/drive_ok", self.upper_ok, qos.QOS_CMD_STREAM
            )
        self.rotation_status = None
        self.motor_frames = deque(maxlen=64)
        self.motor_feedback = None
        self.ob_ready = False
        self.declare_parameter("led_christmas", False)
        self.led_seq = self.led_next_us = 0
        self.led_sent = False
        self.next_diag = 0
        self.power = {}
        self.wheels, self.last_drive, self.upper = [0.0] * 3, None, None
        self.sysid_raw = None
        self.odom = self.create_publisher(Odometry, "/odom", qos.QOS_STATE)
        self.imu = self.create_publisher(Imu, "/imu/data_raw", qos.QOS_STATE)
        self.joints = self.create_publisher(JointState, "/joint_states", qos.QOS_STATE)
        self.diag = self.create_publisher(
            DiagnosticArray, "/diagnostics", qos.QOS_EVENT
        )
        self.state = self.create_publisher(
            UInt64MultiArray, "/central/state", qos.QOS_STATE
        )
        self.drive_state_pub = self.create_publisher(
            cm.drive_state_ros_type(), "/state/drive", qos.QOS_STATE
        )
        self.sysid_pub = self.create_publisher(
            String, "/sysid/telemetry", qos.QOS_STATE
        )
        self.upper_state_pub = self.create_publisher(
            cm.upper_state_ros_type(), "/state/upper", qos.QOS_STATE
        )
        self.power_state_pub = self.create_publisher(
            cm.power_state_ros_type(), "/state/power", qos.QOS_STATE
        )
        self.tf, self.static = (
            TransformBroadcaster(self),
            StaticTransformBroadcaster(self),
        )
        publish_camera_tf = bool(
            self.declare_parameter("publish_camera_static_tf", True).value
        )
        self.static.sendTransform(
            frames.static_sensor_transforms(
                self.get_clock().now().to_msg(), include_camera=publish_camera_tf
            )
        )
        if self.ob_mode == "off":
            self.create_subscription(
                ByteMultiArray, "/cmd/trajectory_chunk", self.chunk, qos.QOS_CMD_STREAM
            )
            self.create_subscription(
                TwistStamped, "/cmd/teleop_twist", self.twist, qos.QOS_CMD_STREAM
            )
        if self.ob_mode in ("off", "manual"):
            self.create_subscription(
                ByteMultiArray, "/cmd/teleop_input", self.teleop, qos.QOS_CMD_STREAM
            )
            self.create_subscription(
                UInt8MultiArray, "/cmd/mode_req", self.mode, qos.QOS_EVENT
            )
        # False when the upper body runs on its own USB-CAN link (upper_dm node).
        self.forward_upper = (
            self.declare_parameter("forward_upper_goal", True).value
            and self.ob_mode == "off"
        )
        if self.forward_upper and self.source not in ("trial", "probe"):
            self.create_subscription(
                Float32MultiArray, "/cmd/upper_goal", self.goal, qos.QOS_CMD_STREAM
            )

        self.telemetry = Telemetry(transport)
        self.capture = None
        folder = self.declare_parameter("fullrate_dir", "").value
        self.fullrate_tags = fullrate_tags() if folder or self.source == "probe" or self.use_cache else set()
        if folder and (transport != "serial" or self.ob_mode == "inspect"):
            raise ValueError("fullrate_dir requires a hardware recording session")
        self.stepped = self.declare_parameter("stepped", False).value
        self.child = None
        if transport == "pipe":
            root = Path(link.__file__).resolve().parents[2]
            exe = self.declare_parameter(
                "sil_path", str(root / "central_firmware/build/host/sil/sil_bridge_cli")
            ).value
            if (
                self.source == "probe"
                and self.ob_mode == "off"
                and self.declare_parameter("sim_auto_run", False).value
            ):
                self.create_subscription(
                    ByteMultiArray,
                    "/sim/probe_input",
                    self.sim_input,
                    qos.QOS_CMD_STREAM,
                )
            reversed_mask = self.declare_parameter("reversed_mask", 0).value
            self.child = subprocess.Popen(
                [exe]
                + (["--stepped"] if self.stepped else [])
                + (["--reversed-mask", str(reversed_mask)] if reversed_mask else []),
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
        if folder:
            from tools.fullrate.capture import Capture
            self.capture = Capture(folder, self.declare_parameter("capture_mode", "full").value)
        self.send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
        self.synchronize()
        if not self.stepped:
            self.create_timer(0.001, self.read_frames)
            self.create_timer(1.0, self.synchronize)

    def destroy_node(self):
        try:
            self.send_mode(link.STOP)
            if self.led_sent:
                self.send_led(False)
        finally:
            self.writer.close()
            if self.child:
                self.reader.close()
                self.child.wait(timeout=2)
            super().destroy_node()
            if getattr(self, "capture", None):
                self.capture.close()

    def send(self, kind, data):
        if self.allows(kind, data):
            self.seq = (self.seq + 1) & 65535
            self.writer.write(link.encode(kind, self.seq, data))

    def send_rotation_arm(self, data):
        # A separate write may let a 5 ms tick consume Options before ARM.
        # Keep both wire frames in one USB-sized write. Never retry a start.
        if self.ob_mode != "rotation" or not self.ob_ready or not self.valid:
            raise RuntimeError("rotation bridge not ready")
        seq, age, flags, *axes = link.LAYOUT[link.TELEOP_INPUT].unpack(data)
        if (seq != self.sample or age >= 40 or any(axes)
                or flags != (link.CONNECTED | link.NEUTRAL | link.OPTIONS)):
            raise RuntimeError("invalid rotation start sample")
        self.req += 1
        request = link.LAYOUT[link.MODE_REQ].pack(link.ARM, self.req)
        pair = (link.encode(link.TELEOP_INPUT, (self.seq + 1) & 65535, data)
                + link.encode(link.MODE_REQ, (self.seq + 2) & 65535, request))
        self.seq = (self.seq + 2) & 65535
        if len(pair) > 64 or self.writer.write(pair) != len(pair):
            raise RuntimeError("incomplete rotation start write")

    def send_led(self, enabled):
        if self.led_seq >= 0xFFFFFFFF:
            return  # never reuse a sequence in this binding, let the lease expire
        self.led_seq += 1
        self.send(
            link.LED_THEME, link.LAYOUT[link.LED_THEME].pack(self.led_seq, int(enabled))
        )
        self.led_sent = enabled

    def refresh_led(self, us):
        # Pace on Central time in both real-time and stepped SIL. No writes in default mode.
        enabled = self.get_parameter("led_christmas").value
        if enabled != self.led_sent or (enabled and us >= self.led_next_us):
            self.send_led(enabled)
            self.led_next_us = us + 200_000

    def upper_ok(self, msg, info):
        self.upper_ok_ns = (
            info["source_timestamp"] if msg.data and fresh(info) else None
        )

    def twist(self, msg):
        age = (
            self.get_clock().now().nanoseconds
            - Time.from_msg(msg.header.stamp).nanoseconds
        ) // 10**6
        if not 0 <= age < TIMEOUT or msg.header.frame_id != "base_link":
            return
        v = msg.twist
        axes = v.linear.x, v.linear.y, v.angular.z
        if not all(math.isfinite(a) and abs(a) < 1e8 for a in axes):
            return
        if self.require_upper and (
            self.upper_ok_ns is None
            or not 0 <= time.time_ns() - self.upper_ok_ns < TIMEOUT * 10**6
        ):
            return
        if not self.claim("twist"):
            return
        self.sample += 1
        flags = link.CONNECTED | link.R1 | (0 if any(axes) else link.NEUTRAL)
        self.send(
            link.TELEOP_INPUT,
            link.LAYOUT[link.TELEOP_INPUT].pack(self.sample, age, flags, *axes),
        )

    def goal(self, msg, info):
        if len(msg.data) == 5 and fresh(info):
            z, r, theta, grip, home = msg.data
            if grip in (0, 1, 2) and home in (0, 1):
                self.send(
                    link.UPPER_GOAL,
                    link.LAYOUT[link.UPPER_GOAL].pack(
                        z, r, theta, int(grip), int(home)
                    ),
                )

    def synchronize(self):
        inspecting = (
            not self.stepped
            and self.telemetry.transport == "serial"
            and self.ob_mode != "off"
            and not self.ob_ready
        )
        if inspecting:
            # Retire an already queued batch before starting the time exchange.
            self.read_frames()
        tx = time.monotonic_ns()
        self.send(link.TIME_SYNC, link.SYNC_REQ.pack(tx))
        if self.stepped:
            while select.select([self.reader], [], [], 1)[0]:
                if self.read_frames():
                    return
            raise TimeoutError("SIL time barrier")
        if inspecting:
            # Keep the single reader. Buffer *publication*, not timestamps:
            # state/drive reports may precede the response in a separate read.
            # Never introduce this wait into an active control session.
            end = tx + 5_000_000
            batches = []
            while (remaining := end - time.monotonic_ns()) > 0:
                if not select.select([self.reader], [], [], remaining * 1e-9)[0]:
                    break
                rx_ns, packets = self.read_batch()
                batches.append((rx_ns, packets))
                if any(p.type == link.TIME_SYNC for p in packets):
                    break
            # Preserve wire order. Slow replies are still evaluated at their
            # actual receive time, including any read by the next timer tick.
            for batch in batches:
                self.publish_batch(*batch)

    def read_batch(self):
        data = os.read(self.reader.fileno(), 4096)
        rx_ns = time.monotonic_ns()
        if getattr(self, "capture", None):
            self.capture.feed(data, rx_ns)
        if not data:
            raise EOFError("Central disconnected")
        return rx_ns, self.decoder.feed(data)

    def read_frames(self):
        if not select.select([self.reader], [], [], 0)[0]:
            return False
        return self.publish_batch(*self.read_batch())

    def publish_batch(self, rx_ns, packets):
        barrier = False
        for p in packets:
            if p.type == link.TIME_SYNC and len(p.payload) == link.SYNC_RESP.size:
                if not self.stepped or not self.sync.samples:
                    # Decoding, publishing earlier packets, and the clock fit
                    # are not part of the USB round trip.
                    self.telemetry.synchronize(
                        self.sync, *link.SYNC_RESP.unpack(p.payload), rx_ns
                    )
                    self.ros_offset = (
                        self.get_clock().now().nanoseconds - time.monotonic_ns()
                    )
                barrier = True
            elif p.type in link.LAYOUT and len(p.payload) == link.LAYOUT[p.type].size:
                values = link.LAYOUT[p.type].unpack(p.payload)
                if p.type == link.HELLO:
                    self.telemetry.control = None
                    self.sysid_raw = None
                    self.motor_feedback = None
                    self.motor_frames.clear()
                    role, self.build_id, self.hash, boot, epoch = values
                    self.bind(boot, epoch)
                    self.valid = (
                        role == 1 and self.hash == CONSTANTS_HASH and bool(self.boot)
                    )
                    # R4 accepts polarity writes but sends body angles straight
                    # to radial-jig drives. Do not arm a probe on that geometry.
                    if (self.valid and self.telemetry.transport == "serial"
                            and (self.source == "probe" or self.use_cache)
                            and self.build_id not in self.fullrate_tags
                            and self.build_id not in (0xd0a0e25a, 0x2fa8eca1, 0xa8d969d0, 0x9be140b9, 0xf0672d46)):
                        self.valid = False
                        self.get_logger().error("Polarity requires the 10/2/6 radial Central build")
                    if not self.valid:
                        self.get_logger().error("Central identity/constants mismatch")
                elif self.valid and p.type == link.POLARITY_ACK:
                    if self.acknowledge(values):
                        boot, epoch, stamp, mask = values
                        payload = dict(
                            boot=boot,
                            epoch=epoch,
                            state_us=stamp,
                            mask=mask,
                            seq=p.seq,
                            t_s=stamp * 1e-6,
                        )
                        self.polarity_ack.publish(String(data=json.dumps(payload)))
                elif self.valid and self.sync.samples:
                    self.publish_frame(p.type, *values)
        return barrier


def main():
    run(CentralBridge)


if __name__ == "__main__":
    main()
