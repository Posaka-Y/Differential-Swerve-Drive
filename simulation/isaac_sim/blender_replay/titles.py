"""Japanese projector titles and instrument overlays for the Blender render pass."""

import json
import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from story import PUSH_VIEW, SHOTS

W, H = 1920, 1080
WHITE = "#f7fbff"
SILVER = "#c8d9e6"
MINT = "#56f2d3"
AMBER = "#ffb34d"
DARK = "#081928"
EDGE = 88


@lru_cache(None)
def font(size, kind):
    if kind in ("num", "label"):
        f = ImageFont.truetype("/usr/share/fonts/truetype/ubuntu/UbuntuSans[wdth,wght].ttf", size)
        f.set_variation_by_axes([95, 700 if kind == "label" else 650])
    elif kind == "mono":
        f = ImageFont.truetype("/usr/share/fonts/truetype/ubuntu/UbuntuSansMono[wght].ttf", size)
        f.set_variation_by_axes([610])
    else:
        f = ImageFont.truetype(f"/usr/share/fonts/opentype/noto/NotoSansCJK-{kind}.ttc", size, index=0)
    return f


def smooth(x):
    x = max(0.0, min(1.0, float(x)))
    return x * x * (3.0 - 2.0 * x)


@lru_cache(None)
def shade(mode):
    x = np.linspace(0, 1, W)[None, :]
    y = np.linspace(0, 1, H)[:, None]

    def ramp(a, b, x):
        s = np.clip((x - a) / (b - a), 0.0, 1.0)
        return s * s * (3.0 - 2.0 * s)

    if mode in ("cover", "finale"):
        a = (0.93 if mode == "finale" else 0.78) * (
            1 - ramp(0.24, 0.55 if mode == "finale" else 0.69, x)
        ) + y * 0.0
    elif mode == "track":
        a = 0.88 * ramp(0.4, 0.81, x) + y * 0.0
    elif mode == "module":
        a = 0.86 * ramp(0.60, 0.98, y) + 0.56 * (1 - ramp(0.0, 0.23, y)) + x * 0.0
    elif mode == "field":
        a = np.maximum(0.91 * (1 - ramp(0, 0.255, y)), 0.84 * ramp(0.79, 1.03, y)) + x * 0.0
        a *= 0.74 + 0.26 * ramp(0.03, 0.35, abs(x - 0.5))
    else:
        a = np.maximum(0.62 * (1 - ramp(0.0, 0.34, y)), 0.8 * ramp(0.735, 1.02, y)) + x * 0.0
    layer = Image.new("RGBA", (W, H), (4, 15, 28, 0))
    layer.putalpha(Image.fromarray(np.round(255 * np.clip(a, 0, 1)).astype("uint8")))
    return layer


def stamp(draw, x, y, text, size, c=WHITE, kind="Bold", anchor="lm", track=0):
    f = font(size, kind)
    if track:
        length = sum(f.getlength(ch) for ch in text) + (len(text) - 1) * track
        if anchor.startswith("r"):
            x -= length
        for char in text:
            draw.text((round(x), round(y)), char, font=f, fill=c, anchor="lm")
            x += f.getlength(char) + track
    else:
        draw.text((int(x), int(y)), text, font=f, fill=c, anchor=anchor)


def emblem(d, x, y, s, color):
    u = np.linspace(0.0, math.tau, 129)
    xy = np.c_[np.cos(u) * s + x, np.sin(u) * np.cos(u) * s * 0.97 + y]
    d.line([tuple(p) for p in xy], color, max(3, int(s * 0.12)), joint="curve")
    d.ellipse((x + s - 5, y - 5, x + s + 5, y + 5), WHITE)


def cover(d, frame):
    drift = round(16 * (1 - smooth((frame - 1) / 22)))
    x = 104
    emblem(d, x + 36, 310 + drift, 33, MINT)
    stamp(d, x + 105, 309 + drift, "DIFFERENTIAL SWERVE DRIVE", 32, MINT, "label", track=3)
    stamp(d, x - 6, 466 + drift, "差動スワーブ", 144, WHITE, "Black")
    stamp(d, x, 621 + drift, "8の字走行と開幕4球の回収", 52, WHITE, "Bold")
    d.line((x, 720, x + round(160 * smooth(frame / 24)), 720), MINT, 6)
    stamp(d, x, 950, "ISAAC LAB   /   PHYSX     +     BLENDER", 29, SILVER, "label", track=2)


