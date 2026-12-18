"""Camera detector node: consumes /camera/image_raw + historical Z height/TF."""

from __future__ import annotations

from collections import deque
import math
from pathlib import Path

import numpy as np
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo, Image, JointState

from simulation.isaac_sim.perception import ak_camera
from tools.constants import camera_calibration as cam_cal
from tools.localization.lidar_objects import BALL_D, BASKET_D

from . import contract_msgs as cm
from . import frames, qos, run

BALL_CENTER_Z_M = BALL_D / 2.0
BASKET_RIM_Z_M = 0.330


def image_to_rgb(msg: Image) -> np.ndarray:
    arr = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.step)
    pixels = arr[:, : msg.width * 3].reshape(msg.height, msg.width, 3)
    if msg.encoding == "rgb8":
        return pixels
    if msg.encoding == "bgr8":
        return pixels[:, :, ::-1].copy()
    raise ValueError(f"unsupported image encoding: {msg.encoding}")


def project_pixel_to_plane_xy(
    cfg: dict,
    center_px: tuple[float, float],
    width: int,
    z_m: float,
    target_z_m: float,
    camera_xy_in_base: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float] | None:
    """Project an image pixel to a horizontal plane using Z-sweep calibrated world_slopes()."""
    native_w = cfg["native_resolution"][0]
    divisor = native_w / float(width)
    lens_z_m = cam_cal.camera_height_m(cfg, z_m)
    depth_m = lens_z_m - float(target_z_m)
    if depth_m <= 0.02:
        return None
    slopes = ak_camera.world_slopes(np.asarray(center_px, dtype=float), divisor=divisor)
    dx_cam = float(slopes[0]) * depth_m
    dy_cam = float(slopes[1]) * depth_m
    # Downward-looking rail frame (+image_x -> right, +image_y -> down) mapped to base_link XY
    return camera_xy_in_base[0] - dy_cam, camera_xy_in_base[1] - dx_cam


class JointHeightHistory:
    """Lookup historical Z/R/theta state at an image capture timestamp."""

    def __init__(self, maxlen: int = 300):
        self.samples: deque[tuple[int, float, float, float]] = deque(maxlen=maxlen)

    def add(self, stamp_ns: int, z_m: float, r_m: float, theta_rad: float) -> None:
        self.samples.append((int(stamp_ns), float(z_m), float(r_m), float(theta_rad)))

    def lookup(self, stamp_ns: int) -> tuple[float, float, float] | None:
        if not self.samples:
            return None
        if len(self.samples) == 1 or stamp_ns <= self.samples[0][0]:
            _, z, r, th = self.samples[0]
            return z, r, th
        if stamp_ns >= self.samples[-1][0]:
            _, z, r, th = self.samples[-1]
            return z, r, th
        prev = self.samples[0]
        for cur in self.samples:
            if cur[0] >= stamp_ns:
                dt = cur[0] - prev[0]
                alpha = 0.0 if dt <= 0 else (stamp_ns - prev[0]) / dt
                return (
                    prev[1] + alpha * (cur[1] - prev[1]),
                    prev[2] + alpha * (cur[2] - prev[2]),
                    prev[3] + alpha * (cur[3] - prev[3]),
                )
            prev = cur
        _, z, r, th = self.samples[-1]
        return z, r, th


