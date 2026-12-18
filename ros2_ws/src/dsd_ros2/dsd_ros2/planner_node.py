"""50 Hz feed-forward planner. All tracking and allocation belong to Central."""

import cmath
import itertools
import math

from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import ByteMultiArray, UInt8MultiArray, UInt64MultiArray

from tools.link import dsd_link as link

from . import octets, qos, run

# Smooth cross20, same arc-length geometry and quintic speed law as benchmark.cpp.
R = 0.8
GAP = 4.25 - 2 * R
ARC = R * (math.pi - math.acos(2 * R / GAP))
LINE = math.sqrt(GAP**2 - 4 * R**2)
HALF = 2 * ARC + LINE
DURATION = {"figure8": HALF + 1.25, "straight": 4.0, "axis_cycle": 12.0}


def ramp(t, duration):
    u = min(1.0, max(0.0, t / duration))
    return (
        duration * u**4 * (2.5 - 3 * u + u * u) + max(0.0, t - duration),
        u**3 * (10 - 15 * u + 6 * u * u),
        30 * u * u * (1 - u) ** 2 / duration,
    )


def eight(s):
    if s > HALF:
        p, v = eight(2 * HALF - s)
        return p.conjugate(), -v.conjugate()
    normal = cmath.exp(1j * ARC / R)
    line = -R + (R + 1j * (s - ARC)) * normal
    near = s < ARC + LINE / 2
    angle = s / R if near else (HALF - s) / R - math.pi
    n = cmath.exp(1j * angle)
    curve = R * n - R - (0 if near else GAP)
    _, w, dw = ramp((s - ARC if near else ARC + LINE - s) + 0.2, 0.4)
    sign = 1 if near else -1
    return (
        curve + w * (line - curve),
        (1 - w) * sign * 1j * n + w * 1j * normal + sign * dw * (line - curve),
    )


def sample(route, t):
    """Local position and velocity in metres and m/s, fixed yaw."""
    t = max(0.0, min(t, DURATION[route]))
    if route == "axis_cycle":
        # right, left, back, front with a 0.5 s hold after each leg.
        points = (0j, -1j, 0j, -0.8 + 0j, 0j)
        i = min(3, int(t // 3))
        _, w, dw = ramp(t - 3 * i, 2.5)
        d = points[i + 1] - points[i]
        return points[i] + w * d, dw * d
    up, start, _ = ramp(t, 1.25)
    down, end, _ = ramp(t - DURATION[route] + 1.25, 1.25)
    s, v = 2 * (up - down), 2 * (start - end)
    if route == "straight":
        return complex(s), complex(v)
    pos, tangent = eight(s)
    return pos, tangent * v


def chunk(route, seq, epoch, t0_us, start_us, origin=0j, yaw=0.0):
    h = 0.020
    axis = cmath.exp(1j * yaw)
    knots = [sample(route, (t0_us - start_us) * 1e-6 + i * h) for i in range(4)]
    segments = []
    for (p, v), (q, w) in itertools.pairwise(knots):
        mean = (q - p) / h
        a = axis * (6 * mean - 4 * v - 2 * w) / h
        j = axis * 6 * (v + w - 2 * mean) / h**2
        p, v = origin + axis * p, axis * v
        segments.append(
            (20000, p.real, v.real, a.real, j.real, p.imag, v.imag, a.imag, j.imag, yaw, 0.0, 0.0)
        )
    return link.trajectory_chunk(seq, epoch, t0_us, segments)


class Planner(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_planner", **kwargs)
        self.route = self.declare_parameter("route", "").value
        if self.route and self.route not in DURATION:
            raise ValueError(self.route)
        self.chunks = self.create_publisher(ByteMultiArray, "/cmd/trajectory_chunk", qos.QOS_CMD_STREAM)
        self.mode = self.create_publisher(UInt8MultiArray, "/cmd/mode_req", qos.QOS_EVENT)
        self.pose = self.session = self.start_us = None
        self.seq = self.last_us = 0
        self.create_subscription(Odometry, "/odom", self.odom, qos.QOS_STATE)
        self.create_subscription(UInt64MultiArray, "/central/state", self.update, qos.QOS_STATE)

    def odom(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        self.pose_ns = Time.from_msg(msg.header.stamp).nanoseconds
        self.pose = complex(p.x, p.y), 2 * math.atan2(q.z, q.w)

    def update(self, msg):
        # Same STATE_FAST sample as /odom, with exact Central clock and epoch.
        now, epoch, state, _, ns, boot = msg.data
        self.last_us = now
        if not self.route:
            return
        if self.session != (boot, epoch):
            self.session = boot, epoch
            self.pending = state in (0, 1)
            self.active = False
        if state not in (2, 3):
            self.active = False
            return
        if self.pending and state == 2 and self.pose and abs(ns - self.pose_ns) <= 20000000:
            self.origin, self.yaw = self.pose
            self.start_us, self.next_us = now + 60000, now
            self.active, self.pending, self.started = True, False, False
        if not self.active or now < self.next_us:
            return
        self.next_us = now + 20000
        # Never retry RUN after a rejected edge, or play a route late.
        if (state == 2 and now > self.start_us + 50000) or now >= self.start_us + (
            DURATION[self.route] + 0.2
        ) * 1e6:
            self.active = False
            self.mode.publish(UInt8MultiArray(data=[link.STOP]))
            return
        self.seq += 1
        data = chunk(self.route, self.seq, epoch, now + 40000, self.start_us, self.origin, self.yaw)
        self.chunks.publish(octets(data))
        if not self.started and now >= self.start_us - 20000:
            self.mode.publish(UInt8MultiArray(data=[link.RUN_TRAJ]))
            self.started = True


def main():
    run(Planner)


if __name__ == "__main__":
    main()
