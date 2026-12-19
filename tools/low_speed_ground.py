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
        if len(fits) < 5 or not np.isfinite(fits).all():
            raise RuntimeError("LiDAR直線照合の観測不足")
        return Pose(*map(float, np.median(fits, axis=0)))


class RoundTrip:
    def __init__(self, shadow):
        self.shadow = shadow
        self.stops = []
        self.since = self.departed = self.arrived = None
        self.done = False
        self.phase = "始点"

    def step(self, now, pose, still):
        if self.departed is not None:
            t = now - self.departed
            if t < 4.5:
                return (1 if len(self.stops) == 1 else -1) * leg_speed(t)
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
        lidar = self.shadow.pose()
        if not self.stops:
            self.origin, self.reference = pose, lidar
        od, ls = relative(self.origin, pose), relative(self.reference, lidar)
        target = Pose(float(len(self.stops) == 1), 0.0, 0.0)
        errors = {
            "odom_target": difference(od, target),
            "lidar_target": difference(ls, target),
            "odom_lidar": difference(od, ls),
        }
        self.stops.append(
            {
                "phase": self.phase,
                "time": now,
                "odom": vars(od),
                "lidar": vars(ls),
                "odom_raw": vars(pose),
                "lidar_map": vars(lidar),
                "target": vars(target),
                "errors": errors,
            }
        )
        if any(e["horizontal_mm"] > 30 or abs(e["yaw_deg"]) > 2 for e in errors.values()):
            raise RuntimeError("停止点の照合差が30 mmまたは2°を超過")
        if len(self.stops) == 3:
            self.done = True
        else:
            self.phase = "前進" if len(self.stops) == 1 else "後退"
            self.departed = now
            self.since = None
        return 0.0

    def report(self):
        return {
            "stops": self.stops,
            "scans": self.shadow.count,
            "verdict": "PASS" if self.done else "FAIL",
        }
