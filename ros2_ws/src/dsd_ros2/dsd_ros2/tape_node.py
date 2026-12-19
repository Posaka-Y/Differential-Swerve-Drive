"""Measure the floor cross independently of the USB and MCAP executors."""

import json
import math
import statistics

import cv2
import numpy as np
from rclpy.node import Node
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String
from tools.vision.tape_baseline import detect_cross_tape, detect_pink_tape

from . import qos, run


class Tape(Node):
    def __init__(self):
        super().__init__("dsd_tape")
        self.width = float(self.declare_parameter("tape_width_mm", 12.0).value)
        self.heights = []
        self.height = None
        self.out = self.create_publisher(String, "/trial/cross", qos.QOS_STATE)
        self.create_subscription(CompressedImage, "/camera/image_raw/compressed", self.image, qos.QOS_IMAGE)

    def image(self, msg):
        frame = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return
        line = detect_pink_tape(frame, tape_width_mm=self.width, lens_h_mm=self.height)
        if line["detected"] and self.height is None and math.isfinite(line["est_lens_h_mm"]):
            self.heights.append(line["est_lens_h_mm"])
            if len(self.heights) >= 10:
                self.height = float(statistics.median(self.heights))
        pose = None
        if line["detected"] and self.height:
            cross = detect_cross_tape(frame, lens_h_mm=self.height, tape_width_mm=self.width)
            if cross["cross_detected"]:
                pose = [cross["x_err_mm"], line["y_err_mm"], line["yaw_err_deg"], cross["cross_yaw_deg"]]
                if not all(map(math.isfinite, pose)):
                    pose = None
        stamp = msg.header.stamp
        row = {
            "stamp_ns": stamp.sec * 10**9 + stamp.nanosec,
            "tape_mm_deg": pose,
            "lens_mm": self.height,
            "width_mm": self.width,
        }
        self.out.publish(String(data=json.dumps(row, allow_nan=False)))


def main():
    run(Tape)
