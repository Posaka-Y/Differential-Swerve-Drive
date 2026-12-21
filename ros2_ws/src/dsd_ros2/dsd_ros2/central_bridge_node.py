"""One host-bin/3 owner. Only the transport changes between USB and SIL."""

import json
import math
import os
import select
import subprocess
import time
from collections import deque
from pathlib import Path

from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from geometry_msgs.msg import TwistStamped, Vector3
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

from tools.constants.robot_constants import CONSTANTS_HASH, SAFETY_LIMITS
from tools.dsd.telemetry import Telemetry
from tools.firmware_v3.images import R10_TAG, fullrate_tags
from tools.link import dsd_link as link

from . import contract_msgs as cm
from . import frames, qos, rotation, run, transform

JOINTS = [f"{kind}_link_{n}" for kind in ("steering", "wheel") for n in range(1, 4)]
JOINTS += ["z_link", "r_link", "link", "gripper_link"]
TIMEOUT = SAFETY_LIMITS["teleop_timeout_ms"]


class CentralBridge(Node):
    ground = False

    def __init__(self, **kwargs):
        super().__init__("dsd_central_bridge", **kwargs)
        self.decoder, self.sync = link.Decoder(), link.TimeSyncEstimator()
        self.clock_degraded = False
        self.seq = self.req = self.sample = self.epoch = self.boot = 0
        self.valid = False
        self.ob_mode = self.declare_parameter("ob_mode", "off").value
        if self.ob_mode not in ("off", "inspect", "manual", "rotation", "clear_fault"):
            raise ValueError("invalid OB bridge mode")
        self.source = self.declare_parameter("control_source", "auto_exclusive").value
        if self.source not in (
            "auto_exclusive",
            "teleop",
            "twist",
            "trial",
            "mission",
            "probe",
        ):
            raise ValueError("invalid control_source")
        self.owner = None
        self.polarity_mask = self.polarity_epoch = self.polarity_stamp = 0
        self.pending_polarity = None
        self.fast_us = self.fast_at = self.pad_at = self.spin_at = 0
        self.spin = 0.0
        self.probe_stopped = self.probing = False
        self.ground_arm = None
        self.polarity_ack = self.create_publisher(
            String, "/state/polarity_ack", qos.QOS_EVENT
        )
        transport = self.declare_parameter("transport", "pipe").value
        self.ground = self.source == "trial" and transport == "serial"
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

        self.use_cache = self.declare_parameter("use_polarity_cache", False).value or self.ground
        if self.use_cache and (transport != "serial" or self.source not in ("trial", "teleop") or self.ob_mode != "off"):
            raise ValueError("cached polarity requires a serial trial or teleop")
        self.trial_mask = None
        self.pending_teleop_run = 0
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
        waiting = self.ob_mode in ("manual", "rotation") and not self.ob_ready
        if (self.ob_mode == "inspect" or waiting) and kind not in (
            link.HELLO,
            link.TIME_SYNC,
        ):
            return
        if self.ob_mode == "clear_fault":
            if kind not in (link.HELLO, link.TIME_SYNC, link.MODE_REQ):
                return
            if kind == link.MODE_REQ and data[0] not in (link.STOP, link.CLEAR_FAULT):
                return
        if self.ob_mode == "rotation" and kind not in (
            link.HELLO,
            link.TIME_SYNC,
            link.ROTATION_SETUP,
            link.TRACE_FULL,
            link.TRACE_STARTS,
            link.TELEOP_INPUT,
            link.MODE_REQ,
        ):
            return
        if (
            self.ob_mode in ("manual", "rotation")
            and kind == link.MODE_REQ
            and data[0] not in (link.ARM, link.RUN_TELEOP, link.STOP)
        ):
            return
        if (
            self.valid
            or kind in (link.HELLO, link.TIME_SYNC)
            or (kind == link.MODE_REQ and data[0] == link.STOP)
        ):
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

    def send_mode(self, action):
        self.req += 1
        self.send(link.MODE_REQ, link.LAYOUT[link.MODE_REQ].pack(action, self.req))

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

    def claim(self, source):
        # Autonomous modes retain the physical pad heartbeat and STOP, but
        # prohibit RUN_TELEOP. Never switch manual streams on timeout.
        if self.source == "auto_exclusive":
            self.owner = self.owner or source
            return self.owner == source
        return source == self.source or (
            source == "teleop" and self.source in ("trial", "mission")
        )

    def stop_probe(self):
        self.probe_stopped = True
        self.spin = self.spin_at = self.pad_at = 0
        self.pending_polarity = None
        self.send_mode(link.STOP)

    def held(self):
        return (
            not self.probe_stopped
            and 0 <= time.time_ns() - self.pad_at < TIMEOUT * 10**6
        )

    def polarity(self, msg, info):
        if (
            self.valid
            and self.held()
            and fresh(info)
            and msg.data <= 7
            and not self.spin
            and self.fast_us > self.polarity_stamp
            and self.last_state[:2] == (2, 1)
            and time.monotonic() - self.fast_at < 0.1
            and self.pending_polarity is None
        ):
            self.polarity_stamp = self.fast_us
            self.pending_polarity = (self.boot, self.epoch, self.fast_us, msg.data)
            self.send(
                link.POLARITY_SET,
                link.LAYOUT[link.POLARITY_SET].pack(*self.pending_polarity),
            )

    def probe_twist(self, msg, info):
        if self.ground and not self.probing:
            return
        w = msg.twist.angular.z
        if (
            self.valid
            and self.held()
            and fresh(info)
            and msg.header.frame_id == "base_link"
            and abs(w) <= 0.55
            and (
                not w
                or (
                    self.polarity_epoch == self.epoch
                    and self.epoch
                    and self.pending_polarity is None
                )
            )
        ):
            self.spin, self.spin_at = w, info["source_timestamp"]

    def sim_input(self, msg, info):
        # Only a pipe bridge subscribes. Synthetic ARM never enters /cmd/mode_req.
        if not fresh(info) or self.probe_stopped:
            return
        self.teleop(msg, info)
        if self.sample == 5 and not self.probe_stopped:
            self.send_mode(link.ARM)

    def restore_trial_mask(self, us):
        # Retry in Ready if the first attempt arrived before drives reported V2_OUTPUT.
        if self.polarity_epoch == self.epoch:
            return
        if self.pending_polarity is not None and us - self.pending_polarity[2] < 50_000:
            return
        if self.trial_mask is None:
            self.send_mode(link.STOP)
            return
        self.pending_polarity = (self.boot, self.epoch, us, self.trial_mask)
        self.send(link.POLARITY_SET, link.LAYOUT[link.POLARITY_SET].pack(*self.pending_polarity))

    def mode(self, msg, info):
        action = list(msg.data)
        if action == [link.STOP]:
            self.pending_teleop_run = 0
        if action == [link.RUN_PROBE] and not self.ground:
            return
        if self.ground:
            if action == [link.STOP]:
                # A missing pad during launch may still be attached before ARM.
                return self.stop_probe() if self.ground_arm else self.send_mode(link.STOP)
            if self.probe_stopped or not fresh(info):
                return
            if action == [link.ARM]:
                if self.ground_arm or not self.valid or not self.fast_us or self.last_state[0] != 0:
                    return self.stop_probe()
                self.ground_arm = self.boot, self.epoch + 1
            elif action in ([link.RUN_PROBE], [link.RUN_TRAJ]):
                if (self.ground_arm != (self.boot, self.epoch) or not self.held()
                        or self.last_state[:2] != (2, 1) or self.pending_polarity or self.spin):
                    return self.stop_probe()
                if action == [link.RUN_PROBE]:
                    if self.probing:
                        return self.stop_probe()
                    self.probing = True
                else:
                    from .polarity_probe import load_cache
                    self.trial_mask = load_cache(self.boot)
                    self.probing = False
            else:
                return
        if self.source == "trial" and self.use_cache and action == [link.RUN_TRAJ]:
            if not self.epoch or self.polarity_epoch != self.epoch or self.polarity_mask != self.trial_mask:
                self.get_logger().error("Trial stopped: no matching polarity ACK")
                return self.stop_probe() if self.ground else self.send_mode(link.STOP)
        if self.source == "teleop" and self.use_cache and action == [link.RUN_TELEOP]:
            if not fresh(info):
                return
            if not self.epoch or self.polarity_epoch != self.epoch or self.polarity_mask != self.trial_mask:
                self.pending_teleop_run = self.epoch
                return
        if self.source == "probe":
            if list(msg.data) == [link.STOP]:
                return self.stop_probe()
            if self.probe_stopped or list(msg.data) not in (
                [link.ARM],
                [link.RUN_TELEOP],
            ):
                return
        if list(msg.data) == [link.RUN_TELEOP] and self.source in ("trial", "mission"):
            return
        if list(msg.data) == [link.RUN_TRAJ] and self.source in ("twist", "teleop"):
            return
        if len(msg.data) == 1 and (msg.data[0] == link.STOP or fresh(info)):
            self.send_mode(msg.data[0])

    def chunk(self, msg):
        if self.source in ("twist", "teleop", "probe"):
            return
        if link.CHUNK.size <= len(msg.data) <= 240:
            self.send(link.TRAJECTORY_CHUNK, b"".join(msg.data))

    def teleop(self, msg, info):
        if len(msg.data) == link.LAYOUT[link.TELEOP_INPUT].size:
            payload = b"".join(msg.data)
            seq, age, flags, *axes = link.LAYOUT[link.TELEOP_INPUT].unpack(payload)
            sample_at = info["source_timestamp"] - age * 10**6
            delay = time.time_ns() - info["source_timestamp"]
            age = min(65535, age + delay // 1_000_000)
            if delay < 0 or age >= TIMEOUT:
                if self.source == "probe" or (self.ground and self.ground_arm):
                    return self.stop_probe()
                if self.source != "twist" and self.owner != "twist":
                    self.send_mode(link.STOP)
                return
            if self.source == "probe" or self.ground:
                held = (
                    flags & link.CONNECTED
                    and flags & link.R1
                    and not flags & (link.L1 | link.CIRCLE)
                )
                if self.ground:
                    held = (self.ground_arm == (self.boot, self.epoch)
                            and flags == link.CONNECTED | link.NEUTRAL | link.R1 and not any(axes))
                    if self.ground_arm and (any(axes) or flags not in (
                            link.CONNECTED | link.NEUTRAL, link.CONNECTED | link.NEUTRAL | link.R1)):
                        return self.stop_probe()
                if self.probe_stopped:
                    return
                if (flags & link.CIRCLE and not self.ground) or (
                    self.pad_at and (not held or not self.held())
                ):
                    return self.stop_probe()
                self.pad_at = sample_at if held else 0
                if (
                    self.spin
                    and not 0 <= time.time_ns() - self.spin_at < TIMEOUT * 10**6
                ):
                    return self.stop_probe()
                axes = (0.0, 0.0, self.spin if held else 0.0)
                if axes[2]:
                    flags &= ~link.NEUTRAL
                elif held:
                    flags |= link.NEUTRAL
            elif not self.claim("teleop"):
                return
            payload = link.LAYOUT[link.TELEOP_INPUT].pack(seq, age, flags, *axes)
            self.sample = max(self.sample, seq)
            self.send(link.TELEOP_INPUT, payload)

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
                rx_ns, packets = self._read_batch()
                batches.append((rx_ns, packets))
                if any(p.type == link.TIME_SYNC for p in packets):
                    break
            # Preserve wire order. Slow replies are still evaluated at their
            # actual receive time, including any read by the next timer tick.
            for batch in batches:
                self._publish_batch(*batch)

    def _read_batch(self):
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
        return self._publish_batch(*self._read_batch())

    def _publish_batch(self, rx_ns, packets):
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
                    self.sysid_raw = None
                    self.motor_feedback = None
                    self.motor_frames.clear()
                    if self.ground and self.ground_arm and (
                            self.pad_at or tuple(values[3:]) != self.ground_arm):
                        self.stop_probe()
                    if values[3] != self.boot:
                        self.polarity_stamp = 0
                    self.pending_teleop_run = 0
                    self.fast_us = self.spin = self.spin_at = self.pad_at = 0
                    self.pending_polarity = None
                    self.polarity_mask = self.polarity_epoch = 0
                    role, self.build_id, self.hash, self.boot, self.epoch = values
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
                    if self.valid and self.use_cache and not self.ground:
                        from .polarity_probe import load_cache
                        self.trial_mask = load_cache(self.boot)
                        if self.trial_mask is None:
                            self.get_logger().error("No polarity result for these boots")
                    if not self.valid:
                        self.get_logger().error("Central identity/constants mismatch")
                elif self.valid and p.type == link.POLARITY_ACK:
                    if values == self.pending_polarity:
                        boot, epoch, stamp, mask = values
                        self.pending_polarity = None
                        self.polarity_mask, self.polarity_epoch = mask, epoch
                        if (self.source == "teleop" and self.use_cache
                                and self.pending_teleop_run == epoch and mask == self.trial_mask):
                            self.pending_teleop_run = 0
                            self.send_mode(link.RUN_TELEOP)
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

    def publish_frame(self, kind, us, *v):
        self.telemetry.observe(kind, us, *v)
        ns = self.sync.host_ns(us) + self.ros_offset
        if kind == link.MOTOR_FEEDBACK:
            samples = link.motor_feedback(us, v)
            self.motor_feedback = (us, samples)
            if samples and self.ob_mode == "rotation":
                self.motor_frames.append(dict(t_central_us=us, epoch=self.epoch,
                                              central_boot=self.boot, samples=samples))
            return
        if kind == link.ROTATION_STATUS and self.ob_mode == "rotation":
            self.rotation_status = (us, *v)
            return
        stamp = Time(nanoseconds=ns).to_msg()
        if kind == link.STATE_FAST:
            self.refresh_led(us)
            x, y, yaw, vx, vy, w, state, reason, motor, flags, applied = v
            self.fast_us, self.fast_at = us, time.monotonic()
            capture = getattr(self, "capture", None)
            if (capture and capture.binding is None and self.valid and not motor and state == 0
                    and (self.ob_mode == "off" or self.ob_ready)):
                # One-shot reservation only. Never issue an ARM or repeat on reconnect.
                if self.build_id not in self.fullrate_tags or (capture.mode == "burst" and self.build_id == R10_TAG):
                    raise RuntimeError("full-rate capture requires compatible Central firmware")
                capture.central_tag = f"{self.build_id:08x}"
                capture.binding = (self.boot, self.epoch + 1)
                self.send(link.TRACE_STARTS if capture.mode=="burst" else link.TRACE_FULL,
                          link.FULL_REQUEST.pack(*capture.binding))
            if not motor:
                self.pending_teleop_run = 0
                self.polarity_mask = self.polarity_epoch = 0
                self.pending_polarity = None
            if self.source == "teleop" and self.use_cache and state == 2 and motor:
                self.restore_trial_mask(us)
            if self.source == "probe" and state in (4, 5):
                self.spin = self.spin_at = self.pad_at = 0
                self.probe_stopped = True
            degraded = bool(flags & CLOCK_DEGRADED)
            if degraded and not self.clock_degraded:
                # Central fell back from its crystal to HSI: the fitted rate no longer holds.
                self.get_logger().error(
                    "Central clock degraded (crystal lost); resetting time sync"
                )
                self.sync = link.TimeSyncEstimator()
                self.telemetry.residual = None
            self.clock_degraded = degraded
            m = Odometry(child_frame_id="base_link")
            m.header.stamp, m.header.frame_id = stamp, "odom"
            m.pose.pose.position.x, m.pose.pose.position.y = x, y
            m.pose.pose.orientation = rotation(yaw)
            m.twist.twist.linear.x, m.twist.twist.linear.y, m.twist.twist.angular.z = (
                vx,
                vy,
                w,
            )
            self.odom.publish(m)
            self.tf.sendTransform(
                transform(
                    stamp, "odom", "base_link", (x, y, 0.0), m.pose.pose.orientation
                )
            )
            self.state.publish(
                UInt64MultiArray(data=[us, self.epoch, state, applied, ns, self.boot])
            )
            if us >= self.next_diag or getattr(self, "last_state", None) != (
                state,
                motor,
                flags,
            ):
                self.next_diag = us + 100000
                self.last_state = (state, motor, flags)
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
                    build_id=self.build_id,
                    boot_id=self.boot,
                    control_epoch=self.epoch,
                    polarity_mask=self.polarity_mask,
                    polarity_epoch=self.polarity_epoch,
                    **self.telemetry.fields(us, self.sync),
                    **self.power,
                )
                status.values = [
                    KeyValue(key=k, value=str(value)) for k, value in fields.items()
                ]
                self.diag.publish(DiagnosticArray(header=m.header, status=[status]))
        elif kind == link.POWER_DIAG:
            self.power = dict(
                zip(
                    (
                        "battery_v",
                        "aux_v",
                        "battery_a",
                        "aux_a",
                        "usb_drops",
                        "can_drops",
                    ),
                    v,
                )
            )
            self.power_state_pub.publish(
                cm.encode_power_state(
                    cm.PowerStateData(
                        stamp_ns=ns,
                        central_time_us=us,
                        battery_v=float(v[0]),
                        aux_v=float(v[1]),
                        battery_a=float(v[2]),
                        aux_a=float(v[3]),
                        usb_drops=int(v[4]),
                        can_drops=int(v[5]),
                    )
                )
            )
        elif kind == link.IMU_ODOM_RAW:
            self.sysid_raw = (us, v[:3], v[8], v[9:12])
            m = Imu()
            m.header.stamp, m.header.frame_id = stamp, "imu_link"
            m.orientation_covariance[0] = -1.0
            if self.child:
                m.linear_acceleration_covariance[0] = -1.0  # no SIL accelerometer
            m.linear_acceleration = Vector3(x=v[3], y=v[4], z=v[5])
            m.angular_velocity = Vector3(x=v[6], y=v[7], z=v[8])
            self.imu.publish(m)
        elif (
            kind == link.UPPER_STATE and self.forward_upper
        ):  # else upper_dm owns /state/upper
            z_mm, r_mm, theta_deg, limits, grip, guard = v
            z_m, r_m, theta_rad, grip_i = frames.upper_fw_to_si(
                z_mm, r_mm, theta_deg, grip
            )
            self.upper = frames.upper_si_to_urdf_joints(z_m, r_m, theta_rad, grip_i)
            self.upper_state_pub.publish(
                cm.encode_upper_state(
                    cm.UpperStateData(
                        stamp_ns=ns,
                        central_time_us=us,
                        z_m=z_m,
                        r_m=r_m,
                        theta_rad=theta_rad,
                        limit_flags=int(limits),
                        gripper_state=grip_i,
                        # state_guard: low 7 bits IDLE 0 / HOMING 1 / READY 2, bit 7 Z-R guard.
                        homed=(guard & 0x7F) == UPPER_READY,
                        guard_active=bool(guard & UPPER_GUARD),
                    )
                )
            )
        elif kind == link.DRIVE_STATE:
            dt = (us - (self.last_drive if self.last_drive is not None else us)) * 1e-6
            self.last_drive = us
            rates = [rpm * math.tau / 60 for rpm in v[3:6]]
            self.wheels = [a + b * dt for a, b in zip(self.wheels, rates)]
            steer_rad = list(map(math.radians, v[:3]))
            drive_pos = steer_rad + self.wheels
            m = JointState(
                name=JOINTS if self.upper else JOINTS[:6],
                position=drive_pos + (self.upper if self.upper else []),
            )
            m.header.stamp = stamp
            self.joints.publish(m)
            currents = [
                (abs(v[6 + 2 * i]) + abs(v[7 + 2 * i])) * 1e-3 for i in range(3)
            ]
            self.drive_state_pub.publish(
                cm.encode_drive_state(
                    cm.DriveStateData(
                        stamp_ns=ns,
                        central_time_us=us,
                        steer_rad=steer_rad,
                        wheel_rad_s=rates,
                        motor_current_a=currents,
                        unit_state=list(map(int, v[12:15])),
                        fault_code=list(map(int, v[15:18])),
                        can_tec=list(map(int, v[18:21])),
                        can_rec=list(map(int, v[21:24])),
                    )
                )
            )
            ia = [x * 1e-3 for x in v[6:12:2]]
            ib = [x * 1e-3 for x in v[7:12:2]]
            payload = {
                "t_central_us": us,
                "steer_rad": steer_rad,
                "wheel_rad_s": rates,
                "current_a_cmd_a": ia,
                "current_b_cmd_a": ib,
                "current_cmd_a": [(a - b) * 0.5 for a, b in zip(ia, ib)],
            }
            if self.motor_feedback is not None:
                if self.motor_feedback[0] == us:
                    payload["motor_feedback"] = self.motor_feedback[1]
                self.motor_feedback = None
            if self.sysid_raw is not None:
                raw_us, speeds, gyro_z, _residual = self.sysid_raw
                if 0 <= us - raw_us <= 100_000:
                    payload.update(zip(("j4_m_s", "j5_m_s", "j6_m_s"), speeds))
                    payload["gyro_rad_s"] = gyro_z
            self.sysid_pub.publish(
                String(data=json.dumps(payload, separators=(",", ":")))
            )


CLOCK_DEGRADED = 0x4000  # central_fusion.h FusionFlag
UPPER_READY, UPPER_GUARD = 2, 0x80  # firmware/upper_body/upper_canonical_core.h


def fresh(info, age=0):
    return 0 <= time.time_ns() - info["source_timestamp"] < (TIMEOUT - age) * 10**6


def main():
    run(CentralBridge)


if __name__ == "__main__":
    main()
