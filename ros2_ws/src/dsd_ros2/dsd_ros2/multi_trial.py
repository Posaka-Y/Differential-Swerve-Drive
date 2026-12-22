"""Closed, feedback-gated out-and-back series, in the trial's initial frame."""
import math

from tools.fullrate.multi_plan import Hold, PRESETS, SETTLE, RETRY
from .trajectory import DRIVE, Reference, angle_delta


class Leg:
    """Original 0.25 m/s² ramp and constant-speed plateau, in the start frame."""
    acceleration = .25

    def __init__(self, distance, speed, returning):
        self.distance, self.speed, self.returning = distance, speed, returning
        self.ramp = speed/self.acceleration
        self.duration = distance/speed+self.ramp
        if self.duration < 2*self.ramp:
            raise ValueError("multi trial needs a speed plateau")

    def sample(self, t):
        t = min(self.duration, max(0.,t))
        edge = min(t, self.duration-t)
        speed = min(self.speed, self.acceleration*edge)
        distance = (.5*speed*edge if edge < self.ramp else
                    self.speed*(edge-.5*self.ramp))
        if t > self.duration/2:
            distance = self.distance-distance
        accel = self.acceleration if 0 < edge < self.ramp else 0.
        if t > self.duration/2:
            accel = -accel
        if self.returning:
            distance, speed, accel = self.distance-distance, -speed, -accel
        return Reference(complex(distance),complex(speed),complex(accel),0j,0.,0.,0.)


class MultiTrial:
    name = "multi"
    tolerance, angle_tol = .03, .08
    limit, angle_limit = .15, math.radians(10)

    def __init__(self, preset):
        self.preset = preset
        self.legs = []
        self.events = []
        self.windows = []
        self.deadline = 60.0 + PRESETS[preset][0].rest + SETTLE + RETRY
        for condition in PRESETS[preset]:
            v = condition.rpm * math.tau * DRIVE["wheel_radius_m"] / 60
            for repeat in range(condition.count):
                for returning in (False, True):
                    path = Leg(condition.distance,v,returning)
                    self.legs.append((condition, repeat+1, returning, path))
                    self.deadline += path.duration + condition.rest + SETTLE + RETRY + .2
        self.index = 0
        self.depart = None
        self.stationary_since = None
        self.hold = Hold(0)
        self.done = False
        self.last_t = None

    def sample(self, t):
        # Never preview the next leg before its measured hold is complete.
        path = self.legs[self.index][3]
        return path.sample(0 if self.depart is None else t-self.depart)

    def observe(self, t, position, yaw, twist, wheels):
        if self.done or t > self.deadline or (self.last_t is not None and t <= self.last_t):
            raise RuntimeError("invalid multi-trial time or deadline")
        if len(wheels)!=3 or not all(map(math.isfinite, (t, position.real, position.imag, yaw, *twist, *wheels))):
            raise RuntimeError("invalid multi-trial feedback")
        self.last_t = t
        condition, repeat, returning, path = self.legs[self.index]
        error = abs(position-self.sample(t).position)
        turn = abs(angle_delta(yaw))
        if error > self.limit or turn > self.angle_limit:
            raise RuntimeError("tracking safety limit")
        phase = "back" if returning else "out"
        if self.depart is None:
            phase = "start"
        elif t >= self.depart + path.duration:
            phase = "home" if returning else "turn"
            if self.hold is None:
                self.hold = Hold(t)
        info = dict(condition=condition.name, condition_round=repeat, round_index=self.index//2+1,
                    leg=self.index, segment=phase, rpm=condition.rpm, preset=self.preset,
                    dwell=self.hold is not None, error_m=error, error_rad=turn,
                    quality_ok=error<=self.tolerance and turn<=self.angle_tol, safety_fault=False)
        if self.hold is not None and t >= 0:
            still = math.hypot(*twist[:2]) < .01 and abs(twist[2]) < .02 and max(map(abs,wheels)) < 3
            pose = (t,position.real,position.imag,yaw,*twist)
            self.hold.observe(t,pose,wheels,still,condition.rest,phase)
            if not still:
                self.stationary_since = None
            elif self.stationary_since is None:
                self.stationary_since = t
            elif t-self.stationary_since >= condition.rest:
                if phase == "turn" and abs(position.real-condition.distance) > .05:
                    raise RuntimeError("turn position exceeds 50 mm")
                if phase == "home" and (abs(position) > .030 or turn > math.radians(2)):
                    raise RuntimeError("home outside 30 mm / 2 degrees")
                self.windows.append(dict(leg=self.index, segment=phase,
                                         still_since=self.stationary_since, start=self.stationary_since+.5, end=t-.1,
                                         x=position.real, y=position.imag, yaw=yaw))
                self.events.extend(dict(e, leg=self.index) for e in self.hold.events)
                if phase == "home" and self.index+1 == len(self.legs):
                    self.done = True
                else:
                    if phase != "start":
                        self.index += 1
                    self.hold = self.stationary_since = None
                    self.depart = t + .12  # clear all outstanding 60 ms previews
        info["hold_windows"] = len(self.windows)
        info["hold_events"] = len(self.events) + (len(self.hold.events) if self.hold and not self.done else 0)
        return info
