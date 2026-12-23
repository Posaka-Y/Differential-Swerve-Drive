"""Four-trench screening variants. Changes stay local to the simulation."""
import cmath
import math
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ros2_ws/src/dsd_ros2"))
from dsd_ros2.trajectory import FieldBrakeFour


def route(speed, offset=0., brake_scale=1., accel=None, brake=None, cap=None, supply=False):
    if accel is not None or brake is not None or cap is not None:
        if (speed != 2. or offset or brake_scale != 1. or accel is None or brake is None
                or cap is None or not 1. <= cap <= 1.5 or not .95 <= accel <= 1.30 or not .65 <= brake <= .95):
            raise ValueError("invalid ramp comparison")
    if speed not in (1.5, 2.) or offset not in (0., .08) or brake_scale not in (1., .85):
        raise ValueError("unsupported comparison")

    class Leg(FieldBrakeFour.leg_type):
        def __init__(self, points, speed, entering, exiting):
            if accel is not None:
                self.high_speed_trench_cap = cap
                self.high_speed_tan_max = accel
                self.high_speed_brake_max = brake
            if entering:
                self.high_speed_brake_max *= brake_scale
                self.a_brake_max *= brake_scale
                # Move the two turn vertices east. Preserve trench stops and home.
                points = [points[0], *(p + offset for p in points[1:-1]), points[-1]]
            super().__init__(points, speed, entering, exiting)

    class Plan(FieldBrakeFour):
        leg_type = Leg

    if not supply:
        return Plan(speed, "blue", field_margin=True)
    if offset or brake_scale != 1.:
        raise ValueError("supply cycles require the unshifted lane")

    class SupplyPlan(Plan):
        """Start at the existing inset pose. Stop at the supply point after each exit."""
        def __init__(self):
            super().__init__(speed, "blue", field_margin=True)
            self.station = complex(6.400, 3.462)
            self.legs, self.starts, self.travel = [], [], []
            self.duration = 0.
            self.entry_legs = []
            waypoints = [self.home]
            for y in self.trench_ys:
                turn = complex(self.lane, self.station.imag)
                mouth = complex(self.lane, y)
                front = complex(3.5, y)
                self.entry_legs.append(len(self.legs))
                for entering, end in ((True, (turn, mouth, front)),
                                      (False, (mouth, turn, self.station))):
                    points = tuple(p-self.home for p in (waypoints[-1], *end))
                    leg = Leg(points, speed, entering=entering, exiting=not entering)
                    self.starts.append(self.duration)
                    self.legs.append(leg)
                    self.travel.append(leg.duration)
                    self.duration += leg.duration + 1.
                    waypoints.extend(end)
            self.points = tuple(p-self.home for p in waypoints)

    return SupplyPlan()


class LocalPlan:
    def __init__(self, lane):
        self.plan = route(**lane["trench"])
        self.duration_s = self.plan.duration
        self.frame = (0j, 0.)
        self.sign = 1 if lane["mirrored"] else -1

    def sample(self, t):
        r = self.plan.sample(t)
        # Blue starts facing west. Stress cases can reflect about the body X axis.
        offset, yaw = self.frame
        axis = cmath.exp(1j*yaw)
        p = offset + axis*complex(-r.position.real, self.sign*r.position.imag)
        v = axis*complex(-r.velocity.real, self.sign*r.velocity.imag)
        return SimpleNamespace(x_m=p.real, y_m=p.imag, vx_mps=v.real, vy_mps=v.imag,
                               yaw_deg=math.degrees(yaw), omega_rad_s=0., alpha_rad_s2=0.)
