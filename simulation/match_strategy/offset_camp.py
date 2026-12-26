"""Perturb the team's own camp only, without changing any opening commands.

One CPU Kit process per case. A failed insertion is retained as a trial result,
while tool, stage and setup failures remain errors.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from .geometry import BALL, RIM

HERE = Path(__file__).resolve().parent
CASES = ((0, 0), (27, 27), (-27, -27), (-27, 27), (27, -27), (15, 15), (-15, -15), (20, 20), (-5, -5), (5, 5))


def run_one(library, folder, team, number):
    import numpy as np

    sys.path.insert(0, str(HERE.parent / "isaac_sim"))
    import fast_four_ball as fast
    from camera_four_ball import Shifted

    case = json.loads((HERE / "fixtures/trials.json").read_text())[0]["replay"]
    line = fast.Timeline(case["start"])
    line.moves = case["moves"]
    balls = {k: v for k, v in case["balls"].items() if k not in fast.PUSHED}
    fast.MARGIN = np.zeros(3)
    folder.mkdir(parents=True)
    fast.simulate(
        library.resolve(),
        Shifted(line, case["errors"]),
        case["events"],
        folder,
        balls,
        blue=bool(team),
        plane=True,
        camp_offset=np.array(CASES[number]) * 0.001,
    )


def collect(folder, team, j):
    m = json.loads((folder / "summary.json").read_text())
    if "initial_error_mm" not in m or m["initial_error_mm"] > 1.0:
        raise RuntimeError(f"unexpected setup {folder}: {m.get('failure')}")
    if m.get("failure") and "outside the camp" not in m["failure"]:
        raise RuntimeError(m["failure"])
    x, y = CASES[j]
    releases = m["releases"]
    audit = m.get("audit", {})
    return {
        "team": team,
        "dx": x,
        "dy": y,
        "passed": m["success"],
        "stored": len(m.get("stored", [])) if "stored" in m else None,
        "release_count": len(releases),
        "radial_gap_mm": [round((RIM - BALL) * 1000 - r["center_offset_mm"], 3) for r in releases],
        "initial_error_mm": round(m["initial_error_mm"], 4),
        "drift_mm": m.get("basket_shift_mm"),
        "cad_clear": audit.get("collision_free"),
        "cad_issue": audit.get("failures", [])[:1],
        "failure": m.get("failure"),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--library", type=Path, required=True)
    ap.add_argument("--side", type=int, choices=(0, 1), required=True)
    ap.add_argument("--case", type=int, choices=range(len(CASES)))
    args = ap.parse_args()
    if args.case is not None:
        run_one(args.library, args.out, args.side, args.case)
        return
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for j in range(len(CASES)):
        dest = args.out / f"case-{j}"
        if dest.exists():
            raise FileExistsError(dest)
        cmd = [
            sys.executable,
            "-m",
            __spec__.name,
            "--out",
            str(dest),
            "--library",
            str(args.library),
            "--side",
            str(args.side),
            "--case",
            str(j),
        ]
        with (args.out / f"case-{j}.log").open("w") as log:
            child = subprocess.run(
                cmd,
                env={**os.environ, "OPENBLAS_NUM_THREADS": "1"},
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=240,
                check=False,
            )
        if child.returncode not in (0, 1):
            raise RuntimeError(f"{cmd} exited {child.returncode}")
        record = collect(dest, args.side, j)
        if (child.returncode == 0) != record["passed"]:
            raise RuntimeError("Kit exit disagrees with test")
        rows.append(record)
        print(record, flush=True)
        (args.out / "results.json").write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
