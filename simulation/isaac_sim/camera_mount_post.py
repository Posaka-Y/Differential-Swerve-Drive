"""Screen locations for a *hypothetical* vertical camera support, no hardware changes.

Cast vertical lines through CAD and held balls. Positive hits rule out a straight
post on the sampled line, but finite samples cannot certify clearance.
"""

import json
from pathlib import Path

import camera_mount_study as c
import numpy as np


def paths():
    for test in c.basket_scenarios():
        states = dict(test["states"])
        start, above, end = [states[k] for k in ("observe", "above", "grasp")]
        name = f"{test['yaw']}/{test['bearing']}"
        yield f"{name}/direct", [c.t.stow, above], True
        yield f"{name}/observe", [c.t.stow, start], True
        yield f"{name}/swing", [start, above], True
        yield f"{name}/lower", [above, end], True
        # Relative joint motions during lift, carry, lower and return.
        _, (_, close2, lift2) = c.t.grip(
            c.t.PLACE, test["yaw"], -3 if test["yaw"] == 90 else 0
        )
        lift = end.copy()
        lift[1] += 0.030
        yield f"{name}/lift", [end, lift], True
        if abs(lift[0] - lift2[-1][0]) > 0.0001:
            yield f"{name}/carry", [lift, lift2[-1]], True
        yield f"{name}/place", [lift2[-1], close2[-1]], True
        yield f"{name}/reset", [close2[-1], close2[0], c.t.stow], True
    drop, _ = c.release_scene()
    yield "release", [c.t.stow, drop], True
    plan = json.loads(
        Path(__file__).with_name("opening_four_ball_plan.json").read_text()
    )
    for entry in plan["route"]:
        name = entry["ball"]
        yield f"{name}/pickup", entry["pickup"]["approach"], False
        yield f"{name}/loaded", entry["pickup"]["loaded_retreat"], True
        for step, route in entry["deposit"]["routes"].items():
            yield f"{name}/{step}", route, True


def test_grid():
    xs = np.arange(-340, -149, 5)
    ys = np.arange(-340, -149, 5)
    p = np.array([[x, y, 140] for x in xs for y in ys]) * 0.001
    axes = np.zeros_like(p)
    axes[:, 2] = 1.0
    hits = {}
    scans = 0
    # The deck and the static drive frame are attachment details, not swinging links.
    for label, route, held in paths():
        route = np.array(route)
        qs = [route[0], *c.t.guard.motion.samples(route)]
        worst = np.zeros(len(p), bool)
        for q in qs[::5] + [qs[-1]]:
            scans += 1
            frames = c.configuration(q)
            for key in c.t.LINKS[1:]:
                scene = c.mesh[key][0]
                center, rotation = frames[key]
                o = np.ascontiguousarray((p - center) @ rotation, np.float32)
                v = np.ascontiguousarray(axes @ rotation, np.float32)
                worst |= scene.run(o, v, output=1)["tfar"] < 0.660
            if held:
                ball = c.B @ c.t.guard.motion.ball_local(q) + c.Z
                worst |= (
                    np.maximum(0.14 - ball[2], 0) ** 2
                    + np.sum((p[:, :2] - ball[:2]) ** 2, axis=1)
                ) <= c.RADIUS**2
        if worst.any():
            hits[label] = worst
    any_hit = np.any(list(hits.values()), axis=0) if hits else np.zeros(len(p), bool)
    records = []
    for x in [-320, -300, -280, -260, -240]:
        for y in [-320, -300, -280, -260, -250, -240]:
            d = np.linalg.norm(p[:, :2] * 1000 - [x, y], axis=1)
            record = {
                "x": x,
                "y": y,
                "center_hit": bool(any_hit[d.argmin()]),
                "hit_10mm": [k for k, w in hits.items() if w[d <= 10.01].any()],
                "nearest_hit_mm": round(float(d[any_hit].min()), 1)
                if any_hit.any()
                else None,
            }
            records.append(record)
            if x in [-300, -320] or not record["hit_10mm"]:
                print(
                    x, y, record["nearest_hit_mm"], record["hit_10mm"][:4], flush=True
                )
    (c.OUT / "posts.json").write_text(
        json.dumps({"samples": scans, "positions": records}, indent=1)
    )
    print(scans, "poses")


if __name__ == "__main__":
    c.init()
    test_grid()
