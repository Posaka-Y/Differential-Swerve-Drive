"""Reconstruct pinhole views directly from the robot and N7876 CAD surfaces."""

import json
from pathlib import Path

import camera_mount_study as c
import numpy as np
from arm_collision import visual_triangles
from camera_mount_study import MOUNTS
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
from front_camera_trials import SIZE
from PIL import Image, ImageDraw, ImageFont
from pxr import Usd, UsdGeom

FIGURE = c.ROOT / "output/sim-review/front-camera-mount-1212.png"


def basket_geometry():
    asset = Path(__file__).with_name("fields") / "n7876_basket.usdc"
    stage = Usd.Stage.Open(str(asset))
    v, f = visual_triangles(stage.GetDefaultPrim(), UsdGeom.XformCache())
    scene = EmbreeScene()
    geometry = TriangleMesh(
        scene, np.ascontiguousarray(v, np.float32), np.ascontiguousarray(f, np.int32)
    )
    return scene, geometry


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1.0e-12)


def render(q, config, basket, ball, geometry, width=672):
    # Trace the original 2688:1520 frame without lens correction or cropping.
    eye, axes = c.pose(q, *config)
    height = round(width * SIZE[1] / SIZE[0])
    y, x = np.indices((height, width))
    v = np.column_stack(
        [(x.ravel() + 0.5) * 2 / width - 1, 1 - (y.ravel() + 0.5) * 2 / height]
    )
    dirs = unit(np.column_stack([v * c.FOV, np.ones(len(v))]) @ axes.T)
    n = len(v)
    normals = np.zeros_like(dirs)
    normals[:, 2] = 1
    distance = np.where(
        dirs[:, 2] < -1.0e-7, -eye[2] / np.minimum(dirs[:, 2], -1.0e-7), 1.0e3
    )
    tag = np.zeros(n, np.int8)
    frames = c.configuration(q)
    shapes = [
        (i, data[0], *frames[name]) for i, (name, data) in enumerate(c.mesh.items(), 1)
    ]
    if basket is not None:
        shapes.append((7, geometry[0], basket, np.eye(3)))
    for idx, scene, pos, r in shapes:
        vectors = np.ascontiguousarray(dirs @ r, np.float32)
        origins = np.ascontiguousarray((eye - pos) @ r + 0.003 * vectors, np.float32)
        hit = scene.run(origins, vectors, output=1)
        depth = hit["tfar"] + 0.003
        sel = depth < distance
        if not np.any(sel):
            continue
        distance[sel] = depth[sel]
        tag[sel] = idx
        normals[sel] = unit(hit["Ng"][sel] @ r.T)
    ray = ball - eye
    depth = dirs @ ray
    det = depth**2 - ray @ ray + c.RADIUS**2
    near = depth - np.sqrt(np.maximum(0, det))
    sel = (det >= 0) & (near > 0) & (near < distance)
    distance[sel] = near[sel]
    tag[sel] = 6
    points = eye + dirs * distance[:, None]
    normals[sel] = unit(points[sel] - ball)
    normals *= np.where((normals * dirs).sum(1) > 0, -1.0, 1.0)[:, None]
    light = unit(np.array([0.45, -0.5, 1.0]))
    diffuse = np.clip(normals @ light, 0, 1)
    sky = np.clip(normals[:, 2], 0, 1)
    gloss = np.maximum(0, (unit(light - dirs) * normals).sum(1)) ** 28
    colors = np.array(
        [
            [60, 95, 94],
            [149, 165, 186],
            [187, 200, 220],
            [145, 162, 186],
            [169, 186, 208],
            [215, 218, 228],
            [250, 78, 47],
            [202, 224, 230],
        ],
        float,
    )
    rgb = (
        colors[tag] * (0.45 + 0.5 * diffuse + 0.17 * sky)[:, None]
        + (36 * gloss)[:, None]
    )
    floor = tag == 0
    grid = np.min(np.abs((points[:, :2] + 0.05) % 0.1 - 0.05), axis=1)
    rgb[floor] *= np.exp(-np.clip(distance[floor] - 0.5, 0, 4) / 4)[:, None]
    rgb[floor & (grid < 0.0008)] += 13
    origin = basket if basket is not None else ball
    radius = 0.1475 if basket is not None else c.RADIUS
    d = np.linalg.norm(points[:, :2] - origin[:2], axis=1)
    rgb[floor] *= (1 - 0.53 * np.exp(-0.5 * (d[floor] / radius) ** 4))[:, None]
    rgb[floor & (distance > 8)] = [37, 57, 69]
    rim = (tag == 7) & (points[:, 2] > 0.343)
    rgb[rim] = np.array([255, 210, 78]) * (0.84 + 0.19 * diffuse[rim])[:, None]
    return Image.fromarray(np.uint8(np.clip(rgb, 0, 255).reshape(height, width, 3)))


