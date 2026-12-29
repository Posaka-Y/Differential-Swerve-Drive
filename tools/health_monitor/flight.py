"""Offline scene geometry and time-stamped read-only observations in REP-103 / SI."""

import math
import xml.etree.ElementTree as ET
from collections import deque
from functools import lru_cache
from pathlib import Path

from tools.constants.drive_installation import AZIMUTH_DEG
from tools.constants.robot_constants import DRIVE, ODOMETRY, UPPER_BODY
from tools.health_monitor.blocker_diagnosis import INPUT_MS, InputLatch

ROOT = Path(__file__).resolve().parents[2]
URDF = ROOT / "exports/urdf/URDF_description/urdf/URDF.urdf"
BASE_Z = 0.0338  # docs/control/ROBOT_TRANSFORMS.md, nominal unloaded CAD reference
POSE_KEYS = ("x_m", "y_m", "yaw_rad")


def numbers(*values):
    return all(type(x) in (int, float) and math.isfinite(x) for x in values)


@lru_cache(maxsize=1)
def model():
    # Same USD footprint as monitor_api_node.FIELD, without a ROS or USD dependency.
    timber = [[0, 0.038, 0.038, 6.886], [6.962, 0.038, 7, 6.886], [0, 0, 7, 0.038], [0, 6.886, 7, 6.924]]
    for b, l, h, t in ((1, 1.038, 1.962, 2), (2.962, 3, 3.924, 3.962), (4.924, 4.962, 5.886, 5.924)):
        timber.extend([[1.962, b, 5.038, l], [1.962, h, 5.038, t], [1.962, l, 2, h], [5, l, 5.038, h]])
    field = {
        "width": 7,
        "height": 6.924,
        "timber": timber,
        "zones": {
            "RedStart": [0.038, 3.112, 0.738, 3.812],
            "RedBase": [1.612, 3.287, 1.962, 3.637],
            "BlueStart": [6.262, 3.112, 6.962, 3.812],
            "BlueBase": [5.038, 3.287, 5.388, 3.637],
        },
    }
    return {
        "field": field,
        "radius": DRIVE["wheel_radius_m"],
        "steer_ratio": DRIVE["steer_ratio"],
        "roller_radius": ODOMETRY["wheel_diameter_m"] / 2,
        "r_sum": sum(UPPER_BODY["urdf_limits"]["r_m"]),
        "gripper_open": UPPER_BODY["gripper_open_m"],
        "base_z": BASE_Z,
        "modules": [
            {
                "x": DRIVE["module_radius_m"] * math.cos(math.radians(a)),
                "y": DRIVE["module_radius_m"] * math.sin(math.radians(a)),
                "azimuth": math.radians(a),
            }
            for a in AZIMUTH_DEG
        ],
        "lidar": ODOMETRY["lidar_link"]["xyz_m"],
        "urdf": URDF.is_file(),
    }


def rotate(v, axis, angle):
    # Rodrigues, all joint axes in this URDF are unit vectors.
    x, y, z = axis
    a, b, c = v
    cross = (y * c - z * b, z * a - x * c, x * b - y * a)
    dot = x * a + y * b + z * c
    co, si = math.cos(angle), math.sin(angle)
    return [co * q + si * w + (1 - co) * dot * u for q, w, u in zip(v, cross, axis)]


@lru_cache(maxsize=1)
def joints():
    tree = ET.parse(URDF)

    def vector(node, key):
        return tuple(map(float, node.get(key, "0 0 0").split()))

    result = {}
    for j in tree.findall("joint"):
        origin = j.find("origin")
        result[j.get("name")] = (
            vector(origin, "xyz"),
            vector(origin, "rpy"),
            vector(j.find("axis"), "xyz") if j.find("axis") is not None else None,
        )
    return result


def arm_points(theta, z, r, grip):
    """Apply actual joint axes/origins, then CAD -Y forward -> REP-103 +X."""
    chain = joints()
    qs = {
        "link": theta,
        "z_link": z,
        "r_link": sum(UPPER_BODY["urdf_limits"]["r_m"]) - r,
        "gripper_link": UPPER_BODY["gripper_open_m"] if grip == 2 else 0.0,
    }

    def point(*path):
        p = [0.0, 0.0, 0.0]
        for name in reversed(("_29", "link", *path)):
            xyz, rpy, axis = chain[name]
            if name == "link":
                p = rotate(p, axis, qs[name])
            elif axis:
                p = [a + q * qs[name] for a, q in zip(p, axis)]
            for i, angle in enumerate(rpy):
                if angle:
                    p = rotate(p, [j == i for j in range(3)], angle)
            p = [a + b for a, b in zip(p, xyz)]
        return [-p[1], p[0], p[2] + BASE_Z]

    return {
        "pivot": point(),
        "carriage": point("z_link"),
        "slider": point("z_link", "r_link"),
        "cup": point("z_link", "r_link", "vortex_catcher_mount"),
        "jaw": point("z_link", "r_link", "gripper_link"),
    }


