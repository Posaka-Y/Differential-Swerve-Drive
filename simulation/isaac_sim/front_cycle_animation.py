"""Top-view animation of the first front cycle: opening trace, trench entry, front carry.

Review aid for the full-course sequence. Draws the field from the USD, the
robot chassis outline from the CAD envelopes, the gripper and catcher points
from the arm kinematics, and labels each phase. Steps that are not planned yet
are shown as captions and marked unresolved; nothing is interpolated for them.
"""

import argparse
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib import animation, font_manager  # noqa: E402
from matplotlib.patches import Circle, Polygon, Rectangle  # noqa: E402
from pxr import UsdGeom  # noqa: E402
from scipy.spatial import ConvexHull  # noqa: E402

from camp_deposit_bench import RIM, Dock, yaw_matrix  # noqa: E402
from four_ball_physx import BASE_Z  # noqa: E402
from opening_four_ball import Clearance  # noqa: E402
from trench_entry import ROOT  # noqa: E402
from upper_motion import LINKS  # noqa: E402

FPS = 20
JP_FONTS = ("Noto Sans CJK JP", "Noto Sans JP", "IPAexGothic", "TakaoPGothic")


def japanese_font():
    names = {f.name for f in font_manager.fontManager.ttflist}
    for name in JP_FONTS:
        if name in names:
            plt.rcParams["font.family"] = name
            return


def chassis_outline(guard):
    centers, extents = guard.bounds.fixed
    corners = []
    for c, e in zip(centers, extents):
        for sx in (-1, 1):
            for sy in (-1, 1):
                corners.append((c[0] + sx * e[0], c[1] + sy * e[1]))
    corners = np.array(corners)
    return corners[ConvexHull(corners).vertices]


def field_shapes(stage):
    cache = UsdGeom.BBoxCache(0, ["default"])
    shapes = []
    for group, color, alpha in (("Tape", "white", 0.9), ("Timber", "#8a5a2b", 1.0)):
        for prim in stage.GetPrimAtPath(f"/Field/{group}").GetChildren():
            r = cache.ComputeWorldBound(prim).ComputeAlignedRange()
            lo, hi = r.GetMin(), r.GetMax()
            name = prim.GetName()
            if group == "Tape" and name.startswith("Red"):
                color = "#d04040"
            elif group == "Tape" and name.startswith("Blue"):
                color = "#4060d0"
            elif group == "Tape":
                color = "white"
            shapes.append((lo[0], lo[1], hi[0] - lo[0], hi[1] - lo[1], color, alpha))
    return shapes


class Timeline:
    """Frames of (time, label, pose, q, balls, held, fronts, note)."""

    def __init__(self):
        self.frames = []
        self.t = 0.0

    def add(self, label, pose, q, balls, held, fronts, note="", dt=1 / FPS):
        self.frames.append(dict(t=self.t, label=label, pose=np.asarray(pose, float), q=q,
                                balls=balls, held=held, fronts=dict(fronts), note=note))
        self.t += dt

    def hold(self, seconds, **frame):
        for _ in range(max(1, round(seconds * FPS))):
            self.add(**frame)