def module(d):
    stamp(d, EDGE, 78, "差動スワーブの仕組み", 41)
    stamp(d, W - EDGE, 78, "0.5 倍速", 33, WHITE, "Bold", "rm")
    stamp(d, EDGE, 862, "2つのモーターで1輪を動かす", 66, WHITE, "Black")
    stamp(d, EDGE, 974, "回転数の和で操舵、差で駆動", 43, MINT, "Bold")


def course(d, label, t, run, summary, short):
    stop = label == "baseline"
    accent = AMBER if stop else MINT
    speed = float(np.interp(t, run["t"], run["speed"]))
    gain = summary["lane_input"]["tune"]["kp_xy"]
    row = summary["score"]
    mark = "基準設定" if stop else "候補 6"
    if short:
        mark = "走行試験"
    d.rectangle((EDGE, 64, EDGE + 7, 95), accent)
    stamp(d, EDGE + 27, 78, f"{mark}     /     位置ゲイン {gain:.1f}     /     ジャイロ 1 kHz", 34, SILVER)
    title = "8の字で出発点に戻る" if stop or short else "位置補正を強くして再試行"
    stamp(d, EDGE - 2, 162, title, 65, WHITE, "Black")
    stamp(d, 1450, 108, "車速", 33, SILVER)
    stamp(d, 1721, 102, f"{speed:.2f}", 83, WHITE, "mono", "rm")
    stamp(d, 1743, 117, "m/s", 40, WHITE, "label")
    x2, width = W - EDGE, 386
    y, left = 169, x2 - width
    d.line((left, y, x2, y), "#415b6b", 9)
    meter = int(width * min(speed / 2.25, 1.0))
    if meter:
        d.line((left, y, left + meter, y), accent, 9)
    tick = left + round(width * 2.0 / 2.25)
    d.line((tick, y - 11, tick, y + 12), WHITE, 3)
    stamp(d, x2, 213, "目標 2.0 m/s", 28, SILVER, "Medium", "rm")
    if stop and t >= row["motion_s"]:
        stamp(d, EDGE, 918, f"{row['motion_s']:.2f} 秒で停止判定", 54, accent, "Black")
        stamp(d, EDGE, 995, f"追従誤差 {row['f405_peak_mm']:.1f} mm　／　上限 150 mm", 37)
    elif not stop and t >= row["motion_s"]:
        stamp(d, EDGE, 918, "出発点まで戻って停止", 52, accent, "Black")
        stamp(
            d,
            EDGE,
            994,
            f"静止後の位置差 {row['truth_end_mm']:.1f} mm　　方位差 {abs(row['truth_end_deg']):.2f}°",
            37,
        )
    elif stop:
        stamp(d, EDGE, 944, "直線2か所で 2 m/s を狙う", 48)
        stamp(d, EDGE, 1008, "3輪の取付角ずれは 0°", 30, SILVER, "Medium")
    else:
        peaks = row["crossings"]
        if t < peaks[0]["truth_at_s"]:
            stamp(d, EDGE, 945, "車体の向きを保ちながら走る", 47)
            stamp(d, EDGE, 1008, "3輪の取付角ずれは 0°", 30, SILVER, "Medium")
        else:
            stamp(d, EDGE, 943, "各直線の最高速度  ／  100 ms平均", 30, SILVER, "Medium")
            for index, item in enumerate(peaks):
                x = EDGE + index * 425
                if t >= item["truth_at_s"]:
                    stamp(d, x, 1005, f"{index + 1}本目", 34)
                    stamp(d, x + 125, 1001, f"{item['truth_mps']:.2f}", 56, accent, "mono")
                    stamp(d, x + 282, 1005, "m/s", 34, WHITE, "label")
    # The gradient leaves the centre clear so the trail and the crossing remain legible.
    lx, ly = 1441, 941
    for i in range(4):
        d.line((lx + i * 24, ly, lx + i * 24 + 12, ly), SILVER, 4)
    stamp(d, lx + 102, ly - 3, "目標", 31, WHITE, "Medium")
    d.line((lx + 205, ly, lx + 288, ly), accent, 8)
    stamp(d, lx + 307, ly - 3, "軌跡", 31, WHITE, "Medium")
    stamp(d, W - EDGE, 1007, "シミュレーション  /  等速", 29, SILVER, "Medium", "rm")


