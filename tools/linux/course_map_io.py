"""Read and write the trinary PGM/YAML pairs produced by the course tools."""

import argparse
import json
import math
from pathlib import Path


def positive_float(text):
    value = float(text)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("expected a finite positive value")
    return value


def read_metadata(path):
    text = path.read_text()
    settings = {
        key.strip(): value.strip()
        for key, value in (
            line.split(":", 1)
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        )
    }
    x, y, yaw = json.loads(settings["origin"])
    if yaw != 0 or not all(math.isfinite(value) for value in (x, y)):
        raise ValueError("expected a finite origin and zero map yaw")
    return text, settings, (x, y), positive_float(settings["resolution"])


def read_grid(path):
    with path.open("rb") as source:
        if source.readline().strip() != b"P5":
            raise ValueError(f"{path}: expected P5 PGM")
        width, height = map(int, source.readline().split())
        if source.readline().strip() != b"255":
            raise ValueError(f"{path}: expected 8-bit PGM")
        pixels = source.read()
    if width <= 0 or height <= 0 or len(pixels) != width * height:
        raise ValueError(f"{path}: invalid dimensions or pixel count")
    if not set(pixels) <= {0, 205, 254}:
        raise ValueError(f"{path}: expected trinary occupancy values")
    return width, height, pixels


def load_grid(metadata_path, settings):
    image = Path(settings["image"].strip("\"'"))
    return read_grid(metadata_path.parent / image)


def write_map(out, width, height, pixels, metadata, resolution=None):
    updated = []
    for line in metadata.splitlines(keepends=True):
        key, _, value = line.partition(":")
        if key.strip() == "image" and value.strip() != "course-map.pgm":
            line = f"{key}: course-map.pgm\n"
        elif key.strip() == "resolution" and resolution is not None:
            line = f"{key}: {resolution}\n"
        updated.append(line)
    out.mkdir(parents=True)
    (out / "course-map.pgm").write_bytes(
        f"P5\n{width} {height}\n255\n".encode() + pixels
    )
    (out / "course-map.yaml").write_text("".join(updated))
