"""Single source of truth loader and validator for OV4689 camera calibration.

Kept separate from config/robot_constants.json so camera recalibration does not
invalidate the STM32 firmware CONSTANTS_HASH.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "config/camera_calibration.json"


def _require(condition: bool, field: str) -> None:
    if not condition:
        raise ValueError(f"invalid {field}")


def _is_number(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _check_rotation(rot, label: str) -> None:
    _require(
        isinstance(rot, list)
        and len(rot) == 3
        and all(isinstance(row, list) and len(row) == 3 and all(_is_number(v) for v in row) for row in rot),
        f"{label} matrix",
    )
    for r in range(3):
        for c in range(3):
            dot = sum(rot[r][k] * rot[c][k] for k in range(3))
            _require(abs(dot - (1.0 if r == c else 0.0)) < 1e-9, f"{label} orthogonality")
    det = (
        rot[0][0] * (rot[1][1] * rot[2][2] - rot[1][2] * rot[2][1])
        - rot[0][1] * (rot[1][0] * rot[2][2] - rot[1][2] * rot[2][0])
        + rot[0][2] * (rot[1][0] * rot[2][1] - rot[1][1] * rot[2][0])
    )
    _require(abs(det - 1.0) < 1e-9, f"{label} handedness")


def validate(cfg: dict) -> None:
    _require(cfg.get("schema_version") == 1, "schema_version")
    frames = cfg["frames"]
    for key in ("parent_frame", "camera_frame", "optical_frame"):
        _require(isinstance(frames[key], str) and bool(frames[key]), f"frames.{key}")

    nw, nh = cfg["native_resolution"]
    _require(type(nw) is int and type(nh) is int and nw > 0 and nh > 0, "native_resolution")

    for mode_name in ("track", "calib"):
        m = cfg["modes"][mode_name]
        div = m["divisor"]
        _require(type(div) is int and div >= 1, f"modes.{mode_name}.divisor")
        _require(m["width"] * div == nw and m["height"] * div == nh, f"modes.{mode_name}.size")
        _require(_is_number(m["fps"]) and m["fps"] > 0, f"modes.{mode_name}.fps")

    intr = cfg["intrinsics_native"]
    for key in ("fx", "fy", "radius_norm_px"):
        _require(_is_number(intr[key]) and intr[key] > 0, f"intrinsics_native.{key}")
    for key in ("cx", "cy", "k1", "k2", "p1", "p2", "k3"):
        _require(_is_number(intr[key]), f"intrinsics_native.{key}")
    _require(0 < intr["cx"] < nw and 0 < intr["cy"] < nh, "principal point")
    _require(intr["distortion_model"] == "plumb_bob", "distortion_model")

    zs = cfg["extrinsics"]["z_sweep_2026_12_16"]
    _require(_is_number(zs["h0_m"]) and _is_number(zs["h_top_m"]) and zs["h_top_m"] > zs["h0_m"] > 0, "z_sweep heights")
    _require(_is_number(zs["z_max_m"]) and abs((zs["h_top_m"] - zs["h0_m"]) - zs["z_max_m"]) < 1e-4, "z_max_m")
    for key in ("tilt_rx_deg", "tilt_ry_deg"):
        _require(_is_number(zs[key]) and abs(zs[key]) < 15.0, key)

    cad = cfg["extrinsics"]["mount_to_parent_cad"]
    _require(len(cad["xyz_m"]) == 3 and all(_is_number(v) for v in cad["xyz_m"]), "mount_to_parent_cad.xyz_m")
    _check_rotation(cad["rotation_to_parent"], "mount_to_parent_cad")

    timing = cfg["timing"]
    _require(_is_number(timing["exposure_delay_ms"]) and 0.0 <= timing["exposure_delay_ms"] <= 200.0, "exposure_delay_ms")

    cap = cfg["capture_defaults"]
    _require(isinstance(cap["auto_exposure"], bool) and isinstance(cap["auto_wb"], bool), "capture flags")
    _require(type(cap["exposure_us"]) is int and 10 <= cap["exposure_us"] <= 100000, "exposure_us")
    _require(type(cap["wb_temp_k"]) is int and 2000 <= cap["wb_temp_k"] <= 10000, "wb_temp_k")
    _require(type(cap["jpeg_quality"]) is int and 1 <= cap["jpeg_quality"] <= 100, "jpeg_quality")


def load(path: Path = SOURCE) -> dict:
    cfg = json.loads(Path(path).read_text())
    validate(cfg)
    return cfg


def scaled_camera_info_dict(cfg: dict, mode: str = "track") -> dict:
    """Return CameraInfo fields scaled for the requested mode ('track' or 'calib')."""
    if mode not in cfg["modes"]:
        raise KeyError(f"unknown camera mode: {mode}")
    m = cfg["modes"][mode]
    div = float(m["divisor"])
    intr = cfg["intrinsics_native"]
    fx = intr["fx"] / div
    fy = intr["fy"] / div
    # Pixel-center convention consistent with ak_camera.py: (p + 0.5) * div - 0.5
    cx = (intr["cx"] + 0.5) / div - 0.5
    cy = (intr["cy"] + 0.5) / div - 0.5
    # Convert ak_camera normalized-radius polynomial (r_norm = r_px / radius_norm_px)
    # to standard OpenCV/ROS normalized image coordinates (r_std = r_px / f).
    scale = intr["fx"] / intr["radius_norm_px"]
    k1 = intr["k1"] * (scale**2)
    k2 = intr["k2"] * (scale**4)
    return {
        "frame_id": cfg["frames"]["optical_frame"],
        "width": int(m["width"]),
        "height": int(m["height"]),
        "distortion_model": intr["distortion_model"],
        "d": [k1, k2, float(intr["p1"]), float(intr["p2"]), float(intr["k3"])],
        "k": [fx, 0.0, cx, 0.0, fy, cy, 0.0, 0.0, 1.0],
        "r": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
        "p": [fx, 0.0, cx, 0.0, 0.0, fy, cy, 0.0, 0.0, 0.0, 1.0, 0.0],
    }


def camera_height_m(cfg: dict, z_m: float) -> float:
    """Lens height above floor (m) for Z travel above lower limit J503 (m)."""
    return float(cfg["extrinsics"]["z_sweep_2026_12_16"]["h0_m"]) + float(z_m)
