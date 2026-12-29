"""Single-source frame, LiDAR rotation, camera TF, and upper-body SI conversions."""

from __future__ import annotations

import math

import numpy as np
from geometry_msgs.msg import Quaternion
from scipy.spatial.transform import Rotation

from tools.constants import camera_calibration as cam_cal
from tools.constants.robot_constants import ODOMETRY, UPPER_BODY

from . import transform

# Standard REP-103 camera_link (+X fwd, +Y left, +Z up) -> camera_optical_frame (+Z fwd, +X right, +Y down)
R_OPTICAL_TO_CAMERA = np.array(
    [
        [0.0, 0.0, 1.0],
        [-1.0, 0.0, 0.0],
        [0.0, -1.0, 0.0],
    ],
    dtype=float,
)


def upper_fw_to_si(z_mm: float, r_mm: float, theta_deg: float, grip: int) -> tuple[float, float, float, int]:
    """Convert firmware upper-body telemetry (mm, mm, deg, grip) to SI (m, m, rad, grip)."""
    return z_mm * 1e-3, r_mm * 1e-3, math.radians(theta_deg), int(grip)


def upper_si_to_fw(z_m: float, r_m: float, theta_rad: float, grip: int) -> tuple[float, float, float, int]:
    """Convert SI upper-body goal (m, m, rad, grip) to firmware units (mm, mm, deg, grip)."""
    return z_m * 1e3, r_m * 1e3, math.degrees(theta_rad), int(grip)


def upper_si_to_urdf_joints(z_m: float, r_m: float, theta_rad: float, grip: int) -> list[float]:
    """Map SI upper-body state to URDF JointState positions [z_link, r_link, link, gripper_link]."""
    r_sum = sum(UPPER_BODY["urdf_limits"]["r_m"])
    return [
        float(z_m),
        float(r_sum - r_m),
        float(theta_rad),
        float(UPPER_BODY["gripper_open_m"]) if int(grip) == 2 else 0.0,
    ]


def upper_urdf_joints_to_si(
    z_urdf: float, r_urdf: float, theta_rad: float, gripper_m: float
) -> tuple[float, float, float, int]:
    """Inverse of upper_si_to_urdf_joints."""
    r_sum = sum(UPPER_BODY["urdf_limits"]["r_m"])
    grip = 2 if abs(gripper_m) > 1e-4 else 1
    return float(z_urdf), float(r_sum - r_urdf), float(theta_rad), grip


def lidar_mount() -> tuple[np.ndarray, np.ndarray]:
    """Return (xyz_m, rotation_to_base 3x3) for lidar_link from robot_constants."""
    m = ODOMETRY["lidar_link"]
    return np.asarray(m["xyz_m"], dtype=float), np.asarray(m["rotation_to_base"], dtype=float)


def lidar_scan_angles_to_base(angle_min: float, angle_increment: float) -> tuple[float, float]:
    """Project planar scan angle parameters from lidar_link into base_link using rotation_to_base."""
    _, rot = lidar_mount()
    # Map unit rays at angle=0 and angle=angle_increment through rotation_to_base into base_link XY.
    v0 = rot @ np.array([math.cos(angle_min), math.sin(angle_min), 0.0])
    v1 = rot @ np.array([math.cos(angle_min + angle_increment), math.sin(angle_min + angle_increment), 0.0])
    a0 = math.atan2(v0[1], v0[0])
    a1 = math.atan2(v1[1], v1[0])
    da = (a1 - a0 + math.pi) % math.tau - math.pi
    return a0, da


def lidar_points_to_base_xy(x_lidar: np.ndarray, y_lidar: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Transform 2D points (x, y, 0) in lidar_link into base_link XY using robot_constants."""
    xyz, rot = lidar_mount()
    pts = np.stack([np.asarray(x_lidar, dtype=float), np.asarray(y_lidar, dtype=float), np.zeros_like(x_lidar)], axis=-1)
    base = pts @ rot.T + xyz
    return base[..., 0], base[..., 1]


def static_sensor_transforms(stamp, *, include_camera: bool = True):
    """Build static TransformStamped list for imu_link, lidar_link, and camera frames."""
    mounts = []
    for name in ("imu_link", "lidar_link"):
        mount = ODOMETRY[name]
        x, y, z, w = Rotation.from_matrix(mount["rotation_to_base"]).as_quat()
        mounts.append(
            transform(
                stamp,
                "base_link",
                name,
                mount["xyz_m"],
                Quaternion(x=x, y=y, z=z, w=w),
            )
        )
    if include_camera:
        cfg = cam_cal.load()
        frames = cfg["frames"]
        cad = cfg["extrinsics"]["mount_to_parent_cad"]
        # config stores USD camera basis (optical -Z, up +Y); convert to REP-103 camera_link (+X fwd, +Z up)
        r_usd = np.asarray(cad["rotation_to_parent"], dtype=float)
        r_cam_to_parent = r_usd @ np.diag([1.0, -1.0, -1.0]) @ R_OPTICAL_TO_CAMERA.T
        cx, cy, cz, cw = Rotation.from_matrix(r_cam_to_parent).as_quat()
        mounts.append(
            transform(
                stamp,
                frames["parent_frame"],
                frames["camera_frame"],
                cad["xyz_m"],
                Quaternion(x=cx, y=cy, z=cz, w=cw),
            )
        )
        ox, oy, oz, ow = Rotation.from_matrix(R_OPTICAL_TO_CAMERA).as_quat()
        mounts.append(
            transform(
                stamp,
                frames["camera_frame"],
                frames["optical_frame"],
                (0.0, 0.0, 0.0),
                Quaternion(x=ox, y=oy, z=oz, w=ow),
            )
        )
    return mounts