def views():
    s = next(s for s in c.basket_scenarios() if (s["yaw"], s["bearing"]) == (90, -3))
    drop, basket = c.release_scene()
    _, floor, target = next(c.floor_scenarios())
    arm = dict(s["states"])
    tests = [
        ("direct", c.t.stow, s["basket"]),
        ("observe", arm["observe"], s["basket"]),
        ("above", arm["above"], s["basket"]),
        ("release", drop, basket),
        ("floor", floor, None),
    ]
    geometry = basket_geometry()
    records = {}
    for stage, q, pos in tests:
        records[stage] = []
        if pos is not None:
            ball = c.B @ c.t.guard.motion.ball_local(q) + c.Z
            inside, seen = c.optics(q, MOUNTS, pos + c.RING)
            _, free = c.optics(q, MOUNTS, pos + c.RING, False)
        else:
            ball = target
        for i, cfg in enumerate(MOUNTS):
            frame = render(q, cfg, pos, ball, geometry)
            frame.save(c.OUT / f"{stage}{i}.png")
            records[stage].append(
                {}
                if pos is None
                else {
                    "visible": seen[i].sum() * 0.5,
                    "framed": inside[i].sum() * 0.5,
                    "no_ball": free[i].sum() * 0.5,
                }
            )
        print(stage, records[stage], flush=True)
    (c.OUT / "views.json").write_text(json.dumps(records, indent=2))


def confirm():
    # The eight distinct chassis/arm headings in the 28 grid + 60 random trials.
    # Motion samples are from the same host arm planner as the trajectory test.
    results = []
    for test in c.basket_scenarios():
        target = test["basket"] + c.RING
        states = dict(test["states"])
        start, above, end = [states[k] for k in ("observe", "above", "grasp")]
        m = c.t.guard.motion
        swing = list(m.samples([start, above]))
        close = list(m.samples([above, end]))
        qs = [start] + swing + close
        idx = list(range(0, len(qs), 5))
        idx = sorted(set(idx + [len(swing), len(qs) - 1]))
        frames = []
        for i in idx:
            _, seen = c.optics(qs[i], MOUNTS, target)
            frames.append(
                {
                    "t": round(i * 0.01, 2),
                    "arc": (seen.sum(1) * 0.5).tolist(),
                    "aim": seen[:, test["index"]].tolist(),
                }
            )
        phi = np.deg2rad(np.arange(0, 360, 30))
        positions = np.vstack(
            ([0, 0, 0], np.c_[np.cos(phi), np.sin(phi), np.zeros(len(phi))] * 0.020)
        )
        points = target[None, :, :] + positions[:, None, :]
        _, ok = c.optics(start, MOUNTS, points.reshape(-1, 3))
        seen = ok.reshape(len(MOUNTS), len(positions), -1)
        _, above_mask = c.optics(above, MOUNTS, points.reshape(-1, 3))
        before = above_mask.reshape(len(MOUNTS), len(positions), -1)
        neutral = start.copy()
        neutral[0] -= np.deg2rad(12)
        cropped, mask = c.optics(neutral, MOUNTS, target)
        _, unheld = c.optics(neutral, MOUNTS, target, False)
        result = {
            "yaw": test["yaw"],
            "bearing": test["bearing"],
            "min_arc": (seen.sum(2).min(1) * 0.5).tolist(),
            "pre_min": (before.sum(2).min(1) * 0.5).tolist(),
            "pre_grip": before[:, :, test["index"]].sum(1).tolist(),
            "grip_visible": seen[:, :, test["index"]].sum(1).tolist(),
            "neutral": [(x.sum(1) * 0.5).tolist() for x in [cropped, unheld, mask]],
            "swing_s": round(len(swing) * 0.01, 2),
            "samples": frames,
        }
        results.append(result)
        print(
            result["yaw"],
            result["bearing"],
            result["min_arc"],
            result["grip_visible"],
            result["neutral"],
            np.min([e["arc"] for e in frames], axis=0),
            [
                max((e["t"] for e in frames if e["arc"][j]), default=-1)
                for j in range(len(MOUNTS))
            ],
            flush=True,
        )
    (c.OUT / "motion.json").write_text(json.dumps(results))


