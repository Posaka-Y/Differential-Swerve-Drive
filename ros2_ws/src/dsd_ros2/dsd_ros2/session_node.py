"""ROS feedback and one-shot motion gate for autonomous consumers."""
import json
import math
import time

from diagnostic_msgs.msg import DiagnosticArray
from geometry_msgs.msg import TwistStamped
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import ByteMultiArray, String, UInt8, UInt8MultiArray, UInt64MultiArray

from tools.link import dsd_link as link

from . import contract_msgs as cm
from . import qos
from .polarity_probe import PolaritySession
from tools.firmware_v3.images import expected_tags

# STATE_FAST is nominally 10 ms. Early samples must not turn a 20 ms chunk period into 30 ms.
STATE_JITTER_US = 2000
# Central's J4/IMU consistency bit can appear for one 10 ms sample during hard acceleration.
# In a ground RUN, stop once it has lasted this long, or when it comes back within the window.
J4_INCONSISTENT = 1
J4_BRIDGED = 4  # CentralFusion validates IMU + FK while replacing only J4
J4_HOLD_NS = 30_000_000
J4_BRIDGE_NS = 300_000_000
J4_REPEAT_NS = 100_000_000


class SessionNode(Node):
    """Call execute only after the approved session has fresh, safe feedback."""

    def configure_session(self, ground, multi="", require_peers=False):
        self.ground, self.multi, self.require_peers = ground, multi, require_peers
        if self.multi and self.require_peers:
            self.expected_tags = expected_tags()
        self.peers = self.ready_at = None
        self.pad_at = 0
        self.probe = self.probe_us = self.approved = None
        if self.ground:
            self.velocity = self.create_publisher(TwistStamped, "/cmd/probe_twist", qos.QOS_CMD_STREAM)
            self.set_mask = self.create_publisher(UInt8, "/cmd/polarity_mask", qos.QOS_EVENT)
            self.create_subscription(String, "/state/polarity_ack", self.receive_ack, qos.QOS_EVENT)
        if self.multi or self.ground:
            self.create_subscription(ByteMultiArray, "/cmd/teleop_input", self.pad, qos.QOS_CMD_STREAM)
        self.mode = self.create_publisher(UInt8MultiArray, "/cmd/mode_req", qos.QOS_EVENT)
        self.session = self.start = self.previous = None
        self.done = False
        self.pose_ns = self.drive_us = self.diag_ns = None
        self.drive_fault = self.central_fault = True
        self.j4_since = self.j4_last = None
        self.j4_limit = J4_HOLD_NS
        self.create_subscription(Odometry, "/odom", self.odom, qos.QOS_STATE)
        self.create_subscription(cm.drive_state_ros_type(), "/state/drive", self.drive, qos.QOS_STATE)
        self.create_subscription(DiagnosticArray, "/diagnostics", self.diag, qos.QOS_EVENT)
        self.create_subscription(UInt64MultiArray, "/central/state", self.update, qos.QOS_STATE)
        self.create_subscription(UInt8MultiArray, "/cmd/mode_req", self.on_mode, qos.QOS_EVENT)
        self.create_timer(0.025, self.watchdog)

    def pad(self, msg, info):
        if len(msg.data) != link.LAYOUT[link.TELEOP_INPUT].size:
            return self.finish("invalid pad")
        _, age, flags, *axes = link.LAYOUT[link.TELEOP_INPUT].unpack(b"".join(msg.data))
        held = flags == (link.CONNECTED | link.NEUTRAL | link.R1) and not any(axes)
        self.pad_at = info["source_timestamp"] - age*1000000 if held else 0
        if (self.start is not None or self.probe) and not held:
            self.finish("operator stop")

    def receive_ack(self, msg):
        if not self.probe or self.probe.phase != "ACK":
            return
        self.probe.receive(msg.data)

    def calibrate(self, now, state):
        if self.probe is None:
            self.probe = PolaritySession(self.session)
            if not self.probe.reused:
                self.mode.publish(UInt8MultiArray(data=[link.RUN_PROBE]))
        if self.drive_us == self.probe_us:
            return False
        if self.probe_us is not None and not 0 < self.drive_us-self.probe_us < 100_000:
            return self.finish("probe drive gap")
        self.probe_us = self.drive_us
        p, yaw = self.pose
        c = self.probe
        w = c.advance(now, self.drive_us, state, (p.real, p.imag, yaw),
                   self.twist[2], self.steer, self.wheels)
        if c.phase == "ABORT":
            return self.finish(c.reason)
        if not c.reused:
            cmd = TwistStamped()
            cmd.header.frame_id = "base_link"
            cmd.header.stamp = self.get_clock().now().to_msg()
            cmd.twist.angular.z = float(w)
            self.velocity.publish(cmd)
        if c.request is not None:
            self.set_mask.publish(UInt8(data=c.request))
        self.report("polarity")
        return c.phase == "DONE"

    def on_mode(self, msg):
        if self.done:
            return
        if self.ground and list(msg.data) == [link.ARM]:
            if self.approved or self.previous != 0 or not self.session or not self.session[0]:
                return self.finish("invalid ground ARM")
            self.approved = self.session[0], self.session[1]+1
            self.last = time.monotonic()

        if list(msg.data) == [link.STOP] and (self.start is not None or self.ready_at is not None or self.approved):
            self.finish("operator stop")

    def watchdog(self):
        if (self.start is not None or self.ready_at is not None or self.approved) and not self.done and time.monotonic() - self.last > 0.15:
            self.finish("central timeout")

    def odom(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        if msg.header.frame_id == "odom" and all(map(math.isfinite, (p.x, p.y, q.z, q.w))):
            self.pose_ns = Time.from_msg(msg.header.stamp).nanoseconds
            self.pose = complex(p.x, p.y), 2 * math.atan2(q.z, q.w)
            v = msg.twist.twist
            self.twist = (v.linear.x, v.linear.y, v.angular.z)

    def drive(self, msg):
        data = msg if cm.HAS_DSD_MSGS else cm.DriveStateData(**json.loads(msg.data))
        self.drive_us = data.central_time_us
        self.steer = tuple(data.steer_rad)
        self.wheels = tuple(x*60/math.tau for x in data.wheel_rad_s)
        self.drive_fault = any(data.fault_code) or any(s & 128 for s in data.unit_state)
        if self.drive_fault and (self.start is not None or self.probe):
            self.finish("drive fault")

    def diag(self, msg):
        for status in msg.status:
            if status.name == "Central":
                self.diag_ns = Time.from_msg(msg.header.stamp).nanoseconds
                fields = {kv.key: kv.value for kv in status.values}
                flags = int(fields.get("degraded_flags", 0))
                if self.j4_transient(flags, fields.get("op_state") == "3"):
                    flags = 0
                self.central_fault = (int.from_bytes(status.level, "little") >= 2
                                      or flags != 0
                                      or int(fields.get("bus_off", 0)) != 0)
                if self.multi and self.require_peers:
                    names = ("drive1","drive2","drive3","odom")
                    peers = tuple(int(fields.get(n+"_boot", 0)) for n in names)
                    valid = int(fields.get("peer_mask",0)) == 15 and all(peers)
                    tags = tuple(fields.get(n+"_tag") for n in names)
                    pair = self.expected_tags.get(int(fields.get("build_id",0)))
                    valid = valid and bool(pair) and tags == (pair[0], pair[0], pair[0], pair[1])
                    if self.peers is None and valid:
                        self.peers = peers
                    self.central_fault |= not valid or self.peers != peers
                if self.central_fault and (self.start is not None or self.probe):
                    self.finish("central fault")

    def j4_transient(self, flags, running):
        """Only an explicitly guarded RUN may use the extended deadline."""
        ns, since = self.diag_ns, self.j4_since
        if not flags:
            if since is not None:
                self.get_logger().warning(f"J4/IMU mismatch cleared after {(ns-since)/1e6:.0f} ms")
                self.j4_since, self.j4_last = None, ns
            return False
        if not self.ground or self.start is None or self.probe and self.probe.phase != "DONE":
            return False
        if flags == J4_INCONSISTENT:
            limit = J4_HOLD_NS
        elif running and flags == (J4_INCONSISTENT | J4_BRIDGED):
            limit = J4_BRIDGE_NS
        else:
            return False
        if since is None:
            if self.j4_last is not None and ns-self.j4_last < J4_REPEAT_NS:
                return False
            self.j4_since = since = ns
            self.j4_limit = limit
        # Neither losing nor acquiring the bridge bit renews an active allowance.
        return limit == self.j4_limit and 0 <= ns-since < limit

    def finish(self, reason=None):
        if not self.done:
            self.done = True
            self.mode.publish(UInt8MultiArray(data=[link.STOP]))
            self.report("aborted" if reason else "complete", reason)

    def update(self, msg):
        if self.done:
            return
        if (self.start is not None or self.ready_at is not None or self.approved) and time.monotonic() - self.last > 0.15:
            return self.finish("central timeout")
        now, epoch, state, _, ns, boot = msg.data
        session = boot, epoch
        previous, self.previous = self.previous, state
        if self.ground:
            if self.approved:
                self.last = time.monotonic()
                if (boot != self.approved[0] or state in (4, 5)
                        or (state == 0 and previous != 0)
                        or (state == 3 and not self.probe)
                        or (state != 0 and session != self.approved)
                        or (self.ready_at is not None and state not in (2, 3))):
                    return self.finish("ground session lost")
                if state == 2 and previous in (0, 1):
                    self.session = self.approved
            elif state != 0:
                return self.finish("no local ground ARM")
        if not self.ground and self.multi and self.start is None and self.ready_at is not None and state!=2:
            return self.finish("session or state changed")
        if self.start is None and state in (0, 1):
            self.session = session
            return
        if self.start is None and self.ready_at is None and (previous not in (0, 1) or state != 2):
            return
        if session != self.session or not boot or state not in (2, 3) or (previous == 3 and state != 3 and self.start is not None):
            return self.finish("session or state changed")
        if self.j4_since is not None and ns-self.j4_since >= self.j4_limit:
            return self.finish("central fault")
        if (self.drive_fault or self.central_fault or None in (self.pose_ns, self.drive_us, self.diag_ns)
                or abs(ns-self.pose_ns) > 50_000_000
                or abs(now-self.drive_us) > 100_000 or abs(ns-self.diag_ns) > 250_000_000
                or abs(self.get_clock().now().nanoseconds-ns) >= 150_000_000):
            return self.finish("fault or stale feedback")
        if self.multi or self.ground:
            self.last = time.monotonic()
            if self.ready_at is None:
                self.ready_at = now
            if not 0 <= time.time_ns()-self.pad_at < 150_000_000:
                if self.probe or self.start is not None or now-self.ready_at >= 8_000_000:
                    return self.finish("operator timeout")
                return
        if self.start is None:
            if self.probe is None:
                self.survey = self.pose
            if self.ground and not self.calibrate(now, state):
                return
            self.start, self.next = now + 60_000, now
        self.last = time.monotonic()
        self.execute(msg)