def detect_rgb_objects(
    cfg: dict,
    rgb: np.ndarray,
    stamp_ns: int,
    *,
    z_m: float = 0.3595,
    camera_xy_in_base: tuple[float, float] = (0.0, 0.0),
    detect_basket: bool = True,
) -> cm.DetectedObjectArrayData:
    """Run supply-ball and optional basket-rim detection and project to base_link."""
    from simulation.isaac_sim.perception.circle_detector import detect_basket_rim, detect_supply_balls

    h, w = rgb.shape[:2]
    objects: list[cm.DetectedObjectData] = []
    for ball in detect_supply_balls(rgb, min_diameter=max(8, int(round(12 * w / 2688.0)))):
        cx, cy = ball["center_px"]
        xy = project_pixel_to_plane_xy(cfg, (cx, cy), w, z_m, BALL_CENTER_Z_M, camera_xy_in_base)
        if xy is None:
            continue
        color_code = cm.COLOR_RED if ball["color"] == "red" else cm.COLOR_BLUE
        sigma = 0.008
        objects.append(
            cm.DetectedObjectData(
                kind=cm.KIND_BALL,
                color=color_code,
                source=cm.SOURCE_CAMERA,
                x=xy[0],
                y=xy[1],
                z=BALL_CENTER_Z_M,
                radius_m=BALL_D / 2.0,
                fit_rms_m=0.003,
                confidence=float(np.clip(ball.get("circularity", 0.85), 0.1, 1.0)),
                support_count=int(ball.get("area_px", 0)),
                xy_covariance=(sigma**2, 0.0, 0.0, sigma**2),
            )
        )

    if detect_basket:
        rim = detect_basket_rim(rgb)
        if rim is not None:
            xy = project_pixel_to_plane_xy(
                cfg, tuple(rim["center_px"]), w, z_m, BASKET_RIM_Z_M, camera_xy_in_base
            )
            if xy is not None:
                sigma = 0.012
                objects.append(
                    cm.DetectedObjectData(
                        kind=cm.KIND_BASKET,
                        color=cm.COLOR_UNKNOWN,
                        source=cm.SOURCE_CAMERA,
                        x=xy[0],
                        y=xy[1],
                        z=BASKET_RIM_Z_M,
                        radius_m=BASKET_D / 2.0,
                        fit_rms_m=float(rim.get("arc_mean_error_px", 0.0)) * 1e-3,
                        confidence=0.85,
                        support_count=int(round(rim.get("arc_span_px", 0.0))),
                        xy_covariance=(sigma**2, 0.0, 0.0, sigma**2),
                    )
                )

    return cm.DetectedObjectArrayData(stamp_ns=stamp_ns, frame_id="base_link", objects=objects)


class CameraDetector(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_camera_detector", **kwargs)
        cal_path = self.declare_parameter("calibration_path", str(cam_cal.SOURCE)).value
        self.cfg = cam_cal.load(Path(cal_path))
        self.detect_basket = bool(self.declare_parameter("detect_basket", True).value)
        self.default_z_m = float(
            self.declare_parameter("default_z_m", self.cfg["extrinsics"]["z_sweep_2026_12_16"]["z_max_m"]).value
        )
        self.joints = JointHeightHistory()
        self.last_info: CameraInfo | None = None
        self.pub = self.create_publisher(
            cm.detected_array_ros_type(), "/perception/camera_detections", qos.QOS_EVENT
        )
        self.create_subscription(Image, "/camera/image_raw", self._on_image, qos.QOS_IMAGE)
        self.create_subscription(CameraInfo, "/camera/camera_info", self._on_info, qos.QOS_IMAGE)
        self.create_subscription(JointState, "/joint_states", self._on_joints, qos.QOS_STATE)

    def _on_info(self, msg: CameraInfo) -> None:
        self.last_info = msg

    def _on_joints(self, msg: JointState) -> None:
        p = dict(zip(msg.name, msg.position))
        if all(k in p for k in ("z_link", "r_link", "link", "gripper_link")):
            z_m, r_m, theta_rad, _ = frames.upper_urdf_joints_to_si(
                p["z_link"], p["r_link"], p["link"], p["gripper_link"]
            )
            self.joints.add(Time.from_msg(msg.header.stamp).nanoseconds, z_m, r_m, theta_rad)

    def _on_image(self, msg: Image) -> None:
        stamp_ns = Time.from_msg(msg.header.stamp).nanoseconds
        state = self.joints.lookup(stamp_ns)
        z_m = state[0] if state is not None else self.default_z_m
        # Approximate planar camera offset from R/theta if available (refined once R-offset verified).
        cam_xy = (0.0, 0.0)
        if state is not None:
            _, r_m, theta_rad = state
            cam_xy = (r_m * math.cos(theta_rad), r_m * math.sin(theta_rad))
        rgb = image_to_rgb(msg)
        detections = detect_rgb_objects(
            self.cfg,
            rgb,
            stamp_ns,
            z_m=z_m,
            camera_xy_in_base=cam_xy,
            detect_basket=self.detect_basket,
        )
        self.pub.publish(cm.encode_detected_array(detections))


def main():
    run(CameraDetector)


if __name__ == "__main__":
    main()