def scan_points(scan):
    """Downsample in beam order, never project an invalid range or unknown sensor frame."""
    if scan.get("frame_id", "lidar_link") not in ("lidar_link", "laser"):
        return []
    mount = ODOMETRY["lidar_link"]
    x, y, _ = mount["xyz_m"]
    rot = mount["rotation_to_base"]
    values = scan.get("ranges", [])
    pts = []
    for i in range(0, len(values), max(1, math.ceil(len(values) / 360))):
        d = values[i]
        if not numbers(d) or not scan.get("range_min", 0) < d < scan.get("range_max", math.inf):
            continue
        a = scan["angle_min"] + i * scan["angle_increment"]
        dx, dy = d * math.cos(a), d * math.sin(a)
        pts.append(
            [round(x + rot[0][0] * dx + rot[0][1] * dy, 4), round(y + rot[1][0] * dx + rot[1][1] * dy, 4)]
        )
    return pts


def wheel_step(pose, speeds, dt):
    j4, j5, j6 = speeds
    span = ODOMETRY["j6"]["y_m"] - ODOMETRY["j5"]["y_m"]
    w = (j5 - j6) / span
    vx = (j5 + j6 + w * (ODOMETRY["j5"]["y_m"] + ODOMETRY["j6"]["y_m"])) / 2
    vy = j4 - ODOMETRY["j4"]["x_m"] * w
    x, y, angle = pose
    c, s = math.cos(angle + w * dt / 2), math.sin(angle + w * dt / 2)
    return [x + dt * (c * vx - s * vy), y + dt * (s * vx + c * vy), angle + w * dt]


def map_display(pose, loc, replaying):
    """A recorded PARTIAL pose is useful for drawing, never for granting FULL."""
    if not (pose["fresh"] and loc["fresh"] and pose.get("frame_id", "map") == "map"
            and loc.get("frame_id", "map") == "map"):
        return None
    if loc.get("mode") in (2, "FULL") and all(loc.get("constrained_" + k, True) for k in ("x", "y", "yaw")):
        return "full"
    if replaying and loc.get("mode") in (1, "PARTIAL"):
        return "partial"
    return None


@lru_cache(maxsize=2)
def _display_scan(payload):
    from tools.health_monitor.records import cdr

    return scan_points(cdr("LaserScan", payload))


