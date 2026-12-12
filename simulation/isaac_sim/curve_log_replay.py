"""Compare the archived 2026-12-12 current-controller recordings to December 11 field feedback.

No physics is run here. Contact variants are diagnostics, never part of the fixed controller trial.
"""
import argparse
import json
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw

import curve_log_match as field
import curve_validation as cv
from lab_validation_movie import AQUA, GOLD, OK, SECONDARY, SIZE, STOP, WHITE, text
from lab_validation_replay import FPS, layout, recording
from drive import DEFAULT_ASSET
from odom_roller_contact import JOINTS

ROUTE = "eight_2.8"
MU = .45
CONTACTS = [("cylinder", "original_odom_convex_hull"), ("cylinder", "directional_rollers"),
            ("sphere", "directional_rollers")]
LAVENDER = "#bfabff"
PANELS = [
    ("実機ログ", "12月11日  /  F405推定", OK),
    ("基準モデル", "駆動輪は円柱 ・ 測定輪は凸包", AQUA),
    ("測定輪のみ近似", "参考  /  駆動輪は円柱", GOLD),
    ("駆動輪も球面", "参考  /  測定輪も近似", LAVENDER),
]


def check_encoder_rotations(poses, names, rows):
    """Verify the first figure eights directly from wheel and suspension orientation histories."""
    from pxr import Usd, UsdPhysics
    from scipy.spatial.transform import Rotation

    stage = Usd.Stage.Open(str(DEFAULT_ASSET))
    axes = []
    for name in JOINTS:
        joint = UsdPhysics.RevoluteJoint(next(p for p in stage.Traverse() if p.GetName() == name))
        assert joint.GetAxisAttr().Get() == "Z" and joint.GetLocalRot1Attr().Get().GetReal() == 1.
        parent, = joint.GetBody0Rel().GetTargets()
        body, = joint.GetBody1Rel().GetTargets()
        axes.append((names.index(parent.name), names.index(body.name)))
    for i, row in enumerate(rows):
        if not row["route"].startswith("eight_"):
            continue
        links = poses[:len(row["trace"]), i]
        derived = []
        for parent, body in axes:
            relative = Rotation.from_quat(links[:, parent, 3:]).inv() * Rotation.from_quat(links[:, body, 3:])
            increments = (relative[:-1].inv() * relative[1:]).as_rotvec()
            if np.max(np.abs(increments[:, 2])) > 2.9:
                raise ValueError("20 ms recording may alias encoder rotation")
            derived.append(round(float(increments[:, 2].sum() * 29.), 2))
        row["j4_j5_j6_mm"]["from_link_rotation"] = derived


def load_runs(folders, reference):
    common = None
    lanes = []
    archive = []
    for folder, contact in zip(folders, CONTACTS, strict=True):
        inputs = json.loads((folder / "validation-contract.json").read_text())
        if (inputs["drive_contact"], inputs["contact"]) != contact:
            raise ValueError(f"Incorrect recording for {contact}")
        conditions = [inputs[k] for k in ("routes", "arms", "period_s", "feedback", "scoring",
                                           "figure_eight_profile", "trace_columns")]
        conditions += [inputs["sha256"][k] for k in ("libdsd_sim_control.so", "libdsd_sim_f405.so",
                       "trajectory_follower.py", "path_planner.py", "differential_swerve_grounded_physx.usda")]
        if common is not None and common != conditions:
            raise ValueError("Different input versions in field comparison")
        common = conditions
        poses, names, rows, _ = recording(folder, "00-current")
        if contact == CONTACTS[0]:
            check_encoder_rotations(poses, names, rows)
        details = []
        for i, row in enumerate(rows):
            if row["route"] == "straight_900":
                continue
            assert row["arm"] == "current" and row["repeat"] == 0
            trace = row.pop("trace")
            key = row["route"], row["friction"]
            at_rest = round((row["elapsed_s"] + cv.REST_S) / cv.PERIOD)
            x, y = poses[at_rest, i, 0, :2] - layout(*key)[:2]
            rest = [round(float(v) * 1000, 3) for v in (-y, x)]
            if "rest_truth_mm" in row:
                np.testing.assert_allclose(rest, row["rest_truth_mm"], atol=.01)
            row["rest_truth_mm"] = rest
            stats = field.match(dict(row, trace=trace), reference[row["route"]], cv.TRACE)
            if "field_match" in row:
                assert row["field_match"] == stats
            row["field_match"] = stats
            details.append(row)
            if key == (ROUTE, MU):
                lanes.append(dict(row, trace=trace))
        assert len(details) == 18
        archive.append(dict(drive=contact[0], odometry=contact[1], input_hashes=inputs["sha256"],
                            runs=details, by_route=field.summarize(details)))
    assert len(lanes) == 3
    return lanes, archive


