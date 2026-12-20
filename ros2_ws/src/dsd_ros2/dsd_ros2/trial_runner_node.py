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
from .trial_scenarios import load_scenario


class TrialRunner(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_trial", **kwargs)
        self.trial_config = self.declare_parameter("trial_config", "").value
        self.plan = load_scenario(self.trial_config)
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

    def on_mode(self, msg):
        if list(msg.data) == [link.STOP] and self.start is not None:
            self.finish("operator stop")

    def watchdog(self):
        if self.start is not None and not self.done and time.monotonic() - self.last > 0.15:
            self.finish("central timeout")

    def odom(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        if msg.header.frame_id == "odom" and all(map(math.isfinite, (p.x, p.y, q.z, q.w))):
            self.pose_ns = Time.from_msg(msg.header.stamp).nanoseconds
            self.pose = complex(p.x, p.y), 2 * math.atan2(q.z, q.w)

    def drive(self, msg):
        data = msg if cm.HAS_DSD_MSGS else cm.DriveStateData(**json.loads(msg.data))
        self.drive_us = data.central_time_us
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
        self.status.publish(String(data=json.dumps(result, allow_nan=False)))

    def finish(self, reason=None):
        if not self.done:
            self.done = True
            self.mode.publish(UInt8MultiArray(data=[link.STOP]))
            self.report("aborted" if reason else "complete", reason)

    def update(self, msg):
        if self.done:
            return
        if self.start is not None and time.monotonic() - self.last > 0.15:
            return self.finish("central timeout")
        now, epoch, state, _, ns, boot = msg.data
        session = boot, epoch
        previous, self.previous = self.previous, state
        if self.start is None and state in (0, 1):
            self.session = session
            return
        if self.start is None and (previous not in (0, 1) or state != 2):
            return
        if session != self.session or not boot or state not in (2, 3) or previous == 3 and state != 3:
            return self.finish("session or state changed")
        if (self.drive_fault or self.central_fault or self.pose_ns is None
                or abs(ns-self.pose_ns) > 50_000_000
                or abs(now-self.drive_us) > 100_000 or abs(ns-self.diag_ns) > 250_000_000
                or abs(self.get_clock().now().nanoseconds-ns) >= 150_000_000):
            return self.finish("fault or stale feedback")
        if self.start is None:
            self.origin, self.heading = self.pose
            self.start, self.next = now + 60_000, now
        self.last = time.monotonic()
        if now < self.next:
            return
        self.next = now + 20_000
        if state == 2 and now > self.start + 50_000:
            return self.finish("RUN timeout")
        t = (now-self.start)*1e-6
        p, yaw = self.pose
        self.metrics = self.plan.evaluate(t, (p-self.origin)*cmath.exp(-1j*self.heading), yaw-self.heading)
        self.metrics["elapsed_s"] = t
        self.deviations += int(not self.metrics["quality_ok"])
        if self.metrics["safety_fault"]:
            return self.finish("tracking safety limit")
        if t >= self.plan.duration:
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
