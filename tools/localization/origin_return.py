"""Face the destination, travel to it and settle at the requested yaw."""
from dataclasses import dataclass
import math

ORIGIN_RETURN_MAX_DISTANCE_M = 4.2


@dataclass(frozen=True)
class Demand:
    mode: str
    fraction: float = 0.
    steer_deg: float = 0.


class OriginReturn:
    """The powered adapter supplies fresh guarded observations and wheel standstill."""

    def __init__(self, start, goal, yaw, tick, cap_mps, *, survey_turn=False):
        self.start = start[:2]
        self.goal = goal
        self.finish_yaw = yaw
        self.cap_mps = cap_mps
        self.phase = "face_route"
        self.since = tick
        self.stable_since = None
        self.turn_center = start[:2]
        self.survey_turn = survey_turn
        self.travel_fraction = 0.
        self.travel_speed = 0.
        self.travel_tick = tick
        self.full_turn_target = None
        self.odom_turn_center = None
        self.travel_heading = math.atan2(goal[1] - start[1], goal[0] - start[0])

    @property
    def mode(self):
        return "parallel" if self.phase == "travel" else "spin"

    def resume_survey_turn(self, pose, odom_position, tick):
        """Resume the remaining positive rotation after an explicit stopped restart."""
        self.advance("face_origin", tick)
        self.turn_center = pose[:2]
        self.odom_turn_center = odom_position
        self.full_turn_target = pose[2] + (self.finish_yaw - pose[2]) % math.tau

    def update(self, tick, observation, wheels_stopped, *, route_clear, turn_clear, odom_position=None):
        if self.phase == "done":
            return Demand("spin")
        x, y, yaw = observation.pose
        vx, vy, omega = observation.twist
        speed = math.hypot(vx, vy)
        stopped = wheels_stopped and speed < .007 and abs(omega) < math.radians(2)
        speed_limit = .14 if self.survey_turn else .10
        fast_travel = self.phase == "travel" and self.cap_mps > .10
        if fast_travel:
            speed_limit = .16
        elif self.phase == "travel" and not self.survey_turn:
            speed_limit = max(speed_limit, 1.35 * self.cap_mps)
        if speed > speed_limit or abs(omega) > math.radians(30):
            raise RuntimeError("Return motion exceeded the low-speed envelope")
        if tick - self.since > (150 if self.phase == "travel" else 55):
            raise RuntimeError(f"Return timed out during {self.phase}")
        dx, dy = self.goal[0] - x, self.goal[1] - y
        distance = math.hypot(dx, dy)
        if self.phase == "travel":
            if not route_clear:
                raise RuntimeError("Return route blocked")
            c, s = math.cos(self.travel_heading), math.sin(self.travel_heading)
            progress_to_goal = c * dx + s * dy
            cross_track = -s * dx + c * dy
            if abs(cross_track) > .13 or progress_to_goal < -.05:
                raise RuntimeError("Return left the surveyed straight corridor")
            if distance <= .032:
                if self.settled(tick, stopped):
                    self.advance("face_origin", tick)
                    self.turn_center = (x, y)
                    if self.survey_turn:
                        self.odom_turn_center = odom_position
                        self.full_turn_target = yaw + math.tau + math.remainder(self.finish_yaw - yaw, math.tau)
                return Demand("parallel")
            self.stable_since = None
            bearing_error = math.remainder(math.atan2(dy, dx) - yaw, math.tau)
            if abs(bearing_error) > math.radians(35):
                raise RuntimeError("Return target outside the forward steering corridor")
            steer = max(-16., min(16., math.degrees(bearing_error)))
            if abs(steer) < 1.5:
                steer = 0.
            fraction = min(1., .85 * distance / self.cap_mps)
            if fast_travel:
                dt = tick - self.travel_tick
                self.travel_tick = tick
                self.travel_speed += (speed - self.travel_speed) * (1 - math.exp(-dt / .15))
                # Leave room for F405 speed fluctuations below the independent stop threshold.
                cruise_fraction = max(0., 1. - 22. * max(0., self.travel_speed - self.cap_mps))
                fraction = min(fraction, cruise_fraction, self.travel_fraction + .33 * dt)
                self.travel_fraction = fraction
            return Demand("parallel", fraction, steer)

        if not turn_clear:
            raise RuntimeError("Rotation clearance lost")
        map_shift = math.dist((x, y), self.turn_center)
        if self.survey_turn and self.full_turn_target is not None and self.odom_turn_center is not None:
            if odom_position is None or math.dist(odom_position, self.odom_turn_center) > .07:
                raise RuntimeError("Survey rotation drift exceeded the F405 bound")
            if map_shift > .13:
                raise RuntimeError("Survey localization shifted beyond the rotation envelope")
        elif map_shift > .07:
            raise RuntimeError("Return rotation position bound lost")
        target = self.travel_heading if self.phase == "face_route" else self.finish_yaw
        error = (self.full_turn_target - yaw if self.full_turn_target is not None
                 else math.remainder(target - yaw, math.tau))
        predicted = error - .22 * omega
        if abs(error) <= math.radians(2.5) or (
                error * predicted <= 0 and abs(error) < math.radians(8)):
            if self.settled(tick, stopped):
                if self.phase == "face_origin" and distance > (.13 if self.survey_turn else .075):
                    raise RuntimeError("Alignment moved away from the target")
                self.advance("travel" if self.phase == "face_route" else "done", tick)
            return Demand("spin")
        self.stable_since = None
        fraction = min(1., max(.27, abs(math.degrees(error)) / 18.))
        return Demand("spin", math.copysign(fraction, error))

    def settled(self, tick, stopped):
        if not stopped:
            self.stable_since = None
            return False
        if self.stable_since is None:
            self.stable_since = tick
        return tick - self.stable_since >= (1.0 if self.survey_turn else .55)

    def advance(self, phase, tick):
        self.phase = phase
        self.travel_tick = tick
        self.since = tick
        self.stable_since = None
