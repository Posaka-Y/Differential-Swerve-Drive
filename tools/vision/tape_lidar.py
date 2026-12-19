"""Record original, inverted URG scans on the same monotonic clock as the tape camera."""

import argparse
import json
import math
import os
import signal
import subprocess
import time
from pathlib import Path

import rclpy
from lifecycle_msgs.srv import ChangeState
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan


def record(folder, seconds):
    driver = Path(os.environ["DSD_URG_DRIVER"])
    rclpy.init()
    node = rclpy.create_node("tape_scan_logger")
    with (
        (folder / "urg.log").open("x") as log,
        (folder / "lidar-raw.jsonl").open("x", buffering=1) as f,
    ):
        proc = subprocess.Popen(
            [
                str(driver),
                "--ros-args",
                "-r",
                "__node:=cross_urg",
                "-r",
                "scan:=cross_scan",
                "-p",
                "serial_port:=/dev/dsd-lidar",
                "-p",
                "angle_min:=-2.356194490192345",
                "-p",
                "angle_max:=2.356194490192345",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            client = node.create_client(ChangeState, "/cross_urg/change_state")
            if not client.wait_for_service(timeout_sec=6):
                raise RuntimeError("URG service unavailable")
            times = []

            def scan(m):
                now = time.monotonic()
                if (
                    len(m.ranges) != 1081
                    or abs(m.angle_min + math.pi * 0.75) > 1e-5
                    or abs(m.angle_increment - math.pi / 720) > 1e-7
                ):
                    raise ValueError("Expected 1081 rays over 270 degrees")
                if not times:
                    print(
                        json.dumps(
                            {
                                "mount_inverted": True,
                                "ranges_order": "raw_sensor",
                                "angle_min": m.angle_min,
                                "angle_increment": m.angle_increment,
                            }
                        ),
                        file=f,
                    )
                stamp = m.header.stamp.sec + m.header.stamp.nanosec * 1e-9
                ranges = [
                    round(x * 1000) if m.range_min <= x <= m.range_max else 0
                    for x in m.ranges
                ]
                if not any(ranges):
                    raise ValueError("Empty scan")
                times.append(now)
                print(
                    json.dumps(
                        {
                            "t": now,
                            "stamp": stamp,
                            "sensor_ms": round(stamp * 1000),
                            "raw_ranges_mm": ranges,
                        },
                        separators=(",", ":"),
                    ),
                    file=f,
                )
                if len(times) == 20:
                    print(
                        "LiDAR ready",
                        len(ranges),
                        "beams",
                        round(19 / (now - times[0]), 1),
                        "Hz",
                        flush=True,
                    )

            node.create_subscription(
                LaserScan, "/cross_scan", scan, qos_profile_sensor_data
            )
            for key in (1, 3):
                request = ChangeState.Request()
                request.transition.id = key
                result = client.call_async(request)
                rclpy.spin_until_future_complete(node, result, timeout_sec=4)
                if not result.done() or not result.result().success:
                    raise RuntimeError(f"URG transition {key} failed")
            start = time.monotonic()
            while rclpy.ok() and (not seconds or time.monotonic() - start < seconds):
                rclpy.spin_once(node, timeout_sec=0.1)
                if (
                    proc.poll() is not None
                    or time.monotonic() - (times[-1] if times else start) > 2
                ):
                    raise RuntimeError("LiDAR stopped")
        except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
            pass
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            node.destroy_node()
            rclpy.try_shutdown()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--seconds", type=float, default=0)
    args = ap.parse_args()
    record(args.folder, args.seconds)