def sensitivity():
    # Same camera and gripper poses, with the true basket centre displaced.
    # Separately quantify a plane-height error for ONE rim pixel backprojected
    # at z=350 mm. This is neither a detector nor a fit to the rest of the rim.
    tests = list(c.basket_scenarios())
    phi = np.deg2rad(np.arange(0, 360, 30))
    offsets = np.vstack(
        ([0, 0, 0], np.c_[np.cos(phi), np.sin(phi), np.zeros(len(phi))] * 0.020)
    )
    records = []
    for t in tests:
        q = dict(t["states"])["above"]
        pts = t["basket"] + c.RING[None, :, :] + offsets[:, None, :]
        _, ok = c.optics(q, MOUNTS, pts.reshape(-1, 3))
        for i, cfg in enumerate(MOUNTS):
            eye, axes = c.pose(q, *cfg)
            uv = (pts - eye) @ axes
            for fov in (86, 89, 92):
                aperture = SIZE / np.linalg.norm(SIZE) * np.tan(np.deg2rad(fov / 2))
                mask = ok[i].reshape(len(offsets), -1) & (
                    np.abs(uv[:, :, :2]) < uv[:, :, 2:] * aperture
                ).all(2)
                aim = mask[:, t["index"]]
                errors = []
                for z in (-0.005, 0.005):
                    if not aim.any():
                        continue
                    direction = pts[aim, t["index"]] + [0, 0, z] - eye
                    dist = np.linalg.norm(direction[:, :2], axis=1)
                    errors.extend((1000 * dist * abs(z / direction[:, 2])).tolist())
                records.append(
                    {
                        "yaw": t["yaw"],
                        "bearing": t["bearing"],
                        "index": i,
                        "fov": fov,
                        "grasp_points": int(aim.sum()),
                        "min_arc": mask.sum(1).min() * 0.5,
                        "height_mm": [min(errors), max(errors)] if errors else None,
                    }
                )
    (c.OUT / "sensitivity.json").write_text(json.dumps(records, indent=1))
    for i in [4, 5, 8]:
        for fov in [86, 89, 92]:
            rows = [r for r in records if r["index"] == i and r["fov"] == fov]
            heights = [v for r in rows for v in r["height_mm"] or []]
            print(
                i,
                fov,
                sum(r["grasp_points"] for r in rows),
                min(r["min_arc"] for r in rows),
                round(min(heights), 1),
                round(max(heights), 1),
            )


