#!/usr/bin/env python3
"""Serve a local planar scan viewer using Hokuyo USB or ROS 2 LaserScan."""

import argparse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import signal
import threading
import time


USB_PORT = "/dev/serial/by-id/usb-Hokuyo_Data_Flex_for_USB_URG-Series_USB_Driver-if00"
ASSETS = Path(__file__).with_suffix("")
STALE_SECONDS = 1.0


from lidar_mount import level_scan


class ScanState:
    def __init__(self, source, inverted=True):
        self.inverted = inverted
        self.source = source
        self.lock = threading.Lock()
        self.arrivals = deque(maxlen=41)
        self.scan = None
        self.error = None
        self.sequence = 0

    def update(self, frame_id, angle_min, angle_increment, range_min, range_max, ranges):
        if not all(map(math.isfinite, (angle_min, angle_increment, range_min, range_max))):
            raise ValueError("Invalid LaserScan metadata")
        if angle_increment == 0 or not 0 <= range_min < range_max:
            raise ValueError("Invalid LaserScan limits")
        angle_min, ranges = level_scan(angle_min, angle_increment, list(ranges), self.inverted)
        scan = {
            "ranges_frame": "level_laser",
            "mount_inverted": self.inverted,
            "frame_id": frame_id,
            "angle_min": angle_min,
            "angle_increment": angle_increment,
            "range_min": range_min,
            "range_max": range_max,
            "ranges": [r if range_min <= r <= range_max else None for r in ranges],
        }
        now = time.monotonic()
        with self.lock:
            if self.arrivals and now - self.arrivals[-1] > STALE_SECONDS:
                self.arrivals.clear()
            self.arrivals.append(now)
            self.sequence += 1
            self.scan = scan

    def snapshot(self):
        with self.lock:
            age = time.monotonic() - self.arrivals[-1] if self.arrivals else None
            fresh = age is not None and age <= STALE_SECONDS and not self.error
            hz = None
            if fresh and len(self.arrivals) > 1:
                hz = (len(self.arrivals) - 1) / (self.arrivals[-1] - self.arrivals[0])
            return {
                "source": self.source,
                "scan": self.scan if fresh else None,
                "sequence": self.sequence,
                "age_ms": round(age * 1000) if age is not None else None,
                "received_monotonic_s": self.arrivals[-1] if age is not None else None,
                "hz": hz,
                "error": self.error,
            }


def scip_block(port):
    lines = []
    while True:
        line = port.read_until(size=128)
        if line == b"\n":
            return lines
        if not line.endswith(b"\n"):
            raise TimeoutError("Incomplete SCIP response")
        if len(lines) >= 256:
            raise ValueError("Oversized SCIP response")
        lines.append(line[:-1])


def checked(line):
    if not line or (sum(line[:-1]) & 63) + 48 != line[-1]:
        raise ValueError("SCIP checksum mismatch")
    return line[:-1]


def scip_command(port, cmd, accepted=(b"00",)):
    port.write(cmd + b"\n")
    # QT can arrive behind scans that the sensor has already sent.
    for _ in range(50):
        echo, status, *data = scip_block(port)
        if echo == cmd:
            status = checked(status)
            if status not in accepted:
                raise ValueError(f"{cmd.decode()} returned {status.decode()}")
            return data
        if cmd != b"QT":
            raise ValueError(f"Unexpected SCIP echo for {cmd.decode()}")
    raise TimeoutError("QT acknowledgement missing")


def usb_scan(state, stop, device):
    import serial

    with serial.Serial(device, 115200, timeout=0.6, write_timeout=0.6, exclusive=True) as port:
        port.reset_input_buffer()
        # Verify the model before issuing any measurement commands.
        version = scip_command(port, b"VV")
        if not any(line.startswith(b"PROD:") and line[:-1].endswith(b" UTM-30LX;")
                   for line in version):
            raise ValueError("USB device is not a Hokuyo UTM-30LX")
        try:
            scip_command(port, b"BM", (b"00", b"02"))
            start, end, count = 0, 1080, 99
            command = f"MD{start:04d}{end:04d}010{count:02d}".encode()
            increment = math.tau / 1440
            while not stop.is_set():
                scip_command(port, command)
                for _ in range(count):
                    if stop.is_set():
                        return
                    echo, status, stamp, *lines = scip_block(port)
                    if echo[:-2] != command[:-2] or checked(status) != b"99":
                        raise ValueError("Unexpected SCIP scan response")
                    if len(checked(stamp)) != 4:
                        raise ValueError("Invalid SCIP timestamp")
                    raw = bytes(c - 48 for line in lines for c in checked(line))
                    if len(raw) != 3 * (end - start + 1) or any(c > 63 for c in raw):
                        raise ValueError("Invalid SCIP range data")
                    ranges = ((a * 4096 + b * 64 + c) / 1000
                              for a, b, c in zip(raw[::3], raw[1::3], raw[2::3]))
                    state.update("laser", -540 * increment, increment, 0.023, 30.0, ranges)
        finally:
            scip_command(port, b"QT")


def ros_scan(state, stop, topic):
    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from rclpy.signals import SignalHandlerOptions
    from sensor_msgs.msg import LaserScan

    def receive(scan):
        try:
            state.update(scan.header.frame_id, scan.angle_min, scan.angle_increment,
                         scan.range_min, scan.range_max, scan.ranges)
        except ValueError as exc:
            node.get_logger().warning(str(exc), throttle_duration_sec=2.0)

    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    try:
        node = rclpy.create_node("swerve_lidar_viewer")
        try:
            node.create_subscription(LaserScan, topic, receive, qos_profile_sensor_data)
            while not stop.is_set() and rclpy.ok():
                rclpy.spin_once(node, timeout_sec=0.2)
        finally:
            node.destroy_node()
    finally:
        rclpy.try_shutdown()


def serve(state, port):
    assets = {
        "/": ("text/html; charset=utf-8", (ASSETS / "index.html").read_bytes()),
        "/viewer.js": ("text/javascript; charset=utf-8", (ASSETS / "viewer.js").read_bytes()),
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/scan":
                content_type = "application/json"
                body = json.dumps(state.snapshot(), allow_nan=False, separators=(",", ":")).encode()
            elif self.path in assets:
                content_type, body = assets[self.path]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upright", action="store_true", help="upright laser or pre-leveled input")
    parser.add_argument("--source", choices=("usb", "ros"), default="usb")
    parser.add_argument("--device", default=USB_PORT, help="Hokuyo serial path")
    parser.add_argument("--topic", default="/scan", help="ROS 2 LaserScan topic")
    parser.add_argument("--port", type=int, default=8766, help="Local HTTP port")
    args = parser.parse_args()
    usb = args.source == "usb"
    state = ScanState("Hokuyo USB" if usb else f"ROS 2 · {args.topic}", inverted=not args.upright)
    stop = threading.Event()

    def read():
        try:
            if usb:
                usb_scan(state, stop, args.device)
            else:
                ros_scan(state, stop, args.topic)
        except Exception as exc:
            with state.lock:
                state.error = str(exc)
            print(f"LiDAR: {exc}", flush=True)

    def interrupt(*_):
        stop.set()

    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    with serve(state, args.port) as server:
        server.timeout = 0.2
        worker = threading.Thread(target=read)
        worker.start()
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            while not stop.is_set():
                server.handle_request()
        finally:
            stop.set()
            worker.join()


if __name__ == "__main__":
    main()
