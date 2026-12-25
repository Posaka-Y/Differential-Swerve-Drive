"""Relative closed trials. RPM denotes peak wheel RPM, distances are metres."""
import math
from pathlib import Path

from .trajectory import TRENCH_ROUTES, DRIVE, DURATION, Reference, TrenchCycle, WaypointTrajectory, angle_delta, finite, sample


def positive(value):
    value = finite(value)
    if value <= 0:
        raise ValueError("expected positive value")
    return value


def load_scenario(config):
    if not isinstance(config, dict):
        import yaml
        config = yaml.safe_load(Path(config).expanduser().read_text())
    return Scenario(**config)


class Scenario:
    def __init__(self, scenario, distance_m=0.3, speed_mps=None, rpm=None, repeats=1,
                 dwell_s=1., stops_m=None, angle_rad=math.pi / 2, omega_rad_s=0.4,
                 tolerance_m=0.03, safety_m=0.35, tolerance_rad=0.08, safety_rad=0.6, team="blue", speed_m_s=None):
        self.name = scenario
        self.tolerance, self.limit = positive(tolerance_m), positive(safety_m)
        self.angle_tol, self.angle_limit = positive(tolerance_rad), positive(safety_rad)
        if scenario in TRENCH_ROUTES:
            self.limit = min(self.limit, TrenchCycle.safety_m)
            self.angle_limit = min(self.angle_limit, TrenchCycle.safety_rad)
        if self.tolerance >= self.limit or self.angle_tol >= self.angle_limit:
            raise ValueError("quality tolerance must be below safety limit")
        if type(repeats) is not int or not 1 <= repeats <= 100:
            raise ValueError("invalid repeats")
        dwell = positive(dwell_s)
        self.legs = []
        self.duration = 0.
        if scenario in TRENCH_ROUTES:
            if rpm is not None or (speed_mps is not None and speed_m_s is not None):
                raise ValueError("specify one trench speed in m/s")
            speed = speed_m_s if speed_m_s is not None else speed_mps
            route = TRENCH_ROUTES[scenario]
            self.cycle = route(route.allowed_speeds[0] if speed is None else speed, team, dwell)
            self.duration = self.cycle.duration
            return
        if speed_m_s is not None:
            raise ValueError("speed_m_s requires a trench route")
        if scenario == "figure8":
            self.duration = DURATION["figure8"] + dwell
            return
        if scenario not in ("rotation", "hold", "rpm_sweep", "roundtrip"):
            raise ValueError(scenario)
        if rpm is not None and speed_mps is not None:
            raise ValueError("specify one speed unit")
        if scenario == "rpm_sweep":
            if not isinstance(rpm, list) or not rpm:
                raise ValueError("expected wheel RPM list")
            speeds = rpm
        else:
            speeds = [rpm]
        if scenario == "hold":
            if not isinstance(stops_m, list) or not stops_m:
                raise ValueError("expected stop positions")
            targets = [(finite(x), 0, 0) for x in stops_m]
        elif scenario == "rotation":
            angle = finite(angle_rad)
            if not 0 < abs(angle) <= math.pi:
                raise ValueError("turn must be within +/- pi")
            targets = [(0, 0, angle)]
        else:
            targets = [(positive(distance_m), 0, 0)]
        home = (0, 0, 0)
        start = home
        for rate in speeds:
            speed = (positive(rate) * math.tau * DRIVE["wheel_radius_m"] / 60
                     if rate is not None else positive(0.1 if speed_mps is None else speed_mps))
            for _ in range(repeats):
                for end in [*targets, home]:
                    leg = WaypointTrajectory([start, end], speed, positive(omega_rad_s))
                    self.legs.append((self.duration, leg, rate))
                    self.duration += leg.duration + dwell
                    start = end

    def reference(self, t):
        if self.name in TRENCH_ROUTES:
            return self.cycle.reference(t)
        if self.name == "figure8":
            p, v = sample("figure8", t)
            return Reference(p, v, 0j, 0j, 0., 0., 0.), 0, None, t >= DURATION["figure8"]
        for i in reversed(range(len(self.legs))):
            start, leg, rate = self.legs[i]
            if t >= start or i == 0:
                return leg.sample(t-start), i, rate, t-start >= leg.duration

    def sample(self, t):
        return self.reference(t)[0]

    def evaluate(self, t, position, yaw):
        ref, leg, rpm, dwell = self.reference(t)
        error = finite(abs(position - ref.position))
        turn = abs(angle_delta(finite(yaw) - ref.yaw))
        return dict(leg=leg, rpm=rpm, dwell=dwell, error_m=error, error_rad=turn,
                    quality_ok=error <= self.tolerance and turn <= self.angle_tol,
                    safety_fault=error > self.limit or turn > self.angle_limit)
