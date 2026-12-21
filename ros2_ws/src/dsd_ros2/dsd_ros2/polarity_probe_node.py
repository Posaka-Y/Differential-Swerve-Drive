"""One-shot polarity calibration with operator heartbeat and one ACK per change."""

import json
import math
import time

from geometry_msgs.msg import TwistStamped
from nav_msgs.msg import Odometry
from rclpy.node import Node
from std_msgs.msg import (
    ByteMultiArray,
    String,
    UInt8,
    UInt8MultiArray,
    UInt64MultiArray,
)

from tools.constants.robot_constants import SAFETY_LIMITS
from tools.link import dsd_link as link

from . import contract_msgs as cm
from . import octets, qos, run
from .polarity_probe import DEFAULT_CACHE, Probe, load_cache, save_cache

TIMEOUT = SAFETY_LIMITS["teleop_timeout_ms"] * 0.001


class PolarityProbe(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_polarity_probe", **kwargs)
        self.auto = self.declare_parameter("sim_auto_run", False).value
        self.sim = self.declare_parameter("simulated", False).value
        self.path = self.declare_parameter("cache_path", DEFAULT_CACHE).value
        self.verify_cache = self.declare_parameter("verify_cache", False).value
        self.core = Probe()
        self.binding = self.ack = None
        self.pad_at = self.odom_at = self.state_at = self.drive_at = 0
        self.last_phase = None
        self.velocity = self.create_publisher(
            TwistStamped, "/cmd/probe_twist", qos.QOS_CMD_STREAM
        )
        self.set_mask = self.create_publisher(
            UInt8, "/cmd/polarity_mask", qos.QOS_EVENT
        )
        self.mode = self.create_publisher(
            UInt8MultiArray, "/cmd/mode_req", qos.QOS_EVENT
        )
        self.status = self.create_publisher(
            String, "/state/polarity_probe", qos.QOS_LATCHED
        )
        self.create_subscription(
            UInt8MultiArray, "/cmd/mode_req", self.action, qos.QOS_EVENT
        )
        self.create_subscription(
            String, "/state/polarity_ack", self.receive_ack, qos.QOS_EVENT
        )
        self.create_subscription(
            UInt64MultiArray, "/central/state", self.state, qos.QOS_STATE
        )
        self.create_subscription(Odometry, "/odom", self.odom, qos.QOS_STATE)
        self.create_subscription(
            cm.drive_state_ros_type(), "/state/drive", self.drive, qos.QOS_STATE
        )
        if self.auto:
            self.sim = True
            self.seq = 0
            self.fake = self.create_publisher(
                ByteMultiArray, "/sim/probe_input", qos.QOS_CMD_STREAM
            )
            self.create_timer(0.02, self.sim_pad)
        else:
            self.create_subscription(
                ByteMultiArray, "/cmd/teleop_input", self.pad, qos.QOS_CMD_STREAM
            )
        self.create_timer(0.01, self.watch)
        self.report()

    def sim_pad(self):
        if (
            self.state_at
            and self.fake.get_subscription_count()
            and self.core.phase != "ABORT"
        ):
            self.seq += 1
            payload = link.LAYOUT[link.TELEOP_INPUT].pack(
                self.seq, 0, link.CONNECTED | link.NEUTRAL | link.R1, 0, 0, 0
            )
            self.fake.publish(octets(payload))
            self.pad_at = time.time()

    def pad(self, msg, info):
        if len(msg.data) != link.LAYOUT[link.TELEOP_INPUT].size:
            if self.active():
                self.abort("invalid operator sample")
            return
        _, age, flags, *_ = link.LAYOUT[link.TELEOP_INPUT].unpack(b"".join(msg.data))
        held = (
            flags & link.CONNECTED
            and flags & link.R1
            and not flags & (link.L1 | link.CIRCLE)
        )
        self.pad_at = info["source_timestamp"] * 1e-9 - age * 0.001 if held else 0
        if self.active() and not held:
            self.abort("R1 released or Circle")

    def action(self, msg):
        if self.active() and list(msg.data) == [link.STOP]:
            self.abort("STOP")

    def active(self):
        return self.core.phase not in ("WAIT_READY", "DONE", "ABORT")

    def watch(self):
        now = time.time()
        fresh = all(
            0 <= now - t < TIMEOUT
            for t in (self.pad_at, self.state_at, self.drive_at, self.odom_at)
        )
        if self.active() and not fresh:
            self.abort("stale operator or telemetry")
        return fresh

    def command(self, w):
        msg = TwistStamped()
        msg.header.frame_id = "base_link"
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.twist.angular.z = float(w)
        self.velocity.publish(msg)

    def abort(self, reason):
        self.core.abort(reason)
        self.command(0)
        self.mode.publish(UInt8MultiArray(data=[link.STOP]))
        self.report()

    def report(self):
        c = self.core
        if c.phase == self.last_phase:
            return
        self.last_phase = c.phase
        wheels = [i + 1 for i in range(3) if c.mask & 1 << i]
        data = {
            "phase": c.phase,
            "mask": c.mask,
            "flipped_units": wheels,
            "verified": c.verified,
            "inferred": c.inferred,
            "reason": c.reason,
        }
        self.status.publish(String(data=json.dumps(data)))
        self.get_logger().info(
            f"Polarity {c.phase}, mask {c.mask}, flipped wheels {wheels} {c.reason}"
        )

    def receive_ack(self, msg):
        if self.core.phase != "ACK":
            return
        try:
            q = json.loads(msg.data)
            if not all(
                type(q[k]) is int for k in ("boot", "epoch", "state_us", "mask")
            ):
                return
        except (ValueError, KeyError, TypeError):
            return
        if (
            (q["boot"], q["epoch"]) == self.binding
            and q["state_us"] >= self.request_us
            and q["mask"] == self.core.mask
        ):
            self.ack = q["mask"]

    def state(self, msg, info):
        self.us, epoch, self.op, _, _, boot = msg.data
        self.identity = (boot, epoch)
        self.state_at = info["source_timestamp"] * 1e-9
        if self.active() and (self.binding != (boot, epoch) or self.op not in (2, 3)):
            self.abort("Central binding or power changed")

    def odom(self, msg, info):
        self.odom_at = info["source_timestamp"] * 1e-9
        p = msg.pose.pose
        self.pose = (
            p.position.x,
            p.position.y,
            2 * math.atan2(p.orientation.z, p.orientation.w),
        )
        self.rate = msg.twist.twist.angular.z

    def drive(self, msg, info):
        self.drive_at = info["source_timestamp"] * 1e-9
        if not self.watch() or self.core.phase in ("DONE", "ABORT"):
            return
        d = msg if cm.HAS_DSD_MSGS else cm.DriveStateData(**json.loads(msg.data))
        if self.active() and not 0 < d.central_time_us - self.last_us < TIMEOUT * 1e6:
            return self.abort("stale drive report")
        self.last_us = d.central_time_us
        if self.core.phase == "WAIT_READY":
            if self.op != 2:
                return
            self.binding = self.identity
            cached = None if self.sim else load_cache(self.binding[0], self.path)
            self.core = Probe(cached, self.verify_cache)
            self.mode.publish(UInt8MultiArray(data=[link.RUN_TELEOP]))
        rpm = [v * 60 / math.tau for v in d.wheel_rad_s]
        # USB DRIVE_STATE carries raw encoder signs; SIL already reports body feedback.
        if not self.sim:
            rpm = [-v if self.core.mask & 1 << i else v for i, v in enumerate(rpm)]
        w = self.core.step(
            d.central_time_us * 1e-6,
            self.op,
            True,
            self.pose,
            self.rate,
            d.steer_rad,
            rpm,
            self.ack,
        )
        self.ack = None
        if self.core.phase == "ABORT":
            return self.abort(self.core.reason)
        self.command(w)
        if self.core.request is not None:
            self.request_us = self.us
            self.set_mask.publish(UInt8(data=self.core.request))
        if self.core.phase == "DONE" and not self.sim:
            try:
                save_cache(self.binding[0], self.core.mask, self.path)
            except OSError as exc:
                self.get_logger().warning(str(exc))
        self.report()


def main():
    run(PolarityProbe)
