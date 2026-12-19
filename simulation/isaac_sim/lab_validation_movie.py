"""Add measurements to RTX frames from lab_validation_replay.py and encode H.264."""
import argparse
import json
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from lab_validation_replay import FOCAL, FPS, MU, ROUTES, SIZE, WIDTH, layout, recording, viewpoint

W, H = SIZE
WHITE = "#f7fbfe"
SECONDARY = "#c1d1dc"
INK = "#10202e"
AQUA = "#56e8eb"
GOLD = "#ffce6d"
STOP = "#ff8c80"
OK = "#69ecc0"
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-{}.ttc"


@lru_cache
def font(size, weight="Medium"):
    return ImageFont.truetype(FONT.format(weight), size)


def text(draw, pos, label, size=26, color=WHITE, anchor="lm", weight="Medium"):
    draw.text(pos, label, fill=color, font=font(size, weight), anchor=anchor)


def tag(draw, x, y, label, color=WHITE, width=130, size=24):
    draw.rounded_rectangle((x-width/2, y-22, x+width/2, y+22), radius=9, fill=(8, 24, 37, 220))
    text(draw, (x, y-1), label, size, color, "mm")


def project(point, eye, target):
    front = target - eye
    front /= np.linalg.norm(front)
    right = np.cross(front, [0., 0., 1.])
    right /= np.linalg.norm(right)
    up = np.cross(right, front)
    rel = point - eye
    f = W * FOCAL / WIDTH / (rel @ front)
    return round(W/2 + f * (rel @ right)), round(H/2 - f * (rel @ up))


def result(row, frame):
    if frame * .02 < row["elapsed_s"]:
        return "", WHITE
    if not row["failed"]:
        return "終端収束", OK
    reason = row["reason"]
    if "position error" in reason:
        return "位置差で停止", STOP
    if reason == "profile_yaw":
        return "方位差で停止", STOP
    if reason == "settle_timeout":
        return "収束時間切れ", GOLD
    return "途中停止", STOP


