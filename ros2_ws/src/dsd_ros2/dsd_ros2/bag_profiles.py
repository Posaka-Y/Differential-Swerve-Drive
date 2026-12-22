"""rosbag2 MCAP recording profiles (ROS2_NODE_CONTRACT_V3 section 9.2).

Never use `ros2 bag record -a`: raw 2688x1520 camera images (~360 MB/s) saturate
mini PC disk I/O and DDS.
"""

from __future__ import annotations

CONTROL_TOPICS = (
    "/odom",
    "/tf",
    "/tf_static",
    "/scan",
    "/imu/data_raw",
    "/joint_states",
    "/central/state",
    "/state/drive",
    "/sysid/telemetry",
    "/state/upper",
    "/state/power",
    "/localization/pose",
    "/localization/shadow_pose",
    "/localization/status",
    "/perception/lidar_detections",
    "/perception/camera_detections",
    "/perception/targets",
    "/diagnostics",
    "/cmd/mode_req",
    "/trial/status",
    "/state/polarity_ack",
    "/cmd/polarity_mask",
    "/cmd/probe_twist",
    "/cmd/trajectory_chunk",
    "/cmd/upper_goal",
)

VISION_TOPICS = CONTROL_TOPICS + (
    "/camera/image_raw/compressed",
    "/camera/camera_info",
)

CALIB_TOPICS = (
    "/camera/image_raw",
    "/camera/camera_info",
    "/joint_states",
    "/tf",
    "/tf_static",
)

BAG_PROFILES: dict[str, tuple[str, ...]] = {
    "off": (),
    "control": CONTROL_TOPICS,
    "vision": VISION_TOPICS,
    "calib": CALIB_TOPICS,
}


def bag_record_cmd(profile: str) -> list[str] | None:
    """Return `ros2 bag record` argv for a named profile, or None when 'off'."""
    if profile not in BAG_PROFILES:
        raise ValueError(f"unknown bag_profile: {profile}")
    topics = BAG_PROFILES[profile]
    if not topics:
        return None
    return ["ros2", "bag", "record", "-s", "mcap", *topics]
