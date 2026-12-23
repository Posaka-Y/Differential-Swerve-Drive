"""Overview plus live arm-camera picture of one camera_four_ball.py PhysX replay (real time).

  eye     WORK RUN TRIALS LIBRARY TRIAL   render the camera picture and draw the detection
  encode  WORK OUTPUT                     combine with WORK/frames from fast_opening.py render
  detect  WORK RUN LIBRARY FROM_S         camera picture with every detection in every frame
  pair    WORK OUTPUT FROM_S              robot and camera side by side, no text
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
FPS, LEAD, TAIL = 30, 1., 2.


def eye(work, run, trials, library, trial):
    import cv2
    import camera_four_ball as cam
    import fast_four_ball as fast
    from perception.ak_camera import world_slopes
    robot = fast.Robot(library)
    case = json.loads(trials.read_text())[trial]
    line = fast.Timeline(case["replay"]["start"])
    line.moves = case["replay"]["moves"]
    supplies = {k: v for k, v in robot.field.supplies.items() if k.startswith("Red")}
    rows = [json.loads(x) for x in (run/"trace.jsonl").open()]
    times = np.array([r["t_s"] for r in rows])
    picks = case["camera"]["picks"]
    y, x = np.indices(cam.SIZE[::-1], dtype=float)
    slopes = world_slopes(np.stack((x, y), axis=-1), 2)
    out = work/"eye"
    out.mkdir()
    camera = cam.Eye(work, 1)
    try:
        for f in range(1, round((LEAD+times[-1]+TAIL)*FPS)+1):
            t = float(np.clip((f-1)/FPS-LEAD, times[0], times[-1]))
            row = rows[min(int(np.searchsorted(times, t)), len(rows)-1)]
            rgb, path = camera.shoot(robot, np.array(row["pose"]), row["balls"])
            path.unlink()
            view = rgb[:, :, ::-1].copy()
            pick = next((p for p in picks if p["frames"][0]["t"]-.6 < t < p["frames"][0]["t"]+.45), None)
            if pick and row["held"] is None:
                lens, axes = cam.lens_pose(robot, line.sample(row["t_s"])[0])
                d = np.array([*supplies[pick["ball"]][:2], robot.radius])-lens
                want = np.array([d @ axes[0], -d @ axes[1]])/-(d @ axes[2])
                off = np.sum((slopes-want)**2, axis=2)
                if off.min() < 1e-5:
                    v, u = np.unravel_index(np.argmin(off), off.shape)
                    cv2.drawMarker(view, (int(u), int(v)), (255, 255, 255), cv2.MARKER_CROSS, 70, 5)
                near = [s for s, _ in camera.detect(rgb, lens[2]) if np.linalg.norm(s-want)*(lens[2]-robot.radius) < cam.GATE_M]
                if len(near) == 1:
                    v, u = np.unravel_index(np.argmin(np.sum((slopes-near[0])**2, axis=2)), off.shape)
                    size = robot.radius/(lens[2]-robot.radius)*710
                    cv2.circle(view, (int(u), int(v)), int(size), (120, 255, 90), 7, cv2.LINE_AA)
                    cv2.circle(view, (int(u), int(v)), 8, (120, 255, 90), -1, cv2.LINE_AA)
            cv2.imwrite(str(out/f"f{f:04d}.jpg"), view, [cv2.IMWRITE_JPEG_QUALITY, 92])
    finally:
        camera.close()
    (work/"picks.json").write_text(json.dumps([dict(ball=p["ball"], t=p["frames"][0]["t"], correction=p["correction_mm"], miss=p["miss_mm"],
                                                    blind=b["miss_mm"]) for p, b in zip(picks, case["blind"]["picks"])]))


def encode(work, output, check=()):
    import subprocess
    import imageio_ffmpeg
    from PIL import Image, ImageDraw
    from titles import AMBER, MINT, SILVER, WHITE, font
    info = json.loads((work/"fast.json").read_text())
    picks = json.loads((work/"picks.json").read_text())
    total = round((LEAD+info["end"]+TAIL)*FPS)

    def frame(f):
        now = float(np.clip((f-1)/FPS-LEAD, 0, info["end"]))
        image = Image.new("RGB", (1920, 1080), (6, 16, 30))
        wide = Image.open(work/f"frames/f{f:04d}.png").convert("RGB").resize((1920, 1080))
        image.paste(wide.crop((330, 0, 1450, 1080)), (0, 0))
        image.paste(Image.open(work/f"eye/f{f:04d}.jpg").resize((760, 430)), (1140, 160))
        d = ImageDraw.Draw(image)

        def text(x, y, s, size, c=WHITE, kind="Bold", anchor="lm"):
            d.text((x, y), s, font=font(size, kind), fill=c, anchor=anchor)
        text(1140, 50, "手先カメラで位置を直す4球投入", 36)
        text(1140, 100, "赤側・PhysXシミュレーション（等倍）", 22, SILVER, "Medium")
        text(1140, 136, "手先カメラの画像", 22, SILVER, "Medium")
        text(1140, 618, "＋ 予定していた位置", 22, WHITE, "Medium")
        text(1400, 618, "○ カメラで求めた位置", 22, MINT, "Medium")
        text(1140, 700, "経過", 22, SILVER, "Medium")
        text(1200, 690, f"{min(now, info['releases'][-1]):.1f}", 64, MINT, "num")
        text(1370, 705, "秒", 26, SILVER, "Medium")
        text(1140, 780, "球", 20, SILVER, "Medium")
        text(1420, 780, "補正なしのずれ", 20, SILVER, "Medium", "mm")
        text(1650, 780, "補正後のずれ", 20, SILVER, "Medium", "mm")
        text(1830, 780, "投入", 20, SILVER, "Medium", "mm")
        for i, (p, r) in enumerate(zip(picks, info["releases"])):
            y = 835+58*i
            seen = now > p["t"]+.1
            text(1140, y, f"{i+1}球目", 26, WHITE if seen else "#40566b")
            if seen:
                text(1420, y, f"{p['blind']:.0f} mm", 28, AMBER, "num", "mm")
                text(1650, y, f"{p['miss']:.1f} mm", 28, MINT, "num", "mm")
            if now >= r:
                text(1830, y, f"{r:.1f} 秒", 24, WHITE, "Bold", "mm")
        return image
    if check:
        for f in check:
            frame(f).save(work/f"check-{f:04d}.png")
        return
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080",
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as p:
        for f in range(1, total+1):
            p.stdin.write(frame(f).tobytes())
        p.stdin.close()
    if p.returncode:
        raise RuntimeError("ffmpeg failed")
    print(output, total, "frames")


def detect(work, run, library, begin):
    """The detector runs on every frame. It assumes floor balls, so a held ball is not looked for."""
    import cv2
    import camera_four_ball as cam
    import fast_four_ball as fast
    from perception.ak_camera import world_slopes
    robot = fast.Robot(library)
    rows = [json.loads(x) for x in (run/"trace.jsonl").open()]
    times = np.array([r["t_s"] for r in rows])
    y, x = np.indices(cam.SIZE[::-1], dtype=float)
    slopes = world_slopes(np.stack((x, y), axis=-1), 2)
    rays = np.dstack((slopes, np.ones(slopes.shape[:2])))
    rays /= np.linalg.norm(rays, axis=2, keepdims=True)
    out = work/"detect"
    out.mkdir()
    camera = cam.Eye(work, 1)
    try:
        for f in range(round(begin*FPS)+1, round((LEAD+times[-1]+TAIL)*FPS)+1):
            t = float(np.clip((f-1)/FPS-LEAD, times[0], times[-1]))
            row = rows[min(int(np.searchsorted(times, t)), len(rows)-1)]
            pose = np.array(row["pose"])
            rgb, path = camera.shoot(robot, pose, row["balls"])
            path.unlink()
            view = rgb[:, :, ::-1].copy()
            height = cam.lens_pose(robot, pose)[0][2]
            for center, _ in camera.detect(rgb, height):
                axis = np.array([*center, 1.])/np.linalg.norm([*center, 1.])
                rho = np.arcsin(robot.radius*axis[2]/(height-robot.radius))
                outline = (rays @ axis > np.cos(rho)).astype(np.uint8)
                cv2.drawContours(view, cv2.findContours(outline, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], -1, (120, 255, 90), 4, cv2.LINE_AA)
                v, u = np.unravel_index(np.argmin(np.sum((slopes-center)**2, axis=2)), slopes.shape[:2])
                if outline[v, u]:
                    cv2.drawMarker(view, (int(u), int(v)), (255, 255, 255), cv2.MARKER_CROSS, 36, 4, cv2.LINE_AA)
            cv2.imwrite(str(out/f"f{f:04d}.png"), view)
    finally:
        camera.close()


def pair(work, output, begin):
    import subprocess
    import imageio_ffmpeg
    from PIL import Image
    files = sorted((work/"detect").glob("f*.png"))
    files = [p for p in files if int(p.stem[1:]) > round(begin*FPS)]
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "2688x760",
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as p:
        for path in files:
            image = Image.new("RGB", (2688, 760))
            image.paste(Image.open(work/"frames"/path.name).convert("RGB").resize((1344, 760)), (0, 0))
            image.paste(Image.open(path), (1344, 0))
            p.stdin.write(image.tobytes())
        p.stdin.close()
    if p.returncode:
        raise RuntimeError("ffmpeg failed")
    print(output, len(files), "frames")


if __name__ == "__main__":
    command, work, *rest = sys.argv[1:]
    work = Path(work).resolve()
    if command == "eye":
        eye(work, Path(rest[0]), Path(rest[1]), Path(rest[2]), int(rest[3]))
    elif command == "detect":
        detect(work, Path(rest[0]), Path(rest[1]), float(rest[2]))
    elif command == "pair":
        pair(work, Path(rest[0]), float(rest[1]))
    else:
        encode(work, Path(rest[0]), [int(v) for v in rest[1:]])
