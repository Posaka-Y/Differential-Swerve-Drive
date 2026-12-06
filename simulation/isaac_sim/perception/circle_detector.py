"""Detect red/blue supply balls and the silver basket rim from OV4689 RGB."""

import argparse
import math
from pathlib import Path

import cv2
import numpy as np

from .ball_detector import detect_circular_mask, process_media

BASKET_WORK_WIDTH = 672
BALL_HSV = {
    "red": (((0, 143, 40), (10, 255, 255)), ((170, 143, 40), (179, 255, 255))),
    "blue": (((100, 115, 39), (132, 255, 255)),),
}
COLORS = {"red": (255, 85, 75), "blue": (120, 220, 255), "basket": (255, 220, 70)}


def detect_supply_balls(rgb, min_diameter=12):
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    detections = []
    for color, ranges in BALL_HSV.items():
        mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
        for low, high in ranges:
            mask |= cv2.inRange(hsv, low, high)
        detections.extend({"kind": "ball", "color": color, **candidate}
                          for candidate in detect_circular_mask(mask, min_diameter))
    return detections


def fit_circle(points):
    """Fit a circle to points on an arc, without constraining its center to the image."""
    origin = points.mean(axis=0)
    centered = points - origin
    design = np.column_stack((2 * centered, np.ones(len(points))))
    x, y, intercept = np.linalg.lstsq(design, np.sum(centered**2, axis=1), rcond=None)[0]
    return origin + (x, y), math.sqrt(x*x + y*y + intercept)


def contour_arcs(contour):
    yield contour
    # A Canny contour can join the rim to other edges. Fit portions as well.
    for length in (120, 220, 350):
        for start in range(0, len(contour) - length, length // 3):
            yield contour[start:start + length]


def detect_basket_rim(rgb):
    """Return one large silver rim candidate in a nearly down-looking camera view."""
    height, width = rgb.shape[:2]
    scale = BASKET_WORK_WIDTH / width
    working = rgb
    if width != BASKET_WORK_WIDTH:
        size = (BASKET_WORK_WIDTH, max(1, round(height * scale)))
        working = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(working, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (0, 0), 1.6), 28, 62)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    best_score, detection = 0, None
    for contour in contours:
        if len(contour) < 145:
            continue
        for arc in contour_arcs(contour[:, 0]):
            points = arc[::3]
            span = np.linalg.norm(np.ptp(points, axis=0))
            if span < 145:
                continue
            center, radius = fit_circle(points)
            if not 200 < radius < 1300 or span / radius <= .35:
                continue
            residuals = np.abs(np.linalg.norm(points - center, axis=1) - radius)
            mean_error = residuals.mean()
            if mean_error >= .75 or np.percentile(residuals, 90) > 2.5:
                continue
            neutral_fraction = np.mean(np.ptp(working[points[:, 1], points[:, 0]], axis=1) < 30)
            if neutral_fraction <= .8:
                continue
            score = span * neutral_fraction / (.5 + mean_error)
            if score > best_score:
                best_score = score
                detection = {
                    "kind": "basket",
                    "center_px": np.round(center / scale, 2).tolist(),
                    "radius_px": round(radius / scale, 2),
                    "arc_span_px": round(float(span / scale), 2),
                    "arc_mean_error_px": round(float(mean_error / scale), 3),
                    "arc_point_px": np.round(points[len(points) // 2] / scale, 2).tolist(),
                }
    return detection


def detect_circles(rgb, min_diameter=12):
    detections = detect_supply_balls(rgb, min_diameter)
    rim = detect_basket_rim(rgb)
    if rim is not None:
        detections.append(rim)
    return detections


def annotate_circles(rgb, detections):
    result = rgb.copy()
    height, width = rgb.shape[:2]
    for detection in detections:
        kind = detection.get("color", detection["kind"])
        color = COLORS[kind]
        center = tuple(round(value) for value in detection["center_px"])
        cv2.circle(result, center, round(detection["radius_px"]), color, 2, cv2.LINE_AA)
        if 0 <= center[0] < width and 0 <= center[1] < height:
            cv2.drawMarker(result, center, color, cv2.MARKER_CROSS, 9, 1, cv2.LINE_AA)
        anchor = detection.get("arc_point_px", center)
        label = "BASKET RIM" if kind == "basket" else f"{kind.upper()} BALL"
        origin = (max(4, min(width - 104, round(anchor[0]) + 8)),
                  max(20, min(height - 5, round(anchor[1]) - 8)))
        cv2.putText(result, label, origin, cv2.FONT_HERSHEY_SIMPLEX, .42, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(result, label, origin, cv2.FONT_HERSHEY_SIMPLEX, .42, color, 1, cv2.LINE_AA)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--min-diameter", type=int, default=12)
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    output = args.output.resolve()
    if args.min_diameter < 1 or source in (output / "annotated.mp4", output / "annotated.png",
                                           output / "detections.json"):
        parser.error("use a positive diameter and a separate output directory")
    result = process_media(source, output, lambda rgb: detect_circles(rgb, args.min_diameter),
                           annotate_circles, {"ball_hsv": BALL_HSV, "basket_work_width": BASKET_WORK_WIDTH})
    for kind in ("ball", "basket"):
        counts = [sum(d["kind"] == kind for d in row["detections"]) for row in result["frames"]]
        print(f"{kind}: {sum(counts)} candidates in {sum(bool(count) for count in counts)}/{len(counts)} frames")


if __name__ == "__main__":
    main()
