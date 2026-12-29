"""Check the fixed-camera option of omitting the catcher-side observation movement.
Only the changed segment is checked. All selected chassis poses remain as before.
"""

import json

import camera_mount_study as c
import numpy as np


def direct():
    t = c.t
    checks = []
    for name in ("forward", "forward-random"):
        for line in (c.ROOT / f"tmp/front-drop/{name}.jsonl").read_text().splitlines():
            a = json.loads(line)[-1]
            assert a["passed"]
            selected = a["attempts"][-1]
            front = np.array([a["x"], t.Y + a["dy"], 0.0])
            t.leg.held = "Red12"
            goal, (pre, close, _) = t.grip(front, a["yaw"], selected["bearing"])
            assert np.allclose(goal, selected["goal"])
            assert np.allclose(pre[0], t.stow)
            row = {
                "name": name,
                "x": a["x"],
                "dy": a["dy"],
                "yaw": a["yaw"],
                "bearing": selected["bearing"],
                "previous_s": selected["inspect"]
                + selected["transfer"]
                + selected["close_s"],
            }
            try:
                move = t.leg.arm(
                    goal,
                    pre,
                    None,
                    0.0,
                    np.vstack((t.leg.other_camps, front)),
                    "direct",
                )
                row.update(
                    duration_s=move["estimate_s"] + selected["close_s"],
                    route=move["route"],
                )
            except RuntimeError as e:
                row["error"] = str(e)
            checks.append(row)
    views = []
    for s in c.basket_scenarios():
        test = next(
            r
            for r in checks
            if r["yaw"] == s["yaw"] and r["bearing"] == s["bearing"] and "route" in r
        )
        pre = np.array(test["route"])
        target = c.RING + s["basket"]
        close = np.array([pre[-1], s["states"][-1][1]])
        approach = list(t.guard.motion.samples(pre))
        qs = [pre[0], *approach, *t.guard.motion.samples(close)]
        frames = []
        for i in sorted({*range(0, len(qs), 5), len(approach), len(qs) - 1}):
            _, seen = c.optics(qs[i], c.MOUNTS, target)
            frames.append(
                {
                    "t": round(i * 0.01, 2),
                    "arc": (seen.sum(1) * 0.5).tolist(),
                    "aim": seen[:, s["index"]].tolist(),
                }
            )
        phi = np.deg2rad(np.arange(0, 360, 30))
        offsets = np.vstack(
            ([0, 0, 0], np.c_[np.cos(phi), np.sin(phi), np.zeros(len(phi))] * 0.020)
        )
        points = target[None, :, :] + offsets[:, None, :]
        _, ok = c.optics(pre[0], c.MOUNTS, points.reshape(-1, 3))
        seen = ok.reshape(len(c.MOUNTS), len(offsets), -1)
        views.append(
            {
                "yaw": s["yaw"],
                "bearing": s["bearing"],
                "above_s": round(len(approach) * 0.01, 2),
                "min_arc": (seen.sum(2).min(1) * 0.5).tolist(),
                "grip": seen[:, :, s["index"]].sum(1).tolist(),
                "frames": frames,
            }
        )
        print(
            "view",
            s["yaw"],
            s["bearing"],
            frames[0]["arc"],
            np.min([f["arc"] for f in frames], axis=0),
            frames[-1]["t"],
            flush=True,
        )
    (c.OUT / "direct.json").write_text(json.dumps({"checks": checks, "views": views}))
    ok = [a for a in checks if "duration_s" in a]
    print(
        len(ok),
        len(checks),
        np.percentile([r["previous_s"] for r in ok], [0, 50, 100]),
        np.percentile([r["duration_s"] for r in ok], [0, 50, 100]),
        np.percentile([r["previous_s"] - r["duration_s"] for r in ok], [0, 50, 100]),
    )


if __name__ == "__main__":
    c.init()
    direct()
