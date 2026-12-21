"""Read-only Pixel v1 telemetry with independent ROS subsystem freshness."""

import hashlib
import json
from collections import deque
import math
import threading
import time
from copy import deepcopy
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from diagnostic_msgs.msg import DiagnosticArray
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import String, UInt64MultiArray

from . import contract_msgs as cm
from . import qos, run

# Display expiry only. Chassis and battery follow the mobile v1 contract.
MAX_AGE_MS = {
    "odom": 100,
    "central": 100,
    "drive": 100,
    "upper": 100,
    "upper_dm": 150,
    "power": 1000,
    "localization": 250,
    "targets": 250,
    "diagnostics": 2000,
}


def _clean(value):
    """Detach input containers and replace non-JSON sensor values with null."""
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if hasattr(value, "tolist"):
        return _clean(value.tolist())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


# XY extents in metres from kantou_haru_robocon_2027.usda, Floor / Timber / Tape.
# Keep the installed monitor independent of the simulator and USD runtime.
TIMBER = [
    [0, .038, .038, 6.886], [6.962, .038, 7, 6.886],
    [0, 0, 7, .038], [0, 6.886, 7, 6.924],
]
for bottom, low, high, top in ((1, 1.038, 1.962, 2), (2.962, 3, 3.924, 3.962),
                               (4.924, 4.962, 5.886, 5.924)):
    TIMBER.extend([
        [1.962, bottom, 5.038, low], [1.962, high, 5.038, top],
        [1.962, low, 2, high], [5, low, 5.038, high],
    ])

FIELD = dict(width=7, height=6.924, timber=TIMBER, zones={
    "RedStart": [.038, 3.112, .738, 3.812], "RedBase": [1.612, 3.287, 1.962, 3.637],
    "BlueStart": [6.262, 3.112, 6.962, 3.812], "BlueBase": [5.038, 3.287, 5.388, 3.637],
})


def _pose(pose):
    q = pose.orientation
    yaw = math.atan2(2 * (q.w*q.z + q.x*q.y), 1 - 2 * (q.y*q.y + q.z*q.z))
    return dict(x=pose.position.x, y=pose.position.y, yaw_deg=math.degrees(yaw))


def _map_cache(grid=None):
    # Horizontal runs in cell coordinates. Apply origin and resolution in the viewer.
    occupied = None
    if grid is not None:
        info = grid.info
        width, height = info.width, info.height
        origin = _pose(info.origin)
        if (not width or not height or len(grid.data) != width * height
                or not math.isfinite(info.resolution) or info.resolution <= 0
                or not all(map(math.isfinite, origin.values()))):
            return None
        runs = []
        for y in range(height):
            start = None
            for x, value in enumerate(grid.data[y*width:(y+1)*width]):
                if value >= 50:
                    if start is None:
                        start = x
                elif start is not None:
                    runs.append([start, y, x-start])
                    start = None
            if start is not None:
                runs.append([start, y, width-start])
        occupied = dict(width=width, height=height, resolution=info.resolution,
                        origin=origin, runs=runs)
    body = json.dumps(dict(FIELD, grid=occupied), separators=(",", ":")).encode()
    return hashlib.sha256(body).hexdigest(), body


