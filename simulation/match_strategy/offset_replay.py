"""Prepare a one-lane visual check of the worst corner: red, T1, -45/+325 mm."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

from .displaced import home, plus, route
from .geometry import LANES
from .loaded_front import DT, fast, phases, simulate
from .physical import drive_sample

CASE = (-45, 325, 0, 0)


def build(robot, capture, report):
    from camp_deposit_bench import yaw_matrix

    g = LANES[0]
    plan = route(0, plus(home(g), (-0.045, 0.325)))
    motions = phases(robot, 0)
    actions = []

    def leg(label, kind, start, end, seconds, q):
        n = math.ceil(seconds / DT - 1e-7)
        t = np.minimum(np.arange(1, n + 1) * DT, seconds)
        base = drive_sample({"name": kind, "path": [[0.0, *start], [1.0, *end]], "duration": seconds}, t)
        if q.ndim == 1:
            q = np.tile(q, (n, 1))
        if len(q) != n:
            raise ValueError("arm leg length")
        actions.append((label, kind, base, q))

    def arm(label, phase, pose):
        q = motions[phase]
        leg(label, phase, pose, pose, len(q) * DT, q)

    stowed = np.array(g["arm_routes"]["pregrasp"][0][:3])
    leg("測定済みのかごへ接近", "aim", g["stage"], plan.pickup, plan.approach_s, stowed)
    leg("位置と縁を再確認", "check", plan.pickup, plan.pickup, 0.75, stowed)
    arm("斜めから縁に合わせる", "pregrasp", plan.pickup)
    arm("グリッパーを閉じる", "grip", plan.pickup)
    before = sum(len(v) for _, _, v, _ in actions)
    arm("その場で30 mm持ち上げる", "raise", plan.pickup)
    lifted = motions["raise"][-1]
    leg("浮かせたまま中央に戻す", "pivot", plan.pickup, plan.aligned, plan.reset_s, lifted)
    # Use the very same angular progress that drove the kinematic basket.
    a = actions[-1][2]
    for j in range(len(a)):
        quat = capture[len(motions["raise"]) + j + 1][0][3:]
        a[j, 2] = math.radians(plan.pickup[2]) + 2 * math.atan2(quat[2], quat[3])
    leg("中央を通って搬送", "transport", plan.aligned, g["place"], plan.carry_s, lifted)
    arm("相手側ヘッドの中央に設置", "lower", g["place"])
    landed = sum(len(v) for _, _, v, _ in actions)
    if abs((landed - before) * DT - report["lift_to_land_s"]) > 1e-6:
        raise ValueError("carry timing mismatch")
    arm("縁の把持を解除", "release_grip", g["place"])
    arm("上半身を収納", "stow", g["place"])
    rotate_time = report["land_to_release_s"] - sum(
        len(motions[k]) * DT for k in ("release_grip", "stow", "over_front")
    )
    leg("投入位置へ旋回", "dock", g["place"], g["turn_dock"], rotate_time, stowed)
    arm("自色球を縁の上へ", "over_front", g["turn_dock"])
    released = sum(len(v) for _, _, v, _ in actions)
    leg(
        "相手球を残したまま自色球を収納",
        "settle",
        g["turn_dock"],
        g["turn_dock"],
        1.35,
        motions["over_front"][-1],
    )
    records = []
    step = 0
    drift = 0.0
    for label, kind, base, q in actions:
        for j, ((x, y, a), joint) in enumerate(zip(base, q)):
            step += 1
            front, other, ball = capture[max(step - before, 0)]
            if (ball is not None) != (step > released):
                raise ValueError("release timing mismatch")
            if before <= step <= landed:
                pos = plan.basket_at((x, y, math.degrees(a)))
                drift = max(drift, math.dist(pos, front[:2]))
            if step % 10 and step != 1 and j + 1 < len(q):
                continue
            tip = yaw_matrix(a) @ robot.tip(joint) + [x, y, fast.BASE_Z]
            records.append(
                {
                    "t_s": round(step * DT, 4),
                    "phase": kind,
                    "label": label,
                    "pose": [x, y, a, *joint],
                    "front": front.tolist(),
                    "other": other.tolist(),
                    "own": tip.tolist() if ball is None else ball.tolist(),
                }
            )
    if drift > 0.001 or step - before != len(capture) - 1:
        raise ValueError("robot and basket reference mismatch")
    return records, {
        "route": "offset",
        "time_s": step * DT,
        "success": report["success"],
        "case_mm": CASE,
        "yaw_deg": math.degrees(plan.angle),
        "max_xy_residual_mm": 1000 * drift,
        "test": report["tests"][0],
        "lift_start": before * DT,
        "land": landed * DT,
        "release": released * DT,
    }


def main():
    from drive import start_app

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    app = start_app(cpu_threads=4)
    status = 1
    try:
        robot = fast.Robot(args.library.resolve())
        capture = []
        result = simulate(robot, 0, CASE, capture)
        rows, info = build(robot, capture, result)
        (args.out / "trace.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n" for r in rows)
        )
        (args.out / "summary.json").write_text(
            json.dumps({"success": info["success"], "continuation": info}, indent=2, allow_nan=False) + "\n"
        )
        status = int(not info["success"])
    except Exception:  # noqa: BLE001 - Kit closes via process exit
        import traceback

        traceback.print_exc()
    finally:
        app.close(exit_code=status)


if __name__ == "__main__":
    main()
