"""One ROS 2 MCAP writer per trial, plus the existing offline scorer inputs."""

import csv
import json
import math
import time
from collections import deque
from pathlib import Path

from diagnostic_msgs.msg import DiagnosticArray
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import CameraInfo, CompressedImage, Imu, JointState, LaserScan
from std_msgs.msg import String, UInt64MultiArray
from tf2_msgs.msg import TFMessage

from tools.trace_v3 import BurstLegIndex, burst_lines, summarize_bursts

from . import contract_msgs as cm
from . import qos, run
from .motor_currents import MotorCurrents

IMAGE = "/camera/image_raw/compressed"
CROSS = "/trial/cross"
SAMPLE = "/trial/sample"
COMPARISON = (IMAGE, "/scan", CROSS)
CONTROL = ("/odom", "/imu/data_raw", "/state/drive", SAMPLE)
TOPICS = {
    "/tf": TFMessage,
    "/tf_static": TFMessage,
    "/trial/usb": String,
    "/trial/system": String,
    "/odom": Odometry,
    "/imu/data_raw": Imu,
    "/scan": LaserScan,
    "/joint_states": JointState,
    "/diagnostics": DiagnosticArray,
    "/central/state": UInt64MultiArray,
    "/state/drive": cm.drive_state_ros_type(),
    "/state/motor_currents": MotorCurrents,
    "/state/current_burst": String,
    "/state/power": cm.power_state_ros_type(),
    IMAGE: CompressedImage,
    "/camera/camera_info": CameraInfo,
    CROSS: String,
    SAMPLE: String,
}


