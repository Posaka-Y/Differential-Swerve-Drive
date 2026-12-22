"""Optical comparison only, keeping the existing wrist module on the arm."""

import json

import camera_mount_study as c
import numpy as np
from camera_mount_post import paths
from camera_mount_review import basket_geometry, render

OUT = c.ROOT / "tmp/camera-add-1212"
CANDIDATES = [
    c.MOUNTS[4],
    ("fixed", (-0.3, -0.3, 0.665, 21, 14, 0)),
    ("fixed", (-0.25, -0.3, 0.665, 21, 14, 0)),
    ("fixed", (-0.225, -0.3, 0.665, 21, 14, 0)),
    ("fixed", (-0.25, -0.3, 0.65, 20, 14, 0)),
    ("fixed", (-0.25, -0.3, 0.62, 18, 14, 0)),
    c.MOUNTS[3],
]


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    c.init(keep_wrist=True)
    trials = list(c.basket_scenarios())
    theta = np.deg2rad(np.arange(0, 360, 30))
    jitter = np.vstack(
        ([0, 0, 0], 0.02 * np.c_[np.cos(theta), np.sin(theta), 0 * theta])
    )
    geometry = basket_geometry()
    results = []
    for s in trials:
        states = dict(s["states"])
        pre = states["above"]
        end = states["grasp"]
        stow = c.t.stow
        targets = s["basket"] + c.RING
        aim = s["index"]
        shifted = targets[None] + jitter[:, None, :]
        m = c.t.guard.motion
        move = list(m.samples([stow, pre]))
        positions = [stow, *move, *m.samples([pre, end])]
        timeline = []
        for j in sorted({*range(0, len(positions), 5), len(move), len(positions) - 1}):
            q = positions[j]
            _, visible = c.optics(q, CANDIDATES, targets)
            _, tip = c.optics(q, CANDIDATES, shifted[:, aim])
            timeline.append(
                {
                    "t": round(j * 0.01, 2),
                    "arc": (visible.sum(1) * 0.5).tolist(),
                    "aim": visible[:, aim].tolist(),
                    "offset_aim": tip.sum(1).tolist(),
                }
            )
        data = {
            "yaw": s["yaw"],
            "bearing": s["bearing"],
            "frames": timeline,
            "stages": {},
        }
        for h in ["stow", 150, 100, 50, 30, 20, 10, 0]:
            q = stow if h == "stow" else end + (pre - end) * h / 150
            _, ok = c.optics(q, CANDIDATES, shifted.reshape(-1, 3))
            mask = ok.reshape(len(CANDIDATES), len(jitter), -1)
            data["stages"][str(h)] = {
                "min_arc": (mask.sum(-1).min(1) * 0.5).tolist(),
                "aim": mask[:, :, aim].sum(1).tolist(),
                "nominal": (mask[:, 0].sum(-1) * 0.5).tolist(),
            }
            if (s["yaw"], s["bearing"]) == (90, -3) and h in ("stow", 150, 50, 10, 0):
                ball = c.B @ m.ball_local(q) + c.Z
                for i in [0, 3]:
                    render(q, CANDIDATES[i], s["basket"], ball, geometry).save(
                        OUT / f"{i}-{h}.png"
                    )
        results.append(data)
    q, b = c.release_scene()
    _, seen = c.optics(q, CANDIDATES, b + c.RING)
    floor = {}
    for label, q, center in c.floor_scenarios():
        _, visible = c.optics(q, [*CANDIDATES, c.MOUNTS[0]], center[None, :], False)
        floor[label] = visible[:, 0].tolist()
    (OUT / "results.json").write_text(
        json.dumps(
            {
                "candidates": CANDIDATES,
                "runs": results,
                "release": (seen.sum(1) * 0.5).tolist(),
                "floor_centers_wrist_last": floor,
            }
        )
    )
    for i, p in enumerate(CANDIDATES):
        print(
            i,
            p,
            "release",
            seen[i].sum() * 0.5,
            "floor",
            sum(row[i] for row in floor.values()),
        )
        for name in results[0]["stages"]:
            rows = [r["stages"][name] for r in results]
            print(
                name,
                min(z["min_arc"][i] for z in rows),
                sum(z["aim"][i] for z in rows),
                end=" / ",
            )
        print(
            "min moving",
            min(f["arc"][i] for r in results for f in r["frames"]),
            "last missing",
            max(
                round(
                    r["frames"][-1]["t"]
                    - max((f["t"] for f in r["frames"] if f["aim"][i]), default=0),
                    2,
                )
                for r in results
            ),
            flush=True,
        )


def check_post():
    origins = (
        np.array(
            [[x, y, 130] for x in range(-280, -169, 2) for y in range(-350, -249, 2)]
        )
        * 0.001
    )
    directions = np.zeros_like(origins)
    directions[:, 2] = 1.0
    dist = np.linalg.norm(origins[:, :2] - np.array([-0.225, -0.3]), axis=1)
    near = []
    count = 0
    for label, path, held in paths():
        if label.endswith(("swing", "observe")):
            continue
        seq = np.array(path)
        mask = np.zeros(len(origins), bool)
        for q in [seq[0], *c.t.guard.motion.samples(seq)]:
            count += 1
            frames = c.configuration(q)
            for key in c.t.LINKS[1:]:
                scene = c.mesh[key][0]
                center, r = frames[key]
                hits = scene.run(
                    np.ascontiguousarray((origins - center) @ r, np.float32),
                    np.ascontiguousarray(directions @ r, np.float32),
                    output=1,
                )
                mask |= hits["tfar"] < 0.57
            if held:
                ball = c.B @ c.t.guard.motion.ball_local(q) + c.Z
                mask |= np.sum((origins[:, :2] - ball[:2]) ** 2, axis=1) <= c.RADIUS**2
        if mask.any():
            near.append([float(dist[mask].min() * 1000), label])
    print("post", count, sorted(near)[:5], flush=True)
    (OUT / "post.json").write_text(json.dumps([count, near]))


if __name__ == "__main__":
    run()
    check_post()
