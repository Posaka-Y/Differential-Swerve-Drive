"""Decode the actual H.264 files and compare the start, middle and end of every cut."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from edit import CUTS, FPS, H, Titles, W, compose
from PIL import Image


def check(work, output, titles, key):
    _, name, shots = CUTS[key]
    movie = output / name
    with movie.open("rb") as f:
        header = f.read(1024 * 1024)
    assert 0 < header.index(b"moov") < header.index(b"mdat") and b"avc1" in header
    n = 0
    stills = {}
    for label, start, count in shots:
        for f in (0, count // 2, count - 1):
            stills[n + f] = label, start + f
        n += count
    reader = imageio_ffmpeg.read_frames(
        str(movie), output_params=["-threads", "3", "-vf", "scale=480:270:flags=area"]
    )
    info = next(reader)
    if (
        info["codec"] != "h264"
        or info["fps"] != FPS
        or info["source_size"] != (W, H)
        or "yuv420p" not in info["pix_fmt"]
    ):
        raise ValueError(info)
    if info["size"] != (480, 270) or abs(info["duration"] - n / FPS) > 0.012:
        raise ValueError("Frame size or duration differs from the edit list")
    diff = []
    previous = None
    freeze = longest = 0
    count = 0
    for i, data in enumerate(reader):
        pixels = np.frombuffer(data, dtype=np.uint8).reshape(270, 480, 3)
        if pixels.max() < 80 or np.std(pixels[48:217:4, ::4, 1]) < 4:
            raise ValueError(f"empty image at frame {i + 1}")
        if previous is not None and np.array_equal(previous, pixels):
            freeze += 1
            longest = max(longest, freeze)
        else:
            freeze = 0
        previous = pixels
        if i in stills:
            label, frame = stills[i]
            original = compose(work, titles, label, frame, key == "short").resize(
                (480, 270), Image.Resampling.BOX
            )
            error = np.abs(np.asarray(original, dtype=np.int16) - pixels)
            diff.append(float(np.mean(error)))
            if diff[-1] > 4.0:
                raise ValueError(f"{label} {frame}: mean RGB error {diff[-1]:.2f}/255")
        count += 1
    if count != n or len(diff) != len(stills):
        raise ValueError(f"{count} frames, {len(diff)} checked images. Expected {n}, {len(stills)}")
    # Independently request fatal errors for damaged packets, including after the last frame.
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            "-xerror",
            "-threads",
            "3",
            "-i",
            str(movie),
            "-map",
            "0:v:0",
            "-f",
            "null",
            "-",
        ],
        check=True,
    )
    with movie.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "file": name,
        "frames": count,
        "seconds": count / FPS,
        "fps": FPS,
        "size": [W, H],
        "format": info["pix_fmt"],
        "codec": info["codec"],
        "sampled_frames": len(diff),
        "max_mean_rgb_error": round(max(diff), 3),
        "longest_identical_following_frames": longest,
        "sha256": sha,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("cuts", nargs="+", choices=CUTS)
    args = ap.parse_args()
    titles = Titles(args.work)
    for cut in args.cuts:
        data = check(args.work, args.output, titles, cut)
        (args.work / f"qa-{cut}.json").write_text(json.dumps(data, indent=2) + "\n")
        print(data, flush=True)
