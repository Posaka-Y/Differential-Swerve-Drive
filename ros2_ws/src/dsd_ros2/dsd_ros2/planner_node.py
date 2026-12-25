"""50 Hz feed-forward or MPC planner. All tracking and allocation belong to Central."""

import bisect
import cmath
import json
import math

from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from rclpy.time import Time
from std_msgs.msg import ByteMultiArray, String, UInt8MultiArray, UInt64MultiArray

from tools.constants.drive_installation import AZIMUTH_DEG
from tools.link import dsd_link as link

from . import contract_msgs as cm
from . import octets, qos, run
from .session_node import STATE_JITTER_US, SessionNode
from .mpc_planner import CircleObstacle, MpcConfig, MpcPlannerAdapter, MpcState
from .trajectory import (
    chunk,
    corrected_transform,
    DURATION,
    FieldBrakeFour,
    GentleFour,
    FieldLaps,
    parse_trench_caps,
    ReturnHome,
    ReturnScan,
    TrenchCycle,
    TRENCH_ROUTES,
    TIMEOUT_NS,
    WaypointTrajectory,
    angle_delta,
    finite,
    sample as sample,
)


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


class Planner(SessionNode):
    def __init__(self, **kwargs):
        super().__init__("dsd_planner", **kwargs)
        self.control_source = self.declare_parameter("control_source", "standalone").value
        if self.control_source not in ("standalone", "mission"):
            raise ValueError(self.control_source)
        self.planner_mode = self.declare_parameter("planner_mode", "feedforward").value
        if self.planner_mode not in ("feedforward", "mpc"):
            raise ValueError(self.planner_mode)
        self.mpc = self.mpc_stats = self.steer = None
        self.obstacles = ()
        self.body_velocity, self.spin = 0j, 0.0
        if self.planner_mode == "mpc":
            from sensor_msgs.msg import JointState
            self.mpc = MpcPlannerAdapter(MpcConfig(
                horizon=self.declare_parameter("mpc_horizon", 20).value,
                eta=self.declare_parameter("mpc_l1_margin", 0.95).value,
                a_max=self.declare_parameter("mpc_max_accel_mps2", 9.0).value,
                j_max=self.declare_parameter("mpc_max_jerk_mps3", 180.0).value,
            ))
            self.create_subscription(JointState, "/joint_states", self.joints, qos.QOS_STATE)
            self.create_subscription(String, "/mpc/obstacles", self.circles, qos.QOS_EVENT)
        self.route = self.declare_parameter("route", "").value
        if self.route and self.route not in DURATION:
            raise ValueError(self.route)
        self.route_plan = self.route
        self.route_duration = DURATION.get(self.route)
        self.soft_map_correction = self.declare_parameter("soft_map_correction", True).value
        self.use_map_localization = self.declare_parameter("use_map_localization", False).value
        self.returning = self.route == "return_home"
        self.field_margin = self.declare_parameter("field_margin", False).value
        # Anchor once after the probe. Keep the existing soft updates in motion.
        four_trenches = self.route in ("trench_four_smooth", "trench_four_fast")
        self.measured_departure = self.field_margin and four_trenches
        self.result_pub = self.create_publisher(String, "/trial/status", qos.QOS_EVENT) if (
            self.returning or four_trenches) else None
        self.ground = self.declare_parameter("ground_trial", False).value
        caps = self.declare_parameter("trench_caps", "1.00").value
        self.lap = 0
        self.home_still_us = None
        if self.returning:
            self.team = self.declare_parameter("team", "blue").value
            # Require FULL before turning and again after settling.
            self.scan_still_ns = None
            self.use_map_localization = False
        if self.route in TRENCH_ROUTES:
            self.start_yaw_deg = finite(self.declare_parameter("start_yaw_deg", 0.0).value)
            x = self.declare_parameter("start_x_m", math.nan).value
            y = self.declare_parameter("start_y_m", math.nan).value
            speeds = TRENCH_ROUTES[self.route].allowed_speeds
            self.trench_speed = self.declare_parameter("trench_speed", speeds[0]).value
            if self.trench_speed not in speeds:
                raise ValueError(f"invalid trench_speed for {self.route}")
            self.team = self.declare_parameter("team", "blue").value
        corridor = self.declare_parameter("trench_corridor", "standard").value
        self.gentle = corridor == "gentle"
        self.caps = parse_trench_caps(caps, corridor=corridor, enabled=self.measured_departure and self.ground
                                      and self.control_source == "standalone"
                                      and self.trench_speed == 2.0 and self.team == "blue")
        if self.route in TRENCH_ROUTES:
            self.trench_plan = TRENCH_ROUTES[self.route]
            if self.measured_departure and self.trench_speed == 2.0:
                self.trench_plan = GentleFour if self.gentle else FieldBrakeFour
                self.get_logger().info(f"FieldBrakeFour: 2.0 m/s, corridor={corridor}, trench_caps={caps}")
            self.route_plan = self.build_trench()
            home = self.route_plan.home
            self.known_start = complex(home.real if math.isnan(x) else finite(x),
                                       home.imag if math.isnan(y) else finite(y))
            self.route_duration = self.route_plan.duration
        self.chunks = self.create_publisher(ByteMultiArray, "/cmd/trajectory_chunk", qos.QOS_CMD_STREAM)
        if self.returning and (not self.ground or self.control_source != "standalone"):
            raise ValueError("return_home requires a ground field session")
        self.tracking_frame = self.bridge_since_ns = None
        timeout = finite(self.declare_parameter("loc_bridge_timeout_s", 2.0).value)
        if timeout < 0:
            raise ValueError("negative localization bridge timeout")
        self.bridge_timeout_ns = round(timeout * 1e9)
        if self.control_source == "mission" or self.ground:
            self.plan = self.goal = self.map_transform = None
            self.samples = {}
            self.health_ns = -1
            self.localized = False
            self.create_subscription(cm.localization_status_ros_type(), "/localization/status",
                                     self.health, qos.QOS_EVENT)
            self.state = None
            self.state_ns = self.goal_ns = -1
            self.create_subscription(
                PoseWithCovarianceStamped,
                "/localization/pose",
                self.localization,
                qos.QOS_EVENT,
            )
        if self.control_source == "mission":
            self.create_subscription(String, "/mission/plan_goal", self.plan_goal, qos.QOS_EVENT)
            self.create_subscription(UInt8MultiArray, "/cmd/mode_req", self.mode_request, qos.QOS_EVENT)
        self.pose = self.session = self.start_us = None
        self.seq = self.last_us = 0
        if self.ground:
            self.configure_session(True)
            self.active = False
            self.motion_state = self.create_publisher(UInt64MultiArray, "/session/motion_state", qos.QOS_STATE)
        else:
            if self.control_source != "mission":
                self.mode = self.create_publisher(UInt8MultiArray, "/cmd/mode_req", qos.QOS_EVENT)
            self.create_subscription(Odometry, "/odom", self.odom, qos.QOS_STATE)
            self.create_subscription(UInt64MultiArray, "/central/state", self.update, qos.QOS_STATE)

    def build_trench(self, map_start=None):
        if self.caps != (1.,):
            return FieldLaps(self.caps, map_start, gentle=self.gentle)
        return self.trench_plan(self.trench_speed, self.team, map_start=map_start,
                                field_margin=self.field_margin)

    def report(self, phase, reason=None, **details):
        if self.result_pub and phase in ("aborted", "complete", "lap_start"):
            self.result_pub.publish(String(data=json.dumps(dict(
                scenario=self.route, phase=phase, reason=reason, session=self.session,
                seq=self.seq, team=self.team, field_margin=self.field_margin, **details))))
        if reason:
            self.get_logger().warning(reason)

    def execute(self, msg):
        self.plan_state(msg)
        if not self.done:
            self.motion_state.publish(msg)

    def joints(self, msg):
        values = dict(zip(msg.name, msg.position))
        self.steer = tuple(values.get(f"steering_link_{i}") for i in (1, 2, 3))
        if None in self.steer:
            self.steer = None
        else:
            self.steer = tuple(a + math.radians(offset) for a, offset in zip(self.steer, AZIMUTH_DEG))

    def circles(self, msg):
        try:
            items = json.loads(msg.data)
            if not isinstance(items, list):
                raise TypeError
            self.obstacles = tuple(CircleObstacle(**item) for item in items)
        except (TypeError, ValueError, OverflowError, RecursionError):
            self.get_logger().warning("Invalid obstacle list, retaining previous obstacles")

    def make_chunk(self, *args):
        if self.mpc is None:
            return chunk(*args)
        p, yaw = self.pose
        m = MpcState(p.real, p.imag, yaw, self.body_velocity.real, self.body_velocity.imag, self.spin)
        data = self.mpc.chunk(*args, m, self.obstacles, self.steer)
        self.mpc_stats = self.mpc.stats
        return data

    def odom(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        ns = Time.from_msg(msg.header.stamp).nanoseconds
        pose = complex(p.x, p.y), 2 * math.atan2(q.z, q.w)
        if self.control_source == "mission" or self.ground:
            if msg.header.frame_id != "odom" or not all(map(math.isfinite, (p.x, p.y, q.z, q.w))):
                return
            self.pair_pose(ns, "odom", pose)
        if self.ground:
            v = msg.twist.twist
            self.twist = v.linear.x, v.linear.y, v.angular.z
        if self.mpc:
            v = msg.twist.twist
            self.body_velocity = complex(v.linear.x, v.linear.y) * cmath.exp(1j * pose[1])
            self.spin = v.angular.z
        self.pose_ns, self.pose = ns, pose

    def health(self, msg):
        status = cm.decode_localization_status(msg)
        if status.stamp_ns >= self.health_ns:
            self.health_ns = status.stamp_ns
            self.localized = (status.frame_id == "map" and status.mode == cm.MODE_FULL
                              and status.constrained_x and status.constrained_y and status.constrained_yaw)
            if self.use_map_localization and self.tracking_frame is not None:
                if self.bridge_since_ns is not None and status.stamp_ns-self.bridge_since_ns > self.bridge_timeout_ns:
                    return self.finish("localization bridge timeout")
                if not self.localized:
                    if status.frame_id != "map" or status.mode not in (cm.MODE_PARTIAL_WALL, cm.MODE_ODOM_ONLY):
                        return self.finish("localization lost")
                    if self.bridge_since_ns is None:
                        self.bridge_since_ns = status.stamp_ns
            if self.localized:
                self.pair_pose(status.stamp_ns, "healthy", True)
            else:
                self.map_transform = None
                self.samples.clear()
                if self.plan is not None and self.goal[0] == "map":
                    self.cancel()

    def localization(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        if msg.header.frame_id == "map" and all(map(math.isfinite, (p.x, p.y, q.z, q.w))):
            ns = Time.from_msg(msg.header.stamp).nanoseconds
            self.pair_pose(ns, "map", (complex(p.x, p.y), 2 * math.atan2(q.z, q.w)))

    def pair_pose(self, ns, frame, pose):
        # Localization echoes the odometry stamp. Pose, odometry and status may arrive in any order.
        pair = self.samples.setdefault(ns, {})
        pair[frame] = pose
        if len(self.samples) > 20:
            del self.samples[next(iter(self.samples))]
        if len(pair) == 3 and (self.map_transform is None or ns > self.map_ns):
            p, yaw = pair["odom"]
            q, heading = pair["map"]
            angle = angle_delta(yaw - heading)
            self.map_transform = p - cmath.exp(1j * angle) * q, angle
            self.map_ns = ns
            if self.localized and ns == self.health_ns:
                self.bridge_since_ns = None

    def cancel(self):
        if self.mpc:
            self.mpc.reset()
        self.goal = self.plan = None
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
                if spec == "return_home" or goal["frame_id"] != "odom" or (spec != "hold" and spec not in DURATION):
                    raise ValueError("unknown relative route")
            if self.mpc:
                self.mpc.reset()
            self.goal_ns = stamp
            self.goal = goal["frame_id"], spec
            self.plan = None
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
            self.cancel()

    def mission_update(self, now, ns, boot, epoch, state):
        if self.session != (boot, epoch):
            if self.session is not None:
                self.samples.clear()
                self.localized = False
                self.health_ns = -1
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
        if frame == "map" and (not self.localized or abs(ns - self.health_ns) >= TIMEOUT_NS
                               or self.map_transform is None or abs(ns - self.map_ns) >= TIMEOUT_NS):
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
            self.start_us, self.next_us = now + 60000, now
        if now + STATE_JITTER_US < self.next_us:
            return
        self.next_us = now + 20000
        t0 = now + 40000
        if frame == "map":
            pivot = self.plan.sample((t0 - self.start_us) * 1e-6).position
            self.transform = corrected_transform(self.transform, self.map_transform, pivot)
        self.seq += 1
        data = self.make_chunk(self.plan, self.seq, epoch, t0, self.start_us, *self.transform)
        self.chunks.publish(octets(data))

    def fresh_full(self, ns):
        return (self.localized and self.map_transform is not None
                and abs(ns-self.health_ns) < TIMEOUT_NS and abs(ns-self.map_ns) < TIMEOUT_NS)

    def map_start(self, ns):
        if not self.fresh_full(ns):
            raise ValueError("fresh full localization required")
        offset, angle = self.map_transform
        p, yaw = self.pose
        return (p-offset)*cmath.exp(-1j*angle), angle_delta(yaw-angle)

    def scan_start(self, ns):
        from .field_map_node import rectangles

        start, heading = self.map_start(ns)
        ReturnHome(self.team, map_start=(start, heading), field_margin=self.field_margin)  # Existing departure checks.
        _, walls = rectangles()
        for left, bottom, right, top in walls:
            distance = math.hypot(max(left-start.real, start.real-right, 0.),
                                  max(bottom-start.imag, start.imag-top, 0.))
            if distance < .400 + TrenchCycle.safety_m:
                raise ValueError("insufficient clearance for return scan")
        return start, heading

    def scan_update(self, now, ns):
        from tools.localization.core import Localizer

        scan = self.route_plan
        elapsed = (now-self.start_us)*1e-6
        if elapsed < scan.turn_s:
            return
        if elapsed >= scan.turn_s + scan.timeout_s:
            return self.finish("no fresh full localization after return scan")
        vx, vy, omega = self.twist
        if not (math.hypot(vx, vy) <= .02 and abs(omega) <= .05):
            self.scan_still_ns = None
            return
        if self.scan_still_ns is None:
            self.scan_still_ns = ns
        # Status can echo a previous match until its scan-age window expires.
        if (not self.fresh_full(ns) or
                self.map_ns-self.scan_still_ns <= Localizer.MAX_SCAN_AGE_S*1e9):
            return
        try:
            start, heading = self.map_start(ns)
            # Preserve the continuous yaw branch through the 2*pi crossing.
            target = scan.heading + math.tau
            heading = target + angle_delta(heading-target)
            leg = ReturnHome(self.team, map_start=(start, heading), field_margin=self.field_margin)
        except ValueError as exc:
            return self.finish(str(exc))
        self.origin, angle = self.map_transform
        self.yaw += angle_delta(angle-self.yaw)
        self.tracking_frame = self.origin, self.yaw
        scan.depart(elapsed+.04, leg)
        self.route_duration = scan.duration

    def update(self, msg):
        # Refuse an invalid departure before even starting the polarity probe.
        # Rebuild from the latest pose after the probe, before issuing chunks.
        if (self.returning and not self.done and self.approved and self.probe is None
                and msg.data[2] == 2 and self.pose is not None):
            try:
                self.scan_start(msg.data[4])
            except ValueError as exc:
                return self.finish(str(exc))
        if self.ground:
            return super().update(msg)
        self.plan_state(msg)

    def check_lap_home(self, now, ns):
        point, angle = self.map_start(ns)
        if (abs(point-self.route_plan.home) > TrenchCycle.safety_m
                or abs(angle_delta(angle-self.route_plan.heading)) > TrenchCycle.safety_rad):
            raise ValueError("lap home safety limit")
        if self.home_still_us is None or now-self.home_still_us < 2_000_000:
            raise ValueError("lap home not stationary for 2 s")

    def plan_state(self, msg):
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
            if self.mpc:
                self.mpc.reset()
            self.pending = state in (0, 1)
            self.active = False
        if state not in (2, 3):
            self.active = False
            return
        if self.ground:
            self.pending = self.start_us is None
        if self.pending and state == 2 and self.pose and abs(ns - self.pose_ns) <= 20000000:
            if self.ground and (self.returning or self.route in TRENCH_ROUTES):
                p, yaw = self.pose
                if self.returning or self.use_map_localization or self.measured_departure:
                    try:
                        if self.returning:
                            self.route_plan = ReturnScan(*self.scan_start(ns))
                        else:
                            start, heading = self.map_start(ns)
                    except ValueError as exc:
                        return self.finish(str(exc))
                    offset, angle = self.map_transform
                else:
                    # Initialize map coordinates at ARMED, after the polarity probe.
                    start = self.known_start
                    heading = angle_delta(math.radians(self.start_yaw_deg))
                    angle = angle_delta(yaw-heading)
                    offset = p-cmath.exp(1j*angle)*start
                if not self.returning:
                    if self.measured_departure:
                        self.get_logger().info(
                            f"Measured departure {start}, yaw={math.degrees(heading):.3f} deg; "
                            f"fixed home {self.route_plan.home}")
                    # Center coordinates, with 302 mm minimum distance to the outer wall.
                    xmin, xmax = (5.85, 6.66) if self.team == "blue" else (.34, 1.15)
                    if not (xmin <= start.real <= xmax and 2.562 <= start.imag <= 4.362):
                        return self.finish("start pose outside safe home zone")
                    self.route_plan = self.build_trench((start, heading))
                self.route_duration = self.route_plan.duration
                self.origin, self.yaw = self.tracking_frame = (offset, angle)
            else:
                self.origin, self.yaw = self.pose
            self.start_us, self.next_us = now + 60000, now
            self.active, self.pending, self.started = True, False, False
        if self.active and isinstance(self.route_plan, FieldLaps) and 0 < self.lap < len(self.caps):
            # Observe every STATE_FAST, using the multi-trial rest thresholds.
            arrival = self.start_us + self.route_plan.starts_us[self.lap] - self.route_plan.home_rest_us
            if (now < arrival or not (math.hypot(*self.twist[:2]) < .01 and abs(self.twist[2]) < .02
                                      and max(map(abs, self.wheels)) < 3)):
                self.home_still_us = None
            elif self.home_still_us is None:
                self.home_still_us = now
        if not self.active or now + STATE_JITTER_US < self.next_us:
            return
        self.next_us = now + 20000
        # Never retry RUN after a rejected edge, or play a route late.
        if (state == 2 and now > self.start_us + 50000) or now >= self.start_us + (
            self.route_duration + 0.2
        ) * 1e6:
            self.active = False
            if self.ground:
                return self.finish("RUN timeout" if state == 2 else None)
            self.mode.publish(UInt8MultiArray(data=[link.STOP]))
            return
        if self.ground and (self.returning or self.route in TRENCH_ROUTES):
            if self.use_map_localization:
                if abs(ns-self.health_ns) >= TIMEOUT_NS:
                    return self.finish("localization stale")
                if self.bridge_since_ns is not None:
                    # Keep the last map anchor frozen. SessionNode checks /odom age every tick.
                    if ns-self.bridge_since_ns > self.bridge_timeout_ns:
                        return self.finish("localization bridge timeout")
                elif (self.localized and self.map_transform is not None
                        and abs(ns-self.map_ns) < TIMEOUT_NS):
                    self.tracking_frame = self.map_transform
                    pivot = self.route_plan.sample((now+40000-self.start_us)*1e-6).position
                    self.origin, self.yaw = corrected_transform((self.origin, self.yaw), self.tracking_frame, pivot)
                else:
                    return self.finish("localization lost")
            elif (self.soft_map_correction and self.fresh_full(ns)
                  and (not self.returning or self.route_plan.leg is not None)):
                pivot = self.route_plan.sample((now+40000-self.start_us)*1e-6).position
                # In soft mode guard tracking against the frame actually sent to Central.
                self.origin, self.yaw = self.tracking_frame = corrected_transform(
                    (self.origin, self.yaw), self.map_transform, pivot, soft=True)
            origin, heading = self.tracking_frame
            ref = self.route_plan.sample((now-self.start_us)*1e-6 + (self.pose_ns-ns)*1e-9)
            position, yaw = self.pose
            if (abs(position-origin-ref.position*cmath.exp(1j*heading)) > TrenchCycle.safety_m
                    or abs(angle_delta(yaw-heading-ref.yaw)) > TrenchCycle.safety_rad):
                return self.finish("tracking safety limit")
            # Check the turn against its fixed odom pivot before switching frames.
            if self.returning and self.route_plan.leg is None:
                self.scan_update(now, ns)
                if self.done:
                    return
        plan, start_us, index = self.route_plan, self.start_us, 0
        if isinstance(plan, FieldLaps):
            # Never expose an unapproved lap to chunk generation, including MPC.
            index = bisect.bisect_right(plan.starts_us, now-start_us+100_000)-1
            start_us += plan.starts_us[index]
            if index > self.lap:
                return self.finish("missed lap start")
            if index and index == self.lap:
                try:
                    self.check_lap_home(now, ns)
                except ValueError as exc:
                    return self.finish(str(exc))
            plan = plan.laps[index]
        self.seq += 1
        data = self.make_chunk(
            plan,
            self.seq,
            epoch,
            now + 40000,
            start_us,
            self.origin,
            self.yaw,
        )
        self.chunks.publish(octets(data))
        if (self.measured_departure and self.trench_speed == 2. and self.team == "blue"
                and now >= start_us and self.lap == index):
            self.lap += 1
            self.report("lap_start", lap=self.lap, cap=self.caps[index], start_us=start_us)
        if not self.started and now >= self.start_us - 20000:
            self.mode.publish(UInt8MultiArray(data=[link.RUN_TRAJ]))
            self.started = True


def main():
    run(Planner)


if __name__ == "__main__":
    main()
