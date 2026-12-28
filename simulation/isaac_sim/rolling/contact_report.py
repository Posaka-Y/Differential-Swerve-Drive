"""Build the range-to-camera review from the raw trials, with consistency checks."""

import argparse
import base64
import csv
import json
import math
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from simulation.match_strategy.geometry import LOW

from .contact_trials import BLOCKS, failure_reason, summarize
from .driveby import NAMES, display_name, world
from .recorded import NAMES as RECORDINGS
from .recorded import measure
from .running_report import inspect
from .sequence import AGE

SCENES = {
    "diagonal": "斜めに離れる",
    "inward": "左へ流れる",
    "short": "手前で止まる",
    "oblique": "遠くから戻る",
    "edge": "外枠付近を進む",
}
STUDIES = {
    "normal": "range_+0",
    "positive": "range_+0.02",
    "negative": "range_-0.02",
    "checked": "walls_range_+0",
    "corrected_plus": "walls_range_+0.02",
    "corrected_minus": "walls_range_-0.02",
    "early": "lead300_walls_range_+0",
    "guarded": "early_prior_range_+0",
}
REPLAYS = {
    "recorded": "recorded_range_+0",
    "prior": "prior_recorded_range_+0",
    "vision": "early_recorded_range_+0",
    "combined": "early_prior_recorded_range_+0",
}


def samples(work, name, seeds):
    rows = []
    for seed in seeds:
        file = work / name / f"paired-{seed}.jsonl"
        block = [json.loads(s) for s in file.read_text().splitlines()]
        if len(block) != 48 or any(row["seed"] != seed * 100 + j for j, row in enumerate(block)):
            raise ValueError(f"incomplete paired set {file}")
        rows.extend(block)
    summary = json.loads((work / name / "sensitivity.json").read_text())
    if summarize(rows) != summary["all"]:
        raise ValueError(f"mismatched aggregate in {name}")
    for row in rows:
        for key in ("baseline", "adaptive"):
            q = row[key]
            if q["options"]["seed"] != row["seed"] or q["options"]["adaptive"] != (key == "adaptive"):
                raise ValueError("wrong controller/seed in paired test")
            if q["success"] and (not q["identity_valid"] or q["min_body_m_s"] <= 0.05 or q["reason"]):
                raise ValueError("inconsistent pickup score")
    solves = [row["adaptive"]["solve_ms"] for row in rows if "solve_ms" in row["adaptive"]]
    if solves:
        summary["solve_ms"] = {
            "count": len(solves),
            "over_300": sum(t > 300 for t in solves),
            "percentiles": np.percentile(solves, [50, 90, 100]).tolist(),
        }
    scales = [row["adaptive"]["wall_fit"]["scale"] for row in rows if "wall_fit" in row["adaptive"]]
    if scales:
        summary["scale"] = {"count": len(scales), "percentiles": np.percentile(scales, [0, 50, 100]).tolist()}
    preview = [row["adaptive"]["search"] for row in rows if "preview" in row["adaptive"].get("search", {})]
    if preview:
        summary["preview"] = {
            "confirmed": len(preview),
            "corrected": sum(s["preview_replan"] for s in preview),
        }
    if rows[0]["adaptive"].get("recorded_motion"):
        for run in RECORDINGS:
            subset = [r for r in rows if r["adaptive"]["recorded_motion"]["run"] == run]
            summary[run] = summarize(subset)
    return rows, summary


def verdict(q):
    if q["success"]:
        return "carry_moving" if q["moving_ball"] else "carry_slow"
    return "bypass" if q["bypassed"] else failure_reason(q)


