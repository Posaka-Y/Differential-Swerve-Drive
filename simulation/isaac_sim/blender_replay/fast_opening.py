"""Render a fast_four_ball.py PhysX trace.

  prepare WORK RUN        (isaac python; WORK/meshes from cad_export.py)
  render  WORK            (inside Blender, after --)
  encode  WORK OUTPUT     (isaac python)
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
FPS, LEAD, TAIL = 30, 1., 2.
W, H = 1920, 1080
OLD_RELEASES = (38.40, 60.06, 80.42, 109.10)  # first frame without the held ball in the 111.6 s trace


def prepare(work, run):
    from replay_data import BASE_Z, channels, planned_wheels
    summary = json.loads((run/"summary.json").read_text())
    if not summary["success"]:
        raise ValueError("run did not pass")
    rows = [json.loads(x) for x in (run/"trace.jsonl").open()]
    t = np.array([x["t_s"] for x in rows])
    pose = np.array([x["pose"] for x in rows])
    root = np.column_stack((pose[:, :2], np.full(len(t), BASE_Z), pose[:, 2]))
    frames = json.loads((work/"meshes/opening.json").read_text())
    arm = np.column_stack((pose[:, 3:], np.zeros(len(t))))
    np.savez_compressed(work/"fast.npz", t=t, balls=np.array([[x["balls"][f"Red{n:02d}"] for n in range(1, 16)] for x in rows]),
                        basket=np.array([x["basket"] for x in rows]),
                        **channels(frames, root, arm, *planned_wheels(frames, root, t)))
    (work/"fast.json").write_text(json.dumps(dict(end=float(t[-1]), releases=[r["t_s"] for r in summary["releases"]],
                                                  audit=summary["audit"])))


def render(work, check, percent):
    import bpy
    from director import lens, lookup, put_pose
    from studio import aim, field, obj, robot, studio
    bpy.ops.wm.read_factory_settings(use_empty=True)
    robot(work/"meshes", "opening")
    field(work/"meshes")
    studio("opening")
    lights = bpy.data.collections["04 / Studio"]
    for o in list(lights.objects):
        if o.type == "LIGHT":
            bpy.data.objects.remove(o)
    for name, at, size, power in (("Key", (-1.5, .5, 4.5), 3., 420), ("Fill", (4., 5., 4.), 3., 260), ("Top", (1.3, 3.3, 5.), 4., 260)):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size = power, size
        o = obj(name, data, lights)
        o.location = at
        aim(o, (1.3, 3.2, 0))
    with np.load(work/"fast.npz") as z:
        data = dict(z)
    info = json.loads((work/"fast.json").read_text())
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.eevee.taa_render_samples = 16
    sc.render.resolution_percentage = percent
    (work/"frames").mkdir(exist_ok=True)
    total = round((LEAD+info["end"]+TAIL)*FPS)
    for f in check or range(1, total+1):
        path = work/f"frames/f{f:04d}.png"
        if path.exists() and not check:
            continue
        t = float(np.clip((f-1)/FPS-LEAD, data["t"][0], info["end"]))
        put_pose(lookup(data, t), sc.camera, "overview", 0., t)
        w = np.clip((t-6.2)/2.6, 0, 1)
        w = w*w*(3-2*w)
        target = (1-w)*np.array([.95, 3.35, .1]) + w*np.array([1.42, 3.16, .2])
        lens(sc.camera, tuple(target), -150+(t-9)*.6*w, 58-12*w, 5.2*(1-w)+2.9*w, 52., (.0, -.09*(1-w)+.025*w))
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)


def encode(work, output, check):
    import subprocess
    import imageio_ffmpeg
    from PIL import Image, ImageDraw
    from titles import AMBER, MINT, SILVER, WHITE, font
    info = json.loads((work/"fast.json").read_text())
    total = round((LEAD+info["end"]+TAIL)*FPS)
    a = info["audit"]

    def overlay(f):
        now = float(np.clip((f-1)/FPS-LEAD, 0, info["end"]))
        image = Image.open(work/f"frames/f{f:04d}.png").convert("RGBA").resize((W, H))
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        panel = (6, 16, 30, 205)

        def text(x, y, s, size, c=WHITE, kind="Bold", anchor="lm"):
            d.text((x, y), s, font=font(size, kind), fill=c, anchor=anchor)
        d.rounded_rectangle((40, 32, 1010, 132), 14, fill=panel)
        text(66, 66, "赤側 開幕4球投入　PhysXシミュレーション（等倍）", 32)
        text(66, 108, "車体と腕は計画どおりに動かし、球とかごは物理計算", 22, SILVER, "Medium")
        d.rounded_rectangle((40, 870, 1880, 1050), 14, fill=panel)
        text(66, 905, "経過", 22, SILVER, "Medium")
        text(66, 975, f"{min(now, info['releases'][-1]):.1f}", 74, MINT, "num")
        text(238, 990, "秒", 26, SILVER, "Medium")
        x0, x1, scale = 420, 1500, 115.
        for y, name, color, releases, clock in ((925, "今回", MINT, info["releases"], now), (995, "旧計画", AMBER, OLD_RELEASES, now)):
            text(400, y, name, 24, color, "Bold", "rm")
            d.line((x0, y, x0+(x1-x0)*releases[-1]/scale, y), fill="#40566b", width=6)
            d.line((x0, y, x0+(x1-x0)*min(clock, releases[-1])/scale, y), fill=color, width=8)
            for i, r in enumerate(releases, 1):
                x = x0+(x1-x0)*r/scale
                d.ellipse((x-9, y-9, x+9, y+9), fill=color if now >= r else "#40566b")
            text(x0+(x1-x0)*releases[-1]/scale+18, y, f"4球目 {releases[-1]:.1f} 秒", 22, color, "Bold")
        text(1560, 1030, "●は投入", 18, SILVER, "Medium")
        text(1650, 910, "展開寸法の最大", 20, SILVER, "Medium")
        text(1650, 950, f"{a['match_chassis_aligned_mm']:.0f} mm", 34, WHITE, "num")
        text(1650, 990, "制限 1000 mm", 20, SILVER, "Medium")
        return Image.alpha_composite(image, layer).convert("RGB")
    if check:
        for f in check:
            overlay(f).save(work/f"check-{f:04d}.png")
        return
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as p:
        for f in range(1, total+1):
            p.stdin.write(overlay(f).tobytes())
        p.stdin.close()
    if p.returncode:
        raise RuntimeError("ffmpeg failed")
    print(output, total, "frames")


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("prepare", "render", "encode"))
    p.add_argument("work", type=Path)
    p.add_argument("path", type=Path, nargs="?")
    p.add_argument("--check", type=int, nargs="+")
    p.add_argument("--percent", type=int, default=100)
    args = p.parse_args(argv)
    args.work = args.work.resolve()
    if args.command == "prepare":
        prepare(args.work, args.path)
    elif args.command == "render":
        render(args.work, args.check, args.percent)
    else:
        encode(args.work, args.path, args.check)
