"""Supervised point-goal adapter for the existing Central V2 manual session."""
from dataclasses import replace
import json
import math
import socket

from tools.localization.point_goal import Observation, PointGoal


class MapPointTrial:
    def __init__(self, port, goal, rpm, event=lambda *args, **kwargs: None):
        self.goal_xy = tuple(goal)
        self.cap_mps = rpm * math.tau * .0325 / 60
        self.event = event
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind(("127.0.0.1", port))
        self.socket.setblocking(False)
        self.map_report = None
        self.controller = None
        self.start_odom_xy = None

    def close(self):
        self.socket.close()

    def observe(self, tick, pose):
        for _ in range(32):
            try:
                self.map_report = json.loads(self.socket.recv(2048))
            except BlockingIOError:
                break
        report = self.map_report
        if report is None or pose is None:
            return None
        if (tuple(report["goal"]) != self.goal_xy or tuple(report["generation"]) != pose.generation
                or not report["clear"] or not 0 <= tick - report["match_at"] < .18
                or not -.015 <= pose.received_s - report["odom_at"] < .18):
            return None
        x, y, yaw = report["pose"]
        odom_x, odom_y, odom_yaw = report["odom_pose"]
        dx, dy = pose.x_mm / 1000 - odom_x, pose.y_mm / 1000 - odom_y
        angle = yaw - odom_yaw
        c, s = math.cos(angle), math.sin(angle)
        current = (x + c * dx - s * dy, y + s * dx + c * dy,
                   angle + math.radians(pose.yaw_deg))
        twist = (pose.vx_mps, pose.vy_mps, math.radians(pose.yaw_rate_degps))
        observation = Observation(current, twist, pose.received_s, report["match_at"])
        return observation if observation.fresh(tick) else None

    def require_start(self, tick, pose):
        observed = self.observe(tick, pose)
        if observed is None:
            raise ValueError("Fresh map match and clear route required")
        x, y, yaw = observed.pose
        dx, dy = self.goal_xy[0] - x, self.goal_xy[1] - y
        if not .10 <= math.hypot(dx, dy) <= .27:
            raise ValueError("Initial distance must be between 0.10 and 0.27 m")
        if abs(math.remainder(math.atan2(dy, dx) - yaw, math.tau)) > math.radians(12):
            raise ValueError("First trial requires a forward target within 12 degrees")
        return observed

    def apply(self, tick, real, armed, aligned, pose):
        if real.deadman or not real.neutral:
            raise RuntimeError("Operator took over the point-goal trial")
        if not armed:
            if self.observe(tick, pose) is None:
                raise RuntimeError("Map or corridor became unavailable after Options")
            return real
        if self.start_odom_xy is None:
            self.start_odom_xy = (pose.x_mm, pose.y_mm)
        if (math.dist(self.start_odom_xy, (pose.x_mm, pose.y_mm)) > 300
                or math.hypot(pose.vx_mps, pose.vy_mps) > .10):
            raise RuntimeError("Point-goal odometry motion bound exceeded")
        obs = self.observe(tick, pose)
        if obs is None:
            raise RuntimeError("Point-goal map or LiDAR corridor lost")
        neutral = replace(real, deadman=True, neutral=True, left_x=0., left_y=0.,
                          right_x=0., right_y=0., dpad_x=0, dpad_y=0, options=False)
        if not aligned:
            return neutral
        if self.controller is None:
            observed = self.require_start(tick, pose)
            self.controller = PointGoal(self.goal_xy, observed, tick, lambda *_: True)
            self.event("point_goal_started", start=observed.pose, goal=self.goal_xy)
        vx, vy, _ = self.controller.update(tick, obs)
        if self.controller.state != "running":
            self.event("point_goal_end", reason=self.controller.state, pose=obs.pose, goal=self.goal_xy)
            if self.controller.state == "arrived":
                return "done"
            raise RuntimeError(f"Point-goal {self.controller.state}")
        speed = math.hypot(vx, vy)
        if speed == 0:
            return neutral
        angle = math.degrees(math.atan2(vy, vx))
        if abs(angle) > 25:
            raise RuntimeError("Point-goal direction left the forward corridor")
        # The manual runner holds heading on straight legs. Use its ordinary
        # parallel steering input for gentle lateral corrections.
        if abs(angle) < 1.5:
            angle = 0.
        return replace(neutral, neutral=False, left_x=-angle / 90., right_y=-min(1., speed / self.cap_mps))
