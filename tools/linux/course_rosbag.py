#!/usr/bin/env python3
"""Convert recorded ODOM and optional raw LiDAR to course-localizer ROS topics."""

import argparse
import base64
import heapq
import json
import math
from pathlib import Path

import numpy as np
from builtin_interfaces.msg import Time
from rclpy.serialization import serialize_message
from rosbag2_py import ConverterOptions, SequentialWriter, StorageOptions, TopicMetadata
from sensor_msgs.msg import LaserScan
from swerve_localization.odom_bridge import convert


def stamp(ns):
    sec, nano = divmod(ns, 1_000_000_000)
    return Time(sec=sec, nanosec=nano)


def odom_rows(path, host_offset):
    base_capture = base_host = previous = generation = None
    with path.open() as stream:
        for line in stream:
            record = json.loads(line).get('odom_rec', {})
            if record.get('id') != '0x304':
                continue
            current = tuple(record[k] for k in ('boot', 'frame_epoch', 'config_revision'))
            explicit = record.get('received_monotonic_s')
            received = explicit if explicit is not None else record['host_s'] + host_offset
            if not math.isfinite(received):
                raise ValueError('nonfinite host receipt time')
            if generation is None:
                generation = current
                base_capture, base_host = record['capture_us'], received
            if generation != current or (previous is not None and record['capture_us'] <= previous):
                raise ValueError('split the replay into individual ODOM generations with monotonic capture time')
            previous = record['capture_us']
            capture = base_host + (previous - base_capture) / 1e6
            yield capture, '/odom/wheel_state', (record, received)
    if generation is None:
        raise ValueError('no ODOM_STATE samples')


def scan_rows(path):
    metadata = None
    previous = -math.inf
    with path.open() as stream:
        for line in stream:
            row = json.loads(line)
            if row.get('event') == 'lidar_start':
                metadata = row
            if 'ranges_mm' not in row:
                continue
            if metadata is None or not math.isfinite(row['t']) or row['t'] <= previous:
                raise ValueError('expected lidar_start metadata and strictly increasing LiDAR host time')
            previous = row['t']
            data = np.frombuffer(base64.b64decode(row['ranges_mm'], validate=True), dtype='<i2')
            if len(data) != metadata['n_ranges']:
                raise ValueError('LiDAR scan length differs from metadata')
            yield previous, '/scan', (metadata, data)
    if not math.isfinite(previous):
        raise ValueError('no raw LiDAR scans')


def scan_message(metadata, data, source_stamp):
    msg = LaserScan()
    msg.header.stamp, msg.header.frame_id = source_stamp, metadata['frame']
    msg.angle_min, msg.angle_increment = metadata['angle_min'], metadata['angle_increment']
    if metadata.get('ranges_frame') == 'level_laser' and metadata.get('mount_inverted'):
        msg.angle_min = metadata['raw_angle_min']
        data = data[::-1]
    msg.angle_max = msg.angle_min + (len(data) - 1) * msg.angle_increment
    msg.range_min, msg.range_max = metadata['range_min'], metadata['range_max']
    msg.scan_time = .025  # Historical Hokuyo captures did not log per-beam timing.
    msg.ranges = np.where(data < 0, np.inf, data / 1000.).tolist()
    return msg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('odom', type=Path)
    parser.add_argument('bag', type=Path)
    parser.add_argument('--lidar', type=Path)
    parser.add_argument('--odom-host-offset-s', type=float,
                        help='Offset for legacy ODOM host_s. Use 0 with recorded host receipt timestamps.')
    args = parser.parse_args()
    if args.lidar and (args.odom_host_offset_s is None or not math.isfinite(args.odom_host_offset_s)):
        parser.error('paired replay requires an explicit finite --odom-host-offset-s; use 0 only for shared clocks')
    odom = odom_rows(args.odom, args.odom_host_offset_s or 0.)
    rows = heapq.merge(odom, scan_rows(args.lidar)) if args.lidar else iter(odom)
    # Establish a synthetic ROS time base. Keep every relative acquisition time.
    first = next(rows)
    start = first[0]
    ns = lambda t: 1_000_000_000 + round((t - start) * 1e9)
    writer = SequentialWriter()
    writer.open(StorageOptions(uri=str(args.bag), storage_id='mcap'), ConverterOptions('cdr', 'cdr'))
    counts = {'/odom/wheel_state': 0, '/scan': 0}
    try:
        for i, (name, kind) in enumerate([
            ('/odom/wheel_state', 'swerve_interfaces/msg/WheelOdometryState'),
            ('/scan', 'sensor_msgs/msg/LaserScan'),
        ]):
            if name != '/scan' or args.lidar:
                writer.create_topic(TopicMetadata(id=i, name=name, type=kind, serialization_format='cdr'))
        for capture, topic, data in heapq.merge([first], rows):
            t = ns(capture)
            if topic == '/scan':
                msg = scan_message(*data, stamp(t))
            else:
                record, received = data
                msg = convert(record, stamp(t), stamp(ns(received)))
            writer.write(topic, serialize_message(msg), t)
            counts[topic] += 1
    finally:
        writer.close()
    print(counts)


if __name__ == '__main__':
    main()