def paired(work, out, *, recorded=False, holdout=False):
    groups = {}
    summaries = {}
    studies = STUDIES | REPLAYS if recorded else STUDIES
    seeds = BLOCKS
    if holdout:
        studies = {k: v for k, v in studies.items() if k in ("normal", "recorded", "combined")}
        seeds = range(281401, 281407)
    for label, folder in studies.items():
        groups[label], summaries[label] = samples(work, folder, seeds)
    lines = []
    for index, row in enumerate(groups["normal"]):
        a = row["adaptive"]
        q = {"seed": row["seed"], **row["impact"], "baseline": verdict(row["baseline"])}
        for label, group in groups.items():
            test = group[index]
            if any(test[k] != row[k] for k in ("seed", "impact", "positions", "velocity_mm_s")):
                raise ValueError("different free motion used in a comparison")
            if label in REPLAYS:
                reference = groups["recorded"][index]["adaptive"]["recorded_motion"]
                if any(test[k]["recorded_motion"] != reference for k in ("baseline", "adaptive")):
                    raise ValueError("different recorded error windows in a pair")
            for key in ("latency", "phase", "noise", "scan_noise", "loss"):
                if any(test[k]["options"][key] != a["options"][key] for k in ("adaptive", "baseline")):
                    raise ValueError("different sensor settings in a pair")
            q[label] = verdict(test["adaptive"])
        if recorded:
            empirical = groups["combined"][index]["adaptive"]
            q.update(
                recording=empirical["recorded_motion"]["run"],
                window_start_s=empirical["recorded_motion"]["start_s"],
                combined_choice=empirical["target"],
                combined_ball_m_s=empirical.get("contact_ball_m_s"),
                combined_range_only_mm=empirical.get("range_only_mm"),
                combined_observed_mm=empirical.get("observed_mm"),
            )
        q.update(
            candidates=len(a.get("search", {}).get("candidates", [])),
            rechecked=a.get("search", {}).get("refreshed", False),
            label_for_audit=a["target"],
        )
        for key in (
            "contact_body_m_s",
            "contact_ball_m_s",
            "cue_error_mm",
            "near_error_mm",
            "open_loop_mm",
            "range_only_mm",
            "observed_mm",
            "contact_error_mm",
            "peak_relative_mm_s",
            "end_s",
        ):
            q[key] = a.get(key)
        lines.append(q)
    with (out / ("holdout.csv" if holdout else "trials.csv")).open("w", newline="") as table:
        writer = csv.DictWriter(table, fieldnames=list(lines[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(lines)
    return summaries


def thumbnail(path):
    image = cv2.imread(str(path))
    if image is None or image.shape != (760, 1344, 3):
        raise ValueError(f"invalid synthetic exposure {path}")
    image = cv2.resize(image, (448, 253), interpolation=cv2.INTER_AREA)
    success, encoded = cv2.imencode(".webp", image, [cv2.IMWRITE_WEBP_QUALITY, 72])
    if not success:
        raise ValueError("cannot encode frame")
    return "data:image/webp;base64," + base64.b64encode(encoded).decode("ascii")


def compact(value):
    if isinstance(value, (float, np.floating)):
        return round(float(value), 5)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (list, tuple, np.ndarray)):
        return [compact(v) for v in value]
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items()}
    return value


def keyframes(folder, q, title):
    """Display the measured poses and exposures. Mark the target retrospectively."""
    data = json.loads((folder / "intercept.json").read_text())
    events = {s: t for t, s in q["events"]}
    frames = data["frames"]
    log = data["lidar"]
    index = [display_name(n, q["blue"]) for n in NAMES].index(q["target"])
    search = q["search"]
    if not (
        search["first_height_mm"] >= 100
        and events["approach"] <= events["acquire"] <= search["first_rgb_s"] + AGE
        and search["first_rgb_s"]
        < events["align"]
        < events["descend"]
        < events["seat"]
        < events["carried"]
        < events["enter"]
    ):
        raise ValueError("missing sensor sequence")
    if len(log) != q["scans"] + 24 or not all(s["first_beam"] < s["t"] for s in log):
        raise ValueError("incomplete scans")
    latency = q["options"]["latency"]
    checkpoints = []
    times = [events["approach"], log[-1]["t"], events["align"], events["seat"], events["carried"], q["end_s"]]
    for t in times:
        f = frames[round(t * 100)]
        point = f["balls"][index]
        if abs(f["t"] - t) > 1e-5:
            raise ValueError("trace not sampled at 100 Hz")
        item = {
            "s": t,
            "pose": f["pose"][:3],
            "tip": f["tip"][:2],
            "balls": [p[:2] for p in f["balls"][:3]],
            "speed": np.linalg.norm(f["velocity"][:2]) * 1000,
            "ballSpeed": np.linalg.norm(f["velocity_ball"][:2]) * 1000,
            "gap": 1000 * math.dist(f["tip"][:2], point[:2]),
            "height": max(0.0, 1000 * (point[2] - 0.0325)),
        }
        ready = [c for c in data["camera"] if c["t"] + latency <= t + 1e-8]
        if ready:
            shot = ready[-1]
            if not 0 <= t - shot["t"] <= AGE:
                raise ValueError("stale exposure")
            item.update(image=thumbnail(folder / "eye/images" / shot["file"]), stamp=shot["t"])
        else:
            item["lidar"] = [s["hits"] for s in log if t - 0.35 <= s["t"] <= t]
        checkpoints.append(item)
    ball_path = [(v["t"], *v["balls"][index][:2]) for v in frames[::8]]
    body_path = [(v["t"], *v["pose"][:2]) for v in frames[::8]]
    opening = [json.loads(s) for s in (folder / "trace.jsonl").read_text().splitlines()]
    release = [world(f["balls"][q["target"]], q["blue"])[:2] for f in opening[::5]]
    return compact(
        {
            "title": title,
            "target": q["target"],
            "impact": q["impact"],
            "index": index,
            "ball": ball_path,
            "body": body_path,
            "release": release,
            "steps": checkpoints,
            "handoff": q["handoff_s"],
            "cue": q["cue"],
            "fused": search.get("fused"),
            "candidates": search["candidates"],
            "track": search["track"],
            "first": q["cue_error_mm"],
            "near": q["near_error_mm"],
            "rangeAtSeat": q["range_only_mm"],
            "error": q["observed_mm"],
            "contact": q["contact_ball_m_s"] * 1000,
            "bias": q["options"].get("range_bias", 0),
            "recorded": "recorded_motion" in q,
        }
    )


def physical(work):
    runs = {}
    scenes = []
    for file in sorted(work.glob("*-wheels-*/summary.json")):
        folder = file.parent
        s = inspect(folder)
        q = s.get("continuation")
        result = {
            "status": "opening_rejected",
            "stored": s.get("stored", []),
            "failures": s.get("audit", {}).get("failures", []),
        }
        if s.get("failure"):
            raise ValueError(f"incomplete simulation {folder}: {s['failure']}")
        if q:
            result.update(status="bypass" if q["bypassed"] else verdict(q), continuation=q)
            if q["rgb"] and q["success"] and not q["blue"] and not q["options"].get("plan_ahead_ms", 0):
                label = next((name for name in SCENES if "-" + name + "-" in folder.name), None)
                if label:
                    priority = list(SCENES).index(label)
                    title = SCENES[label]
                    if "recorded_motion" in q:
                        run = q["recorded_motion"]["run"]
                        priority = -2 if run == "obj_back06" else -1
                        title += " · " + ("後退時" if run == "obj_back06" else "前進時") + "の揺れ"
                    scenes.append((priority, keyframes(folder, q, title)))
        runs[folder.name] = result
    if not scenes:
        raise ValueError("no complete RGB trial")
    scenes.sort(key=lambda x: x[0])
    return runs, [scene for _, scene in scenes]


def write_page(out, scenes, summaries, holdout=None):
    stats = {k: v["all"] for k, v in summaries.items()}
    data = {
        "scenes": scenes,
        "summary": stats,
        "hull": np.round(LOW, 4).tolist(),
        "holdout": {k: v["all"] for k, v in (holdout or {}).items()},
    }
    template = Path(__file__).with_name("contact_review.html").read_text()
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    page = template.replace("__RECORDS__", encoded)
    (out / "index.html").write_text(page)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--holdout", type=Path, help="independent block of openings (281401 through 281406)")
    ap.add_argument("--control", type=Path, help="original push proxy, fixed and adaptive controls")
    ap.add_argument(
        "--recorded-motion",
        type=Path,
        help="include the two stationary-ball recordings and their replay studies",
    )
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    studies = paired(args.work, args.out, recorded=bool(args.recorded_motion))
    runs, scenes = physical(args.work)
    output = {"paired": studies, "physical": runs}
    if args.holdout:
        output["holdout"] = paired(args.holdout, args.out, recorded=bool(args.recorded_motion), holdout=True)
    if args.control:
        output["control"] = {}
        for file in sorted(args.control.glob("*-red-plane/summary.json")):
            if file.parent.name not in (
                "position-red-plane",
                "adaptive-position-red-plane",
                "adaptive-wheels-rgb-red-plane",
            ):
                continue
            run = inspect(file.parent)
            output["control"][file.parent.name] = run["continuation"]
    if args.recorded_motion:
        output["stationary_reference"] = {n: measure(args.recorded_motion / n)[1] for n in RECORDINGS}
    (args.out / "results.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    write_page(args.out, scenes, studies, output.get("holdout"))
    print("physical", dict(Counter(run["status"] for run in runs.values())))
    print("sensitivity", {k: v["all"]["adaptive"]["held"] for k, v in studies.items()})


if __name__ == "__main__":
    main()
