"""Low-speed, single-goal position feedback in SI units."""

from dataclasses import dataclass
import math


STOP = (0.0, 0.0, 0.0)
MAX_DISTANCE_M = 0.60
MAX_SPEED_MPS = 0.065
POSITION_TOLERANCE_M = 0.035
BRAKE_ENTRY_M = 0.025
HEADING_TOLERANCE_RAD = math.radians(3)
MAX_ODOM_AGE_S = 0.10
MAX_MATCH_AGE_S = 0.35


@dataclass(frozen=True)
class Observation:
    pose: tuple[float, float, float]  # map x, y, yaw
    twist: tuple[float, float, float]  # body vx, vy, yaw rate
    odom_at: float
    match_at: float

    def fresh(self, now):
        return (all(map(math.isfinite, (*self.pose, *self.twist, now)))
                and 0 <= now - self.odom_at <= MAX_ODOM_AGE_S
                and 0 <= now - self.match_at <= MAX_MATCH_AGE_S)


class PointGoal:
    """One explicitly started operation. The runner owns motor permission."""

    def __init__(self, goal_xy, observation, now, route_clear):
        x, y, self.yaw = observation.pose
        self.goal = tuple(goal_xy)
        self.route_clear = route_clear
        if not observation.fresh(now) or not all(map(math.isfinite, self.goal)):
            raise ValueError("Goal requires a finite, fresh map pose and target")
        if math.dist((x, y), self.goal) > MAX_DISTANCE_M:
            raise ValueError("Target exceeds the short-distance limit")
        if not route_clear((x, y), self.goal):
            raise ValueError("Route passes outside known clear space")
        self.started = self.last_tick = now
        self.last_odom_at = observation.odom_at
        self.last_match_at = observation.match_at
        self.settled_since = None
        self.braking = False
        self.state = "running"

    def stop(self, reason):
        if self.state == "running":
            self.state = reason
        return STOP

    def update(self, now, observation, *, cancelled=False):
        if cancelled:
            return self.stop("cancelled")
        if self.state != "running":
            return STOP
        if (observation is None or not observation.fresh(now) or now < self.last_tick
                or observation.odom_at < self.last_odom_at
                or observation.match_at < self.last_match_at):
            return self.stop("position_lost")
        if now - self.started >= 18.0:
            return self.stop("timeout")
        self.last_tick = now
        x, y, yaw = observation.pose
        dx, dy = self.goal[0] - x, self.goal[1] - y
        distance = math.hypot(dx, dy)
        if distance > MAX_DISTANCE_M or not self.route_clear((x, y), self.goal):
            return self.stop("route_blocked")

        heading = math.remainder(self.yaw - yaw, math.tau)
        if abs(heading) > math.radians(12):
            return self.stop("heading_changed")
        vx, vy, omega = observation.twist
        in_position = distance <= POSITION_TOLERANCE_M
        self.braking = distance <= BRAKE_ENTRY_M or (self.braking and in_position)
        if observation.odom_at - self.last_odom_at > MAX_ODOM_AGE_S:
            self.settled_since = None
        if (self.braking and abs(heading) <= HEADING_TOLERANCE_RAD
                and math.hypot(vx, vy) < 0.02 and abs(omega) < math.radians(4)):
            if self.settled_since is None:
                self.settled_since = observation.odom_at
            if observation.odom_at - self.settled_since >= 0.30:
                return self.stop("arrived")
        else:
            self.settled_since = None
        self.last_odom_at = observation.odom_at
        self.last_match_at = observation.match_at

        angular = max(-0.15, min(0.15, heading))
        if self.braking:
            return (0.0, 0.0, angular if abs(heading) > HEADING_TOLERANCE_RAD else 0.0)
        gain = min(0.90, MAX_SPEED_MPS / distance)
        c, s = math.cos(yaw), math.sin(yaw)
        return (gain * (c * dx + s * dy), gain * (c * dy - s * dx), angular)
