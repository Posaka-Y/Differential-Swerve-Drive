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


def _hermite_join(distance):
    """Circle minus tangent in the local normal frame, C2 at +/-0.2 m."""
    width = 0.4
    t = 0.5 + distance / width
    # D=(1-t)^3*(a+b*t+c*t^2). Match D,D',D'' at t=0 to the circle.
    n = cmath.exp(-0.5j * width / R)
    a = R * (n - 1) + 0.5j * width
    b = 3 * a + 1j * width * (n - 1)
    c = 3 * (b - a) - 0.5 * width**2 * n / R
    q = a + t * (b + c * t)
    dq = b + 2 * c * t
    return (1 - t) ** 3 * q, (1 - t) ** 2 * ((1 - t) * dq - 3 * q) / width


def eight(s, *, hermite=False):
    if s > HALF:
        p, v = eight(2 * HALF - s, hermite=hermite)
        return p.conjugate(), -v.conjugate()
    normal = cmath.exp(1j * ARC / R)
    line = -R + (R + 1j * (s - ARC)) * normal
    near = s < ARC + LINE / 2
    angle = s / R if near else (HALF - s) / R - math.pi
    n = cmath.exp(1j * angle)
    curve = R * n - R - (0 if near else GAP)
    sign = 1 if near else -1
    distance = s - ARC if near else ARC + LINE - s
    if hermite and abs(distance) < 0.2:
        offset, slope = _hermite_join(distance)
        return line + sign * normal * offset, normal * (1j + slope)
    _, w, dw = ramp(distance + 0.2, 0.4)
    return (
        curve + w * (line - curve),
        (1 - w) * sign * 1j * n + w * 1j * normal + sign * dw * (line - curve),
    )


def sample(route, t, *, hermite=False):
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
    pos, tangent = eight(s, hermite=hermite)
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


def corrected_transform(current, target, pivot, *, distance=.02, rotation=.03):
    """Limit the SE(2) correction at the commanded point, even far from map origin."""
    offset, yaw = current
    new_offset, new_yaw = target
    p = offset + cmath.exp(1j * yaw) * pivot
    delta = new_offset + cmath.exp(1j * new_yaw) * pivot - p
    yaw += max(-rotation, min(rotation, angle_delta(new_yaw - yaw)))
    p += delta * (distance / max(distance, abs(delta)))
    return p - cmath.exp(1j * yaw) * pivot, yaw


def chunk(route, seq, epoch, t0_us, start_us, origin=0j, yaw=0.0, *, hermite=False):
    h = 0.020
    axis = cmath.exp(1j * yaw)
    t = (t0_us - start_us) * 1e-6
    if isinstance(route, WaypointTrajectory):
        refs = [route.sample(t + i * h) for i in range(4)]
        knots = [(r.position, r.velocity) for r in refs]
        # Yaw has no jerk on the wire. While turning give x/y the same order, matching the
        # velocities at both ends: unequal truncation spins the wheels near standstill.
        turning = any(r.omega or r.alpha for r in refs)
        angles = [(yaw + r.yaw, r.omega, (q.omega - r.omega) / h)
                  for r, q in itertools.pairwise(refs)]
    else:
        knots = [sample(route, t + i * h, hermite=hermite) for i in range(4)]
        angles, turning = [(yaw, 0.0, 0.0)] * 3, False
    segments = []
    for (p, v), (q, w) in itertools.pairwise(knots):
        mean = (q - p) / h
        a = axis * (6 * mean - 4 * v - 2 * w) / h
        j = axis * 6 * (v + w - 2 * mean) / h**2
        if turning:
            a, j = axis * (w - v) / h, 0j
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