def sheet():
    """Print the same frames at a uniform scale and keep the sensitivity tests separate."""
    from functools import lru_cache

    motion = json.loads((c.OUT / "motion.json").read_text())
    direct = json.loads((c.OUT / "direct.json").read_text())
    views = json.loads((c.OUT / "views.json").read_text())
    variants = json.loads((c.OUT / "variation.json").read_text())
    columns = [
        (0, "現状の手先", "真下", "位置変更なし"),
        (1, "手先を少し移動", "右40・上60 mm", "傾き32°　横振り10°　ロール45°"),
        (2, "手先を斜め上へ", "右60・上80 mm", "傾き24°　ロール45°"),
        (4, "車体固定  665 mm", "後300・右300 mm", "俯角50°　左45°　ロール60°"),
        (8, "車体固定  800 mm", "後300・右300 mm", "俯角57°　左35°　ロール60°"),
    ]
    rows = [
        ("direct", "収納姿勢", "かごの前で停止"),
        ("observe", "手先で観察", "腕を12°ずらす"),
        ("above", "下降の直前", "狙う縁の150 mm上"),
        ("release", "投入の直前", "かご中心の手前35 mm"),
        ("floor", "開幕の球拾い", "後方の赤球 Red04"),
    ]
    W, H = 2352, 1968
    ink = "#12293C"
    sub = "#466173"
    teal = "#006F69"
    light = "#D4DFE2"
    paper = "#F6F9F8"
    blue = "#22598B"
    fig = Image.new("RGB", (W, H), paper)
    draw = ImageDraw.Draw(fig)

    @lru_cache(None)
    def font(size, bold):
        variant = "Bold" if bold else "Regular"
        return ImageFont.truetype(
            f"/usr/share/fonts/opentype/noto/NotoSansCJK-{variant}.ttc", size
        )

    def label(x, y, caption, size=23, color=ink, bold=False, anchor="lm"):
        draw.text((x, y), caption, fill=color, font=font(size, bold), anchor=anchor)

    gutter = 241
    stride = 416
    w, h = 398, 225
    draw.rectangle((0, 0, W, 130), fill=ink)
    label(38, 49, "ボールを持ったまま、かごの縁はどこまで見えるか", 45, "white", True)
    label(
        40,
        101,
        "同じカメラ1台で比較　／　OV4689　対角92°を仮定　／　フロント外径295 mm・高さ350 mm　／　CAD投影",
        23,
        "#C7D9E1",
    )
    draw.ellipse((1774, 45, 1800, 71), fill="#FFD24E")
    label(1818, 57, "かごの上縁", 24, "white", True)
    draw.ellipse((2032, 45, 2058, 71), fill="#FB5E40")
    label(2076, 57, "サプライ", 24, "white", True)
    label(1774, 101, "数値は映った縁の合計角度。全周は360°。", 21, "#C7D9E1")
    label(35, 182, "姿勢ごとの視野", 25, ink, True)
    label(35, 224, "代表姿勢の比較", 20, sub)
    for j, (i, title, position, angles) in enumerate(columns):
        x = gutter + j * stride
        color = teal if j == 3 else blue if j in (2, 4) else ink
        label(x, 167, title, 28, color, True)
        label(x, 207, position, 23, ink, True)
        label(x, 239, angles, 19, sub)
        draw.rectangle((x, 259, x + w, 263), fill=color)
    for k, (phase, title, note) in enumerate(rows):
        y = 274 + k * 277
        label(36, y + 65, f"0{k + 1}", 22, teal, True)
        label(34, y + 106, title, 27, ink, True)
        label(35, y + 151, note, 18, sub)
        for j, (i, *_) in enumerate(columns):
            x = gutter + stride * j
            with Image.open(c.OUT / f"{phase}{i}.png") as frame:
                fig.paste(frame.resize((w, h), Image.Resampling.LANCZOS), (x, y))
            color = teal if i == 4 else blue if i in (2, 8) else sub
            if phase == "floor":
                data = next(
                    r
                    for r in variants
                    if r["params"] == json.loads(json.dumps(MOUNTS[i]))
                )
                successes = sum(n >= 0.95 for n in data["floor_nominal"][1])
                label(
                    x, y + 246, f"各球の真上で確認　{successes} / 4 球", 20, color, True
                )
            else:
                angle = views[phase][i]["visible"]
                draw.rectangle((x, y + 242, x + 277, y + 250), fill=light)
                if angle:
                    draw.rectangle(
                        (x, y + 242, x + round(277 * angle / 360), y + 250), fill=color
                    )
                label(x + w - 2, y + 245, f"{angle:g}°", 24, color, True, "rm")
    y = 1666
    draw.rectangle((0, y, W, H), fill="#E4EEEF")
    label(35, y + 34, "位置ずれを含めた下降直前の確認", 27, ink, True)
    label(
        575,
        y + 34,
        "8姿勢 × 13位置（基準点と半径20 mmの12方向）。狙う点が見えた回数と、見えた縁の合計角度の最小値。",
        22,
        sub,
    )
    for j, (i, *_) in enumerate(columns):
        x = gutter + stride * j
        n = sum(r["pre_grip"][i] for r in motion)
        small = min(r["pre_min"][i] for r in motion)
        label(x, y + 88, f"{n} / 104", 32, teal if n else sub, True)
        label(x + 165, y + 90, f"最小 {small:g}°", 22, sub)
    draw.line((34, y + 123, W - 34, y + 123), fill="#B6CDD1", width=2)
    checks = direct["checks"]
    prev = np.median([r["previous_s"] for r in checks])
    now = np.median([r["duration_s"] for r in checks])
    label(35, y + 159, "車体固定で試す動き", 24, teal, True)
    label(
        315,
        y + 159,
        f"① 収納 → ③ 縁の上で再計測 → 下降。② を省くと停止後から把持位置までの計画時間は中央値 {prev:.2f} 秒 → {now:.2f} 秒（{len(checks)}配置、計測待ちを除く）。",
        23,
        ink,
    )
    label(
        35,
        y + 213,
        "手先の「右」は現カメラの画面右。傾きは真下から先端側へ。固定案の位置は車体中心基準、高さは床からレンズまで。800 mm案は開始時の高さ700 mmに収める展開機構が必要。",
        20,
        sub,
    )
    label(
        35,
        y + 255,
        "機体と保持球による遮りを計算し、縁を黄色で強調。床は表示用の格子。実写の認識精度、支持具と配線、相手の機体による遮り、動いたかごの追従は未検証。",
        20,
        sub,
    )
    FIGURE.parent.mkdir(exist_ok=True, parents=True)
    fig.save(FIGURE)


if __name__ == "__main__":
    c.init()
    confirm()
    sensitivity()
    views()
    sheet()
