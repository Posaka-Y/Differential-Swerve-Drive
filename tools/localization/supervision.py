"""ROS-independent mission endpoint check shared by field and simulation."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class ArrivalLimits:
    # Provisional until verified against field odometry.
    arrival_m: float = .05
    arrival_rad: float = .05
    stationary_mps: float = .03
    stationary_rad_s: float = .05
    stationary_s: float = .25

    def __post_init__(self):
        if not all(math.isfinite(x) and x > 0 for x in vars(self).values()):
            raise ValueError("Expected positive finite arrival thresholds")


class Arrival:
    def __init__(self, limits):
        self.limits = limits
        self.since = self.last = None

    def update(self, ns, pose, twist, endpoint):
        p, yaw = pose
        target, heading = endpoint
        speed, spin = twist
        lim = self.limits
        if self.last is not None and not 0 < ns - self.last <= 50_000_000:
            self.since = None
        self.last = ns
        if not (abs(p - target) <= lim.arrival_m
                and abs(math.remainder(yaw - heading, math.tau)) <= lim.arrival_rad
                and abs(speed) <= lim.stationary_mps and abs(spin) <= lim.stationary_rad_s):
            self.since = None
            return False
        if self.since is None:
            self.since = ns
        return ns - self.since >= lim.stationary_s * 1e9