class TrialRecorder(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_trial_recorder", **kwargs)
        import rosbag2_py as bag

        self.folder = Path(self.declare_parameter("folder", "").value).expanduser()
        self.execute = self.declare_parameter("execute", False).value
        if self.declare_parameter("activate_urg", False).value:
            self.activate_driver()
        self.folder.mkdir(parents=True, exist_ok=False)
        (self.folder / "cam").mkdir()
        self.bag = bag.SequentialWriter()
        self.bag.open(
            bag.StorageOptions(uri=str(self.folder / "bag"), storage_id="mcap"),
            bag.ConverterOptions("cdr", "cdr"),
        )
        self.files = [
            (self.folder / name).open("x", buffering=1)
            for name in ("samples.jsonl", "lidar-raw.jsonl", "cam/tape_baseline.csv")
        ]
        self.csv = csv.writer(self.files[2])
        self.csv.writerow(
            [
                "host_mono_s",
                "detected",
                "cross_detected",
                "x_err_mm",
                "y_err_mm",
                "yaw_err_deg",
                "cross_yaw_deg",
                "used_lens_h_mm",
            ]
        )
        self.latest = {}
        self.comparison_gaps = []
        self.open_gaps = {}
        self.crosses = deque(maxlen=30)
        self.finished = False
        self.last_status = None
        self.stream_start = None
        self.opened = time.monotonic()
        self.ready = self.create_publisher(String, "/trial/recording", qos.QOS_STATE)
        for idx, (topic, cls) in enumerate(TOPICS.items(), 1):
            name = cls.__module__.split(".")[0] + "/msg/" + cls.__name__
            self.bag.create_topic(
                bag.TopicMetadata(id=idx, name=topic, type=name, serialization_format="cdr")
            )
            q = qos.QOS_SENSOR if topic in (IMAGE, "/camera/camera_info", "/scan") else qos.QOS_STATE
            if topic in ("/state/current_burst", "/trial/usb"):
                q = QoSProfile(depth=100)
            if topic == "/tf_static":
                q = QoSProfile(depth=5, durability=DurabilityPolicy.TRANSIENT_LOCAL)
            self.create_subscription(cls, topic, lambda raw, key=topic: self.record(key, raw), q, raw=True)
        self.system = self.create_publisher(String, "/trial/system", qos.QOS_STATE)
        self.create_timer(1.0, self.system_info)
        self.create_timer(0.1, self.health)
        self.get_logger().info(str(self.folder))

    def system_info(self):
        from tools.constants.robot_constants import (
            DRIVE,
            DRIVE_INSTALLATION,
            SAFETY_LIMITS,
        )
        from tools.tape_cycle import DISTANCE, RAMP, REST, SPEED

        info = dict(
            mono=time.monotonic(),
            cpu_ticks=Path("/proc/stat").read_text().splitlines()[0],
            mem=Path("/proc/meminfo").read_text().splitlines()[:3],
            load=Path("/proc/loadavg").read_text().strip(),
            drive=DRIVE,
            mounts=DRIVE_INSTALLATION,
            safety=SAFETY_LIMITS,
            speed=SPEED,
            distance=DISTANCE,
            ramp=RAMP,
            rest=REST,
        )
        self.system.publish(String(data=json.dumps(info)))

    def activate_driver(self):
        import rclpy
        from lifecycle_msgs.srv import ChangeState

        client = self.create_client(ChangeState, "/dsd_trial_urg/change_state")
        if not client.wait_for_service(timeout_sec=12):
            raise RuntimeError("LiDAR service unavailable")
        for key in (1, 3):
            request = ChangeState.Request()
            request.transition.id = key
            future = client.call_async(request)
            rclpy.spin_until_future_complete(self, future, timeout_sec=5)
            if not future.done() or not future.result().success:
                raise RuntimeError("LiDAR activation failed")

    def record(self, topic, raw):
        now = time.monotonic()
        ns = self.get_clock().now().nanoseconds
        self.bag.write(topic, raw, ns)
        if topic in (CROSS, SAMPLE, "/scan"):
            msg = deserialize_message(raw, TOPICS[topic])
            if topic == "/scan":
                if (
                    len(msg.ranges) != 1081
                    or abs(msg.angle_min + 0.75 * math.pi) > 1e-5
                    or abs(msg.angle_increment - math.pi / 720) > 1e-7
                ):
                    raise ValueError("Unexpected LiDAR geometry")
                stamp = msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec
                mm = [round(x * 1000) if msg.range_min <= x <= msg.range_max else 0 for x in msg.ranges]
                if not any(mm) or not 0 <= ns - stamp < 350_000_000:
                    return
                if topic not in self.latest:
                    print(
                        json.dumps(
                            {
                                "mount_inverted": True,
                                "ranges_order": "raw_sensor",
                                "angle_min": msg.angle_min,
                                "angle_increment": msg.angle_increment,
                            }
                        ),
                        file=self.files[1],
                    )
                print(
                    json.dumps({"t": now - (ns - stamp) * 1e-9, "stamp": stamp * 1e-9, "raw_ranges_mm": mm}),
                    file=self.files[1],
                )
            elif topic == CROSS:
                row = json.loads(msg.data)
                if not 0 <= ns - row["stamp_ns"] < 500_000_000:
                    return
                pose = row["tape_mm_deg"]
                t = now - (ns - row["stamp_ns"]) * 1e-9
                self.crosses.append((t, bool(pose)))
                self.csv.writerow([t, int(bool(pose)), int(bool(pose)), *(pose or [""] * 4), row["lens_mm"]])
            else:
                row = json.loads(msg.data)
                if row.get("run_id") != self.folder.name:
                    return
                self.sample(row)
        self.latest[topic] = now

    def sample(self, row):
        print(json.dumps(row, ensure_ascii=False), file=self.files[0])
        if self.finished or row["phase"] not in ("aborted", "complete"):
            return
        self.finished = True
        result = {
            "completed": row["phase"] == "complete",
            "off": row["off"],
            "windows": row["windows"],
            "leg_stops": row.get("leg_stops", {}),
            "error": row["error"],
            "first_stop": row.get("first_stop"),
            "comparison_gaps": self.comparison_gaps,
            "mask": row["mask"],
            "boot": row["boot"],
            "epoch": row["epoch"],
        }
        (self.folder / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
        if result["completed"] and result["off"]:
            from tools.vision.cross_score import score

            self.get_logger().info(json.dumps(score(self.folder)))
        else:
            self.get_logger().error(json.dumps(result, ensure_ascii=False))
        # Allow the final telemetry to arrive, then close the MCAP before launch shuts down.
        self.create_timer(0.5, self.context.try_shutdown)

    def health(self):
        now = time.monotonic()
        def stale(topic):
            return now - self.latest.get(topic, -math.inf) >= 0.45

        missing = [k for k in COMPARISON if stale(k)]
        control_missing = [k for k in CONTROL if stale(k)] if self.execute else []
        ok = not missing and not control_missing
        if self.execute and not self.finished:
            # Record observed outages, including ones that recover before scoring.
            for topic in COMPARISON:
                if topic not in missing:
                    if topic in self.open_gaps:
                        self.open_gaps.pop(topic)["recovered_at"] = now
                elif topic in self.latest and topic not in self.open_gaps:
                    gap = dict(topic=topic, last_rx=self.latest[topic], detected_at=now, recovered_at=None)
                    self.comparison_gaps.append(gap)
                    self.open_gaps[topic] = gap
        cross = sum(detected and now - t < 3 for t, detected in self.crosses) >= 20
        if not self.execute and not self.finished:
            if now - self.opened > 30:
                raise RuntimeError("センサー受信または十字検出が30秒以内に成立しません")
            if not ok or not cross:
                self.stream_start = None
            elif self.stream_start is None:
                self.stream_start = now
            elif now - self.stream_start > 4.0:
                from tools.vision.cross_score import check

                report = check(self.folder)
                (self.folder / "score.json").write_text(json.dumps(report, indent=2, allow_nan=False))
                self.get_logger().info(json.dumps(report))
                self.finished = True
                self.create_timer(0.5, self.context.try_shutdown)
        if self.last_status != (ok, cross):
            self.last_status = ok, cross
            self.get_logger().info(f"MCAP streams ready={ok}, start cross={cross}")
        self.ready.publish(
            String(data=json.dumps({
                "run_id": self.folder.name, "ok": ok, "mono": now, "cross": cross,
                "control_ok": self.execute and not control_missing,
                "control_missing": control_missing,
            }))
        )

    def verify_bag(self):
        import rosbag2_py as bag

        reader = bag.SequentialReader()
        reader.open(
            bag.StorageOptions(uri=str(self.folder / "bag"), storage_id="mcap"),
            bag.ConverterOptions("cdr", "cdr"),
        )
        counts = {}
        bursts = []
        index = BurstLegIndex()
        while reader.has_next():
            topic, raw, _ = reader.read_next()
            if self.execute and topic in ("/state/current_burst", "/trial/usb", SAMPLE):
                row = json.loads(deserialize_message(raw, String).data)
                if topic == "/state/current_burst":
                    bursts.append(row)
                elif topic == "/trial/usb":
                    index.usb(row)
                elif row.get("run_id") == self.folder.name:
                    index.sample(row)
            counts[topic] = counts.get(topic, 0) + 1
        expected = list(COMPARISON)
        optional = []
        if self.execute:
            expected.extend(CONTROL)
            optional = ["/trial/usb", "/state/power", "/state/motor_currents", "/state/current_burst"]
            stats = summarize_bursts(bursts, index)
            (self.folder / "burst_check.json").write_text(json.dumps(stats, indent=2))
            for line in burst_lines(stats):
                self.get_logger().info(line)
        missing = [k for k in expected if not counts.get(k)]
        (self.folder / "bag_check.json").write_text(
            json.dumps(
                {
                    "counts": counts,
                    "missing": missing,
                    "optional_missing": [k for k in optional if not counts.get(k)],
                },
                indent=2,
            )
        )
        if missing:
            raise RuntimeError(f"MCAP missing {missing}")

    def destroy_node(self):
        try:
            self.bag.close()
            if self.finished:
                self.verify_bag()
        finally:
            for stream in self.files:
                stream.close()
            super().destroy_node()


def main():
    run(TrialRecorder)
