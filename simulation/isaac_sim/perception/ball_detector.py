"""Detect orange circular candidates in rendered or recorded arm-camera RGB."""

import argparse
from itertools import chain
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

DEFAULT_HSV_LOW = (5, 115, 45)
DEFAULT_HSV_HIGH = (28, 255, 255)


def detect_balls(rgb, hsv_low=DEFAULT_HSV_LOW, hsv_high=DEFAULT_HSV_HIGH, min_diameter=12):
    """Return pixel centers, radii and circularity for isolated orange contours."""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return detect_circular_mask(cv2.inRange(hsv, hsv_low, hsv_high), min_diameter)


def detect_circular_mask(mask, min_diameter):
    """Measure isolated, filled circular contours in a binary mask."""
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    height, width = mask.shape
    candidates = []
    for contour in contours:
        (x, y), radius = cv2.minEnclosingCircle(contour)
        if 2 * radius < min_diameter or min(x, y, width - 1 - x, height - 1 - y) < radius:
            continue
        area = cv2.contourArea(contour)
        perimeter = cv2.arcLength(contour, True)
        if perimeter <= 0:
            continue
        circularity = 4 * math.pi * area / perimeter**2
        fill = area / (math.pi * radius**2)
        if circularity < 0.73 or fill < 0.68:
            continue
        candidates.append({
            "center_px": [round(x, 2), round(y, 2)], "radius_px": round(radius, 2),
            "circularity": round(circularity, 3), "fill": round(fill, 3),
        })
    return sorted(candidates, key=lambda candidate: candidate["center_px"][0])


def annotate(rgb, detections):
    result = rgb.copy()
    for detection in detections:
        center = tuple(round(v) for v in detection["center_px"])
        cv2.circle(result, center, round(detection["radius_px"]), (70, 255, 130), 2, cv2.LINE_AA)
        cv2.drawMarker(result, center, (255, 255, 255), cv2.MARKER_CROSS, 9, 1, cv2.LINE_AA)
    return result


def read_video(path):
    import imageio_ffmpeg

    reader = imageio_ffmpeg.read_frames(str(path))
    try:
        metadata = next(reader)
        width, height = metadata["size"]
        for frame in reader:
            yield np.frombuffer(frame, dtype=np.uint8).reshape(height, width, 3), metadata["fps"]
    finally:
        reader.close()


def process(source, output, low, high, min_diameter):
    return process_media(
        source, output, lambda frame: detect_balls(frame, low, high, min_diameter),
        annotate, {"hsv_low": low, "hsv_high": high},
    )


def process_media(source, output, detect, draw, metadata):
    import imageio_ffmpeg
    from PIL import Image

    is_video = source.suffix.lower() == ".mp4"
    if is_video:
        stream = read_video(source)
    else:
        with Image.open(source) as image:
            stream = iter([(np.asarray(image.convert("RGB")), 1.0)])
    output.mkdir(parents=True, exist_ok=True)
    frame, fps = next(stream, (None, 0))
    if frame is None:
        raise ValueError("No frames decoded")
    height, width = frame.shape[:2]
    entries = []
    with TemporaryDirectory(prefix="detect-", dir=output) as directory:
        tmp = Path(directory)
        writer = None
        if is_video:
            writer = imageio_ffmpeg.write_frames(str(tmp / "annotated.mp4"), (width, height), fps=fps,
                                                codec="libx264", macro_block_size=1)
        best_count = -1
        try:
            if writer:
                writer.send(None)
            for i, (frame, _) in enumerate(chain([(frame, fps)], stream)):
                detections = detect(frame)
                rendered = draw(frame, detections)
                if writer:
                    writer.send(rendered.tobytes())
                if len(detections) > best_count:
                    Image.fromarray(rendered).save(tmp / "annotated.png")
                    best_count = len(detections)
                entries.append({"frame": i, "time_s": i / fps, "detections": detections})
        finally:
            if writer:
                writer.close()
        if is_video:
            (tmp / "annotated.mp4").replace(output / "annotated.mp4")
        (tmp / "annotated.png").replace(output / "annotated.png")
        summary = {
            "source": source.name, "resolution": [width, height], **metadata,
            "frames": entries, "frames_with_candidates": sum(bool(row["detections"]) for row in entries),
        }
        (tmp / "detections.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
        (tmp / "detections.json").replace(output / "detections.json")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--hsv-low", type=int, nargs=3, default=DEFAULT_HSV_LOW)
    parser.add_argument("--hsv-high", type=int, nargs=3, default=DEFAULT_HSV_HIGH)
    parser.add_argument("--min-diameter", type=int, default=12)
    args = parser.parse_args()
    if (args.min_diameter < 1 or not all(0 <= lo <= hi <= limit
                                       for lo, hi, limit in zip(args.hsv_low, args.hsv_high, (179, 255, 255)))):
        parser.error("invalid HSV bounds or minimum diameter")
    source = args.source.resolve(strict=True)
    output = args.output.resolve()
    if source in (output / "annotated.mp4", output / "annotated.png", output / "detections.json"):
        parser.error("use a separate output directory")
    result = process(source, output, args.hsv_low, args.hsv_high, args.min_diameter)
    print(f"Detected candidates in {result['frames_with_candidates']}/{len(result['frames'])} frames")


if __name__ == "__main__":
    main()
