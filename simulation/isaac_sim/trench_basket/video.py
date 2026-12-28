"""Render a 1280x720 30fps H.264 MP4 review video of the representative 3-wheel PhysX run
and verify that every frame decodes cleanly to the end.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

from simulation.match_strategy.geometry import BALL, COURSE, RIM

W, H = 1280, 720
FPS = 30
LEFT_W = 900
HUD_X = 920

# Colors (BGR for OpenCV)
BG = (31, 23, 14)
PANEL = (40, 31, 22)
FLOOR = (48, 56, 36)
WOOD = (129, 167, 200)
OWN_HEAD = (110, 105, 195)
FAR_HEAD = (210, 160, 100)
MINT = (206, 225, 101)
WHITE = (250, 246, 240)
GRAY = (185, 175, 165)
AMBER = (105, 202, 255)
RED = (110, 125, 255)
BLUE = (255, 180, 110)
GREEN = (140, 230, 140)
CYAN = (240, 220, 100)

WHEEL_OFFSETS_BODY = [
    (0.18 * math.cos(math.radians(60)), 0.18 * math.sin(math.radians(60))),
    (0.18 * math.cos(math.radians(-60)), 0.18 * math.sin(math.radians(-60))),
    (0.18 * math.cos(math.radians(180)), 0.18 * math.sin(math.radians(180))),
]


def _interp_frame(frames: list[dict], t_s: float) -> dict:
    if t_s <= frames[0]["t_s"]:
        return frames[0]
    if t_s >= frames[-1]["t_s"]:
        return frames[-1]
    lo, hi = 0, len(frames) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if frames[mid]["t_s"] <= t_s:
            lo = mid
        else:
            hi = mid
    a, b = frames[lo], frames[hi]
    dt = max(1e-6, b["t_s"] - a["t_s"])
    u = (t_s - a["t_s"]) / dt
    out = dict(a)
    out["t_s"] = t_s
    out["pose"] = [a["pose"][i] + u * (b["pose"][i] - a["pose"][i]) for i in range(3)]
    out["ref_pose"] = [a["ref_pose"][i] + u * (b["ref_pose"][i] - a["ref_pose"][i]) for i in range(3)]
    out["arm"] = [a["arm"][i] + u * (b["arm"][i] - a["arm"][i]) for i in range(3)]
    out["basket"] = [a["basket"][i] + u * (b["basket"][i] - a["basket"][i]) for i in range(3)]
    out["balls"] = [
        [a["balls"][k][i] + u * (b["balls"][k][i] - a["balls"][k][i]) for i in range(3)]
        for k in range(len(a["balls"]))
    ]
    return out


def _draw_frame(
    trace: dict,
    frame: dict,
    trail_xy: list[tuple[float, float]],
    duration: float,
) -> np.ndarray:
    img = np.full((H, W, 3), BG, dtype=np.uint8)
    g = trace["lane_geometry"]
    summary = trace["summary"]
    hull = np.asarray(COURSE["hulls"]["low"], dtype=float)

    # Top-down viewport covering X in [0.85, 5.35] m, Y centered on g["y"] +/- 1.15 m
    x_min, x_max = 0.85, 5.35
    scale = (LEFT_W - 40) / (x_max - x_min)  # ~191 px/m
    cx_px = 20
    cy_px = 320

    def to_px(wx: float, wy: float) -> tuple[int, int]:
        px = int(round(cx_px + (wx - x_min) * scale))
        py = int(round(cy_px - (wy - g["y"]) * scale))
        return px, py

    # Draw field background in left viewport
    cv2.rectangle(img, (0, 0), (LEFT_W, H), (26, 20, 14), -1)
    p0 = to_px(0.85, g["max_y"] + 0.35)
    p1 = to_px(5.35, g["min_y"] - 0.35)
    cv2.rectangle(img, p0, p1, FLOOR, -1)

    # Draw own head (red) and far head (blue)
    oh0 = to_px(g["own_head"][0], g["max_y"])
    oh1 = to_px(g["own_head"][1], g["min_y"])
    overlay = img.copy()
    cv2.rectangle(overlay, oh0, oh1, OWN_HEAD, -1)
    fh0 = to_px(g["head"][0], g["max_y"])
    fh1 = to_px(g["head"][1], g["min_y"])
    cv2.rectangle(overlay, fh0, fh1, FAR_HEAD, -1)
    cv2.addWeighted(overlay, 0.32, img, 0.68, 0, img)

    # Draw centerline
    cv2.line(img, to_px(0.90, g["y"]), to_px(5.30, g["y"]), (95, 105, 95), 1, cv2.LINE_AA)

    # Draw timber walls bordering this trench
    wall_rects = [
        (0.85, g["max_y"], 5.35, g["max_y"] + 0.038),
        (g["mouth"], g["min_y"] - 0.038, g["head"][1], g["min_y"]),
    ]
    for x0, y0, x1, y1 in wall_rects:
        cv2.rectangle(img, to_px(x0, y1), to_px(x1, y0), WOOD, -1)

    # Draw LiDAR scan points during and right after LIDAR_SCAN
    phase = frame["phase"]
    if phase in ("lidar_scan", "return_from_scan", "turn_to_approach", "oblique_approach"):
        rx, ry, _ = frame["pose"]
        for pt in trace.get("scan_points_xy", []):
            p_pt = to_px(pt[0], pt[1])
            if 0 <= p_pt[0] < LEFT_W and 0 <= p_pt[1] < H:
                if phase == "lidar_scan":
                    cv2.line(img, to_px(rx, ry), p_pt, (55, 85, 65), 1, cv2.LINE_AA)
                cv2.circle(img, p_pt, 2, CYAN, -1, cv2.LINE_AA)

    # Draw LiDAR estimated basket center marker once scan is done
    est_xy = summary.get("lidar_estimated_xy")
    scan_end_t = summary.get("phase_times", {}).get("return_from_scan", 999.0)
    if est_xy and frame["t_s"] >= scan_end_t - 0.15:
        ep = to_px(est_xy[0], est_xy[1])
        cv2.circle(img, ep, int(round(RIM * scale)), CYAN, 1, cv2.LINE_AA)
        cv2.drawMarker(img, ep, CYAN, cv2.MARKER_CROSS, 12, 1, cv2.LINE_AA)

    # Draw robot trajectory trail
    if len(trail_xy) >= 2:
        pts = np.array([to_px(u, v) for u, v in trail_xy], dtype=np.int32)
        cv2.polylines(img, [pts], False, (120, 180, 150), 2, cv2.LINE_AA)

    # Draw basket
    bx, by, bz = frame["basket"]
    bp = to_px(bx, by)
    rim_px = int(round(RIM * scale))
    inner_px = int(round(0.118 * scale))
    cv2.circle(img, bp, rim_px, AMBER if frame["basket_held"] else WHITE, 3, cv2.LINE_AA)
    cv2.circle(img, bp, inner_px, (55, 45, 35), -1, cv2.LINE_AA)
    cv2.circle(img, bp, inner_px, GRAY, 1, cv2.LINE_AA)

    # Draw dynamic cargo balls inside basket
    ball_px = max(4, int(round(BALL * scale)))
    for bxyz in frame["balls"]:
        cv2.circle(img, to_px(bxyz[0], bxyz[1]), ball_px, BLUE, -1, cv2.LINE_AA)
        cv2.circle(img, to_px(bxyz[0], bxyz[1]), ball_px, WHITE, 1, cv2.LINE_AA)

    # Draw 3-wheel robot CAD hull
    rx, ry, ryaw = frame["pose"]
    c, s = math.cos(ryaw), math.sin(ryaw)
    rot_hull = np.column_stack([rx + c * hull[:, 0] - s * hull[:, 1], ry + s * hull[:, 0] + c * hull[:, 1]])
    hull_pts = np.array([to_px(u, v) for u, v in rot_hull], dtype=np.int32)
    cv2.fillPoly(img, [hull_pts], (70, 115, 95))
    cv2.polylines(img, [hull_pts], True, MINT, 2, cv2.LINE_AA)

    # Draw 3 swerve wheel modules with live steering angle
    wheels = frame.get("wheels", [])
    for (wx_b, wy_b), wstate in zip(WHEEL_OFFSETS_BODY, wheels):
        wx = rx + c * wx_b - s * wy_b
        wy = ry + s * wx_b + c * wy_b
        steer = ryaw + wstate[0]
        dx_w = 0.055 * math.cos(steer)
        dy_w = 0.055 * math.sin(steer)
        cv2.line(img, to_px(wx - dx_w, wy - dy_w), to_px(wx + dx_w, wy + dy_w), AMBER, 4, cv2.LINE_AA)
        cv2.circle(img, to_px(wx, wy), 3, WHITE, -1, cv2.LINE_AA)

    # Draw LiDAR forward arrow (CAD -Y)
    lh = ryaw - math.pi / 2.0
    l0 = to_px(rx + 0.20 * math.cos(lh), ry + 0.20 * math.sin(lh))
    l1 = to_px(rx + 0.36 * math.cos(lh), ry + 0.36 * math.sin(lh))
    cv2.arrowedLine(img, l0, l1, CYAN, 2, cv2.LINE_AA, tipLength=0.35)

    # Draw side-elevation mini-panel at bottom-left (showing basket Z height & balls)
    elev_x0, elev_y0, elev_w, elev_h = 24, 520, 320, 120
    cv2.rectangle(img, (elev_x0, elev_y0), (elev_x0 + elev_w, elev_y0 + elev_h), PANEL, -1)
    cv2.rectangle(img, (elev_x0, elev_y0), (elev_x0 + elev_w, elev_y0 + elev_h), (75, 85, 95), 1)
    floor_y = elev_y0 + elev_h - 20
    cv2.line(img, (elev_x0 + 10, floor_y), (elev_x0 + elev_w - 10, floor_y), WOOD, 2)
    z_scale = 260.0  # px per meter
    bc_x = elev_x0 + elev_w // 2
    bz_px = int(round(floor_y - bz * z_scale))
    bw_px = int(round(RIM * z_scale))
    bh_px = int(round(0.24 * z_scale))
    cv2.rectangle(img, (bc_x - bw_px, bz_px - bh_px), (bc_x + bw_px, bz_px), AMBER if frame["basket_held"] else WHITE, 2)
    for bxyz in frame["balls"]:
        rel_x = bxyz[0] - bx
        bpx = int(round(bc_x + rel_x * z_scale))
        bpy = int(round(floor_y - bxyz[2] * z_scale))
        cv2.circle(img, (bpx, bpy), max(5, int(round(BALL * z_scale))), BLUE, -1, cv2.LINE_AA)
    cv2.putText(
        img,
        f"SIDE ELEVATION  Basket Z: {bz * 1000.0:4.1f} mm",
        (elev_x0 + 10, elev_y0 + 18),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.46,
        GRAY,
        1,
        cv2.LINE_AA,
    )

    # Phase banner at bottom of left viewport
    cv2.putText(
        img,
        f"T{summary['lane']} DISPLACED BASKET  |  3-WHEEL PHYSX + LIDAR + Z/R/THETA",
        (24, 34),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.58,
        MINT,
        1,
        cv2.LINE_AA,
    )
    cv2.putText(
        img,
        f"PHASE: {phase.upper()}",
        (365, 565),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.82,
        WHITE,
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        img,
        f"t = {frame['t_s']:5.2f} / {duration:5.2f} s",
        (365, 602),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.62,
        CYAN,
        1,
        cv2.LINE_AA,
    )

    # Progress bar
    bar_x0, bar_x1, bar_y = 24, LEFT_W - 24, 682
    cv2.line(img, (bar_x0, bar_y), (bar_x1, bar_y), (75, 85, 95), 5)
    prog = min(1.0, max(0.0, frame["t_s"] / max(duration, 1e-6)))
    cv2.line(img, (bar_x0, bar_y), (int(bar_x0 + (bar_x1 - bar_x0) * prog), bar_y), MINT, 5)

    # Right HUD panel
    cv2.rectangle(img, (LEFT_W, 0), (W, H), PANEL, -1)
    cv2.line(img, (LEFT_W, 0), (LEFT_W, H), (70, 80, 90), 2)

    y = 40
    cv2.putText(img, "TRENCH BASKET", (HUD_X, y), cv2.FONT_HERSHEY_SIMPLEX, 0.72, WHITE, 2, cv2.LINE_AA)
    cv2.putText(img, "PHYSX", (HUD_X + 205, y), cv2.FONT_HERSHEY_SIMPLEX, 0.72, MINT, 2, cv2.LINE_AA)
    y += 22
    cv2.line(img, (HUD_X, y), (W - 20, y), (75, 85, 95), 1)

    def row(label: str, val: str, color=WHITE):
        nonlocal y
        y += 32
        cv2.putText(img, label, (HUD_X, y), cv2.FONT_HERSHEY_SIMPLEX, 0.46, GRAY, 1, cv2.LINE_AA)
        cv2.putText(img, val, (HUD_X + 155, y), cv2.FONT_HERSHEY_SIMPLEX, 0.48, color, 2, cv2.LINE_AA)

    row("Scenario", summary["name"][:20], CYAN)
    row("Basket Offset", f"{summary['dx_mm']:+.0f}, {summary['dy_mm']:+.0f} mm", AMBER)
    row("Basket Yaw / Cargo", f"{summary['yaw_deg']:+.0f} deg / {summary['cargo_count']} balls", WHITE)
    y += 10
    cv2.line(img, (HUD_X, y), (W - 20, y), (65, 75, 85), 1)

    lidar_err = summary.get("lidar_error_mm")
    row("LiDAR Est Err", f"{lidar_err:.2f} mm" if lidar_err is not None else "N/A", GREEN if (lidar_err is not None and lidar_err < 5.0) else AMBER)
    oblique = summary.get("oblique_yaw_deg")
    row("Oblique Grasp", f"{oblique:+.1f} deg" if oblique is not None else "N/A", MINT)
    gr = summary.get("grasp_radial_mm")
    row("Rim Residual", f"{gr:.2f} mm" if gr is not None else "N/A", GREEN if (gr is not None and gr <= 10.0) else AMBER)
    y += 10
    cv2.line(img, (HUD_X, y), (W - 20, y), (65, 75, 85), 1)

    xy_err = math.hypot(frame["pose"][0] - frame["ref_pose"][0], frame["pose"][1] - frame["ref_pose"][1]) * 1000.0
    row("Base XY Err", f"{xy_err:5.1f} mm", WHITE)
    row("Wood Clearance", f"{frame['wood_mm']:5.1f} mm", GREEN if frame["wood_mm"] >= 5.0 else RED)
    row("Arm Z / R", f"{frame['arm'][1]*1000:5.1f} / {frame['arm'][2]*1000:5.1f} mm", WHITE)
    row("Arm Theta", f"{math.degrees(frame['arm'][0]):+6.1f} deg", WHITE)
    row("Basket Held", "YES (CARRY)" if frame["basket_held"] else "NO", AMBER if frame["basket_held"] else GRAY)
    row("Cargo Inside", "ALL OK" if summary["cargo_contained"] else "LOST", GREEN if summary["cargo_contained"] else RED)
    y += 16
    cv2.line(img, (HUD_X, y), (W - 20, y), (65, 75, 85), 1)

    y += 30
    cv2.putText(img, "3-Wheel FirmwareControl + SwervePlant", (HUD_X, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, MINT, 1, cv2.LINE_AA)
    y += 24
    cv2.putText(img, "Mixed-pixel Mesh LiDAR (+2% bias)", (HUD_X, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, GRAY, 1, cv2.LINE_AA)
    y += 24
    cv2.putText(img, "Virtual grasp constraint (see README)", (HUD_X, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, GRAY, 1, cv2.LINE_AA)
    y += 24
    cv2.putText(img, f"Outcome: {summary['outcome'].upper()}", (HUD_X, y), cv2.FONT_HERSHEY_SIMPLEX, 0.56, GREEN if summary["outcome"] == "success" else RED, 2, cv2.LINE_AA)

    return img


def render_trace_to_mp4(trace_path: Path, out_mp4: Path, hold_end_s: float = 1.5) -> dict:
    """Render a recorded PhysX trace JSON into a H.264 MP4 and verify full decode."""
    trace = json.loads(trace_path.read_text())
    frames = trace["frames"]
    if not frames:
        raise ValueError(f"Empty trace: {trace_path}")
    duration = float(frames[-1]["t_s"])
    total_frames = int(math.ceil((duration + hold_end_s) * FPS)) + 1

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "20",
        "-preset",
        "medium",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    trail: list[tuple[float, float]] = []
    try:
        for i in range(total_frames):
            t_s = min(duration, i / FPS)
            fr = _interp_frame(frames, t_s)
            if not trail or math.dist(trail[-1], (fr["pose"][0], fr["pose"][1])) > 0.015:
                trail.append((fr["pose"][0], fr["pose"][1]))
            img = _draw_frame(trace, fr, trail, duration)
            assert proc.stdin is not None
            proc.stdin.write(img.tobytes())
        assert proc.stdin is not None
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg exited with code {ret}")
    finally:
        if proc.poll() is None:
            proc.kill()

    return verify_mp4_decode(out_mp4, expected_min_frames=total_frames - 2)


def verify_mp4_decode(mp4_path: Path, expected_min_frames: int = 30) -> dict:
    """Decode every frame of mp4_path with ffmpeg to prove it plays cleanly to the end."""
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    check = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(mp4_path), "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if check.returncode != 0 or check.stderr.strip():
        raise RuntimeError(f"ffmpeg decode error on {mp4_path}: {check.stderr.strip()}")
    gen = imageio_ffmpeg.read_frames(str(mp4_path))
    meta = next(gen)
    count = 0
    for _ in gen:
        count += 1
    width, height = meta["size"]
    fps = float(meta["fps"])
    if count < expected_min_frames:
        raise RuntimeError(f"Decoded only {count} frames (< {expected_min_frames}) from {mp4_path}")
    return {
        "path": str(mp4_path),
        "decoded_frames": count,
        "width": int(width),
        "height": int(height),
        "fps": round(fps, 2),
        "duration_s": round(count / max(fps, 1.0), 2),
        "size_bytes": mp4_path.stat().st_size,
        "decode_verified": True,
    }