def offset(d, t, cases):
    x = 1080
    stamp(d, x, 182, "8の字走行   /   同じ制御設定で各1走", 35, MINT)
    stamp(d, x, 302, "出発点からのずれ", 72, WHITE, "Black")
    scale = 16.0
    for i, (title, label, c) in enumerate(
        (("取付角ずれなし", "tuned", MINT), ("取付角ずれあり", "offset", AMBER))
    ):
        y = 458 + 193 * i
        score = cases[label]["score"]["truth_end_mm"]
        stamp(d, x, y, title, 38)
        stamp(d, 1742, y - 6, f"{score:.1f}", 57, c, "mono", "rm")
        stamp(d, 1755, y, "mm", 35, WHITE, "label")
        d.rectangle((x, y + 49, x + 640, y + 72), "#385164")
        d.rectangle((x, y + 49, x + int(scale * score * smooth((t - 6.05 - i * 0.24) / 0.68)), y + 72), c)
        dx = x + scale * 30
        d.line((dx, y + 38, dx, y + 84), WHITE, 4)
    stamp(d, x + 480, 786, "判定基準 30 mm", 30, WHITE, "Medium", "mm")
    stamp(d, x, 903, "ずれありの設定は 1.7°、1.0°、3.7°", 34, SILVER, "Medium")
    stamp(d, x, 973, "シミュレーション  /  走行後半を再生", 29, SILVER, "Medium")


def pusher(d, run, t):
    """Show the rectangular PhysX contact surface at ball-centre height, in the clear shot only."""
    (tx, ty, tz), azimuth, elevation, width, focal = PUSH_VIEW
    assert azimuth == 0 and focal == 0
    # opening_four_ball.make_stage: the proxy translates without rotating.
    x, y = (np.interp(t, run["t"], p) for p in run["root"][:, :2].T)
    e = math.radians(elevation)
    u = W / 2 + (y + 0.006 - ty) * W / width
    v = H / 2 + ((x - tx) * math.sin(e) - (0.0325 - tz) * math.cos(e)) * W / width
    dx, dy = 0.675 / 2 * W / width, 0.673 / 2 * math.sin(e) * W / width
    l, b, r, a = map(round, (u - dx, v + dy, u + dx, v - dy))
    d.rectangle((l, a, r, b), outline=(255, 207, 95, 218), width=4)
    for i, j in ((l, a), (l, b), (r, a), (r, b)):
        d.line(
            [(i + (28 if i == l else -28), j), (i, j), (i, j + (28 if j == a else -28))],
            fill="#ffdb68",
            width=7,
        )


def field(d, label, t, run, speed, short):
    index = max(0, np.searchsorted(run["t"], t, side="right") - 1)
    stored = int(run["stored"][index])
    phase = {
        "clear": "6球を押し出して進路を確保",
        "approach": "列の外側から回り込む",
        "pickup": "1球目を吸着して持ち上げる",
        "lift": "アームを回してかごへ",
        "drop": "1球目をかごへ落とす",
        "second": "2球目を回収",
        "red09": "2球目を投入",
        "third": "3球目を回収",
        "red10": "3球目を投入",
        "around": "反対側から4球目へ" if t < 95.34 else "4球目を持って回り込む",
        "red11": "最後の1球を投入",
    }[label]
    stamp(d, EDGE, 61, "競技シム   /   開幕4球", 31, MINT)
    stamp(d, EDGE, 129, phase, 50, WHITE, "Black")
    stamp(d, 1524, 86, "収納", 35, WHITE, "Bold")
    stamp(d, 1687, 82, str(stored), 77, WHITE, "mono", "rm")
    stamp(d, 1710, 91, "/ 4", 53, WHITE, "mono")
    for i in range(4):
        x = 1633 + i * 47
        if i < stored:
            d.ellipse((x - 11, 142 - 11, x + 11, 142 + 11), "#ff5849", WHITE, 2)
        else:
            d.ellipse((x - 11, 142 - 11, x + 11, 142 + 11), None, "#e5ecf4", 3)
    if label == "clear":
        pusher(d, run, t)
        note = "黄線の箱で車体を近似し、球との接触を計算"
    elif label in ("drop", "red09", "red10", "red11"):
        note = "解放後の落下と跳ね返りは PhysX で計算"
    elif label in ("pickup", "lift"):
        note = "保持中の球は吸着口に追従"
    else:
        note = "車体とアームは計画軌道を再生"
    stamp(d, EDGE, 1000, note, 34, WHITE, "Bold")
    stamp(d, W - EDGE, 1000, ("等速" if speed == 1 else f"{speed:g} 倍速"), 35, WHITE, "Bold", "rm")


