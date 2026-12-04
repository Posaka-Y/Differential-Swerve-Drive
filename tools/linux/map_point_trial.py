"""Supervised point-goal adapter for the existing Central V2 manual session."""
from dataclasses import replace
import json
import math
import socket

from tools.localization.origin_return import ORIGIN_RETURN_MAX_DISTANCE_M, OriginReturn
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

    def observe(self, tick, pose, *, require_path=True, use_home=False):
        for _ in range(32):
            try:
                self.map_report = json.loads(self.socket.recv(2048))
            except BlockingIOError:
                break
        report = self.map_report
        if report is None or pose is None:
            return None
        if (tuple(report["goal"]) != self.goal_xy or tuple(report["generation"]) != pose.generation
                or (require_path and not report["clear"]) or not 0 <= tick - report["match_at"] < .25
                or not -.015 <= pose.received_s - report["odom_at"] < .25):
            return None
        matched_pose = report.get("home_pose") if use_home else report["pose"]
        if matched_pose is None:
            return None
        x, y, yaw = matched_pose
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


class MapOriginReturn(MapPointTrial):
    def __init__(self, port, goal, rpm, *, via=None, survey_meters=None, survey_resume=None,
                 turn_rpm=None, return_resume=False, home_approach=False, turn_only_deg=None,
                 short_roundtrip=False):
        super().__init__(port, goal, rpm)
        self.drive_mode = "parallel"
        self.mission = None
        self.survey_meters = survey_meters
        self.survey_resume = survey_resume
        self.return_resume = return_resume
        self.home_approach = home_approach
        self.turn_only_deg = turn_only_deg
        self.short_roundtrip = short_roundtrip
        self.wheel_rpm = rpm
        self.turn_rpm = rpm if turn_rpm is None else turn_rpm
        self.station = survey_resume or 1
        self.via = (float(survey_meters), 0.) if survey_meters is not None else None if via is None else tuple(via)
        self.outbound = self.via is not None

    def require_start(self, tick, pose):
        observed = self.observe(tick, pose, require_path=False)
        report = self.map_report
        if observed is None or not report["turn_clear"]:
            raise ValueError("Fresh map pose and rotation clearance required")
        if self.turn_only_deg is not None:
            return observed
        if report["map_clearance_m"] < .41:
            raise ValueError("Full return route required")
        distance = math.dist(observed.pose[:2], self.goal_xy)
        if self.survey_resume is not None:
            heading = abs(math.remainder(observed.pose[2], math.tau))
            if (math.dist(observed.pose[:2], (float(self.station), 0.)) > .15
                    or not math.radians(125) <= heading <= math.pi):
                raise ValueError("Resume requires the robot stopped at the named station mid-turn")
            if tuple(report.get("via", ())) != self.via or report["via_map_m"] < .41:
                raise ValueError("Remaining survey route is not clear on the map")
        elif self.short_roundtrip and self.return_resume:
            if math.dist(observed.pose[:2], (1., 0.)) > .15:
                raise ValueError("Short round-trip resume requires the 1 m station")
        elif self.short_roundtrip:
            # The initial turn can begin at any heading. Check live outbound clearance before travel.
            if distance > .10 or tuple(report.get("via", ())) != self.via or report["via_map_m"] < .41:
                raise ValueError("The 1 m round trip requires the home area and a clear route on the map")
        elif self.via is not None:
            yaw = math.remainder(observed.pose[2], math.tau)
            start_radius_m = .10 if self.survey_meters is not None else .075
            if distance > start_radius_m or abs(yaw) > math.radians(3.5):
                raise ValueError(f"Survey or round-trip start must be within {start_radius_m * 1000:g} mm "
                                 "and 3.5 degrees of the origin")
            if tuple(report.get("via", ())) != self.via or not report["via_clear"]:
                raise ValueError("The outbound leg is not clear")
        elif self.home_approach:
            x, y, _ = observed.pose
            if not .85 <= x <= 1.10 or abs(y) > .10:
                raise ValueError("Home approach must start from the 1 m survey station")
        elif self.return_resume:
            x, y, yaw = observed.pose
            route_heading = math.atan2(-y, -x)
            if (not .3 <= x <= 3.0 or abs(y) > .13 or not report["clear"]
                    or abs(math.remainder(yaw - route_heading, math.tau)) > math.radians(15)):
                raise ValueError("Return resume requires a clear corridor and heading toward the origin")
        elif not 3.0 <= distance <= ORIGIN_RETURN_MAX_DISTANCE_M:
            raise ValueError("Start outside the surveyed origin-return section")
        return observed

    def apply(self, tick, real, armed, aligned, pose, *, wheels_stopped):
        if real.deadman or not real.neutral:
            raise RuntimeError("Operator took over the origin return")
        use_home = self.home_approach and self.mission is not None and self.mission.phase != "face_route"
        observed = self.observe(tick, pose, require_path=False, use_home=use_home)
        report = self.map_report
        if observed is None:
            raise RuntimeError("Home approach lost the L-shaped landmark" if use_home
                               else "Origin return lost its fresh map pose")
        if not armed:
            return real
        neutral = replace(real, deadman=True, neutral=True, left_x=0., left_y=0.,
                          right_x=0., right_y=0., dpad_x=0, dpad_y=0, options=False)
        if not aligned:
            return neutral
        odom_xy = (pose.x_mm / 1000, pose.y_mm / 1000)
        if self.mission is None:
            self.require_start(tick, pose)
            if self.turn_only_deg is not None:
                target_yaw = observed.pose[2] + math.radians(self.turn_only_deg)
                self.mission = OriginReturn(observed.pose, observed.pose[:2], target_yaw, tick, self.cap_mps)
                self.mission.advance("face_origin", tick)
                self.event("stationary_turn_started", pose=observed.pose, turn_deg=self.turn_only_deg)
            elif self.survey_meters is not None:
                self.mission = OriginReturn(observed.pose, (float(self.station), 0.), 0., tick,
                                            self.cap_mps, survey_turn=True)
                if self.survey_resume is not None:
                    self.mission.resume_survey_turn(observed.pose, odom_xy, tick)
                    self.event("map_survey_resumed", station=self.station, pose=observed.pose, end=self.via)
                else:
                    self.event("map_survey_started", pose=observed.pose, end=self.via,
                               travel_rpm=self.wheel_rpm, turn_rpm=self.turn_rpm)
            elif self.home_approach:
                x, y, _ = observed.pose
                finish_yaw = math.atan2(-y, self.goal_xy[0] - x)
                self.mission = OriginReturn(observed.pose, self.goal_xy, finish_yaw, tick, self.cap_mps)
                self.event("home_approach_started", pose=observed.pose, goal=self.goal_xy)
            elif self.outbound:
                return_yaw = math.atan2(self.goal_xy[1] - self.via[1], self.goal_xy[0] - self.via[0])
                self.mission = OriginReturn(observed.pose, self.via, return_yaw, tick, self.cap_mps)
                self.event("map_roundtrip_started", pose=observed.pose, via=self.via, goal=self.goal_xy)
            else:
                self.mission = OriginReturn(observed.pose, self.goal_xy, 0., tick, self.cap_mps)
                self.event("origin_return_started", pose=observed.pose, goal=self.goal_xy,
                           travel_rpm=self.wheel_rpm, turn_rpm=self.turn_rpm)
        before = self.mission.phase
        route_clear = report["clear"]
        if self.outbound:
            route_clear = tuple(report.get("via", ())) == self.via and report["via_clear"]
        demand = self.mission.update(tick, observed, wheels_stopped, route_clear=route_clear,
                                     turn_clear=report["turn_clear"], odom_position=odom_xy)
        self.drive_mode = demand.mode
        if self.mission.phase != before:
            self.event("origin_return_phase", phase=self.mission.phase, pose=observed.pose,
                       leg="out" if self.outbound else "return",
                       station=self.station if self.survey_meters is not None else None)
        if self.mission.phase == "done":
            if self.turn_only_deg is not None:
                self.event("point_goal_end", reason="stationary_turn_complete", pose=observed.pose,
                           goal=self.mission.goal)
                return "done"
            if self.survey_meters is not None:
                self.event("map_survey_station", station=self.station, pose=observed.pose)
                if self.station == self.survey_meters:
                    self.event("point_goal_end", reason="survey_complete", pose=observed.pose, goal=self.via)
                    return "done"
                self.station += 1
                self.mission = OriginReturn(observed.pose, (float(self.station), 0.), 0., tick,
                                            self.cap_mps, survey_turn=True)
                return neutral
            if self.outbound:
                self.outbound = False
                self.mission = OriginReturn(observed.pose, self.goal_xy, 0., tick, self.cap_mps)
                self.event("map_roundtrip_turnaround", pose=observed.pose)
                return neutral
            reason = "roundtrip_arrived" if self.via is not None else "origin_arrived"
            if self.home_approach:
                reason = "home_approach_arrived"
            self.event("point_goal_end", reason=reason, pose=observed.pose, goal=self.goal_xy)
            return "done"
        if demand.fraction == 0:
            return neutral
        if demand.mode == "spin":
            # Positive world yaw uses negative Central V2 spin-wheel command.
            return replace(neutral, neutral=False, right_x=-demand.fraction)
        return replace(neutral, neutral=False, left_x=-demand.steer_deg / 90.,
                       right_y=-demand.fraction)
