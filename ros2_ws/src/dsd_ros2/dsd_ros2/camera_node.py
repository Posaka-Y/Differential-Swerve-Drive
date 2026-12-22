"""OV4689 camera driver node (driver only: no vision/detection logic).

Publishes:
  - /camera/image_raw (sensor_msgs/Image, bgr8)
  - /camera/camera_info (sensor_msgs/CameraInfo, scaled from config/camera_calibration.json)
  - /camera/image_raw/compressed (sensor_msgs/CompressedImage, jpeg)
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from builtin_interfaces.msg import Time as RosTime
from rclpy.node import Node
from sensor_msgs.msg import CameraInfo, CompressedImage, Image

from tools.constants import camera_calibration as cam_cal

from . import qos, run


def stamp_with_exposure_delay(now_ns: int, exposure_delay_ms: float) -> RosTime:
    """Subtract calibrated exposure + USB transfer delay to estimate capture midpoint."""
    corrected_ns = max(0, int(now_ns) - int(round(float(exposure_delay_ms) * 1e6)))
    sec, nsec = divmod(corrected_ns, 10**9)
    return RosTime(sec=sec, nanosec=nsec)


def build_camera_info(cfg: dict, mode: str, stamp: RosTime) -> CameraInfo:
    """Create a scaled CameraInfo message from config/camera_calibration.json."""
    info = cam_cal.scaled_camera_info_dict(cfg, mode)
    msg = CameraInfo()
    msg.header.stamp = stamp
    msg.header.frame_id = info["frame_id"]
    msg.width = info["width"]
    msg.height = info["height"]
    msg.distortion_model = info["distortion_model"]
    msg.d = info["d"]
    msg.k = info["k"]
    msg.r = info["r"]
    msg.p = info["p"]
    return msg


def image_msg_from_bgr(frame_bgr: np.ndarray, frame_id: str, stamp: RosTime) -> Image:
    if frame_bgr.ndim != 3 or frame_bgr.shape[2] != 3 or frame_bgr.dtype != np.uint8:
        raise ValueError("expected HxWx3 uint8 BGR frame")
    h, w, _ = frame_bgr.shape
    msg = Image()
    msg.header.stamp = stamp
    msg.header.frame_id = frame_id
    msg.height = int(h)
    msg.width = int(w)
    msg.encoding = "bgr8"
    msg.is_bigendian = 0
    msg.step = int(w * 3)
    msg.data = frame_bgr.tobytes()
    return msg


def compress_jpeg(frame_bgr: np.ndarray, quality: int = 80) -> bytes:
    """Encode BGR frame to JPEG using OpenCV if installed, else Pillow."""
    q = max(1, min(100, int(quality)))
    try:
        import cv2

        ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), q])
        if not ok:
            raise RuntimeError("cv2.imencode(.jpg) failed")
        return buf.tobytes()
    except ImportError:
        from PIL import Image as PilImage

        rgb = frame_bgr[:, :, ::-1]
        out = io.BytesIO()
        PilImage.fromarray(rgb, mode="RGB").save(out, format="JPEG", quality=q)
        return out.getvalue()


class CameraNode(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_camera", **kwargs)
        cal_path = self.declare_parameter("calibration_path", str(cam_cal.SOURCE)).value
        self.cfg = cam_cal.load(Path(cal_path))
        self.mode = self.declare_parameter("mode", "track").value
        if self.mode not in self.cfg["modes"]:
            raise ValueError(f"unsupported camera mode: {self.mode}")
        mode_cfg = self.cfg["modes"][self.mode]
        cap_def = self.cfg["capture_defaults"]

        self.device = self.declare_parameter("device", "/dev/video0").value
        self.source = self.declare_parameter("source", "v4l2").value
        self.fps = float(self.declare_parameter("fps", float(mode_cfg["fps"])).value)
        self.exposure_delay_ms = float(
            self.declare_parameter("exposure_delay_ms", float(self.cfg["timing"]["exposure_delay_ms"])).value
        )
        self.auto_exposure = bool(self.declare_parameter("auto_exposure", cap_def["auto_exposure"]).value)
        self.exposure_us = int(self.declare_parameter("exposure_us", cap_def["exposure_us"]).value)
        self.auto_wb = bool(self.declare_parameter("auto_wb", cap_def["auto_wb"]).value)
        self.wb_temp_k = int(self.declare_parameter("wb_temp_k", cap_def["wb_temp_k"]).value)
        self.jpeg_quality = int(self.declare_parameter("jpeg_quality", cap_def["jpeg_quality"]).value)
        self.publish_compressed = bool(self.declare_parameter("publish_compressed", True).value)
        self.compressed_every_n = max(1, int(self.declare_parameter("compressed_every_n", 2).value))

        self.width = int(mode_cfg["width"])
        self.height = int(mode_cfg["height"])
        self.optical_frame = self.cfg["frames"]["optical_frame"]
        self.frame_count = 0
        self.cap = None

        self.img_pub = self.create_publisher(Image, "/camera/image_raw", qos.QOS_IMAGE)
        self.info_pub = self.create_publisher(CameraInfo, "/camera/camera_info", qos.QOS_IMAGE)
        self.comp_pub = (
            self.create_publisher(CompressedImage, "/camera/image_raw/compressed", qos.QOS_IMAGE)
            if self.publish_compressed
            else None
        )

        if self.source == "v4l2":
            self._open_v4l2()
        elif self.source != "synthetic":
            raise ValueError(f"unsupported camera source: {self.source}")

        self.timer = self.create_timer(1.0 / max(1.0, self.fps), self._tick)

    def _open_v4l2(self):
        import cv2

        cap = cv2.VideoCapture(self.device, cv2.CAP_V4L2)
        if not cap.isOpened():
            raise RuntimeError(f"Failed to open camera device: {self.device}")
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        # V4L2 auto exposure: 1 = manual, 3 = aperture priority auto
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 3 if self.auto_exposure else 1)
        if not self.auto_exposure:
            cap.set(cv2.CAP_PROP_EXPOSURE, max(1.0, self.exposure_us / 100.0))
        cap.set(cv2.CAP_PROP_AUTO_WB, 1 if self.auto_wb else 0)
        if not self.auto_wb:
            cap.set(cv2.CAP_PROP_WB_TEMPERATURE, self.wb_temp_k)
        self.cap = cap

    def _read_frame(self) -> np.ndarray | None:
        if self.source == "synthetic":
            frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)
            frame[:, :, 1] = 24
            return frame
        ok, frame = self.cap.read()
        if not ok or frame is None:
            return None
        return frame

    def publish_frame(self, frame_bgr: np.ndarray, now_ns: int | None = None) -> None:
        now = self.get_clock().now().nanoseconds if now_ns is None else int(now_ns)
        stamp = stamp_with_exposure_delay(now, self.exposure_delay_ms)
        self.img_pub.publish(image_msg_from_bgr(frame_bgr, self.optical_frame, stamp))
        self.info_pub.publish(build_camera_info(self.cfg, self.mode, stamp))
        if self.comp_pub is not None and (self.frame_count % self.compressed_every_n == 0):
            comp = CompressedImage()
            comp.header.stamp = stamp
            comp.header.frame_id = self.optical_frame
            comp.format = "jpeg"
            comp.data = compress_jpeg(frame_bgr, self.jpeg_quality)
            self.comp_pub.publish(comp)
        self.frame_count += 1

    def _tick(self):
        frame = self._read_frame()
        if frame is not None:
            self.publish_frame(frame)

    def destroy_node(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        super().destroy_node()


def main():
    run(CameraNode)


if __name__ == "__main__":
    main()
