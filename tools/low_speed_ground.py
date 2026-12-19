"""Open-loop one metre out and back. Independent static timber line fits at all stops."""

import json
import math
from collections import deque
from pathlib import Path

import numpy as np

from tools.localization.adapters import laser_scan
from tools.localization.core import Pose
from tools.localization.outer_frame_map import load_dimensions, observe

MAP = Path(__file__).resolve().parents[1] / "output/sim-review/outer-frame-20261213/map.json"
BEAMS = np.linspace(-0.75 * math.pi, 0.75 * math.pi, 1081)


def leg_speed(t):
    # 0.5 s linear ramps and a 3.5 s plateau. Integral = 1.000 m.
    return max(0.0, min(0.25, t * 0.5, (4.5 - t) * 0.5))


def leg_distance(t):
    # Integral of leg_speed during the 4.5 s leg.
    if t < 0.5:
        return 0.25 * t**2
    if t < 4:
        return 0.25 * (t - 0.25)
    return 1 - 0.25 * (4.5 - t)**2


def exceeds(error, mm, deg):
    # Ignore floating point noise when subtracting metre-scale coordinates.
    return round(error["horizontal_mm"], 9) > mm or round(abs(error["yaw_deg"]), 9) > deg


def relative(origin, pose):
    p = origin.inverse().compose(pose)
    return Pose(p.x, p.y, math.remainder(p.yaw, math.tau))


def difference(a, b):
    return {
        "dx_mm": 1000 * (a.x - b.x),
        "dy_mm": 1000 * (a.y - b.y),
        "horizontal_mm": 1000 * math.hypot(a.x - b.x, a.y - b.y),
        "yaw_deg": math.degrees(math.remainder(a.yaw - b.yaw, math.tau)),
    }


class MissingFix(RuntimeError):
    """Fresh scans without enough geometry to estimate a pose."""


class Shadow:
    def __init__(self, log):
        self.log = log
        self.dimensions = load_dimensions(MAP)
        self.window = deque(maxlen=16)
        self.count = 0
        self.stopping = False

    def subscribe(self, node):
        from dsd_ros2.frames import lidar_scan_angles_to_base
        from dsd_ros2.qos import QOS_SENSOR
        from sensor_msgs.msg import LaserScan

        def scan(msg):
            if self.stopping:
                return
            stamp = msg.header.stamp
            s = laser_scan(msg, frame_id="lidar_link", capture_s=stamp.sec + stamp.nanosec * 1e-9)
            a, da = lidar_scan_angles_to_base(s.angle_min, s.angle_increment)
            rays = a + np.arange(len(s.ranges)) * da
            r = np.where((s.ranges >= s.range_min) & (s.ranges <= s.range_max), s.ranges, 0.0)
            if da < 0:
                rays, r = rays[::-1], r[::-1]
            if len(r) != 1081 or not np.allclose(rays, BEAMS, atol=1e-6):
                raise ValueError("LiDAR走査角不一致")
            self.add(s.stamp, r, node.get_clock().now().nanoseconds * 1e-9)

        node.create_subscription(LaserScan, "/scan", scan, QOS_SENSOR)

    def add(self, stamp, ranges, now):
        if (
            not 0 <= now - stamp < 0.25
            or self.window
            and (stamp <= self.window[-1][0] or stamp - self.window[-1][0] >= 0.25)
        ):
            raise RuntimeError("LiDAR時刻異常・欠測")
        self.window.append((stamp, ranges))
        self.count += 1
        print(
            json.dumps([stamp, ranges.tolist()], allow_nan=False, separators=(",", ":")),
            file=self.log,
        )

    def check(self, now):
        if not self.window or not 0 <= now - self.window[-1][0] < 0.25:
            raise RuntimeError("LiDAR期限超過")
        if not np.any(self.window[-1][1] > 0):
            raise RuntimeError("LiDAR有効点なし")

    def pose(self):
        # Heading ambiguity is resolved by the approved +X starting orientation.
        rows = [r for t, r in self.window if self.window[-1][0] - t <= 0.6]
        fits = observe(rows, BEAMS).poses(self.dimensions)
        fits = fits[np.isfinite(fits).all(axis=1)]
        if len(fits) < 5:
            raise MissingFix("LiDAR直線照合の観測不足")
        return Pose(*map(float, np.median(fits, axis=0)))


class RoundTrip:
    def __init__(self, shadow):
        self.shadow = shadow
        self.stops = []
        self.reference = None
        self.since = self.departed = self.arrived = None
        self.done = False
        self.phase = "始点"

    def step(self, now, pose, still):
        if self.departed is not None:
            t = now - self.departed
            if t < 4.5:
                outward = len(self.stops) == 1
                distance = leg_distance(t)
                target = Pose(distance if outward else 1 - distance, 0.0, 0.0)
                error = difference(relative(self.origin, pose), target)
                if exceeds(error, 150, 10):
                    raise RuntimeError(f"{self.phase} ODOMが150 mmまたは10°を超過 "
                                       f"{error['horizontal_mm']:.2f} mm {error['yaw_deg']:+.3f}°")
                return leg_speed(t) if outward else -leg_speed(t)
            self.arrived = now
            self.departed = None
            self.phase = "折返し" if len(self.stops) == 1 else "帰着"
        if not still:
            if self.since is not None or self.arrived is None or now - self.arrived > 1:
                raise RuntimeError("静止条件不成立")
            return 0.0
        if self.since is None:
            self.since = now
        if now - self.since < 3:
            return 0.0
        try:
            lidar = self.shadow.pose()
        except MissingFix:
            lidar = None
        if not self.stops:
            self.origin = pose
            self.reference = lidar or self.reference
        od = relative(self.origin, pose)
        ls = relative(self.reference, lidar) if self.reference and lidar else None
        target = Pose(float(len(self.stops) == 1), 0.0, 0.0)
        errors = {"odom_target": difference(od, target)}
        if ls:
            errors.update(lidar_target=difference(ls, target), odom_lidar=difference(od, ls))
        for error in errors.values():
            error["reference_pass"] = not exceeds(error, 30, 2)
        self.stops.append(
            {
                "phase": self.phase,
                "time": now,
                "odom": vars(od),
                "lidar": vars(ls) if ls else None,
                "odom_raw": vars(pose),
                "lidar_map": vars(lidar) if lidar else None,
                "target": vars(target),
                "errors": errors,
            }
        )
        for pair in ("odom_target", "lidar_target"):
            error = errors.get(pair)
            if error and exceeds(error, 150, 10):
                raise RuntimeError(f"{self.phase} {pair} が150 mmまたは10°を超過")
        if len(self.stops) == 3:
            self.done = True
        else:
            self.phase = "前進" if len(self.stops) == 1 else "後退"
            self.departed = now
            self.since = None
        return 0.0

    def report(self):
        return {
            "completed": self.done,
            "lidar_reference": vars(self.reference) if self.reference else None,
            "stops": self.stops,
            "scans": self.shadow.count,
            "verdict": "PASS" if self.done else "FAIL",
        }
