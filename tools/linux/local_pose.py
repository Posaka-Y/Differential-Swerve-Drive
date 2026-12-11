"""Local test coordinates referenced to a recorded ODOM origin and right wall."""

import json
import math
from dataclasses import dataclass

import logio


def wrap_deg(degrees):
    return (degrees + 180.0) % 360.0 - 180.0


@dataclass(frozen=True)
class LocalPose:
    x_m: float
    y_m: float
    yaw_deg: float
    yaw_odom_deg: float
    yaw_wall_deg: float | None


@dataclass(frozen=True)
class LocalReference:
    x_m: float
    y_m: float
    yaw_deg: float
    generation: tuple
    wall_normal_deg: float | None

    def estimate(self, pose, wall_normal_deg=None):
        if pose.generation != self.generation:
            raise ValueError('ODOM generation differs from the saved origin')
        dx = pose.x_mm / 1000 - self.x_m
        dy = pose.y_mm / 1000 - self.y_m
        angle = math.radians(self.yaw_deg)
        c, s = math.cos(angle), math.sin(angle)
        odom_yaw = wrap_deg(pose.yaw_deg - self.yaw_deg)
        wall_yaw = None
        yaw = odom_yaw
        if self.wall_normal_deg is not None and wall_normal_deg is not None:
            wall_yaw = wrap_deg(self.wall_normal_deg - wall_normal_deg)
            difference = wrap_deg(wall_yaw - odom_yaw)
            if abs(difference) > 5:
                raise ValueError('ODOM and right-wall headings disagree by more than 5 degrees')
            yaw = wrap_deg(odom_yaw + 0.25 * difference)
        return LocalPose(c * dx + s * dy, -s * dx + c * dy, yaw, odom_yaw, wall_yaw)


def load_reference(path):
    """Read the first trial's original origin. Require a single ODOM generation."""
    origin = wall = None
    generations = set()
    with logio.open_text(path) as stream:
        for line in stream:
            row = json.loads(line)
            if row.get('event') == 'auto_origin' and origin is None:
                origin = row
            elif row.get('event') == 'right_wall_settled' and row.get('maneuver') == 'wall_align' and wall is None:
                wall = -90 + row['error_deg']
            rec = row.get('odom_rec', {})
            if rec.get('id') == '0x304':
                generations.add((rec['boot'], rec['frame_epoch'], rec['config_revision']))
    if origin is None or len(generations) != 1:
        raise ValueError('return log must contain an auto_origin and exactly one ODOM generation')
    values = origin['x_m'], origin['y_m'], origin['yaw_deg']
    if any(not math.isfinite(value) for value in values) or (wall is not None and not math.isfinite(wall)):
        raise ValueError('return origin and wall heading must be finite')
    return LocalReference(*values, generations.pop(), wall)
