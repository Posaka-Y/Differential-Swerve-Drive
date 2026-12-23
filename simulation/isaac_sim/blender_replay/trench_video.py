"""Prepare, caption and encode a four-trench replay from saved Isaac Lab lanes."""
import argparse
import csv
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
FPS = 30
LEAD, TAIL = 1.5, 3.5  # seconds held before the first and after the last sample
W, H = 1920, 1080


def field_pose(plan, a):
    """Lane-relative millimetres to field metres. Blue starts facing west."""
    return np.column_stack((plan.plan.home.real-a[:, 1]/1000,
                            plan.plan.home.imag+plan.sign*a[:, 2]/1000,
                            np.radians(a[:, 3]+90)+math.pi))


def prepare(work, batch, case, main, rival):
    from replay_data import BASE_Z, channels
    from lab_translation_odometry import COUNTS_PER_RAD
    from scipy.integrate import cumulative_trapezoid
    from tools.localization.eval_trench_lines import TIMBER_BOXES
    from trench_night_plan import LocalPlan

    job = json.loads(batch.with_suffix(".json").read_text())
    rows = list(csv.DictReader(batch.with_suffix(".csv").open()))
    frames = json.loads((work/"meshes/drive.json").read_text())
    boxes = np.array(list(TIMBER_BOXES.values()))
    out = {}
    with np.load(batch.with_suffix(".npz")) as data:
        for key, setting in (("main", main), ("rival", rival)):
            (i,) = [i for i, l in enumerate(job["lanes"]) if l["case"] == case and
                    tuple(l["trench"][k] for k in ("accel", "brake", "cap")) == setting]
            lane, row, a = job["lanes"][i], rows[i], data["trace"][i]
            if row["ok"] != "True" or lane["mirrored"]:
                raise ValueError(f"lane {i} is not a passing blue run")
            plan = LocalPlan(lane)
            t = a[:, 0]-a[0, 0]
            pose = field_pose(plan, a)
            x, y = pose[:, :2].T
            speed = np.linalg.norm(pose[10:, :2]-pose[:-10, :2], axis=1)/(t[10:]-t[:-10])
            gap = np.min([np.hypot(np.maximum(0, np.maximum(l-x, x-r)), np.maximum(0, np.maximum(b-y, y-u)))
                          for l, b, r, u in boxes], axis=0)-.4
            if abs(gap[t <= float(row["seconds"])].min()*1000-float(row["min_gap_mm"])) > 1:
                raise ValueError("replayed clearance differs from the saved score")
            out[key] = dict(lane=i, row=row, settled=float(row["seconds"]),
                            returns=np.cumsum([float(row[f"cycle{n}_s"]) for n in (3, 4, 2, 1)]).tolist())
            np.savez_compressed(work/f"{key}-hud.npz", t=t, x=x, y=y, gap=gap*1000,
                                speed=np.interp(t, t[5:-5], speed))
            if key == "main":
                toe = np.array([lane["params"][f"toe{j}"] for j in (1, 2, 3)])
                rolling = np.deg2rad(a[:, 10:13]-[-60, 60, 0]+[-90, 90, 90]+toe)
                spin = cumulative_trapezoid(a[:, 13:16]*math.tau/60, t, axis=0, initial=0)
                root = np.column_stack((pose[:, :2], np.full(len(a), BASE_Z), pose[:, 2]))
                np.savez_compressed(work/"main.npz", t=t, **channels(
                    frames, root, np.zeros((len(a), 4)), spin, rolling, a[:, 7:10]/COUNTS_PER_RAD))
                legs = [plan.plan.starts[j] for j in plan.plan.entry_legs]
                exits = [plan.plan.starts[j+1] for j in plan.plan.entry_legs]
    out.update(batch=str(batch), case=case, ys=list(plan.plan.trench_ys), starts=legs, exits=exits)
    (work/"replay.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out[k] for k in ("starts", "exits", "ys")}))
    print({k: (out[k]["lane"], out[k]["settled"], out[k]["returns"]) for k in ("main", "rival")})


def count(work):
    r = json.loads((work/"replay.json").read_text())
    return round((LEAD+max(r[k]["settled"] for k in ("main", "rival"))+TAIL)*FPS)


def overlay(work, info, huds, f, picture):
    from PIL import Image, ImageDraw
    from titles import AMBER, MINT, SILVER, WHITE, font
    from tools.localization.eval_trench_lines import TIMBER_BOXES
    image = Image.open(picture).convert("RGBA").resize((W, H))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    now = max(0., (f-1)/FPS-LEAD)
    panel = (6, 16, 30, 205)

    def text(x, y, s, size, c=WHITE, kind="Bold", anchor="lm"):
        d.text((x, y), s, font=font(size, kind), fill=c, anchor=anchor)

    def at(key, name):
        h = huds[key]
        return float(np.interp(min(now, info[key]["settled"]), h["t"], h[name]))

    m, r = (float(info[k]["row"]["cap"]) for k in ("main", "rival"))
    d.rounded_rectangle((40, 36, 960, 138), 14, fill=panel)
    text(66, 70, "青側 4トレンチ補給往復　Isaac Lab シミュレーション", 32)
    text(66, 113, f"トレンチ内上限 {m:.2f} m/s（候補）｜等倍再生｜経路上の球・かごは計算対象外（非表示）", 22, SILVER, "Medium")

    # Live values of the rendered robot.
    d.rounded_rectangle((40, 896, 960, 1044), 14, fill=panel)
    done = now >= info["main"]["settled"]
    for x, name, value, unit in ((66, "経過", f"{min(now, info['main']['settled']):.1f}", "秒"),
                                 (300, "車体速度", f"{0. if done else at('main', 'speed'):.2f}", "m/s"),
                                 (570, "木枠との隙間", f"{at('main', 'gap'):.0f}", "mm")):
        text(x, 928, name, 23, SILVER, "Medium")
        text(x, 988, value, 62, MINT, "num")
        text(x+font(62, "num").getlength(value)+12, 1000, unit, 26, SILVER, "Medium")
    text(790, 973, "半径400 mmの", 19, SILVER, "Medium")
    text(790, 1001, "円で計算", 19, SILVER, "Medium")

    # Plan view, east half only. North is up.
    s, x0, y0 = 80, 1442, 96
    left = 1.8

    def px(x, y):
        return x0+(x-left)*s, y0+(6.924-y)*s
    d.rounded_rectangle((1420, 36, 1880, 1044), 14, fill=panel)
    for l, b, rr, u in TIMBER_BOXES.values():
        if rr > left:
            d.rectangle((*px(max(l, left), u), *px(rr, b)), fill="#b98956")
    qx, qy = px(6.4, 3.462)
    d.rectangle((qx-9, qy-9, qx+9, qy+9), outline=WHITE, width=2)
    for n, y in zip((3, 4, 2, 1), info["ys"]):
        text(*px(2.3, y), str(n), 27, SILVER, "Bold", "mm")
    for key, color in (("rival", AMBER), ("main", MINT)):
        h = huds[key]
        t1 = min(now, info[key]["settled"])
        k = (h["t"] <= t1) & (h["t"] >= t1-6)
        pts = [px(x, y) for x, y in zip(h["x"][k][::5], h["y"][k][::5])]
        if len(pts) > 1:
            d.line(pts, fill=color, width=4, joint="curve")
        cx, cy = px(at(key, "x"), at(key, "y"))
        d.ellipse((cx-13, cy-13, cx+13, cy+13), fill=color, outline="#081928", width=2)
    top = 742
    text(1446, top, "補給地点の出発可能時刻", 22, SILVER, "Medium")
    text(1702, top+36, f"{m:.2f}", 24, MINT, "num", "rm")
    text(1856, top+36, f"{r:.2f} m/s", 24, AMBER, "num", "rm")
    for j, n in enumerate((3, 4, 2, 1)):
        y = top+76+j*40
        text(1446, y, f"第{n}から帰着", 23, WHITE, "Medium")
        for x, key, color in ((1702, "main", MINT), (1856, "rival", AMBER)):
            v = info[key]["returns"][j]
            text(x, y, f"{v:.2f} 秒" if now >= v else "—", 24, color, "Bold", "rm")
    if all(now >= info[k]["settled"] for k in ("main", "rival")):
        delta = info["rival"]["settled"]-info["main"]["settled"]
        text(1650, 1012, f"候補が {delta:.2f} 秒短縮", 30, MINT, "Bold", "mm")
    return Image.alpha_composite(image, layer).convert("RGB")


def encode(work, output, frames):
    import imageio_ffmpeg
    info = json.loads((work/"replay.json").read_text())
    huds = {}
    for k in ("main", "rival"):
        with np.load(work/f"{k}-hud.npz") as z:
            huds[k] = dict(z)
    total = count(work)
    wanted = frames or range(1, total+1)
    if frames:
        for f in wanted:
            overlay(work, info, huds, f, work/f"frames/f{f:04d}.png").save(work/f"checks/hud-{f:04d}.png")
        return
    missing = [f for f in wanted if not (work/f"frames/f{f:04d}.png").exists()]
    if missing:
        raise ValueError(f"{len(missing)} frames missing, first {missing[0]}")
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "20", "-preset", "medium",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as p:
        for f in wanted:
            p.stdin.write(overlay(work, info, huds, f, work/f"frames/f{f:04d}.png").tobytes())
        p.stdin.close()
    if p.returncode:
        raise RuntimeError("ffmpeg failed")
    print(output, total, "frames")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("work", type=Path)
    p.add_argument("batch", type=Path, help="completed batch path without suffix")
    p.add_argument("--case", default="reference")
    p.add_argument("--main", type=lambda s: tuple(map(float, s.split(","))), default=(.95, .65, 1.2))
    p.add_argument("--rival", type=lambda s: tuple(map(float, s.split(","))), default=(.95, .65, 1.))
    p = sub.add_parser("encode")
    p.add_argument("work", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--check", type=int, nargs="+")
    args = parser.parse_args()
    if args.cmd == "prepare":
        prepare(args.work, args.batch, args.case, args.main, args.rival)
    else:
        encode(args.work, args.output, args.check)
