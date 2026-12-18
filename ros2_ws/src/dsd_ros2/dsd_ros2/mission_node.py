"""Offline mission supervisor. Central owns arming, deadman and motion permission.

The autonomous operator sends /mission/event String JSON with action="start",
boot_id, epoch and stamp_ns (ROS time). "arrived" and "done" use the same
envelope. "stop" is unconditional. A start can supply absolute waypoints
([{x,y,yaw}, ...], frame_id=odom/map) instead of the configured test route.
Pair with control_source=mission so this node is the only RUN_TRAJ issuer.
"""

import json
import math

from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import String, UInt8MultiArray, UInt64MultiArray
from tools.constants.robot_constants import SAFETY_LIMITS
from tools.link import dsd_link as link

from . import contract_msgs as cm
from . import qos, run
from .planner_node import waypoint_spec

TIMEOUT_NS = SAFETY_LIMITS["teleop_timeout_ms"] * 10**6
OFF, ARMING, ARMED, RUNNING, STOPPING, FAULT = range(6)


class MissionStateMachine:
    """Single-threaded logic. Return a mode edge once, never queue or retry it."""

    def __init__(self, team_color="red", route="collect"):
        if team_color not in ("red", "blue") or route not in (
            "collect",
            "figure8",
            "straight",
            "axis_cycle",
        ):
            raise ValueError((team_color, route))
        self.color = cm.COLOR_RED if team_color == "red" else cm.COLOR_BLUE
        self.route = route
        self.boot_id = self.epoch = self.op_state = None
        self.central_ns = self.start_ns = self.barrier_ns = -1
        self._clear("IDLE", "startup")

    def _clear(self, state, reason):
        self.state, self.reason = state, reason
        self.active_route = self.target_track_id = None

    def snapshot(self):
        return {
            "state": self.state,
            "active_route": self.active_route,
            "target_track_id": self.target_track_id,
            "reason": self.reason,
            "epoch": self.epoch,
            "boot_id": self.boot_id,
        }

    def central(self, boot_id, epoch, op_state, stamp_ns):
        changed = (boot_id, epoch) != (self.boot_id, self.epoch)
        if changed:
            self.boot_id, self.epoch = boot_id, epoch
            self.barrier_ns = stamp_ns
            self._clear("IDLE", "new_session")
        elif stamp_ns <= self.central_ns:
            if op_state not in (STOPPING, FAULT):
                return
            stamp_ns = self.central_ns  # STOP and FAULT override even on a repeated timestamp.
        elif op_state == ARMED and self.op_state != ARMED:
            # Discard pre-arm triggers, including queued events after a stop.
            self.barrier_ns = max(self.barrier_ns, stamp_ns)
        timeout = self.tick(stamp_ns) if self.active_route else None
        self.central_ns, self.op_state = stamp_ns, op_state
        if op_state == FAULT:
            self._clear("FAULT", "central_fault")
        elif op_state == STOPPING:
            self._clear("STOPPING", "central_stop")
        elif op_state == OFF:
            self._clear("IDLE", "central_idle")
        elif timeout is not None:
            return timeout
        elif op_state == RUNNING and self.state == "READY":
            self.state, self.reason = "RUN_ROUTE", "central_running"
        elif self.active_route and op_state != RUNNING and not (self.state == "READY" and op_state == ARMED):
            return self.stop("permission_lost")

    def stop(self, reason="stop"):
        if self.state not in ("FAULT", "STOPPING"):
            self._clear("STOPPING", reason)
        return link.STOP

    def tick(self, now_ns):
        if self.active_route and not 0 <= now_ns - self.central_ns < TIMEOUT_NS:
            return self.stop("central_timeout")
        if self.state == "READY" and now_ns - self.start_ns >= TIMEOUT_NS:
            return self.stop("run_timeout")

    def event(self, action, *, now_ns, boot_id=None, epoch=None, stamp_ns=None):
        if action == "stop":
            return self.stop()
        if (
            not self.boot_id
            or type(boot_id) is not int
            or type(epoch) is not int
            or (boot_id, epoch) != (self.boot_id, self.epoch)
            or type(stamp_ns) is not int
            or stamp_ns <= self.barrier_ns
            or not 0 <= now_ns - stamp_ns < TIMEOUT_NS
            or not 0 <= now_ns - self.central_ns < TIMEOUT_NS
        ):
            return
        self.barrier_ns = stamp_ns
        if action == "start" and self.state == "IDLE" and self.op_state == ARMED:
            self.active_route, self.start_ns = self.route, stamp_ns
            self.state, self.reason = "READY", "start_requested"
            return link.RUN_TRAJ
        if action == "arrived" and self.state == "APPROACH_BALL":
            self.state, self.reason = "PICKUP", "at_ball"
        elif action == "done" and self.state in ("RUN_ROUTE", "PICKUP"):
            return self.stop("complete")

    def targets(self, tracks, robot_x, robot_y):
        if self.state != "RUN_ROUTE" or self.active_route != "collect":
            return
        candidates = (
            (not t.stationary, math.hypot(t.x - robot_x, t.y - robot_y), t.track_id)
            for t in tracks
            if t.kind == cm.KIND_BALL and t.color == self.color and math.isfinite(t.x) and math.isfinite(t.y)
        )
        best = min(candidates, default=None)
        if best is not None:
            self.target_track_id = best[2]
            self.state, self.reason = "APPROACH_BALL", "ball_selected"


