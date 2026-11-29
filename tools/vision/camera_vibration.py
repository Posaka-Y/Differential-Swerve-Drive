"""Estimate residual image translation in a constant-frame-rate clip after a stop."""

import argparse
import json
from contextlib import closing
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np


def estimate(frames, fps, tolerance):
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError("a positive frame rate is required")
    reference = next(frames, None)
    if reference is None:
        raise ValueError("empty recording")
    points = cv2.goodFeaturesToTrack(reference, 100, 0.01, 8)
    if points is None or len(points) < 4:
        raise ValueError("too few reference features")
    shifts = [[0.0, 0.0]]
    counts = [len(points)]
    for i, frame in enumerate(frames, 1):
        tracked, status, _ = cv2.calcOpticalFlowPyrLK(reference, frame, points, None)
        returned, back_status, _ = cv2.calcOpticalFlowPyrLK(frame, reference, tracked, None)
        valid = (status.ravel() == 1) & (back_status.ravel() == 1)
        valid &= np.linalg.norm((returned - points)[:, 0], axis=1) < 1
        counts.append(int(valid.sum()))
        if counts[-1] < max(4, len(points) / 2):
            raise ValueError(f"insufficient matching features at frame {i}")
        shifts.append(np.median((tracked - points)[valid, 0], axis=0).tolist())

    xy = np.array(shifts)
    tail = max(2, int(np.ceil(fps * 0.25)))
    if len(xy) < max(8, 2 * tail):
        raise ValueError("record at least 8 frames and two 0.25 s observation windows")
    centered = xy - xy.mean(axis=0)
    spectrum = np.fft.rfft(centered * np.hanning(len(xy))[:, None], axis=0)
    power = np.sum(abs(spectrum) ** 2, axis=1)
    bin_hz = fps / len(xy)
    dominant = None
    if np.max(np.linalg.norm(centered, axis=1)) >= 0.05:
        dominant = float(1 + np.argmax(power[1:])) * bin_hz

    distance = np.linalg.norm(xy - np.median(xy[-tail:], axis=0), axis=1)
    outside = np.flatnonzero(distance > tolerance)
    first = int(outside[-1]) + 1 if len(outside) else 0
    return dict(fps=fps, frequency_bin_hz=bin_hz, dominant_hz=dominant,
                tolerance_px=tolerance, settled_s=first / fps if len(xy)-first >= tail else None,
                frames=[dict(t_s=i/fps, dx_px=x, dy_px=y, tracked=counts[i])
                        for i, (x, y) in enumerate(shifts)])


def benchmark(image, tolerance):
    if image is None:
        rng = np.random.default_rng(2026)
        gray = rng.integers(0, 256, (240, 320), dtype=np.uint8)
    else:
        gray = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError(f"cannot read image {image}")
    t = np.arange(120) / 60
    truth = 2 * np.exp(-1.5*t) * np.sin(2*np.pi*5*t)
    frames = (cv2.warpAffine(gray, np.float32([[1, 0, dx], [0, 1, 0]]),
                             gray.shape[::-1], borderMode=cv2.BORDER_REFLECT) for dx in truth)
    result = estimate(frames, 60, tolerance)
    measured = np.array([row["dx_px"] for row in result["frames"]])
    result["horizontal_rmse_px"] = float(np.sqrt(np.mean((measured-truth)**2)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--video", type=Path)
    source.add_argument("--demo", action="store_true", help="measure a synthetic 5 Hz damped translation")
    parser.add_argument("--image", type=Path, help="reference image for --demo")
    parser.add_argument("--tolerance-px", type=float, default=0.5)
    parser.add_argument("--output", type=Path, help="save summary and per-frame samples as JSON")
    args = parser.parse_args()
    if args.image and not args.demo:
        parser.error("--image requires --demo")
    if not np.isfinite(args.tolerance_px) or args.tolerance_px <= 0:
        parser.error("--tolerance-px must be positive")
    if args.output and any(p and p.resolve() == args.output.resolve() for p in (args.video, args.image)):
        parser.error("output must differ from input")
    try:
        if args.demo:
            result = benchmark(args.image, args.tolerance_px)
        else:
            with closing(imageio_ffmpeg.read_frames(str(args.video), pix_fmt="gray", bpp=1)) as reader:
                metadata = next(reader)
                w, h = metadata["size"]
                frames = (np.frombuffer(raw, np.uint8).reshape(h, w) for raw in reader)
                result = estimate(frames, metadata["fps"], args.tolerance_px)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"camera vibration: {exc}\n")
    print(json.dumps({k: v for k, v in result.items() if k != "frames"}))


if __name__ == "__main__":
    main()
