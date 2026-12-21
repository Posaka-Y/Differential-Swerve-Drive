"""One trial per launch, following an observed local ARM transition."""
import cmath
import json
import math
import time

from diagnostic_msgs.msg import DiagnosticArray
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import ByteMultiArray, String, UInt8MultiArray, UInt64MultiArray

from tools.link import dsd_link as link

from . import contract_msgs as cm
from . import octets, qos, run
from .planner_node import chunk
from .multi_trial import MultiTrial
from .trial_scenarios import load_scenario


class TrialRunner(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_trial", **kwargs)
        self.trial_config = self.declare_parameter("trial_config", "").value
        self.multi = self.declare_parameter("multi_preset", "").value
        self.require_peers = self.declare_parameter("require_peers", True).value
        if self.multi and self.require_peers:
            self.expected_tags = {0x23bc4eee: ("6c84ad27", "e081dc9c"), 0xe70bf3c6: ("c4144fb8", "e081dc9c")}
            try:
                from tools.firmware_v3.images import read_current_release_ids, read_image
                c_id, d_id, o_id = read_current_release_ids()
                self.expected_tags[read_image(c_id).tag] = (
                    f"{read_image(d_id).tag:08x}",
                    f"{read_image(o_id).tag:08x}",
                )
            except (OSError, ValueError, KeyError):
                pass
        self.peers = self.ready_at = None
        self.pad_at = 0
        self.plan = MultiTrial(self.multi) if self.multi else load_scenario(self.trial_config)
        if self.multi:
            self.create_subscription(ByteMultiArray, "/cmd/teleop_input", self.pad, qos.QOS_CMD_STREAM)
        self.mode = self.create_publisher(UInt8MultiArray, "/cmd/mode_req", qos.QOS_EVENT)
        self.chunks = self.create_publisher(ByteMultiArray, "/cmd/trajectory_chunk", qos.QOS_CMD_STREAM)
        self.status = self.create_publisher(String, "/trial/status", qos.QOS_EVENT)
        self.session = self.start = self.previous = None
        self.done = self.sent = False
        self.seq = self.deviations = 0
        self.metrics = {}
        self.pose_ns = self.drive_us = self.diag_ns = None
        self.drive_fault = self.central_fault = True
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
        if self.start is not None and not held:
            self.finish("operator stop")

    def on_mode(self, msg):
        if list(msg.data) == [link.STOP] and (self.start is not None or self.ready_at is not None):
            self.finish("operator stop")

    def watchdog(self):
        if (self.start is not None or self.ready_at is not None) and not self.done and time.monotonic() - self.last > 0.15:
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
        self.wheels = tuple(x*60/math.tau for x in data.wheel_rad_s)
        self.drive_fault = any(data.fault_code) or any(s & 128 for s in data.unit_state)
        if self.drive_fault and self.start is not None:
            self.finish("drive fault")

    def diag(self, msg):
        for status in msg.status:
            if status.name == "Central":
                self.diag_ns = Time.from_msg(msg.header.stamp).nanoseconds
                fields = {kv.key: kv.value for kv in status.values}
                self.central_fault = (int.from_bytes(status.level, "little") >= 2
                                      or int(fields.get("degraded_flags", 0)) != 0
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
                if self.central_fault and self.start is not None:
                    self.finish("central fault")

    def report(self, phase, reason=None):
        result = dict(scenario=self.plan.name, trial_config=self.trial_config,
                      tolerance_m=self.plan.tolerance, tolerance_rad=self.plan.angle_tol,
                      safety_m=self.plan.limit, safety_rad=self.plan.angle_limit,
                      session=self.session, phase=phase, reason=reason,
                      deviations=self.deviations, seq=self.seq, **self.metrics)
        result["safety_fault"] = reason is not None and reason != "operator stop"
        result["quality_pass"] = self.deviations == 0
        if self.multi and self.done:
            result.update(windows=self.plan.windows, events=self.plan.events)
            if not self.plan.done and self.plan.hold:
                result["events"] = self.plan.events + self.plan.hold.events
        self.status.publish(String(data=json.dumps(result, allow_nan=False)))

    def finish(self, reason=None):
        if not self.done:
            self.done = True
            self.mode.publish(UInt8MultiArray(data=[link.STOP]))
            self.report("aborted" if reason else "complete", reason)

    def update(self, msg):
        if self.done:
            return
        if (self.start is not None or self.ready_at is not None) and time.monotonic() - self.last > 0.15:
            return self.finish("central timeout")
        now, epoch, state, _, ns, boot = msg.data
        session = boot, epoch
        previous, self.previous = self.previous, state
        if self.multi and self.start is None and self.ready_at is not None and state!=2:
            return self.finish("session or state changed")
        if self.start is None and state in (0, 1):
            self.session = session
            return
        if self.start is None and self.ready_at is None and (previous not in (0, 1) or state != 2):
            return
        if session != self.session or not boot or state not in (2, 3) or previous == 3 and state != 3:
            return self.finish("session or state changed")
        if (self.drive_fault or self.central_fault or self.pose_ns is None
                or abs(ns-self.pose_ns) > 50_000_000
                or abs(now-self.drive_us) > 100_000 or abs(ns-self.diag_ns) > 250_000_000
                or abs(self.get_clock().now().nanoseconds-ns) >= 150_000_000):
            return self.finish("fault or stale feedback")
        if self.multi:
            self.last = time.monotonic()
            if self.ready_at is None:
                self.ready_at = now
            if not 0 <= time.time_ns()-self.pad_at < 150_000_000:
                if self.start is not None or now-self.ready_at >= 8_000_000:
                    return self.finish("operator timeout")
                return
        if self.start is None:
            self.origin, self.heading = self.pose
            self.start, self.next = now + 60_000, now
        self.last = time.monotonic()
        if now < self.next:
            return
        if self.multi and now-self.next >= 80_000:
            return self.finish("multi-trial update gap")
        self.next = now + 20_000
        if state == 2 and now > self.start + 50_000:
            return self.finish("RUN timeout")
        t = (now-self.start)*1e-6
        p, yaw = self.pose
        local = (p-self.origin)*cmath.exp(-1j*self.heading)
        try:
            if self.multi:
                self.metrics = self.plan.observe(t, local, yaw-self.heading, self.twist, self.wheels)
            else:
                self.metrics = self.plan.evaluate(t, local, yaw-self.heading)
        except (ValueError, RuntimeError) as error:
            return self.finish(str(error))
        self.metrics["elapsed_s"] = t
        self.deviations += int(not self.metrics["quality_ok"])
        if self.metrics["safety_fault"]:
            return self.finish("tracking safety limit")
        complete = self.plan.done if self.multi else t >= self.plan.duration
        if complete:
            return self.finish()
        self.seq += 1
        data = chunk(self.plan, self.seq, epoch, now+40_000, self.start, self.origin, self.heading)
        self.chunks.publish(octets(data))
        if not self.sent and now >= self.start-20_000:
            self.mode.publish(UInt8MultiArray(data=[link.RUN_TRAJ]))
            self.sent = True
        self.report("running" if state == 3 else "priming")


def main():
    run(TrialRunner)