def to_points(i, xy):
    return np.round(xy[:, ::-1] * 151 + [270 + i * 460, 736]).astype(int)


def at(t, times, values):
    return np.array([np.interp(t, times, v) for v in values.T])


def plot(draw, i, t, times, xy, color, width):
    last = at(t, times, xy)
    points = to_points(i, np.vstack((xy[times < t], last)))
    draw.line([tuple(p) for p in points], fill=color, width=width, joint="curve")
    return tuple(points[-1])


def backdrop():
    img = Image.new("RGB", SIZE, "#081726")
    draw = ImageDraw.Draw(img)
    text(draw, (50, 54), "実機の8の字を再現できるか", 43, WHITE, weight="Bold")
    text(draw, (50, 110), "現行制御  /  横加速度上限 2.8 m/s²  /  シムの摩擦係数 0.45（実機は未同定）", 26, SECONDARY)
    text(draw, (1430, 53), "走行開始からの時間", 25, SECONDARY, "rm")
    text(draw, (1862, 111), "色線と丸はF405推定　   白い輪はシムの物理真値", 24, SECONDARY, "rm")
    traj = cv.path_planner.plan_from_dict(cv.plan_spec(ROUTE))
    path = np.array([traj.path.eval(s)[:2] for s in np.linspace(0., traj.path.total_length_m, 1000)])
    for i, (title, label, tint) in enumerate(PANELS):
        x = 270 + 460 * i
        draw.rounded_rectangle((x-218, 149, x+218, 953), 18, fill="#102437")
        text(draw, (x, 183), title, 32, tint, "mm", "Bold")
        text(draw, (x, 222), label, 22, SECONDARY, "mm")
        for u in range(-2, 3):
            draw.line((x + u*75, 252, x + u*75, 743), fill="#1d3447")
        for v in range(7):
            draw.line((x-175, 736 - v*75, x+175, 736 - v*75), fill="#1d3447")
        draw.line([tuple(p) for p in to_points(i, path)], fill="#41586b", width=6, joint="curve")
        draw.line((x-190, 829, x+190, 829), fill="#325069")
        text(draw, (x-188, 860), "曲線減速係数の最小値", 21, SECONDARY)
        text(draw, (x-188, 911), "実機との位置差 RMS" if i else "3輪の平均絶対輪速", 21, SECONDARY)
    return img