class MissionNode(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_mission", **kwargs)
        self.fsm = MissionStateMachine(
            self.declare_parameter("team_color", "red").value,
            self.declare_parameter("route", "collect").value,
        )
        self.pose = self.custom_goal = None
        self.last_goal_ns = -1
        self.speed = self.declare_parameter("max_v_mps", 2.0).value
        self.spin = self.declare_parameter("max_omega_rad_s", 2.0).value
        if not all(math.isfinite(x) and x > 0 for x in (self.speed, self.spin)):
            raise ValueError("expected positive mission speeds")
        self.goal_pub = self.create_publisher(String, "/mission/plan_goal", qos.QOS_EVENT)
        self.state_pub = self.create_publisher(String, "/mission/state", qos.QOS_EVENT)
        self.mode_pub = self.create_publisher(UInt8MultiArray, "/cmd/mode_req", qos.QOS_EVENT)
        self.create_subscription(UInt64MultiArray, "/central/state", self._central, qos.QOS_STATE)
        self.create_subscription(UInt8MultiArray, "/cmd/mode_req", self._mode, qos.QOS_EVENT)
        self.create_subscription(cm.planner_status_ros_type(), "/planner/status",
                                 self._planner_status, qos.QOS_EVENT)
        self.create_subscription(String, "/mission/event", self._event, qos.QOS_EVENT)
        self.create_subscription(Odometry, "/odom", self._odom, qos.QOS_STATE)
        self.create_subscription(
            cm.tracked_array_ros_type(),
            "/perception/targets",
            self._targets,
            qos.QOS_EVENT,
        )
        self.create_timer(0.05, self._tick)

    def _goal(self, stamp, **plan):
        # A detection and the RUN acknowledgment can share one ROS clock tick.
        self.last_goal_ns = max(stamp, self.last_goal_ns + 1)
        goal = {
            "boot_id": self.fsm.boot_id,
            "epoch": self.fsm.epoch,
            "stamp_ns": self.last_goal_ns,
            "frame_id": "odom",
            "max_v_mps": self.speed,
            "max_omega_rad_s": self.spin,
        }
        goal.update(plan)
        self.goal_pub.publish(String(data=json.dumps(goal, allow_nan=False)))

    def _publish(self, edge=None):
        if edge is not None:
            self.mode_pub.publish(UInt8MultiArray(data=[edge]))
        self.state_pub.publish(String(data=json.dumps(self.fsm.snapshot())))

    def _tick(self):
        self._publish(self.fsm.tick(self.get_clock().now().nanoseconds))

    def _central(self, msg):
        _, epoch, state, _, stamp, boot = msg.data
        previous = self.fsm.state
        if (boot, epoch) != (self.fsm.boot_id, self.fsm.epoch):
            self.last_goal_ns = -1
        armed = self.fsm.op_state == ARMED and self.last_goal_ns >= 0
        edge = self.fsm.central(boot, epoch, state, stamp)
        if not armed and self.fsm.op_state == ARMED and self.fsm.state == "IDLE":
            # Prefill Central's horizon with a stationary reference before RUN.
            self._goal(stamp, route="hold")
        if previous == "READY" and self.fsm.state == "RUN_ROUTE":
            route = self.fsm.active_route
            self._goal(
                stamp,
                **(self.custom_goal or {"route": "hold" if route == "collect" else route}),
            )
        if edge is not None:
            self._publish(edge)

    def _planner_status(self, msg):
        result = cm.decode_planner_status(msg)
        if (result.boot_id, result.epoch, result.goal_stamp_ns) != (
                self.fsm.boot_id, self.fsm.epoch, self.last_goal_ns):
            return
        if self.fsm.state in ("STOPPING", "FAULT"):
            return
        if result.state == "ABORTED":
            self._publish(self.fsm.stop("planner_" + result.reason))
        elif result.state == "SUCCEEDED" and self.fsm.active_route:
            now = self.get_clock().now().nanoseconds
            if not 0 <= now - result.stamp_ns < TIMEOUT_NS:
                self._publish(self.fsm.stop("result_timeout"))
                return
            action = "arrived" if self.fsm.state == "APPROACH_BALL" else "done"
            edge = self.fsm.event(action, now_ns=now, boot_id=result.boot_id,
                                  epoch=result.epoch, stamp_ns=result.stamp_ns)
            if action == "arrived" and self.fsm.state == "PICKUP":
                self._goal(now, route="hold")
            self._publish(edge)

    def _mode(self, msg):
        if list(msg.data) == [link.STOP]:
            self.fsm.stop("external_stop")  # Already sent to Central. Never echo.
            self._publish()

    def _event(self, msg):
        try:
            data = json.loads(msg.data)
        except (ValueError, RecursionError):
            return
        if not isinstance(data, dict):
            return
        action = data.get("action")
        custom = None
        if action == "start" and "waypoints" in data:
            try:
                points, speed, spin = waypoint_spec(data)
            except (ValueError, TypeError, KeyError, OverflowError):
                return
            custom = {
                "frame_id": data["frame_id"],
                "waypoints": [{"x": x, "y": y, "yaw": yaw} for x, y, yaw in points],
                "max_v_mps": min(self.speed, speed),
                "max_omega_rad_s": min(self.spin, spin),
            }
        previous = self.fsm.state
        edge = self.fsm.event(
            action,
            now_ns=self.get_clock().now().nanoseconds,
            boot_id=data.get("boot_id"),
            epoch=data.get("epoch"),
            stamp_ns=data.get("stamp_ns"),
        )
        if edge == link.RUN_TRAJ:
            self.custom_goal = custom
            if custom:
                self.fsm.active_route = "waypoints"
        elif previous == "APPROACH_BALL" and self.fsm.state == "PICKUP":
            self._goal(data["stamp_ns"], route="hold")
        self._publish(edge)

    def _odom(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        if msg.header.frame_id == "odom" and all(map(math.isfinite, (p.x, p.y, q.z, q.w))):
            self.pose = (
                Time.from_msg(msg.header.stamp).nanoseconds,
                p.x,
                p.y,
                2 * math.atan2(q.z, q.w),
            )

    def _targets(self, msg):
        if not self.pose or self.fsm.state != "RUN_ROUTE":
            return
        data = cm.decode_tracked_array(msg)
        stamp, x, y, yaw = self.pose
        now = self.get_clock().now().nanoseconds
        if (
            data.frame_id == "odom"
            and stamp >= self.fsm.start_ns
            and self.fsm.start_ns <= data.stamp_ns <= now
            and 0 <= now - stamp < TIMEOUT_NS
            and now - data.stamp_ns < TIMEOUT_NS
        ):
            tracks = [
                t
                for t in data.targets
                if self.fsm.start_ns <= t.last_seen_ns <= now and now - t.last_seen_ns < TIMEOUT_NS
            ]
            self.fsm.targets(tracks, x, y)
            if self.fsm.state == "APPROACH_BALL":
                ball = next(t for t in tracks if t.track_id == self.fsm.target_track_id)
                self._goal(now, waypoints=[{"x": ball.x, "y": ball.y, "yaw": yaw}])


def main():
    run(MissionNode)


if __name__ == "__main__":
    main()
