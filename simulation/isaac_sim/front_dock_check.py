"""Measure the least residual basket clearance in the fixed-coordinate deposit."""

import json
from types import MethodType

import front_sequence_trials as t
import numpy as np
from camp_deposit_bench import HEIGHT, RADIUS, RIM, Dock, yaw_matrix
from front_drop_trials import OUT


def check(yaw, dist):
    leg = t.leg
    g = t.guard
    m = g.motion
    leg.held = "Red12"
    b = -3 if yaw == 90 else 0
    place, (_pre, _close, _lift) = t.grip(t.PLACE, yaw, b)
    cs = np.vstack((leg.other_camps, t.PLACE))
    dock = np.r_[t.PLACE[:2] - [dist, 0.0], yaw]
    q = t.stow
    xyz = np.r_[dock[:2], t.BASE_Z]
    rot = yaw_matrix(np.deg2rad(yaw))
    row = {"yaw": yaw, "distance": dist, "short": round((dist - 0.485) * 1000)}
    old = leg.clear
    gaps = []

    def logged(self, pose, j, pad, c, z, camps):
        errors = old(pose, j, pad, c, z, camps)
        for fixed in [False, True]:
            centers, ext = g.bounds.boxes(
                None if fixed else m.body.world(j),
                m.dock.rotation,
                m.dock.xyz,
                fixed=fixed,
            )
            ext = ext + [pad + g.margin, pad + g.margin, g.margin]
            mask = (centers[:, 2] - ext[:, 2] <= HEIGHT) & (
                centers[:, 2] + ext[:, 2] >= 0
            )
            if not mask.any():
                continue
            d = np.maximum(np.abs(centers[mask, :2] - t.PLACE[:2]) - ext[mask, :2], 0)
            gaps.append(min(np.linalg.norm(d, axis=1)) - RIM)
        return errors

    leg.clear = MethodType(logged, leg)
    try:
        leg.drive(place, dock, q, None, 0.0, cs, "dock")
        m.dock = Dock(xyz, rot)
        target = np.r_[(rot.T @ [0.485, 0, 0])[:2], m.ball_local(q)[2]]
        path = list(m.catcher_route(q, target))
        leg.arm(dock, path, None, 0.0, cs, "over")
        row["release"] = m.ball_world(np.asarray(path[-1])).tolist()
        row["ball_z_gap_mm"] = 1000 * (row["release"][2] - HEIGHT - RADIUS)
        leg.held = None
        leg.arm(dock, path[::-1], None, 0.0, cs, "retract")
        leg.drive(dock, [4.0, t.Y, yaw], q, None, 0.0, cs, "exit")
    except (RuntimeError, ValueError) as ex:
        row["error"] = str(ex)
    finally:
        leg.clear = old
    row["gap_mm"] = round(1000 * min(gaps), 2)
    return row


if __name__ == "__main__":
    t.setup()
    results = []
    for y in [90, 115]:
        for d in [0.54, 0.52, 0.50, 0.485]:
            r = check(y, d)
            print(r, flush=True)
            results.append(r)
    (OUT / "clearance.json").write_text(json.dumps(results, indent=2))