class MonitorStateStore:
    """Latest samples. The injected clock and source stamps share a time base."""

    def __init__(self, clock_ns=time.monotonic_ns):
        self._clock_ns = clock_ns
        self._lock = threading.Lock()
        self._samples = {}
        self._poses = {}
        self._trail = deque(maxlen=2000)
        self._map = _map_cache()

    def update_map(self, msg):
        cached = _map_cache(msg)
        if cached:
            with self._lock:
                self._map = cached

    def map_bytes(self):
        with self._lock:
            return self._map[1]

    def update_pose(self, name, pose, stamp):
        point = _pose(pose)
        if not all(map(math.isfinite, point.values())):
            return
        with self._lock:
            self._poses[name] = stamp, point
            if name != "localization_pose":
                return
            xy = [point["x"], point["y"]]
            if self._trail and stamp < self._last_stamp:
                self._trail.clear()
            if (not self._trail or stamp - self._last_stamp >= 100_000_000
                    or math.dist(xy, self._trail[-1]) >= .02):
                self._trail.append(xy)
                self._last_stamp = stamp

    def clear_trail(self):
        with self._lock:
            self._trail.clear()

    def field_snapshot(self):
        with self._lock:
            now = self._clock_ns()

            def fresh(samples, key, limit="localization"):
                stamp, value = samples.get(key, (now, None))
                return value if 0 <= now - stamp < MAX_AGE_MS[limit] * 10**6 else None

            status = fresh(self._samples, "localization")
            odom = fresh(self._samples, "odom", "odom")
            odom_pose = None
            if odom and all(odom.get(k) is not None for k in ("x_m", "y_m", "yaw_rad")):
                odom_pose = dict(x=odom["x_m"], y=odom["y_m"], yaw_deg=math.degrees(odom["yaw_rad"]))
            return dict(map_revision=self._map[0], trajectory=list(self._trail),
                        localization_pose=fresh(self._poses, "localization_pose"),
                        shadow_pose=fresh(self._poses, "shadow_pose"),
                        localization_status=status, odom_pose=odom_pose)

    def update(self, name, data, stamp_ns=None):
        if name not in MAX_AGE_MS:
            raise KeyError(name)
        stamp = self._clock_ns() if stamp_ns is None else stamp_ns
        sample = _clean(data)
        with self._lock:
            self._samples[name] = stamp, sample

    def snapshot(self):
        with self._lock:
            samples = self._samples.copy()
            now = self._clock_ns()
        result = {}
        for name, limit in MAX_AGE_MS.items():
            stamp, sample = samples.get(name, (None, {}))
            age = (now - stamp) // 10**6 if stamp is not None and now >= stamp else None
            fresh = age is not None and age < limit
            result[name] = dict(deepcopy(sample) if fresh else {}, fresh=fresh, age_ms=age)

        # Preserve the three mandatory wheel slots even before the first sample.
        drive, power = result["drive"], result["power"]
        wheels = []
        for i in range(3):
            wheel = {"unit": i + 1, "fresh": drive["fresh"], "age_ms": drive["age_ms"]}
            for key in (
                "steer_rad",
                "wheel_rad_s",
                "motor_current_a",
                "unit_state",
                "fault_code",
                "can_tec",
                "can_rec",
            ):
                values = drive.get(key, [])
                wheel[key] = values[i] if i < len(values) else None
            wheels.append(wheel)
        status = "streaming" if drive["fresh"] else "stale"
        return dict(
            result,
            version=1,
            source="dsd_ros2",
            mode="monitor",
            status="waiting" if drive["age_ms"] is None else status,
            central_boot=result["central"].get("boot_id"),
            wheels=wheels,
            chassis=result["odom"],
            battery={
                "supported": True,
                "fresh": power["fresh"],
                "age_ms": power["age_ms"],
                "voltage_v": power.get("battery_v"),
                "current_a": power.get("battery_a"),
            },
        )


def make_server(store, host="127.0.0.1", port=8780):
    """Bind without starting a thread, allowing callers to own shutdown."""

    class Handler(BaseHTTPRequestHandler):
        def parse_request(self):
            if not super().parse_request():
                return False
            if self.command == "GET" or (self.command == "POST" and self.path == "/api/field/clear"):
                return True
            self.send_response(405)
            self.send_header("Allow", "GET")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return False

        def do_POST(self):
            store.clear_trail()
            self._respond(b'{"ok":true}')

        def do_GET(self):
            if self.path == "/api/map":
                return self._respond(store.map_bytes())
            if self.path == "/api/field":
                return self._respond(json.dumps(store.field_snapshot(), allow_nan=False).encode())
            if self.path == "/api/v1/state":
                payload = store.snapshot()
            elif self.path == "/healthz":
                payload = {"ok": True}
            else:
                self.send_error(404)
                return
            body = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
            self._respond(body)

        def _respond(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)


def _stamp(msg):
    return Time.from_msg(msg.header.stamp).nanoseconds


