"""A deterministic boundary survey. Counts refer to a grid, not match probabilities."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from .displaced import METHODS, PAD, home, measured_route, plus
from .geometry import RIM, lane, rotate

# Include points exactly on a scoring boundary and cases inside the lane
# that are explicitly not a scoring placement.
DX = (-52.5, -50, -45, -35, -20, 0, 20, 35, 45, 50, 52.5)
MID = (80, 250, 500, 1000, 1338, 1600, 2000, 2250, 2500, 2600)
HALF = (5, 10, 20, 50, 100, 125, 135, 150, 200, 250, 300, 310, 320, 325, 330, 333.5)
DY = tuple(-n for n in reversed(HALF)) + (0,) + HALF


def classify(plan, truth, *, bound=0.0, radial=5.0, angle=5.0):
    if plan.wood_m < PAD - 1e-9:
        return "wood"
    if not plan.allowed(bound):
        return "margin"
    e = plan.errors(truth)
    if e["radial_mm"] > radial + 1e-6 or e["tangent_deg"] > angle + 1e-6:
        return "grip"
    if e["front_mm"] < 1000 * PAD - 1e-6:
        return "overlap"
    if e["head_mm"] < 1000 * PAD - 1e-6:
        return "partial"
    return "pass"


def sample(side, i, x, y):
    # y is always world +Y (towards T1). x is forward from the home head.
    g = lane(side, i)
    truth = plus(home(g), (x * 0.001, y * 0.001 * (1 - 2 * side)))
    world = rotate(side, truth)
    result = {}
    for method in METHODS:
        p = measured_route(side, i, world, method)
        result[method] = classify(p, truth)
        # Each button displays the selected method's own estimate. In
        # particular a blind pickup does not bring a shifted rim to centre.
        result[method + "_detail"] = {
            "status": [result[method], *(classify(p, truth, bound=b) for b in (0.005, 0.010))],
            "drive_s": round(p.time, 4),
            "gap_mm": round(1000 * p.swept_front_gap(truth), 4),
        }
        if method == "pivot":
            detail = result["pivot_detail"]
            result.update(
                yaw=round(math.degrees(p.angle), 4),
                bound5=detail["status"][1],
                bound10=detail["status"][2],
            )
    return result


def survey():
    rows = []
    for side in range(2):
        for i in range(4):
            for x in (*DX, *MID):
                for y in DY:
                    rows.append({"side": side, "trench": i + 1, "dx": x, "dy": y, **sample(side, i, x, y)})

    def group(items):
        return {
            "n": len(items),
            **{name: dict(Counter(r[name] for r in items)) for name in (*METHODS, "bound5", "bound10")},
        }

    sets = {
        "head": group([r for r in rows if r["dx"] in DX]),
        "interior": group([r for r in rows if abs(r["dx"]) <= 45 and abs(r["dy"]) <= 325]),
        "middle": group([r for r in rows if r["dx"] in MID]),
        "transverse_300": group([r for r in rows if r["dx"] == 0 and abs(r["dy"]) == 300]),
    }
    return {
        "head_x_mm": DX,
        "middle_x_mm": MID,
        "y_mm": DY,
        "rim_m": RIM,
        "margin_m": PAD,
        "summary": sets,
        "rows": rows,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    result = survey()
    args.out.write_text(json.dumps(result, allow_nan=False, separators=(",", ":")) + "\n")
    print(json.dumps(result["summary"], ensure_ascii=False))
