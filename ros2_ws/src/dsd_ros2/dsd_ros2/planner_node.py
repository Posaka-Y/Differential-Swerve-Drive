"""50 Hz feed-forward planner. All tracking and allocation belong to Central."""

import bisect
import cmath
import itertools
import json
import math
from typing import NamedTuple

from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import ByteMultiArray, String, UInt8MultiArray, UInt64MultiArray
from tools.constants.robot_constants import DRIVE, SAFETY_LIMITS
from tools.link import dsd_link as link

from tools.localization.supervision import Arrival, ArrivalLimits

from . import contract_msgs as cm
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


# DRIVE_RATIO is a speed multiplier (KINEMATICS_AND_RPM.md).
WHEEL_LIMIT = math.tau * DRIVE["wheel_radius_m"] * DRIVE["drive_ratio"] * DRIVE["planned_motor_rpm"] / 60
TIMEOUT_NS = SAFETY_LIMITS["teleop_timeout_ms"] * 10**6


def angle_delta(angle):
    return math.remainder(angle, math.tau)


class Reference(NamedTuple):
    position: complex
    velocity: complex
    acceleration: complex
    jerk: complex
    yaw: float
    omega: float
    alpha: float


def finite(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("expected finite number")
    return float(value)


class WaypointTrajectory:
    """Absolute poses, shortest yaw arc, zero velocity/acceleration/jerk at each stop."""

    def __init__(self, waypoints, max_v_mps=2.0, max_omega_rad_s=2.0):
        speed, spin = finite(max_v_mps), finite(max_omega_rad_s)
        if min(speed, spin) <= 0:
            raise ValueError("non-positive speed limit")
        self.times = [0.0]
        self.points = []
        for x, y, yaw in waypoints:
            p, yaw = complex(finite(x), finite(y)), finite(yaw)
            if self.points:
                prev, heading = self.points[-1]
                distance, turn = abs(p - prev), angle_delta(yaw - heading)
                yaw = heading + turn
                if not distance and not turn:
                    continue
                # Peak of 140*u^3*(1-u)^3 is 35/16. Triangle inequality
                # bounds |v + omega x r_i| for every module at every yaw.
                travel = distance + DRIVE["module_radius_m"] * abs(turn)
                duration = (35 / 16) * max(distance / speed, abs(turn) / spin, travel / WHEEL_LIMIT)
                # Allow for extrapolating omega linearly across the 20 ms wire
                # segment. Relative error <= 12*(0.020/T)^2 (peak jerk / 2).
                self.times.append(finite(self.times[-1] + max(0.24, duration + 0.020)))
            self.points.append((p, yaw))
        if not self.points:
            raise ValueError("empty trajectory")
        self.duration = self.times[-1]

    def sample(self, t):
        if t <= 0 or t >= self.duration:
            p, yaw = self.points[0 if t <= 0 else -1]
            return Reference(p, 0j, 0j, 0j, yaw, 0.0, 0.0)
        i = bisect.bisect_right(self.times, t) - 1
        h = self.times[i + 1] - self.times[i]
        u = (t - self.times[i]) / h
        z = u * (1 - u)
        s = u**4 * (35 + u * (-84 + u * (70 - 20 * u)))
        v = 140 * z**3 / h
        a = 420 * z**2 * (1 - 2 * u) / h**2
        j = 840 * z * (1 - 5 * z) / h**3
        p, yaw = self.points[i]
        q, end = self.points[i + 1]
        d, turn = q - p, end - yaw
        return Reference(p + d * s, d * v, d * a, d * j, yaw + turn * s, turn * v, turn * a)


def waypoint_spec(goal):
    if goal["frame_id"] not in ("odom", "map") or "route" in goal:
        raise ValueError("expected absolute waypoints in odom or map")
    points = goal["waypoints"]
    if not isinstance(points, list) or not points:
        raise ValueError("expected a nonempty waypoint list")
    xyz = [(finite(p["x"]), finite(p["y"]), finite(p["yaw"])) for p in points]
    speed, spin = (
        finite(goal.get("max_v_mps", 2.0)),
        finite(goal.get("max_omega_rad_s", 2.0)),
    )
    if min(speed, spin) <= 0:
        raise ValueError("non-positive speed limit")
    return xyz, speed, spin


def corrected_transform(current, target, pivot):
    """Limit the SE(2) correction at the commanded point, even far from map origin."""
    offset, yaw = current
    new_offset, new_yaw = target
    p = offset + cmath.exp(1j * yaw) * pivot
    delta = new_offset + cmath.exp(1j * new_yaw) * pivot - p
    yaw += max(-0.03, min(0.03, angle_delta(new_yaw - yaw)))
    p += delta * (0.02 / max(0.02, abs(delta)))
    return p - cmath.exp(1j * yaw) * pivot, yaw


def chunk(route, seq, epoch, t0_us, start_us, origin=0j, yaw=0.0):
    h = 0.020
    axis = cmath.exp(1j * yaw)
    t = (t0_us - start_us) * 1e-6
    if isinstance(route, WaypointTrajectory):
        refs = [route.sample(t + i * h) for i in range(4)]
        knots = [(r.position, r.velocity) for r in refs]
        angles = [(yaw + r.yaw, r.omega, r.alpha) for r in refs]
    else:
        knots = [sample(route, t + i * h) for i in range(4)]
        angles = [(yaw, 0.0, 0.0)] * 3
    segments = []
    for (p, v), (q, w) in itertools.pairwise(knots):
        mean = (q - p) / h
        a = axis * (6 * mean - 4 * v - 2 * w) / h
        j = axis * 6 * (v + w - 2 * mean) / h**2
        p, v = origin + axis * p, axis * v
        segments.append(
            (
                20000,
                p.real,
                v.real,
                a.real,
                j.real,
                p.imag,
                v.imag,
                a.imag,
                j.imag,
                *angles[len(segments)],
            )
        )
    return link.trajectory_chunk(seq, epoch, t0_us, segments)


class Planner(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_planner", **kwargs)
        self.control_source = self.declare_parameter("control_source", "standalone").value
        if self.control_source not in ("standalone", "mission"):
            raise ValueError(self.control_source)
        self.route = self.declare_parameter("route", "").value
        if self.route and self.route not in DURATION:
            raise ValueError(self.route)
        self.chunks = self.create_publisher(ByteMultiArray, "/cmd/trajectory_chunk", qos.QOS_CMD_STREAM)
        if self.control_source == "mission":
            self.map_enabled = self.declare_parameter("map_control_enabled", False).value
            self.limits = ArrivalLimits(**{
                key: self.declare_parameter(key, default).value
                for key, default in vars(ArrivalLimits()).items()
            })
            self.status_pub = self.create_publisher(cm.planner_status_ros_type(), "/planner/status", qos.QOS_EVENT)
            self.create_subscription(cm.localization_status_ros_type(), "/localization/status",
                                     self.localization_status, qos.QOS_EVENT)
            self.create_timer(.02, self.watchdog)
            self.loc_status = None
            self.blocked = False
            self.plan = self.goal = self.map_transform = None
            self.samples = {}
            self.state = None
            self.state_ns = self.goal_ns = -1
            self.create_subscription(String, "/mission/plan_goal", self.plan_goal, qos.QOS_EVENT)
            self.create_subscription(UInt8MultiArray, "/cmd/mode_req", self.mode_request, qos.QOS_EVENT)
            self.create_subscription(
                PoseWithCovarianceStamped,
                "/localization/pose",
                self.localization,
                qos.QOS_EVENT,
            )
        else:
            self.mode = self.create_publisher(UInt8MultiArray, "/cmd/mode_req", qos.QOS_EVENT)
        self.pose = self.session = self.start_us = None
        self.seq = self.last_us = 0
        self.create_subscription(Odometry, "/odom", self.odom, qos.QOS_STATE)
        self.create_subscription(UInt64MultiArray, "/central/state", self.update, qos.QOS_STATE)

    def odom(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        ns = Time.from_msg(msg.header.stamp).nanoseconds
        pose = complex(p.x, p.y), 2 * math.atan2(q.z, q.w)
        if self.control_source == "mission":
            if msg.header.frame_id != "odom" or not all(map(math.isfinite, (p.x, p.y, q.z, q.w))):
                return
            if self.pose and ns <= self.pose_ns:
                return
            twist = msg.twist.twist
            self.motion = math.hypot(twist.linear.x, twist.linear.y), twist.angular.z
            self.pair_pose(ns, "odom", pose)
        self.pose_ns, self.pose = ns, pose

    def localization(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        if msg.header.frame_id == "map" and all(map(math.isfinite, (p.x, p.y, q.z, q.w))):
            ns = Time.from_msg(msg.header.stamp).nanoseconds
            self.pair_pose(ns, "map", (complex(p.x, p.y), 2 * math.atan2(q.z, q.w)))

    def pair_pose(self, ns, frame, pose):
        # Localization echoes the odometry stamp. Either DDS topic may arrive first.
        pair = self.samples.setdefault(ns, {})
        pair[frame] = pose
        if len(self.samples) > 20:
            del self.samples[next(iter(self.samples))]
        if len(pair) == 2 and (self.map_transform is None or ns > self.map_ns):
            p, yaw = pair["odom"]
            q, heading = pair["map"]
            angle = angle_delta(yaw - heading)
            self.map_transform = p - cmath.exp(1j * angle) * q, angle
            self.map_ns = ns

    def localization_status(self, msg):
        status = cm.decode_localization_status(msg)
        if self.loc_status and status.stamp_ns < self.loc_status.stamp_ns:
            return
        if (self.goal and self.goal[0] == "map" and self.loc_status
                and status.stamp_ns - self.loc_status.stamp_ns >= TIMEOUT_NS):
            self.cancel("status_stale")
        self.loc_status = status
        self.watchdog()

    def map_error(self, ns):
        status = self.loc_status
        if not self.map_enabled:
            return "map_disabled"
        if not status or status.frame_id != "map" or not 0 <= ns - status.stamp_ns < TIMEOUT_NS:
            return "status_stale"
        if status.mode not in (cm.MODE_FULL, cm.MODE_PARTIAL_WALL):
            return "localization_untrusted"
        if self.map_transform is None or abs(ns - self.map_ns) >= TIMEOUT_NS:
            return "map_pose_stale"

    def watchdog(self):
        if not self.goal:
            return
        ns = self.get_clock().now().nanoseconds
        if abs(ns - self.state_ns) >= TIMEOUT_NS:
            self.cancel("central_timeout")
        elif self.goal[0] == "map":
            error = self.map_error(ns)
            if error:
                self.cancel(error)

    def report(self, state, reason):
        data = cm.PlannerStatusData(self.get_clock().now().nanoseconds, *self.session,
                                    self.goal_ns, state, reason)
        self.status_pub.publish(cm.encode_planner_status(data))

    def cancel(self, reason="invalid_goal", state="ABORTED"):
        if self.goal:
            self.report(state, reason)
        self.goal = self.plan = self.state = None
        self.blocked = True  # Only a newly armed epoch restores permission.
        self.goal_ns = max(self.goal_ns, self.state_ns)

    def mode_request(self, msg):
        if list(msg.data) == [link.STOP]:
            self.cancel("stop", "CANCELED")

    def plan_goal(self, msg):
        try:
            goal = json.loads(msg.data)
            boot, epoch = goal["boot_id"], goal["epoch"]
            if type(boot) is not int or type(epoch) is not int or not boot or (boot, epoch) != self.session:
                self.cancel()
                return
            stamp = goal["stamp_ns"]
            if (
                self.blocked or self.state not in (2, 3)
                or type(stamp) is not int or not self.goal_ns < stamp < 2**64
            ):
                return
            now_ns = self.get_clock().now().nanoseconds
            if abs(self.state_ns - stamp) >= TIMEOUT_NS or abs(now_ns - stamp) >= TIMEOUT_NS:
                self.cancel("goal_expired")
                self.goal_ns = stamp
                self.report("ABORTED", "goal_expired")
                return
            if "waypoints" in goal:
                spec = waypoint_spec(goal)
            else:
                spec = goal["route"]
                if goal["frame_id"] != "odom" or (spec != "hold" and spec not in DURATION):
                    raise ValueError("unknown relative route")
            if self.goal:
                self.report("CANCELED", "superseded")
            self.goal_ns = stamp
            self.goal = goal["frame_id"], spec
            self.plan = None
            if self.goal[0] == "map":
                error = self.map_error(self.get_clock().now().nanoseconds)
                if error:
                    self.cancel(error)
                    return
            self.arrival = Arrival(self.limits)
            self.running = False
            self.report("ACCEPTED", "valid_goal")
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
            self.cancel()

    def mission_update(self, now, ns, boot, epoch, state):
        if self.session != (boot, epoch):
            if self.session is not None:
                self.cancel("session_changed", "CANCELED")
                self.samples.clear()
                self.loc_status = self.map_transform = self.pose = None
            self.session = boot, epoch
            self.state_ns = self.goal_ns = -1
            self.blocked = False
        if ns < self.state_ns:
            return
        if self.goal and ns - self.state_ns >= TIMEOUT_NS:
            self.cancel("central_timeout")
        self.state_ns = ns
        if state not in (2, 3) or (state == 2 and self.state == 3):
            if self.state is not None:
                self.cancel("permission_lost", "CANCELED")
            self.goal_ns = max(self.goal_ns, ns)
            return
        if self.blocked or (state == 3 and self.state is None):
            return
        self.state = state
        if not self.goal:
            return
        frame, spec = self.goal
        self.watchdog()
        if not self.goal:
            return
        if self.plan is None and ns - self.goal_ns >= TIMEOUT_NS:
            self.cancel("start_timeout")
            return
        if state == 2 and spec != "hold":
            return  # a RUN_ROUTE callback may beat the corresponding STATE_FAST
        if self.plan is not None and (not self.pose or abs(ns - self.pose_ns) >= TIMEOUT_NS):
            self.cancel("odom_timeout")
            return
        if self.plan is None:
            if not self.pose or abs(ns - self.pose_ns) > 20_000_000:
                return
            p, yaw = self.pose
            if isinstance(spec, str) and spec in DURATION:
                self.plan, self.transform = spec, self.pose
            else:
                self.transform = self.map_transform if frame == "map" else (0j, 0.0)
                offset, angle = self.transform
                start = (p - offset) * cmath.exp(-1j * angle)
                points, speed, spin = ([], 1, 1) if spec == "hold" else spec
                try:
                    self.plan = WaypointTrajectory(
                        [(start.real, start.imag, yaw - angle), *points], speed, spin
                    )
                except (ValueError, OverflowError):
                    self.cancel()
                    return
            self.start_us, self.next_us = now + 60000, now
            self.report("READY", "planned")
        if state == 3 and not self.running:
            self.running = True
            self.report("RUNNING", "central_running")
        if spec != "hold" and self.arrived(now, ns, frame):
            self.goal = self.plan = None
            self.report("SUCCEEDED", "settled")
            return
        if now < self.next_us:
            return
        self.next_us = now + 20000
        t0 = now + 40000
        if frame == "map":
            pivot = self.plan.sample((t0 - self.start_us) * 1e-6).position
            self.transform = corrected_transform(self.transform, self.map_transform, pivot)
        self.seq += 1
        data = chunk(self.plan, self.seq, epoch, t0, self.start_us, *self.transform)
        self.chunks.publish(octets(data))

    def arrived(self, now, ns, frame):
        if isinstance(self.plan, str):
            duration = DURATION[self.plan]
            target, yaw = sample(self.plan, duration)[0], 0.
        else:
            duration = self.plan.duration
            target, yaw = self.plan.points[-1]
        # Compare measured pose at its capture time, never the lookahead chunk.
        if (now - self.start_us) * 1000 + self.pose_ns - ns < duration * 1e9:
            return False
        offset, angle = self.map_transform if frame == "map" else self.transform
        endpoint = offset + cmath.exp(1j * angle) * target, yaw + angle
        if self.arrival.last == self.pose_ns:
            return False
        return self.arrival.update(self.pose_ns, self.pose, self.motion, endpoint)

    def update(self, msg):
        # Same STATE_FAST sample as /odom, with exact Central clock and epoch.
        now, epoch, state, _, ns, boot = msg.data
        self.last_us = now
        if self.control_source == "mission":
            self.mission_update(now, ns, boot, epoch, state)
            return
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
        data = chunk(
            self.route,
            self.seq,
            epoch,
            now + 40000,
            self.start_us,
            self.origin,
            self.yaw,
        )
        self.chunks.publish(octets(data))
        if not self.started and now >= self.start_us - 20000:
            self.mode.publish(UInt8MultiArray(data=[link.RUN_TRAJ]))
            self.started = True


def main():
    run(Planner)


if __name__ == "__main__":
    main()
