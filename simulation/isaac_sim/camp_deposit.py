"""One opening-strategy action: deposit one carried supply in the team's camp."""
from dataclasses import dataclass, field
from enum import Enum, auto
from math import isfinite


class Phase(Enum):
    IDLE = auto()
    LIFT = auto()
    ABOVE_CAMP = auto()
    LOWER = auto()
    RELEASE = auto()
    VERIFY = auto()
    RAISE = auto()
    RETRACT = auto()
    DONE = auto()
    FAULT = auto()


@dataclass(frozen=True)
class Observation:
    time: float
    permitted: bool
    base_stopped: bool
    held: str | None
    at_target: bool = False
    arm_stopped: bool = False
    over_opening: bool = False
    contained_ball: str | None = None
    ball_stopped: bool = False


@dataclass
class CampDeposit:
    team: str
    stored: set[str] = field(default_factory=set)
    phase: Phase = Phase.IDLE
    ball: str = ""
    reason: str = ""
    events: list = field(default_factory=list)
    last_time: float = 0.
    stable: float | None = None
    entered: float = 0.

    def move(self, phase, now):
        self.phase, self.entered, self.stable = phase, now, None
        self.events.append((now, self.ball, phase.name))

    def fault(self, why, now):
        self.reason = why
        self.move(Phase.FAULT, now)

    def begin(self, ball, obs):
        if self.phase not in (Phase.IDLE, Phase.DONE):
            return False
        if (self.team not in ("Red", "Blue") or
                ball not in {f"{self.team}{n:02}" for n in range(1, 16)} or ball in self.stored or
                len(self.stored) >= 4 or
                not isfinite(obs.time) or obs.time < self.last_time or
                not obs.permitted or not obs.base_stopped or obs.held != ball):
            return False
        self.ball, self.last_time = ball, obs.time
        self.move(Phase.LIFT, obs.time)
        return True

    def recover(self, obs, observed_stored):
        """Explicit reset after inspecting the camp; motion requires another begin."""
        if (self.phase != Phase.FAULT or not obs.permitted or not obs.base_stopped
                or not obs.arm_stopped or not isfinite(obs.time) or obs.time <= self.last_time):
            return False
        confirmed = set(observed_stored)
        # A release can have succeeded even if confirmation was interrupted.
        if not confirmed <= (self.stored | {self.ball}) or obs.held in confirmed:
            return False
        self.stored = confirmed
        self.reason = ""
        self.last_time = obs.time
        self.move(Phase.IDLE, obs.time)
        return True

    def waypoints(self, camp, carry_tip, carry_lift, release_height):
        """Held ball centre XYZ waypoints in metres in the docked chassis frame.
        Dock with chassis +X facing the camp. The height is measured from the
        camp base to the ball centre. Generate once per accepted ball handoff.
        """
        if self.phase != Phase.LIFT:
            raise ValueError("Waypoints require a newly accepted supply")
        slot = len(self.stored)
        dx, dy = (.055, .085)[slot//2], (-.037, .037)[slot%2]
        x, y = camp[0]-dx, camp[1]+dy
        raised = carry_tip[2]+carry_lift
        release = camp[2]+release_height
        if (not all(map(isfinite, (*camp, *carry_tip, raised, release))) or
                carry_lift <= 0 or raised <= release):
            raise ValueError("Invalid TCP offset or deposit height")
        return {Phase.LIFT: (*carry_tip[:2], raised), Phase.ABOVE_CAMP: (x, y, raised),
                Phase.LOWER: (x, y, release), Phase.RAISE: (x, y, raised),
                Phase.RETRACT: tuple(carry_tip)}

    def tick(self, obs):
        """Return True exactly once, to release the stationary supply under gravity."""
        if self.phase in (Phase.IDLE, Phase.DONE, Phase.FAULT):
            return False
        t = obs.time
        if (not isfinite(t) or t <= self.last_time or t-self.last_time > .10 or
                not obs.permitted or not obs.base_stopped):
            self.fault("observation or motion permission lost", self.last_time)
            return False
        self.last_time = t
        if t-self.entered > (4. if self.phase == Phase.VERIFY else 12.):
            self.fault("phase timeout", t)
            return False
        if self.phase in (Phase.LIFT, Phase.ABOVE_CAMP, Phase.LOWER, Phase.RELEASE):
            if obs.held != self.ball:
                self.fault("held supply lost", t)
                return False
        if self.phase == Phase.RELEASE:
            if not (obs.at_target and obs.arm_stopped and obs.over_opening):
                self.fault("release pose lost", t)
                return False
            if t-self.entered >= .10:
                self.move(Phase.VERIFY, t)
                return True
        elif self.phase == Phase.VERIFY:
            if obs.held is None and obs.contained_ball == self.ball and obs.ball_stopped:
                if self.stable is None:
                    self.stable = t
                if t-self.stable >= .25:
                    self.stored.add(self.ball)
                    self.move(Phase.RAISE, t)
            else:
                self.stable = None
        elif obs.held is not None and self.phase in (Phase.RAISE, Phase.RETRACT):
            self.fault("unexpected attachment during withdrawal", t)
        elif obs.at_target and obs.arm_stopped:
            self.move({Phase.LIFT: Phase.ABOVE_CAMP, Phase.ABOVE_CAMP: Phase.LOWER,
                       Phase.LOWER: Phase.RELEASE, Phase.RAISE: Phase.RETRACT,
                       Phase.RETRACT: Phase.DONE}[self.phase], t)
        return False
