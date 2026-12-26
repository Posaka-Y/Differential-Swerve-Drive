"""Build the local manual-offset explainer from completed offline studies."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .displaced import METHODS, home, look_time, route
from .geometry import COURSE, LANES
from .offset_camp import CASES
from .offset_study import DX, DY, MID


def read(path):
    return json.loads(path.read_text())


def prepare(work, out):
    grid = read(work / "grid.json")
    cad = read(work / "cad.json")
    obs = read(work / "observation.json")
    phys = read(work / "shifted.json")
    scan = read(work / "scan-guarded/summary.json")
    optical_cargo = {
        "development": read(work / "check-blind/summary.json"),
        "holdout": read(work / "cargo-blind/summary.json"),
    }
    a, b = optical_cargo.values()
    if not (a["seed"] + a["n"] <= b["seed"] or b["seed"] + b["n"] <= a["seed"]):
        raise ValueError("cargo validation must use independent seeds")
    for block in optical_cargo.values():
        for name in ("empty_basket_clear", "one_clear", "three_clear", "floor_obstruction_clear"):
            if block["all"][name]["n"] != block["n"]:
                raise ValueError("incomplete cargo scans")
    clip = read(work / "replay/summary.json")["continuation"]
    camp = [r for side in (0, 1) for r in read(work / f"camp-{side}/results.json")]
    if len(camp) != 2 * len(CASES) or {(r["team"], r["dx"], r["dy"]) for r in camp} != {
        (side, x, y) for side in (0, 1) for x, y in CASES
    }:
        raise ValueError("missing camp trial")
    if not clip["success"] or any(len(r["tests"]) != 4 for r in phys["sides"]):
        raise ValueError("missing cargo or example")
    if len(phys["sides"]) != 24 or len(grid["rows"]) != 8 * (len(DX) + len(MID)) * len(DY):
        raise ValueError("incomplete offset study")
    if len(cad) != 168 or len(obs) != 48 or len(scan) != 10:
        raise ValueError("missing CAD or optical controls")
    for value in scan.values():
        for s in value["all"].values():
            if s["n"] != sum(s["counts"].values()):
                raise ValueError("invalid counts")
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "grid": grid["summary"],
        "x_mm": DX + MID,
        "y_mm": DY,
        "watch_s": round(look_time(LANES[0]), 4),
        "cad": cad,
        "observation": obs,
        "physical": phys,
        "video": clip,
        "optical_cargo": optical_cargo,
        "camp": camp,
        "setup_square": {str(c): read(work / f"camp-{c}-envelope.json") for c in (0, 5)},
        "scans": {
            k: {
                name: r[name]
                for name in (
                    "seed",
                    "bias",
                    "ball_present",
                    "all",
                    "sensitivity",
                    "settled_sensitivity",
                    "isolated_sensitivity",
                )
            }
            for k, r in scan.items()
        },
        "by_y": {
            k: {key: val["isolated"] for key, val in case["lateral"].items()}
            for k, case in scan.items()
            if k in ("plus2", "stress")
        },
    }
    (out / "offsets.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    unique = {}
    codes = ["pass", "grip", "wood", "margin", "overlap", "partial"]
    for row in grid["rows"]:
        key = ",".join(str(i) for i in [row["side"], row["trench"], row["dx"], row["dy"]])
        methods = []
        for method in METHODS:
            obj = row[method + "_detail"]
            methods.append([*(codes.index(v) for v in obj["status"]), obj["drive_s"], obj["gap_mm"]])
        unique[key] = [*methods, row["yaw"]]
    if len(unique) != len(grid["rows"]):
        raise ValueError("duplicate offset case")
    v = LANES[0]
    detail = {
        "base": round(route(0, home(v)).time, 4),
        "results": unique,
        "xs": DX + MID,
        "ys": DY,
        "low": COURSE["hulls"]["low"],
        "radius": COURSE["rim"],
        "origin": home(v)[0],
        "vx": v["target"][0] - v["place"][0],
        "vy": v["y"] - v["place"][1],
        "walls": COURSE["walls"],
        "lanes": [g["y"] for g in LANES],
    }
    template = Path(__file__).with_name("offsets.html").read_text()
    raw = json.dumps(detail, allow_nan=False, separators=(",", ":"))
    (out / "offsets.html").write_text(template.replace("/*STUDY*/null", raw))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    prepare(args.work, args.out)