def parallel(d, t, report):
    rows = report["rows"]
    stopped = sum(not r["finished"] and t >= r["motion_s"] for r in rows)
    arrived = all(t >= r["motion_s"] for r in rows)
    stamp(d, 78, 72, "48走を同時に試す", 61, WHITE, "Black")
    stamp(d, 1841, 74, "6条件 ×（基準2走 ＋ 候補6走）", 37, SILVER, "Bold", "rm")
    names = ("基準 A", "基準 B", "候補 6", "候補 7", "候補 8", "候補 9", "候補 10", "候補 11")
    for c, name in enumerate(names):
        stamp(d, 292 + c * 208, 168, name, 31, WHITE, "Bold", "mm")
    for r, name in enumerate(("標準", "角度差 0°", "低摩擦", "高摩擦", "遅延", "複合外乱")):
        stamp(d, 169, 259 + r * 115, name, 26, SILVER, "Medium", "rm")
    for i in range(7):
        y = 202 + i * 115
        d.line((64, y, 1855, y), "#273d4a", 2 if i in (0, 6) else 1)
    d.line((603, 144, 603, 892), "#2a4156", 2)
    for x, clr, label, num in (
        (81, MINT, "終端に到達" if arrived else "走行中・到達", 48 - stopped),
        (525, AMBER, "途中で停止", stopped),
    ):
        d.line((x, 982, x + 49, 982), clr, 8)
        stamp(d, x + 74, 980, label, 34, WHITE)
        stamp(d, x + 366, 981, str(num), 49, clr, "mono", "rm")
    if t >= 13.2:
        stamp(
            d,
            1840,
            980,
            "速度・整定・帰着を達成   " + str(sum(r["success"] for r in rows)) + " / 48",
            39,
            WHITE,
            "Bold",
            "rm",
        )
    else:
        stamp(d, 1840, 980, "走行シミュレーション  /  2 倍速", 32, SILVER, "Medium", "rm")


def finale(d, report):
    x = 98
    settles = [r["settled_s"] for r in report["releases"]]
    stamp(d, x, 256, "競技シミュレーション   /   開幕", 36, MINT)
    stamp(d, x, 419, "4球すべて収納", 94, WHITE, "Black")
    d.line((x, 534, x + 154, 534), MINT, 6)
    stamp(d, x, 649, "解放から静止判定まで", 39, SILVER, "Medium")
    stamp(d, x, 757, f"{min(settles):.2f} – {max(settles):.2f}", 76, WHITE, "num")
    stamp(d, x + 376, 770, "秒", 42, WHITE, "Bold")
    stamp(d, x, 951, "車体・アームは計画軌道  /  球・かごは物理計算", 29, SILVER, "Medium")


class Titles:
    def __init__(self, work):
        self.data, self.cases = {}, {}
        for src in {s.source for s in SHOTS.values()}:
            self.cases[src] = json.loads((work / f"{src}.json").read_text())
            with np.load(work / f"{src}.npz") as source:
                self.data[src] = {
                    name: source[name] for name in ("t", "speed", "stored", "root") if name in source
                }

    def overlay(self, label, frame, short=False):
        shot = SHOTS[label]
        t = shot.time(frame)
        mode = (
            "cover"
            if label == "cover"
            else "finale"
            if label == "finale"
            else "field"
            if shot.source == "opening"
            else shot.lens
        )
        layer = shade(mode).copy()
        draw = ImageDraw.Draw(layer)
        if label == "cover":
            cover(draw, frame)
        elif label == "parallel":
            parallel(draw, t, self.cases["parallel"])
        elif label == "module":
            module(draw)
        elif label == "offset":
            offset(draw, t, self.cases)
        elif label == "finale":
            finale(draw, self.cases["opening"])
        elif shot.lens == "course":
            course(draw, label, t, self.data[shot.source], self.cases[shot.source], short)
        else:
            field(draw, label, t, self.data["opening"], shot.speed, short)
        return layer