def decorate(path, shot, data):
    frame = int(path.stem)
    poses, _, rows, indices = data
    eye, target = viewpoint(shot, frame, poses, indices)
    picture = Image.open(path).convert("RGB")
    draw = ImageDraw.Draw(picture, "RGBA")
    draw.rectangle((0, 0, W, 100), fill=(8, 23, 35, 242))
    draw.rectangle((0, H-82, W, H), fill=(8, 23, 35, 243))
    title, subtitle = {
        "wide": ("24台の並列走行", "Isaac Lab    /    8の字 18台   ＋   18 m直線 6台"),
        "cruise": ("直線6台を追走", "後退 18 m    /    目標 900 rpm"),
        "detail": ("駆動輪の動き", "摩擦係数 0.45    /    速度は物理真値"),
        "arc": ("低グリップの8の字", "半径 0.8 m    /    横加速度上限 3.2 m/s²"),
    }[shot]
    accent = AQUA if shot in ("wide", "arc") else GOLD
    draw.rectangle((40, 24, 47, 76), fill=accent)
    text(draw, (68, 46), title, 42, weight="Bold")
    text(draw, (515, 50), subtitle, 28, SECONDARY)
    text(draw, (1480, 49), "予備試験   /   #176・測定輪近似", 25, GOLD, "rm")
    text(draw, (1640, 50), "0.5倍速" if shot == "detail" else "等速", 26, accent, "rm")
    text(draw, (1874, 47), f"{frame*.02:.2f} s", 38, WHITE, "rm", "Bold")
    if shot == "wide":
        # The label anchors are fixed to the ground, not the image bounds.
        for mu in MU:
            x, y = project(layout(ROUTES[0], mu) + [0., 3.75, 0.], eye, target)
            tag(draw, x, y-36, f"μ {mu:.2f}", AQUA, 121, 23)
        for route in ROUTES[:3]:
            x, y = project(layout(route, .25) + [-1.32, 1.55, 0.], eye, target)
            tag(draw, x-59, y, route[-3:], AQUA, 84)
        x, y = project(np.array([8.2, 9.6, 0.]), eye, target)
        tag(draw, x, y-38, "18 m   /   900 rpm", GOLD, 280, 25)
        stopped = settled = 0
        for i, row in enumerate(rows):
            state, color = result(row, frame)
            if not state:
                continue
            x, y = project(poses[frame, i, 0, :3] + [0., 0., .87], eye, target)
            draw.ellipse((x-11, y-11, x+11, y+11), fill=INK)
            draw.ellipse((x-7, y-7, x+7, y+7), fill=color)
            if row["failed"]:
                stopped += 1
            else:
                settled += 1
        text(draw, (42, H-44), "左の3段は横加速度上限（m/s²）  ・  μ は摩擦係数  ・  走行記録を整列して再生", 25)
        text(draw, (1450, H-44), f"●  停止判定  {stopped} 台", 26, STOP, "rm")
        text(draw, (1868, H-44), f"●  終端収束  {settled} 台", 26, OK, "rm")
    elif shot == "cruise":
        for mu in MU:
            i = indices["straight_900", mu]
            row = rows[i]
            x, y = project(poses[frame, i, 0, :3], eye, target)
            label, color = result(row, frame)
            if not label:
                rates = abs(row["trace"][frame, 15:18])
                label = f"{np.mean(rates):.0f} rpm"
                color = OK if np.all((rates >= 855) & (rates <= 945)) else WHITE
            tag(draw, x, y+110, f"μ {mu:.2f}", WHITE, 162, 23)
            tag(draw, x, y+157, label, color, 162, 24)
        text(draw, (42, H-44), "各車の表示は3輪の平均回転数", 26)
        text(draw, (1868, H-44), "3輪すべてが 855〜945 rpm に入ると緑で表示", 26, OK, "rm")
    elif shot == "detail":
        i = indices["straight_900", .45]
        trace = rows[i]["trace"][frame]
        text(draw, (43, H-44), f"車速   {trace[13]:.2f} m/s", 28)
        for k, rate in enumerate(abs(trace[15:18])):
            text(draw, (798+395*k, H-44), f"ID {k+1}     {rate:.0f} rpm", 27,
                 OK if 855 <= rate <= 945 else WHITE)
    elif shot == "arc":
        for mu in MU[:3]:
            row = rows[indices["eight_3.2", mu]]
            label, color = result(row, frame)
            x, y = project(layout("eight_3.2", mu) + [0., 1.6, 0.], eye, target)
            if not label:
                label = f"車速  {row['trace'][frame, 13]:.2f} m/s"
            tag(draw, x, H-130, f"μ {mu:.2f}    {label}", color, 363, 26)
        text(draw, (42, H-44), "水色の線は計画経路。停止判定後の惰走も表示", 25)
        text(draw, (1872, H-44), "F405推定で追従    /    PhysX真値で採点", 25, SECONDARY, "rm")
    return picture


def schedule(length):
    yield "wide", range(0, length, 2)
    yield "cruise", range(0, 172, 2)
    yield "detail", range(172, 256)
    yield "cruise", range(256, min(length, 435), 2)
    yield "arc", range(0, min(length, 382), 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("frames", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stills", action="store_true")
    args = parser.parse_args()
    contract = json.loads((args.run / "validation-contract.json").read_text())
    if (contract["drive_contact"], contract["contact"]) != ("cylinder", "directional_rollers"):
        parser.error("This edit is specific to the recorded #176 passive-roller diagnostic")
    data = recording(args.run, "01-176")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    if args.stills:
        for shot in ("wide", "cruise", "detail", "arc"):
            available = sorted((args.frames / shot).glob("*.png"))
            if available:
                frame = available[int(len(available)*.6)]
                decorate(frame, shot, data).save(args.output.with_name(shot + "-proof.jpg"), quality=92)
        return
    writer = imageio_ffmpeg.write_frames(str(args.output), SIZE, fps=FPS, codec="libx264", macro_block_size=1,
                                       output_params=["-crf", "16", "-preset", "fast", "-threads", "6",
                                                      "-movflags", "+faststart"])
    writer.send(None)
    count = 0
    try:
        for shot, frames in schedule(len(data[0])):
            for frame in frames:
                path = args.frames / shot / f"{frame:04d}.png"
                writer.send(decorate(path, shot, data).tobytes())
                count += 1
            print(shot, count, flush=True)
    finally:
        writer.close()
    assert imageio_ffmpeg.count_frames_and_secs(str(args.output))[0] == count


if __name__ == "__main__":
    main()
