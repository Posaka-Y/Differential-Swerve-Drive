#!/usr/bin/env python3
"""Convert one Central V2 odometry log to a ROS 2 Jazzy MCAP replay bag."""

import argparse
import json
import math
from pathlib import Path

from nav_msgs.msg import Odometry
from rclpy.serialization import serialize_message
from rosbag2_py import ConverterOptions, SequentialWriter, StorageOptions, TopicMetadata

TOPIC = "/odom/replay"
REQUIRED_VALIDITY = 0x3F
# The source has no covariance for these estimates. Use a large diagonal
# for the replay display, including unobserved z, roll and pitch.
REPLAY_VARIANCE = 1e6


def read_poses(path):
    poses = []
    generation = None
    previous_us = -1
    skipped = 0
    with path.open() as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                record = json.loads(line).get("odom_rec")
                if not record or record["id"] != "0x304":
                    continue
                value = record["value"]
                if value["validity"] & REQUIRED_VALIDITY != REQUIRED_VALIDITY:
                    skipped += 1
                    continue
                current = (record["boot"], record["frame_epoch"], record["config_revision"])
                if generation is not None and current != generation:
                    raise ValueError("ODOM boot, frame epoch or configuration changed")
                capture_us = record["capture_us"]
                if not isinstance(capture_us, int) or capture_us <= previous_us:
                    raise ValueError("ODOM capture clock is not strictly increasing")
                x, y, yaw, vx, vy, rate = (
                    value[key] for key in ("x_mm", "y_mm", "yaw_deg", "vx_mps", "vy_mps", "yaw_degps")
                )
                if not all(map(math.isfinite, (x, y, yaw, vx, vy, rate))):
                    raise ValueError("ODOM pose or velocity is non-finite")
            except (KeyError, AttributeError, TypeError, ValueError) as exc:
                raise ValueError(f"{path}:{line_number}: {exc}") from exc
            generation = current
            previous_us = capture_us
            poses.append((capture_us, x / 1000, y / 1000, math.radians(yaw),
                          vx, vy, math.radians(rate)))
    if not poses:
        raise ValueError("No valid ODOM_STATE (0x304) samples")
    return poses, skipped


def odometry(stamp_ns, x, y, yaw, vx, vy, rate):
    message = Odometry()
    message.header.stamp.sec, message.header.stamp.nanosec = divmod(stamp_ns, 1_000_000_000)
    message.header.frame_id = "odom_replay"
    message.child_frame_id = "base_link_replay"
    message.pose.pose.position.x = x
    message.pose.pose.position.y = y
    message.pose.pose.orientation.z = math.sin(yaw / 2)
    message.pose.pose.orientation.w = math.cos(yaw / 2)
    message.twist.twist.linear.x = vx
    message.twist.twist.linear.y = vy
    message.twist.twist.angular.z = rate
    covariance = [REPLAY_VARIANCE if i % 7 == 0 else 0.0 for i in range(36)]
    message.pose.covariance = covariance
    message.twist.covariance = covariance
    return message


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSONL from odom_capture.py or canable_rc.py")
    parser.add_argument("output", type=Path, help="New bag directory")
    args = parser.parse_args()
    try:
        poses, skipped = read_poses(args.input)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    writer = SequentialWriter()
    writer.open(StorageOptions(uri=str(args.output), storage_id="mcap"),
                ConverterOptions(input_serialization_format="cdr", output_serialization_format="cdr"))
    try:
        writer.create_topic(TopicMetadata(id=0, name=TOPIC, type="nav_msgs/msg/Odometry",
                                          serialization_format="cdr"))
        start_us = poses[0][0]
        for capture_us, *values in poses:
            stamp_ns = 1_000_000_000 + (capture_us - start_us) * 1000
            writer.write(TOPIC, serialize_message(odometry(stamp_ns, *values)), stamp_ns)
    finally:
        writer.close()
    print(f"{TOPIC}: {len(poses)} samples, {(poses[-1][0] - start_us) / 1e6:.3f} s, "
          f"{skipped} invalid samples skipped")


if __name__ == "__main__":
    main()
