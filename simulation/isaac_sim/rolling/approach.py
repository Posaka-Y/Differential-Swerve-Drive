"""Post-opening rendezvous in the local team's CAD coordinates (m, rad, s).

First drive past a south-facing scan window. Only the measured track enters
the remainder of the plan. While the nozzle follows the ball the chassis
travels around it, then blends into the approach to the trench at Y=2.481.
"""

import math
from dataclasses import dataclass

import numpy as np
from lowered_lidar import CAD_YAW, SCAN_HEIGHT_M
from scipy.interpolate import BPoly

from tools.localization.core import rotate
from tools.localization.eval_trench_lines import TIMBER_BOXES
from tools.localization.lidar_objects import BALL_D, detect_moving

from .arm import THETA

SCAN_END = 1.80
ACQUIRE = 4.50
EXIT = ACQUIRE + 2.10
GATE = EXIT + 3.68
END = GATE + 2.85
DIRECT_GATE = SCAN_END + 2.60
DIRECT_END = DIRECT_GATE + (END - GATE)
R_PICK = 0.250
SCAN_POSE = np.array([1.183, 2.70, math.radians(-24.7)])
SCAN_SPEED = np.array([-0.305, -0.138, -1.20])
ZERO = np.zeros(3)
STAGE = np.array([1.462, 2.481, -math.pi / 2])
RAYS = np.radians(np.arange(-90, 90.01, 0.25))
BEAM_DT = 0.025 / 1440.0


@dataclass(frozen=True)
class Cue:
    xy: np.ndarray
    velocity: np.ndarray
    stamp: float
    frames: int
    rms: float
    margin: float = 0.0

    def at(self, t):
        return self.xy + self.velocity * (t - self.stamp)


def scan_path(start, *, wide=False):
    """Start at the last real opening sample. The LiDAR is on CAD -Y."""
    if wide:
        # Turn away from the camp without overrunning balls that barely
        # left the original row. The detector rejects all ranges <350 mm.
        return blend(
            0.0,
            SCAN_END,
            [start[:3], ZERO, ZERO],
            [[1.351, 2.917, 0.256], [-0.063, -0.035, -0.945], ZERO],
            [-0.036, -0.023, -0.152],
        )
    return BPoly.from_derivatives([0.0, SCAN_END], [[start[:3], ZERO, ZERO], [SCAN_POSE, SCAN_SPEED, ZERO]])


def bypass(scout=None):
    """Paired reference: same scan, same entry and final leg, no attempt."""
    gate_state = [STAGE, [0.12, 0.0, 0.0], ZERO]
    origin = [SCAN_POSE, SCAN_SPEED, ZERO] if scout is None else [scout(SCAN_END, i) for i in range(3)]
    offset = [-0.07, -0.05, 0.40] if scout is None else [0.116, 0.138, -0.156]
    entry = blend(SCAN_END, DIRECT_GATE, origin, gate_state, offset)
    trench = BPoly.from_derivatives(
        [DIRECT_GATE, DIRECT_END], [gate_state, [[2.43, STAGE[1], STAGE[2]], ZERO, ZERO]]
    )
    entry.extend(trench.c, trench.x[1:])
    return entry


def rays_at(path, stamp):
    """One origin/direction per beam on the unobstructed front 180 degrees."""
    t = stamp + np.arange(len(RAYS)) * BEAM_DT
    pose = path(t)
    h = pose[:, 2] + CAD_YAW
    origins = pose[:, :2] + 0.275 * np.column_stack((np.cos(h), np.sin(h)))
    angles = h - RAYS  # inverted scanner
    directions = np.column_stack((np.cos(angles), np.sin(angles)))
    return t, origins, directions


def first_returns(path, stamp, xyz, velocity, baskets, rng, noise=0.002, loss=0.05):
    """Sensor-side rendering only. xyz and velocities are surface states at beam 0."""
    t, origin, rays = rays_at(path, stamp)
    background = np.full(len(t), np.inf)
    with np.errstate(divide="ignore", invalid="ignore"):
        for box in TIMBER_BOXES.values():
            a = (box[:2] - origin) / rays
            b = (box[2:] - origin) / rays
            enter = np.minimum(a, b).max(axis=1)
            leave = np.maximum(a, b).min(axis=1)
            background = np.minimum(background, np.where((enter > 0) & (leave >= enter), enter, np.inf))
    depth = background.copy()
    floor = np.abs(xyz[:, 2] - SCAN_HEIGHT_M) < BALL_D / 2
    circles = [
        (p[:2], v[:2], math.sqrt((BALL_D / 2) ** 2 - (p[2] - SCAN_HEIGHT_M) ** 2))
        for p, v in zip(xyz[floor], velocity[floor])
    ]
    circles += [(p[:2], np.zeros(2), 0.1244) for p in baskets]
    for center, speed, radius in circles:
        d = center + np.outer(t - stamp, speed) - origin
        ahead = (rays * d).sum(axis=1)
        disc = ahead**2 - (d * d).sum(axis=1) + radius**2
        depth = np.minimum(
            depth, np.where((ahead > 0.0) & (disc >= 0.0), ahead - np.sqrt(np.maximum(disc, 0.0)), np.inf)
        )
    depth += rng.normal(0.0, noise, depth.shape)
    depth[(rng.random(len(t)) < loss) | (depth > 4.0)] = np.nan
    return depth, background


