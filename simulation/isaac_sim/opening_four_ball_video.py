"""Render the measured balls, basket and replayed poses from the opening run."""
import argparse
from bisect import bisect_right
from functools import lru_cache
import json
import math
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial.transform import Rotation

from camp_deposit_bench import Field, HEIGHT, RADIUS, RIM

FPS = 25
SIZE = (1280, 800)
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-{}.ttc"
TARGETS = ("Red04", "Red09", "Red10", "Red11")
PUSHED = {"Red01", "Red02", "Red03", "Red05", "Red06", "Red07"}
PHASES = dict(align="退避位置へ移動", push_north="05・06・07を押す", cross="南側へ移動",
              push_south="01・02・03を押す", settle_push="押し出し後の静止を待つ",
              approach="回収位置へ移動", pickup="回収・持ち上げ", carry="保持して移動",
              deposit="かご上の投入位置へ", release="球を解放・静止を確認",
              retract="アームを退避", complete="4球の収納を確認")
INK, MUTED, BLUE, RED, GREEN = "#1d2d3a", "#52636c", "#1a7080", "#bb4557", "#517855"
GOLD = "#ac773b"
MAP_SCALE = 87


@lru_cache
def font(size, bold=False):
    return ImageFont.truetype(FONT.format("Bold" if bold else "Regular"), size)


def text(draw, xy, label, size=18, color=INK, bold=False, anchor=None):
    draw.text(xy, label, fill=color, font=font(size, bold), anchor=anchor)


def disc(draw, p, radius, color, outline=None):
    x, y = p
    draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color, outline=outline, width=2)


def map_xy(p):
    return 99 + MAP_SCALE*p[0], 724 - MAP_SCALE*p[1]


def close_xy(p):
    return 1001 + 790*p[0], 547 - 790*p[1]


def base_layer():
    canvas = Image.new("RGB", SIZE, "#f3f6f7")
    d = ImageDraw.Draw(canvas)
    text(d, (54, 22), "赤側の開幕 · 4球の連続投入", 33, bold=True)
    text(d, (56, 69), "同じPhysXステージで退避から収納まで  /  2倍速", 17, MUTED)
    d.rectangle((*map_xy((0, 6.924)), *map_xy((7, 0))), fill="#e9f0e6", outline="#a8baaa")
    for lo, hi in Field().walls[:-3]:
        d.rectangle((*map_xy((lo[0], hi[1])), *map_xy((hi[0], lo[1]))), fill="#d9cfb9")
    d.rounded_rectangle((814, 118, 1226, 724), 16, fill="white", outline="#dce4e8")
    text(d, (842, 312), "かご周辺 · 上面", 18, bold=True)
    text(d, (842, 691), "青い点は吸着口が保持する球の中心目標", 14, MUTED)
    for p, color, name in ((58, GOLD, "退避6球"), (200, RED, "回収4球"), (342, GREEN, "残す5球")):
        disc(d, (p+7, 752), 5, color)
        text(d, (p+20, 741), name, 15, MUTED)
    text(d, (819, 754), "足回り・アームは計画軌道を再生", 15, MUTED)
    return canvas


def ball_color(name):
    return RED if name in TARGETS else GOLD if name in PUSHED else GREEN


def draw_frame(base, frame):
    canvas = base.copy()
    d = ImageDraw.Draw(canvas)
    phase = frame["phase"]
    heading = PHASES[phase]
    active = frame["active"]
    if phase == "approach" and active == "Red04":
        heading = "04の南側を回り込む"
    elif active:
        heading = f"{active[-2:]}  {heading}"
    text(d, (840, 142), heading, 23, bold=True)
    text(d, (842, 185), f"シム時刻  {frame['t_s']:05.1f} s", 16, MUTED)
    for i, name in enumerate(TARGETS):
        x = 842 + i*88
        stored = name in frame["stored"]
        color = GREEN if stored else BLUE if name == active else MUTED
        d.rounded_rectangle((x, 229, x+79, 287), 8, fill="#edf5ee" if stored else "#edf2f5")
        text(d, (x+39, 246), name[-2:], 19, color, True, "mm")
        text(d, (x+39, 271), "収納済" if stored else "動作中" if name == active else "待機", 12, color, anchor="mm")

    basket = np.array(frame["basket"])
    inv = Rotation.from_quat(basket[3:]).inv()
    disc(d, map_xy(basket), RIM*MAP_SCALE, "#f8ebc1", GOLD)
    disc(d, close_xy((0, 0)), RIM*790, "#faf2da", GOLD)
    base_xy = np.asarray(frame["pose"][:2])
    yaw = math.radians(frame["pose"][2] - 90)
    rot = np.array([[math.cos(yaw), -math.sin(yaw)], [math.sin(yaw), math.cos(yaw)]])
    box = np.array([[-.3365, -.3315], [.3365, -.3315], [.3365, .3435], [-.3365, .3435]])
    d.polygon([map_xy(p) for p in box@rot.T+base_xy], fill="#bed4d7", outline=BLUE, width=2)
    disc(d, map_xy(base_xy), 4, BLUE)
    tip = frame["tip_m"]
    if tip:
        d.line((map_xy(base_xy), map_xy(tip)), fill=BLUE, width=2)
        disc(d, map_xy(tip), 4, BLUE)
        local_tip = inv.apply(np.asarray(tip) - basket[:3])
        if np.linalg.norm(local_tip[:2]) < .19:
            disc(d, close_xy(local_tip), 5, BLUE)
    for name, xyz in frame["balls"].items():
        point = map_xy(xyz)
        color = ball_color(name)
        disc(d, point, 7, color, "white")
        text(d, point, name[-2:], 9, "white", True, "mm")
        relative = inv.apply(np.asarray(xyz)-basket[:3])
        if np.linalg.norm(relative[:2]) <= .19 and (name == active or name in frame["stored"]):
            p = close_xy(relative)
            disc(d, p, RADIUS*790, color, "white")
            text(d, p, name[-2:], 15, "white", True, "mm")
            if name == active:
                text(d, (842, 350), f"球底の高さ  {1000*(relative[2]-RADIUS-HEIGHT):+.0f} mm  （かご縁基準）", 15, MUTED)
    return canvas


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    frames = [json.loads(line) for line in args.trace.read_text().splitlines()]
    times = [frame["t_s"] for frame in frames]
    base = base_layer()
    writer = imageio_ffmpeg.write_frames(str(args.output), SIZE, fps=FPS, codec="libx264",
                                         output_params=["-crf", "19", "-preset", "veryfast", "-movflags", "+faststart"])
    writer.send(None)
    try:
        for t in np.arange(0., times[-1]+2., 2./FPS):
            frame = frames[bisect_right(times, t)-1]
            writer.send(draw_frame(base, frame).tobytes())
    finally:
        writer.close()


if __name__ == "__main__":
    main()