class MapWindow(WaypointTrajectory):
    """Apply a moving map frame to the unchanged path, continuous across overlapping chunks."""

    def __init__(self, path, start, current, target):
        self.path, self.start = path, start
        self.pivot = self.reference(start).position
        self.offset, self.yaw = current
        self.anchor = self.offset + cmath.exp(1j * self.yaw) * self.pivot
        offset, angle = corrected_transform(current, target, self.pivot, distance=.002, rotation=.002)
        self.speed = (offset + cmath.exp(1j * angle) * self.pivot - self.anchor) / .12
        self.rate = (angle - self.yaw) / .20
        # Do not command steady motion to chase sub-mm scan noise.
        if abs(self.speed) < .008:
            self.speed = 0j
        if abs(self.rate) < .005:
            self.rate = 0.

    def at(self, t):
        dt = min(.06, max(0., t - self.start))
        angle = self.yaw + self.rate * dt
        return self.anchor + dt * self.speed - cmath.exp(1j * angle) * self.pivot, angle

    def reference(self, t):
        if isinstance(self.path, str):
            p, v = sample(self.path, t)
            return Reference(p, v, 0j, 0j, 0., 0., 0.)
        return self.path.sample(t)

    def sample(self, t):
        r = self.reference(t)
        offset, angle = self.at(t)
        axis = cmath.exp(1j * angle)
        v = self.speed + axis * (r.velocity + 1j * self.rate * (r.position - self.pivot))
        return r._replace(position=offset + axis * r.position, velocity=v,
                          yaw=r.yaw + angle, omega=r.omega + self.rate)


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
        self.perimeter = bool(self.declare_parameter("outer_frame_map", "").value)
        self.window = self.map_transform = None
        self.samples = {}
        self.status_ns = -1
        self.fix = self.admitted = False
        if self.perimeter:
            self.create_subscription(cm.localization_status_ros_type(), "/localization/status",
                                     self.localization_status, qos.QOS_EVENT)
        if self.perimeter or self.control_source == "mission":
            self.create_subscription(PoseWithCovarianceStamped, "/localization/pose",
                                     self.localization, qos.QOS_EVENT)
        if self.control_source == "mission":
            self.plan = self.goal = None
            self.state = None
            self.state_ns = self.goal_ns = -1
            self.create_subscription(String, "/mission/plan_goal", self.plan_goal, qos.QOS_EVENT)
            self.create_subscription(UInt8MultiArray, "/cmd/mode_req", self.mode_request, qos.QOS_EVENT)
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
        if self.perimeter or self.control_source == "mission":
            if msg.header.frame_id != "odom" or not all(map(math.isfinite, (p.x, p.y, q.z, q.w))):
                return
            self.pair_pose(ns, "odom", pose)
        self.pose_ns, self.pose = ns, pose

    def localization(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        if msg.header.frame_id == "map" and all(map(math.isfinite, (p.x, p.y, q.z, q.w))):
            ns = Time.from_msg(msg.header.stamp).nanoseconds
            self.pair_pose(ns, "map", (complex(p.x, p.y), 2 * math.atan2(q.z, q.w)))

    def localization_status(self, msg):
        try:
            s = cm.decode_localization_status(msg)
            if type(s.stamp_ns) is not int or s.stamp_ns <= self.status_ns:
                return
            self.status_ns = s.stamp_ns
            if not all(type(v) is bool for v in (s.constrained_x, s.constrained_y, s.constrained_yaw)):
                self.fix = False
                return
            full = s.mode == cm.MODE_FULL and s.constrained_x and s.constrained_y
            partial = s.mode == cm.MODE_PARTIAL_WALL and (s.constrained_x != s.constrained_y)
            self.fix = (s.frame_id == "map" and (full or partial) and s.constrained_yaw
                        and s.matched_points >= 24 and 0 <= s.residual_m <= .018)
            if self.fix:
                self.pair_pose(s.stamp_ns, "status", True)
        except (TypeError, ValueError, AttributeError):
            self.fix = False

    def pair_pose(self, ns, frame, pose):
        # Localization echoes the odometry stamp. Either DDS topic may arrive first.
        pair = self.samples.setdefault(ns, {})
        pair[frame] = pose
        if len(self.samples) > 20:
            del self.samples[next(iter(self.samples))]
        if len(pair) == (3 if self.perimeter else 2) and (self.map_transform is None or ns > self.map_ns):
            p, yaw = pair["odom"]
            q, heading = pair["map"]
            angle = angle_delta(yaw - heading)
            self.map_transform = p - cmath.exp(1j * angle) * q, angle
            self.map_ns = ns

    def fresh_map(self, ns):
        return (self.map_transform is not None and abs(ns - self.map_ns) < TIMEOUT_NS
                and (not self.perimeter or self.fix))

    def bind_path(self, transform):
        # Freeze the path in map at departure, including an odom or relative route.
        self.transform, self.window = transform, None
        self.target = transform
        origin, yaw = self.map_transform
        p, heading = transform
        self.map_path = (p - origin) * cmath.exp(-1j * yaw), heading - yaw

    def corrected_path(self, path, t0, ns):
        t = (t0 - self.start_us) * 1e-6
        if self.window:
            self.transform = self.window.at(t)
        if self.fresh_map(ns):
            origin, yaw = self.map_transform
            p, heading = self.map_path
            self.target = origin + cmath.exp(1j * yaw) * p, yaw + heading
        # On dropout finish the last accepted correction, then coast on odometry.
        self.window = MapWindow(path, t, self.transform, self.target)
        return self.window

    def cancel(self):
        self.goal = self.plan = None
        self.admitted = False
        self.state = None  # require a fresh ARMED transition after STOP
        self.goal_ns = max(self.goal_ns, self.state_ns)

    def mode_request(self, msg):
        if list(msg.data) == [link.STOP]:
            self.cancel()

    def plan_goal(self, msg):
        try:
            goal = json.loads(msg.data)
            boot, epoch = goal["boot_id"], goal["epoch"]
            if type(boot) is not int or type(epoch) is not int or not boot or (boot, epoch) != self.session:
                self.cancel()
                return
            stamp = goal.get("stamp_ns", self.state_ns)
            if (
                self.state not in (2, 3)
                or type(stamp) is not int
                or stamp <= self.goal_ns
                or abs(self.state_ns - stamp) >= TIMEOUT_NS
            ):
                return
            if "waypoints" in goal:
                spec = waypoint_spec(goal)
            else:
                spec = goal["route"]
                if goal["frame_id"] != "odom" or (spec != "hold" and spec not in DURATION):
                    raise ValueError("unknown relative route")
            self.goal_ns = stamp
            self.goal = goal["frame_id"], spec
            self.plan = None
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
            self.cancel()

    def mission_update(self, now, ns, boot, epoch, state):
        if self.session != (boot, epoch):
            if self.session is not None:
                self.samples.clear()
                self.status_ns = -1
                self.map_transform = self.pose = None
            self.session = boot, epoch
            self.state_ns = self.goal_ns = -1
            self.cancel()
        if state not in (2, 3) or ns - self.state_ns >= TIMEOUT_NS:
            self.cancel()
        if ns < self.state_ns:
            return
        self.state_ns = ns
        if state not in (2, 3):
            self.goal_ns = max(self.goal_ns, ns)
            return
        if state == 2 and self.state == 3:
            self.cancel()
        if state == 3 and self.state is None:
            return
        self.state = state
        if not self.goal:
            return
        frame, spec = self.goal
        if state == 2 and spec != "hold":
            return  # a RUN_ROUTE callback may beat the corresponding STATE_FAST
        if self.plan is None and ns - self.goal_ns >= TIMEOUT_NS:
            self.cancel()
            return
        correct = self.perimeter and spec != "hold"
        if self.perimeter and state == 2 and not self.fresh_map(ns):
            return  # No stationary prefill for RUN_TRAJ before start validation.
        if correct and self.plan is not None and abs(ns - self.pose_ns) >= TIMEOUT_NS:
            self.cancel()
            return
        if correct and not self.admitted and not self.fresh_map(ns):
            self.cancel()  # never start a stale goal when scans return
            return
        if not self.perimeter and frame == "map" and not self.fresh_map(ns):
            if self.plan is not None:
                self.cancel()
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
            if correct:
                self.bind_path(self.transform)
                self.admitted = True  # subsequent goals in this RUN may arrive during a dropout
            self.start_us, self.next_us = now + 60000, now
        if now < self.next_us:
            return
        self.next_us = now + 20000
        t0 = now + 40000
        route, transform = self.plan, self.transform
        if correct:
            route, transform = self.corrected_path(self.plan, t0, ns), (0j, 0.)
        elif frame == "map":
            pivot = self.plan.sample((t0 - self.start_us) * 1e-6).position
            self.transform = transform = corrected_transform(self.transform, self.map_transform, pivot)
        self.seq += 1
        data = chunk(route, self.seq, epoch, t0, self.start_us, *transform)
        self.chunks.publish(octets(data))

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
            if self.perimeter and self.session is not None:
                self.map_transform = None
                self.samples.clear()
                self.status_ns = -1
            self.session = boot, epoch
            self.pending = state in (0, 1)
            self.active = False
        if state not in (2, 3):
            self.active = False
            return
        if self.pending and state == 2 and self.pose and abs(ns - self.pose_ns) <= 20000000:
            self.origin, self.yaw = self.pose
            if self.perimeter:
                if not self.fresh_map(ns):
                    self.pending = False
                    return
                self.bind_path(self.pose)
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
        route, transform = self.route, (self.origin, self.yaw)
        if self.perimeter:
            route, transform = self.corrected_path(self.route, now + 40000, ns), (0j, 0.)
        data = chunk(route, self.seq, epoch, now + 40000, self.start_us, *transform)
        self.chunks.publish(octets(data))
        if not self.started and now >= self.start_us - 20000:
            self.mode.publish(UInt8MultiArray(data=[link.RUN_TRAJ]))
            self.started = True


def main():
    run(Planner)


if __name__ == "__main__":
    main()