class Flight:
    def __init__(self):
        self.boot = self.epoch = None
        self.profile = "auto"
        self.trail = deque(maxlen=600)
        self.last_trail = None
        self.slots = {}
        self.pad = InputLatch()
        self.physical = InputLatch()
        self.ack_since = self.pending_mask = None
        self.ack_seen = False
        self.preparing_since = self.link_boot = None
        self.low_since_ms = None
        self.battery_latched = False
        self.previous_raw = self.drops = self.drop_at = None
        self.spin = [0.0, 0.0, 0.0]
        self.roller_spin = [0.0, 0.0, 0.0]
        self.drive_at = None
        self.probe_pending = False
        self.request = None

    def battery(self, mv, time_ms):
        """Mirror Central's BatteryVoltageThreshold on fresh POWER_DIAG samples only."""
        if not mv or mv >= 21300:
            self.battery_latched = False
            self.low_since_ms = None
        elif not self.battery_latched:
            if mv > 21000:
                self.low_since_ms = None
            elif self.low_since_ms is None or time_ms < self.low_since_ms:
                self.low_since_ms = time_ms
            elif time_ms - self.low_since_ms >= 2000:
                self.battery_latched = True

    def put(self, key, value, now):
        self.slots[key] = (now - (value.get("age_ms") or 0) / 1000, value)

    def get(self, key, now, limit=250):
        if key not in self.slots:
            return {"fresh": False, "age_ms": None}
        at, v = self.slots[key]
        age = round((now - at) * 1000)
        return dict(v, age_ms=age, fresh=bool(v.get("fresh", True) and 0 <= age < limit))

    def raw(self, speeds, stamp, now):
        # Integration is in central time only. Re-anchor after invalid data or gaps.
        if not numbers(*speeds, stamp):
            self.previous_raw = None
            self.slots.pop("wheel_pose", None)
            return
        dt = (stamp - self.previous_raw) * 1e-6 if self.previous_raw is not None else None
        if dt is not None and dt <= 0:
            return
        self.previous_raw = stamp
        if dt is not None and dt <= 0.05:
            for i, speed in enumerate(speeds):
                self.roller_spin[i] = (self.roller_spin[i] + 2 * speed * dt / ODOMETRY["wheel_diameter_m"]) % math.tau
        if dt is not None and dt <= 0.05 and "wheel_pose" in self.slots:
            p = wheel_step(self.slots["wheel_pose"][1]["pose"], speeds, dt)
        else:
            start = self.get("odom", now, 100)
            if not start["fresh"] or not start.get("pose"):
                return
            p = start["pose"]
        self.put("wheel_pose", {"pose": p, "derived": True}, now)

    def observe(self, snap, fields, now, *, replaying=False):
        c = snap.get("central") or {}
        boot = c.get("boot_id", fields.get("boot_id"))
        epoch = c.get("control_epoch", fields.get("control_epoch"))
        if boot:
            if self.boot and self.boot != boot:
                profile = self.profile
                self.__init__()
                self.profile = profile
            self.boot = boot
        if epoch is not None:
            if self.epoch is not None and self.epoch != epoch:
                self.slots.pop("trial", None)
                self.slots.pop("mission", None)
                self.slots.pop("goal", None)
                self.probe_pending = False
                self.ack_seen = False
                # OFF can span PREPARE. An already nonzero epoch at first sight
                # does not prove that an ARM has just been accepted.
                self.preparing_since = now if epoch > self.epoch and fields.get("op_state") == 0 else None
            self.epoch = epoch
        if c and (fields.get("op_state") not in (None, 0) or fields.get("op_reason")):
            self.preparing_since = None
        if fields.get("odom_link_age_ms") is not None:
            self.link_boot = self.boot
        drops, generation = fields.get("odom_tx_drops"), fields.get("odom_boot")
        if drops is not None and generation:
            if self.drops and self.drops[0] == generation:
                if drops > self.drops[1]:
                    self.drop_at = now
            else:
                self.drop_at = None
            self.drops = generation, drops
        if "input" in snap and isinstance(snap["input"], dict):
            self.pad.observe(snap["input"], now)
        if "mode_req" in snap:
            action = snap["mode_req"]
            self.request = {1: "ARM", 2: "手動", 3: "軌道", 4: "停止", 5: "解除", 6: "極性確認"}.get(action)
            if action == 1:
                self.pad.arm_at = now
                self.slots.pop("trial", None)
            if action in (1, 4, 6):
                self.probe_pending = action == 6
            if action in (1, 6):
                self.ack_seen = False
                self.pending_mask = self.ack_since = None
        if snap.get("polarity_set") is not None:
            self.probe_pending = True
            if self.pending_mask != snap["polarity_set"]:
                self.pending_mask, self.ack_since = snap["polarity_set"], now
                self.ack_seen = False
        ack = snap.get("polarity_ack") or {}
        if (
            ack
            and self.boot
            and self.epoch is not None
            and self.pending_mask is not None
            and (ack.get("boot"), ack.get("epoch"), ack.get("mask"))
            == (self.boot, self.epoch, self.pending_mask)
        ):
            self.probe_pending = False
            # Probe.advance consumes ACK for one tick, even if not yet still.
            # Preserve the observation through ABORT/STOP until the next SET.
            self.ack_seen = True
        if (snap.get("trial") or {}).get("polarity_phase") in ("DONE", "ABORT"):
            self.probe_pending = False
        if not self.probe_pending:
            self.pending_mask = self.ack_since = None
        for key in ("goal", "trial", "mission", "localization", "scan", "imu", "camera"):
            if isinstance(snap.get(key), dict):
                self.put(key, snap[key], now)
        for key in ("odom", "map_pose", "wheel_pose", "raw_pose"):
            if key in snap:
                v = snap[key] or {}
                p = [v.get(k) for k in POSE_KEYS]
                self.put(
                    key,
                    {
                        "pose": p if numbers(*p) else None,
                        "frame_id": v.get("frame_id", "map" if key == "map_pose" else "odom"),
                        "age_ms": v.get("age_ms"),
                        "fresh": v.get("fresh", True) and v.get("valid", True) and numbers(*p),
                    },
                    now,
                )
        if "map_pose" in snap:
            pose = self.get("map_pose", now)
            loc = self.get("localization", now, 350)
            quality = map_display(pose, loc, replaying)
            if quality and (self.last_trail is None or now - self.last_trail >= 0.1):
                point = pose["pose"][:2]
                if self.trail and (math.dist(point, self.trail[-1][0]) > 0.5 or now - self.last_trail > .35):
                    self.trail.clear()
                self.trail.append((point, quality))
                self.last_trail = now
        if "sysid" in snap:
            v = snap["sysid"]
            self.raw([v.get(k + "_m_s") for k in ("j4", "j5", "j6")], v.get("t_central_us"), now)
        if snap.get("wheels"):
            stamp = (snap.get("drive") or {}).get("central_time_us")
            at = stamp * 1e-6 if numbers(stamp) else now
            dt = at - self.drive_at if self.drive_at is not None else 0
            self.drive_at = at
            for i, w in enumerate(snap["wheels"][:3]):
                speed = w.get("wheel_rad_s")
                if numbers(speed) and 0 < dt <= 0.25 and w.get("fresh", True):
                    self.spin[i] = (self.spin[i] + speed * dt) % math.tau
        if "spin" in snap:
            self.spin = snap["spin"]

    def view(self, now, c, *, indexing=False, replaying=False):
        loc = self.get("localization", now, 350)
        loc["full"] = (
            loc["fresh"]
            and loc.get("mode") in (2, "FULL")
            and loc.get("frame_id", "map") == "map"
            and all(loc.get("constrained_" + k, True) for k in ("x", "y", "yaw"))
        )
        camera = self.get("camera", now)
        imu = self.get("imu", now, 100)
        upper = c.get("upper") or {}
        arm = None
        if not indexing and upper.get("fresh") and model()["urdf"]:
            z, r, theta = upper.get("z_m"), upper.get("r_m"), upper.get("theta_rad")
            if numbers(z, r, theta):
                arm = arm_points(theta, z, r, upper.get("gripper_state"))
                # The DM bridge publishes zero as a placeholder outside the CAD range.
                arm["theta_measured"] = theta != 0
        poses = {
            k: self.get(k, now, 250 if k == "map_pose" else 100)
            for k in ("map_pose", "odom", "wheel_pose", "raw_pose")
        }
        loc["planner_fresh"] = bool(
            loc["full"]
            and loc["age_ms"] < INPUT_MS
            and poses["map_pose"]["fresh"]
            and poses["map_pose"]["age_ms"] < INPUT_MS
        )
        if (c.get("degraded_flags") or 0) & 0x8000:
            poses["odom"]["fresh"] = False
        scan = self.get("scan", now)
        if "payload" in scan:
            payload = scan.pop("payload")
            if scan["fresh"] and not indexing:
                try:
                    scan["points"] = _display_scan(payload)
                except (ValueError, KeyError, OverflowError):
                    scan.update(fresh=False, error="LaserScan形式不正")
        pad = self.pad.view(now)
        physical = self.physical.view(now)
        physical_live = physical.get("connected") and 0 <= physical["age_ms"] < INPUT_MS
        use_physical = physical["observed"] and (physical_live or not pad["observed"])
        if use_physical:
            physical.update(
                arm_age_ms=pad["arm_age_ms"],
                r1=pad.get("r1"),
                command_age_ms=pad["age_ms"],
                command_connected=pad.get("connected"),
                sampled_options=pad.get("options"),
                need_r1_neutral=pad["need_r1_neutral"],
            )
            pad = physical
        mission = self.slots.get("mission", (None, {}))[1]
        goal = self.slots.get("goal", (None, {}))[1]
        if (
            goal
            and self.boot
            and (goal.get("boot_id"), goal.get("epoch")) == (self.boot, self.epoch)
            and mission.get("state") in ("READY", "RUN_ROUTE", "APPROACH_BALL", "PICKUP")
        ):
            mission = dict(mission, frame_id=goal.get("frame_id"))
        return {
            "poses": poses,
            "arm": arm,
            "spin": self.spin.copy(),
            "roller_spin": self.roller_spin.copy(),
            "scan": scan,
            "input": pad,
            "request": self.request,
            "localization": loc,
            "profile": self.profile,
            "map_display": map_display(poses["map_pose"], loc, replaying),
            "trail": [] if indexing else [point for point, _ in self.trail],
            "partial_trail": [] if indexing else [i for i, (_, q) in enumerate(self.trail) if q == "partial"],
            "trial": self.slots.get("trial", (None, {}))[1],
            "mission": mission,
            "drop_window": self.drop_at is not None and now - self.drop_at < 1,
            "odom_link_lost": bool(
                self.boot
                and self.link_boot == self.boot
                and c.get("odom_link_age_ms") is None
                and (c.get("peer_mask") or 0) & 8
            ),
            "preparing": self.preparing_since is not None and 0 <= now - self.preparing_since < 4,
            "battery_latched": self.battery_latched,
            "physical_lost": physical["observed"] and not use_physical,
            "probe_pending": self.probe_pending,
            "ack_seen": self.ack_seen,
            "ack_timeout": self.ack_since is not None and now - self.ack_since > 0.4,
            "color_received": camera.get("color_received") if camera["fresh"] else None,
            "imu_valid": imu.get("valid") if imu["fresh"] else None,
        }