def observe(path, stamp, depth, background, *, wide=False, error=None):
    """Deskew using first-beam odometry, then fit the existing detector to anonymous ranges."""
    pose, twist = path(stamp), path(stamp, 1)
    heading = pose[2] + CAD_YAW
    local = rotate(twist[:2], -heading)
    blobs = detect_moving(
        depth,
        RAYS[0],
        RAYS[1] - RAYS[0],
        BEAM_DT,
        *local,
        twist[2],
        background=background,
        scan_height_m=SCAN_HEIGHT_M,
    )
    hits = []
    for blob in blobs:
        if blob["kind"] != "ball":
            continue
        xy = pose[:2] + rotate([blob["cx"], blob["cy"]], heading)
        if error is not None:
            xy = xy + error
        # Broad return lane for the outermost of the three balls pushed south.
        # No access to a simulator ID, colour, exact launch or rebound point.
        if wide or (0.66 < xy[0] < 0.92 and 1.35 < xy[1] < 2.25):
            beam = np.argmin(abs(RAYS + blob["bearing"]))
            hits.append((stamp + beam * BEAM_DT, xy))
    if len(hits) > 1 and not wide:
        times, pts = map(np.asarray, zip(*hits))
        # Beam dropout can split one arc. Only merge a tight group
        # whose entire diameter is far smaller than two ball centres.
        if np.linalg.norm(np.ptp(pts, axis=0)) < 0.020:
            hits = [(float(np.mean(times)), pts.mean(axis=0))]
    return hits


def fit_cue(scans):
    """One persistent, unambiguous ball rolling back into the approach."""
    if any(len(points) > 1 for points in scans):
        return None
    hits = [row[0] for row in scans if row]
    if len(hits) < 12:
        return None
    stamps, xy = map(np.asarray, zip(*hits))
    if (np.diff(stamps) <= 0).any() or stamps[-1] - stamps[0] < 0.40 or not 0 <= SCAN_END - stamps[-1] < 0.10:
        return None
    dt = stamps - stamps.mean()
    v = dt @ (xy - xy.mean(axis=0)) / (dt @ dt)
    p = xy.mean(axis=0) + v * dt[-1]
    errors = np.linalg.norm(xy - p - np.outer(stamps - stamps[-1], v), axis=1)
    if errors.max() > 0.012 or not (0.005 < v[1] < 0.095 and abs(v[0]) < 0.020):
        return None
    return Cue(p, v, float(stamps[-1]), len(hits), float(np.sqrt(np.mean(errors**2))))


def blend(start, stop, a, b, offset):
    """Quintic blend plus offset * 64 u³(1-u)³. The extra midpoint
    freedom avoids pivot reversals while preserving C2 at both joins.
    """
    curve = BPoly.from_derivatives([start, stop], [a, b])
    c = curve.c
    weights = np.arange(1, 6)[:, None, None] / 6
    middle = weights * c[:-1] + (1.0 - weights) * c[1:]
    middle[2, 0] += (64 / 20) * np.asarray(offset)
    return BPoly(np.concatenate((c[:1], middle, c[-1:])), curve.x)


class Route:
    """C2 clock for an arc about a moving, estimated centre. No simulator state."""

    def __init__(self, scan, cue, reach, side, *, spin=0.53, bearing=-77.0):
        self.scan, self.cue = scan, cue
        self.reach, self.side = reach, side
        self.spin, self.bearing = spin, math.radians(bearing)
        self.entry = blend(
            SCAN_END,
            ACQUIRE,
            [SCAN_POSE, SCAN_SPEED, ZERO],
            [self.arc(ACQUIRE, i) for i in range(3)],
            [-0.103, 0.120, -0.251],
        )
        gate_state = [STAGE, [0.12, 0.0, 0.0], ZERO]
        self.finish = blend(
            EXIT, GATE, [self.arc(EXIT, i) for i in range(3)], gate_state, [0.055, -0.020, 0.415]
        )
        self.trench = BPoly.from_derivatives(
            [GATE, END], [gate_state, [[2.43, STAGE[1], STAGE[2]], ZERO, ZERO]]
        )

    def arc(self, t, order):
        angle = self.bearing - (t - ACQUIRE) * self.spin
        arm = rotate([self.reach, self.side], angle)
        if order == 0:
            return np.array([*(self.cue.at(t) - arm), angle - THETA - math.pi])
        if order == 1:
            return np.array([*(self.cue.velocity + self.spin * np.array([-arm[1], arm[0]])), -self.spin])
        return np.array([*(self.spin**2 * arm), 0.0])

    def __call__(self, t, order=0):
        if t < SCAN_END:
            return self.scan(t, order)
        if t < ACQUIRE:
            return self.entry(t, order)
        if t < EXIT:
            return self.arc(t, order)
        if t < GATE:
            return self.finish(t, order)
        return self.trench(min(t, END), order)