def scene(base, lanes, ref, t):
    img = base.copy()
    draw = ImageDraw.Draw(img)
    text(draw, (1865, 54), f"{t:05.2f}  s", 48, WHITE, "rm", "Bold")
    for i, (_, _, tint) in enumerate(PANELS):
        x = 270 + 460*i
        if not i:
            times = ref[:, 0]
            xy = ref[:, 1:3] / 1000.
            scale = ref[:, 4]
            metric = f"{at(t, times, ref[:, 5:8]).mean():.0f} rpm"
            end = times[-1]
            outcome = "終端到達" if t >= end else "走行中"
        else:
            row = lanes[i-1]
            tr = row["trace"]
            times, xy, scale = tr[:, 0], tr[:, 5:7], tr[:, 12]
            end = times[-1]
            live = (times <= t) & (times <= ref[-1, 0])
            actual = np.column_stack([np.interp(times[live], ref[:, 0], v) for v in ref[:, 1:3].T])
            rms = np.sqrt(np.mean(np.sum((1000*xy[live] - actual)**2, axis=1)))
            metric = f"{rms:.1f} mm"
            outcome = "走行中"
            if t >= end:
                if row["reason"] == "settle_timeout":
                    outcome = "収束待ち時間切れ"
                elif "position error" in row["reason"]:
                    outcome = "位置差で停止"
                else:
                    raise ValueError(row["reason"])
        p, q = plot(draw, i, t, times, xy, tint, 6)
        draw.ellipse((p-11, q-11, p+11, q+11), fill=tint, outline="#081726", width=2)
        if i:
            p, q = to_points(i, at(t, times, tr[:, 2:4])[None, :])[0]
            draw.ellipse((p-15, q-15, p+15, q+15), outline=WHITE, width=3)
        state_color = STOP if i and t >= end else tint
        label = f"{outcome}   {end:.2f} s" if t >= end else outcome
        text(draw, (x, 795), label, 26, state_color, "mm", "Bold")
        low = min(scale[times <= t].min(), np.interp(t, times, scale))
        text(draw, (x+188, 860), f"{low:.3f}", 27, tint, "rm")
        text(draw, (x+188, 911), metric, 27, WHITE, "rm")
    early, later, final = lanes
    if t < early["elapsed_s"]:
        cue = "灰色は計画経路。4つの記録を同じ時計で再生し、停止判定の時点で表示を固定します。"
    elif t < final["field_match"]["field_slowdown_s"]:
        cue = f"基準モデルは、F405推定と物理真値が {early['guard']['odom_mm']:.0f} mm 離れた時点で、計画との位置差が150 mmを超えて停止。"
    elif t < later["elapsed_s"]:
        cue = "実機では曲線減速が作動。右端の球面モデルはこの区間で減速していません。"
    elif t < ref[-1, 0]:
        cue = "測定輪のみを近似した試験も途中で停止。停止後の位置差は集計から除外します。"
    else:
        cue = "球面の試験は終端まで進んでも、実機の曲線減速を再現できませんでした。制御候補の採用は保留です。"
    text(draw, (56, 1011), cue, 28, WHITE)
    return img


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for param in ("original", "rollers", "sphere", "output"):
        parser.add_argument(param, type=Path)
    parser.add_argument("--proof", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    reference = json.loads(field.REFERENCE.read_text())["routes"]
    lanes, archive = load_runs([args.original, args.rollers, args.sphere], reference)
    ref = np.array(reference[ROUTE]["samples"])
    base = backdrop()
    if args.proof:
        scene(base, lanes, ref, 4.20).save(args.proof)
        return
    result = dict(reference={k: {n: v for n, v in r.items() if n != "samples"} for k, r in reference.items()},
                  first_batch_current_only=archive, video=dict(route=ROUTE, friction=MU, arm="current"))
    (args.original / "pilot.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    dst = args.output / "log-match.mp4"
    writer = imageio_ffmpeg.write_frames(str(dst), SIZE, fps=FPS, codec="libx264", macro_block_size=1,
                                        output_params=["-crf", "16", "-preset", "fast", "-threads", "5",
                                                       "-movflags", "+faststart"])
    writer.send(None)
    count = round(14 * FPS)
    stop = max(lane["elapsed_s"] for lane in lanes)
    try:
        for frame in range(count):
            writer.send(scene(base, lanes, ref, min(stop, frame / FPS)).tobytes())
    finally:
        writer.close()
    assert imageio_ffmpeg.count_frames_and_secs(str(dst))[0] == count


if __name__ == "__main__":
    main()
