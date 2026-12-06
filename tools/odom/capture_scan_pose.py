"""Record ROS LaserScan and F405 bench CAN on the same host performance clock."""
import argparse
import base64
import json
import math
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from can_viewer import acquire


class CaptureStatus:
    def __init__(self):
        self.pose_start = self.pose_end = None
        self.summary = {}

    def put(self, event):
        if event.get('id') == '0x304':
            if self.pose_start is None:
                self.pose_start = event['host_s']
            self.pose_end = event['host_s']
        if 'finished' in event:
            self.summary = event['finished']


def capture(node, args):
    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from rclpy.serialization import serialize_message
    from sensor_msgs.msg import LaserScan

    args.output.mkdir(parents=True, exist_ok=False)
    status = CaptureStatus()
    stop = threading.Event()
    can_args = SimpleNamespace(**dict(vars(args), output=args.output/'can', raw_imu_hz=10))
    worker = threading.Thread(target=acquire, args=(can_args, status, stop))
    scan_receipts = []
    with (args.output/'scans.jsonl').open('x') as stream:
        def receive(scan):
            before = time.perf_counter_ns()
            ros_now = node.get_clock().now().nanoseconds
            after = time.perf_counter_ns()
            stamp = scan.header.stamp
            row = dict(host_perf_ns=before, ros_now_ns=ros_now, host_after_clock_ns=after,
                       header_ns=stamp.sec*10**9+stamp.nanosec, frame_id=scan.header.frame_id,
                       rays=len(scan.ranges), time_increment_s=scan.time_increment,
                       cdr_b64=base64.b64encode(serialize_message(scan)).decode('ascii'))
            stream.write(json.dumps(row)+'\n')
            scan_receipts.append(before*1e-9)

        sub = node.create_subscription(LaserScan, args.topic, receive, qos_profile_sensor_data)
        worker.start()
        try:
            while rclpy.ok() and worker.is_alive():
                rclpy.spin_once(node, timeout_sec=.05)
        finally:
            stop.set()
            worker.join()
            node.destroy_subscription(sub)
    overlapping = sum(status.pose_start <= t <= status.pose_end for t in scan_receipts
                      if status.pose_start is not None)
    summary = dict(topic=args.topic, scans=len(scan_receipts), scans_between_pose_receipts=overlapping,
                   pose_samples=status.summary.get('samples', {}).get('0x304', 0),
                   can_failure=status.summary.get('failure'), use_sim_time=node.get_parameter('use_sim_time').value,
                   capture_clocks_synchronized=False)
    (args.output/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    return summary


if __name__ == '__main__':
    import rclpy
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seconds', type=float, required=True)
    parser.add_argument('--port', required=True, help='F405 sensor-bus CANable serial port')
    parser.add_argument('--topic', default='/scan')
    args = parser.parse_args()
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error('Duration must be positive and finite')
    args.interface, args.serial = 'slcan', None
    rclpy.init()
    node = rclpy.create_node('f405_scan_capture')
    try:
        summary = capture(node, args)
        print(json.dumps(summary))
        if summary['can_failure'] or not summary['scans_between_pose_receipts']:
            raise SystemExit(1)
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
