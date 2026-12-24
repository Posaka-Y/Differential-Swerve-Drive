"""Rolling virtual scan, shared localization and soft map feedback in the start frame."""
import cmath
import math
from collections import deque
from functools import lru_cache

import numpy as np

from dsd_ros2.trajectory import corrected_transform, TIMEOUT_NS
from tools.constants.robot_constants import ODOMETRY
from tools.localization.core import GridMatcher, Localizer, Odom, Pose, Scan
from tools.localization.eval_trench_lines import TIMBER_BOXES

MOUNT = Pose(*ODOMETRY["lidar_link"]["xyz_m"][:2], 0.)
# 231832 /scan in base coordinates after lidar_link Y inversion.
ANGLES = np.deg2rad(np.linspace(135., -135., 1081))
DT = .025/1440
BOX = np.array(list(TIMBER_BOXES.values()))


@lru_cache
def matcher():
    cell = .015
    grid = np.zeros((math.ceil(6.924/cell), math.ceil(7/cell)), bool)
    for l, b, r, t in BOX:
        grid[math.floor(b/cell):math.ceil(t/cell), math.floor(l/cell):math.ceil(r/cell)] = True
    return GridMatcher(grid, ~grid, (0., 0.), cell)


def scan(history, start, rng, boxes=BOX):
    stamps, xs, ys, headings = np.array(history).T
    times = start + np.arange(len(ANGLES))*DT
    if times[0] < stamps[0] or times[-1] > stamps[-1]:
        raise ValueError("scan outside sensor history")
    yaw = np.interp(times, stamps, np.unwrap(headings))
    x = np.interp(times, stamps, xs) + MOUNT.x*np.cos(yaw) - MOUNT.y*np.sin(yaw)
    y = np.interp(times, stamps, ys) + MOUNT.x*np.sin(yaw) + MOUNT.y*np.cos(yaw)
    near, far = 0., np.inf
    for pos, direction, j in ((x, np.cos(yaw+ANGLES), 0), (y, np.sin(yaw+ANGLES), 1)):
        scale = 1/np.where(abs(direction) < 1e-12, 1e-12, direction)
        a = (boxes[:, j]-pos[:, None])*scale[:, None]
        b = (boxes[:, j+2]-pos[:, None])*scale[:, None]
        near = np.maximum(near, np.minimum(a, b))
        far = np.minimum(far, np.maximum(a, b))
    ranges = np.where(near <= far, near, np.inf).min(axis=1)
    ranges += rng.normal(0, .004, len(ANGLES))
    return Scan(start, ANGLES[0], ANGLES[1]-ANGLES[0], DT, .023, 60., ranges)


class LaserFeedback:
    def __init__(self, plan, lane):
        if lane["mirrored"]:
            raise ValueError("blue field only")
        self.plan = plan
        self.home = Pose(plan.plan.home.real, plan.plan.home.imag, math.pi)
        self.lag = lane.get("pose_lag_ms", 0)
        self.rng = np.random.default_rng(lane["seed"])
        self.core = Localizer(matcher(), MOUNT, self_radius_m=.35)
        self.history = deque(maxlen=12)
        self.next_scan = 0
        self.counts = {}
        self.boxes = BOX.copy()
        shift = lane.get("timber_shift_m", 0.)
        for i, name in enumerate(TIMBER_BOXES):
            if name.startswith("Bay1_"):
                self.boxes[i, [1,3]] += shift

    def sense(self, tick, x, y, heading):
        # Only the virtual range sensor may see PhysX ground truth.
        if not tick:
            self.origin = complex(x, y)
            self.axis = heading - math.pi/2
        delta = (complex(x, y)-self.origin)*cmath.exp(-1j*self.axis)
        self.history.append((tick/1000, self.home.x-delta.real, self.home.y-delta.imag,
                             self.home.yaw + math.remainder(heading-math.pi/2-self.axis, math.tau)))

    def update(self, tick, pose, status):
        if tick and tick <= self.lag:
            return
        stamp = max(0, tick-self.lag)
        odom = Odom(stamp/1000, (1, 0, 0), Pose(*pose))
        if not tick:
            self.core.initialize(odom, self.home)
            status["matches"] = self.counts
            status["updates"] = 0
            return
        if not self.core.add_odom(odom):
            raise ValueError("invalid odometry")
        if tick >= self.next_scan+22 and stamp >= self.next_scan+19:
            s = scan(self.history, self.next_scan/1000, self.rng, self.boxes)
            self.next_scan += 25
            result = self.core.match_scan(s, odom.stamp)
            self.counts[result.reason] = self.counts.get(result.reason, 0)+1
        if tick % 20 or self.lag*10**6 >= TIMEOUT_NS:
            return
        estimate = self.core.estimate(odom.stamp)
        if estimate.status != "localized":
            return
        goal = self.core.map_T_odom.inverse().compose(getattr(self, "goal_home", self.home))
        target = complex(goal.x, goal.y), goal.yaw
        pivot = -self.plan.plan.sample(tick/1000).position
        self.plan.frame = corrected_transform(self.plan.frame, target, pivot, soft=True)
        status["updates"] += 1
