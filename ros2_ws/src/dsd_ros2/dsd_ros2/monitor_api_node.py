"""Read-only Pixel v1 telemetry with independent ROS subsystem freshness."""

import json
import math
import threading
import time
from copy import deepcopy
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from diagnostic_msgs.msg import DiagnosticArray
from nav_msgs.msg import Odometry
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


class MonitorStateStore:
    """Latest samples. The injected clock and source stamps share a time base."""

    def __init__(self, clock_ns=time.monotonic_ns):
        self._clock_ns = clock_ns
        self._lock = threading.Lock()
        self._samples = {}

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
            if self.command == "GET":
                return True
            self.send_response(405)
            self.send_header("Allow", "GET")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return False

        def do_GET(self):
            if self.path == "/api/v1/state":
                payload = store.snapshot()
            elif self.path == "/healthz":
                payload = {"ok": True}
            else:
                self.send_error(404)
                return
            body = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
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