def _state_data(msg):
    if isinstance(msg, String):
        return json.loads(msg.data)
    return dict(
        stamp_ns=_stamp(msg),
        **{key: getattr(msg, key) for key in msg.get_fields_and_field_types() if key != "header"},
    )


class MonitorApiNode(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_monitor_api", **kwargs)
        host = self.declare_parameter("host", "127.0.0.1").value
        port = self.declare_parameter("port", 8780).value
        self.store = MonitorStateStore(lambda: self.get_clock().now().nanoseconds)
        self.create_subscription(OccupancyGrid, "/map", self.store.update_map, qos.QOS_LATCHED)
        self.create_subscription(
            PoseWithCovarianceStamped, "/localization/pose",
            lambda m: self.store.update_pose("localization_pose", m.pose.pose, _stamp(m)), qos.QOS_EVENT,
        )
        self.create_subscription(
            PoseStamped, "/localization/shadow_pose",
            lambda m: self.store.update_pose("shadow_pose", m.pose, _stamp(m)), qos.QOS_EVENT,
        )
        self.create_subscription(Odometry, "/odom", self._odom, qos.QOS_STATE)
        self.create_subscription(UInt64MultiArray, "/central/state", self._central, qos.QOS_STATE)
        for name, msg_type in (
            ("drive", cm.drive_state_ros_type()),
            ("upper", cm.upper_state_ros_type()),
            ("power", cm.power_state_ros_type()),
        ):
            self.create_subscription(
                msg_type,
                "/state/" + name,
                lambda msg, key=name: self._sample(key, _state_data(msg)),
                qos.QOS_STATE,
            )
        self.create_subscription(
            cm.localization_status_ros_type(), "/localization/status", self._localization, qos.QOS_EVENT
        )
        self.create_subscription(
            cm.tracked_array_ros_type(), "/perception/targets", self._targets, qos.QOS_EVENT
        )
        self.create_subscription(DiagnosticArray, "/diagnostics", self._diagnostics, qos.QOS_EVENT)
        self.create_subscription(String, "/upper/ob_status", self._upper_dm, qos.QOS_STATE)
        self.server = make_server(self.store, host, port)
        self._thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)
        self._thread.start()

    def _sample(self, name, data):
        self.store.update(name, data, data["stamp_ns"])

    def _upper_dm(self, msg):
        try:
            sample=json.loads(msg.data)
            if isinstance(sample,dict) and type(sample.get("stamp_ns")) is int:
                self._sample("upper_dm",sample)
        except (ValueError, TypeError):
            return

    def _odom(self, msg):
        pose, twist = msg.pose.pose, msg.twist.twist
        self.store.update(
            "odom",
            {
                "x_m": pose.position.x,
                "y_m": pose.position.y,
                "yaw_rad": 2 * math.atan2(pose.orientation.z, pose.orientation.w),
                "vx_mps": twist.linear.x,
                "vy_mps": twist.linear.y,
                "omega_rad_s": twist.angular.z,
            },
            _stamp(msg),
        )

    def _central(self, msg):
        us, epoch, state, applied, stamp, boot = msg.data
        self.store.update(
            "central",
            {
                "central_time_us": us,
                "control_epoch": epoch,
                "op_state": state,
                "applied_chunk_seq": applied,
                "boot_id": boot,
            },
            stamp,
        )

    def _localization(self, msg):
        self._sample("localization", asdict(cm.decode_localization_status(msg)))

    def _targets(self, msg):
        self._sample("targets", asdict(cm.decode_tracked_array(msg)))

    def _diagnostics(self, msg):
        items = [
            {
                "name": s.name,
                "level": int.from_bytes(s.level, "little"),
                "message": s.message,
                "values": {kv.key: kv.value for kv in s.values},
            }
            for s in msg.status
        ]
        self.store.update("diagnostics", {"status": items}, _stamp(msg))

    def destroy_node(self):
        self.server.shutdown()
        self.server.server_close()
        self._thread.join()
        return super().destroy_node()


def main():
    run(MonitorApiNode)


if __name__ == "__main__":
    main()