def build(guard, trace_path, entry, carry, opening_speedup):
    tl = Timeline()
    fronts = {k: np.asarray(v[:2]) for k, v in guard.field.camps.items() if k.startswith("Front")}
    labels = dict(align="開幕: 押し出し準備", push_north="開幕: 球を北へ押す", cross="開幕: 横断",
                  push_south="開幕: 球を南へ押す", settle_push="開幕: 球の停止待ち",
                  approach="開幕: Red04へ回り込み", pickup="開幕: 4球回収", carry="開幕: 搬送",
                  deposit="開幕: キャンプ投入", release="開幕: キャンプ投入", retract="開幕: 腕を戻す",
                  complete="開幕完了")
    rows = [json.loads(line) for line in trace_path.open()]
    step = 1 / FPS * opening_speedup
    next_t = 0.0
    final = rows[-1]
    for row in rows:
        if row["t_s"] + 1e-9 < next_t:
            continue
        next_t = row["t_s"] + step
        tl.add(labels.get(row["phase"], row["phase"]), row["pose"], None,
               {k: np.asarray(v[:2]) for k, v in row["balls"].items()}, row["held"],
               {**fronts, "RedCamp": np.asarray(row["basket"][:2])},
               note=f"開幕トレース（{opening_speedup:.0f}倍速）", dt=step)
    balls = {k: np.asarray(v[:2]) for k, v in final["balls"].items() if k not in final["stored"]}
    camps = {**fronts, "RedCamp": np.asarray(final["basket"][:2])}
    held = carry.get("held_supply") or "Red12"
    stowed = guard.stowed

    tl.hold(3.0, label="未計画: Red12を拾う", pose=final["pose"], q=stowed, balls=balls, held=None,
            fronts=camps, note="開幕後に次の球（Red12）を拾う区間はまだ経路計画なし")
    balls = {k: v for k, v in balls.items() if k != held}

    traj = entry["trajectory"]
    times = np.asarray(traj["sample_t_s"])
    poses = np.asarray(traj["pose_xy_rad"])
    for t in np.arange(0.0, times[-1], 1 / FPS):
        i = min(np.searchsorted(times, t), len(times) - 1)
        x, y, yaw = poses[i]
        tl.add("第3トレンチへ後ろ向きに進入", (x, y, math.degrees(yaw)), stowed, balls, held, camps,
               note=f"trench_entry.py 計画 {times[-1]:.1f} s")

    for s in carry.get("steps", []):
        label = dict(close_on_rim="フロントの西リムを掴む", lift_front="フロントを持ち上げる",
                     carry_to_head_zone="青側ヘッドゾーンへ運ぶ", lower_front="フロントを下ろす",
                     release_rim="リムを離す", stow_with_supply="腕を収納（球は保持）",
                     turn_for_drop="向きを変えて投入位置へ", catcher_over_front="球をフロント上へ",
                     stow_arm="腕を収納", exit_trench="トレンチから退出")[s["phase"]]
        n = max(1, round(s["estimate_s"] * FPS))
        held_now = held if s.get("held") else None
        for k in range(n):
            f = (k + 0.5) / n
            if s["kind"] == "drive":
                a, b = np.asarray(s["start"]), np.asarray(s["goal"])
                pose = a + f * (b - a)
                q = np.asarray(s["arm_q"])
                if s["carried_offset_m"] is not None:
                    camps = {**camps, "Front3": pose[:2] + np.asarray(s["carried_offset_m"])}
            else:
                pose = np.asarray(s["pose"])
                route = np.asarray(s["route"])
                seg = f * (len(route) - 1)
                j = min(int(seg), len(route) - 2)
                q = route[j] + (seg - j) * (route[j + 1] - route[j])
                if s["front_xyz_m"] is not None:
                    camps = {**camps, "Front3": np.asarray(s["front_xyz_m"][:2])}
            tl.add(label, pose, q, balls, held_now, camps, note="front_carry.py 計画（CAD干渉検査済み）")
    last = tl.frames[-1]
    if carry.get("status") != "ready":
        tl.hold(5.0, label="未解決: 球をフロントへ投入", pose=last["pose"], q=last["q"], balls=balls,
                held=held, fronts=camps,
                note="キャッチャーが置いたフロント上に届く位置が見つからない（次の課題）")
        tl.hold(3.0, label="予定: 腕収納 → トレンチ退出 → 次の球へ", pose=last["pose"], q=last["q"],
                balls=balls, held=held, fronts=camps, note="この先は未計画")
    return tl


def render(guard, tl, output, carry):
    japanese_font()
    fig, ax = plt.subplots(figsize=(10, 9.6), dpi=100)
    fig.subplots_adjust(left=0.06, right=0.98, top=0.90, bottom=0.05)
    ax.set_xlim(-0.05, 7.05)
    ax.set_ylim(-0.05, 6.98)
    ax.set_aspect("equal")
    ax.set_facecolor("#2f6b2f")
    ax.set_xlabel("X [m]（+X 青側）")
    ax.set_ylabel("Y [m]（+Y 第1トレンチ側）")
    for x, y, w, h, color, alpha in field_shapes(guard.field.stage):
        ax.add_patch(Rectangle((x, y), w, h, color=color, alpha=alpha, lw=0))
    ax.axvline(3.5, color="white", lw=0.5, ls=":")
    from front_carry import trench_geometry

    zone = trench_geometry(guard.field.stage, 3)["head_x"]
    if zone:
        ax.add_patch(Rectangle((zone[0], 2.0), zone[1] - zone[0], 0.962, fill=False, ec="yellow",
                               lw=1.6, ls="--", zorder=2))
        ax.text(zone[0], 1.93, "青側ヘッドゾーン（第3）", color="yellow", fontsize=8)
    outline = chassis_outline(guard)
    robot = Polygon(outline, closed=True, fc="#e0e0e0", ec="black", alpha=0.85, zorder=5)
    ax.add_patch(robot)
    heading, = ax.plot([], [], color="red", lw=2, zorder=6)
    arm, = ax.plot([], [], color="#ffcc00", lw=3, zorder=7)
    tip, = ax.plot([], [], "o", color="#ffcc00", ms=6, zorder=8)
    ball_dots = ax.scatter([], [], s=30, c="#ff3030", ec="black", lw=0.4, zorder=4)
    held_dot = ax.scatter([], [], s=60, c="#ff3030", ec="white", lw=1.5, zorder=9)
    basket_patches = {}
    for name in ("RedCamp", "BlueCamp", "Front1", "Front2", "Front3", "Front4"):
        p = Circle((0, 0), RIM, fc="none", ec="#9ad0ff" if name.startswith("Front") else "white",
                   lw=1.6, zorder=3)
        ax.add_patch(p)
        basket_patches[name] = p
    blue_camp = guard.field.camps["BlueCamp"][:2]
    title = ax.set_title("", fontsize=13, loc="left")
    note = fig.text(0.06, 0.93, "", fontsize=9, color="#333333")
    clock = ax.text(6.95, 6.85, "", ha="right", va="top", color="white", fontsize=11, zorder=10)
    motion = guard.motion

    def draw(i):
        fr = tl.frames[i]
        x, y, deg = fr["pose"]
        rot = yaw_matrix(math.radians(deg))
        world = outline @ rot[:2, :2].T + [x, y]
        robot.set_xy(world)
        front_dir = rot[:2, :2] @ np.array([0.0, -0.30])  # CAD -Y = front (LiDAR side)
        heading.set_data([x, x + front_dir[0]], [y, y + front_dir[1]])
        ball_xy = None
        if fr["q"] is not None:
            xyz = np.r_[x, y, BASE_Z]
            motion.dock = Dock(xyz, rot)
            frames = motion.body.world(np.asarray(fr["q"]))
            grip = rot @ frames[LINKS[-1]][:3, 3] + xyz
            ball_xy = motion.ball_world(np.asarray(fr["q"]))[:2]
            arm.set_data([ball_xy[0], x, grip[0]], [ball_xy[1], y, grip[1]])
            tip.set_data([grip[0]], [grip[1]])
        else:
            arm.set_data([], [])
            tip.set_data([], [])
        balls = fr["balls"]
        held = fr["held"]
        pts = [v for k, v in balls.items() if k != held]
        ball_dots.set_offsets(np.array(pts) if pts else np.empty((0, 2)))
        if held and ball_xy is not None:
            held_dot.set_offsets([ball_xy])
        elif held and held in balls:
            held_dot.set_offsets([balls[held]])
        else:
            held_dot.set_offsets(np.empty((0, 2)))
        for name, patch in basket_patches.items():
            center = blue_camp if name == "BlueCamp" else fr["fronts"].get(name)
            patch.set_center(center)
        title.set_text(fr["label"])
        note.set_text(fr["note"])
        clock.set_text(f"計画上の経過 {fr['t']:6.1f} s")
        return robot, heading, arm, tip, ball_dots, held_dot, title, note, clock

    ani = animation.FuncAnimation(fig, draw, frames=len(tl.frames), interval=1000 / FPS, blit=False)
    import imageio_ffmpeg

    plt.rcParams["animation.ffmpeg_path"] = imageio_ffmpeg.get_ffmpeg_exe()
    ani.save(str(output), writer=animation.FFMpegWriter(fps=FPS, bitrate=2400))
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", type=Path, required=True)
    parser.add_argument("--carry", type=Path, required=True)
    parser.add_argument("--trace", type=Path,
                        default=ROOT / "tmp/four-ball-entry/integration-six-repeat/trace.jsonl")
    parser.add_argument("--library", type=Path,
                        default=ROOT / "tmp/upper-path/host/libupper_arm_path.so")
    parser.add_argument("--opening-speedup", type=float, default=4.0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    guard = Clearance(args.library, {}, None)
    entry = json.loads(args.entry.read_text())
    carry = json.loads(args.carry.read_text())
    tl = build(guard, args.trace, entry, carry, args.opening_speedup)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    render(guard, tl, args.output, carry)
    print(f"{args.output} frames={len(tl.frames)} plan_time={tl.t:.1f} s")


if __name__ == "__main__":
    main()
