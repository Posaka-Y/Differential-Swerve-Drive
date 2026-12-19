"""Reconstruct the four local fixed-arm jobs from the saved Dec 13 recordings.

Prepare input batches or score an existing output folder. No simulation or hardware launch.
The generated commands and pose data stay in a new directory inside tmp/.
"""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from control_cases import controller_spec
from control_metrics import metrics, summarize
from control_screen import match_panel
from drive import DEFAULT_URDF, HERE, REPO
from field_night import load_field, paths, prepare_inputs, verified_sources
from upper_motion import UpperBody

REVIEW = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def prepare():
    saved = json.loads((REVIEW / "summary.json").read_text())
    cfg = saved["contract"]
    verified_sources()
    # 11/29 and 11/30 differ at the catcher proxy and a massless attachment.
    # The four upper joint transforms and minimum proxy gaps match at both tested poses.
    for name, expected in cfg["sources"].items():
        if name == "fixed_lab.py":
            continue
        if name == DEFAULT_URDF.name:
            require(
                digest(DEFAULT_URDF)
                in (expected, "15820cf0c27925429d720f5a318be4ab651dc467e0bc45ebda9b3687203e0656"),
                "unknown upper assembly",
            )
        else:
            require(digest(HERE / name) == expected, f"changed source: {name}")
    profile = json.loads((HERE / "upper_limits_2026-11-28.json").read_text())
    body = UpperBody(DEFAULT_URDF, {"limit_profile": profile})
    poses = cfg["poses_theta_deg_z_r_gripper_mm"]
    for label, pose in poses.items():
        q = np.array(pose) * [np.pi / 180, 0.001, 0.001, 0.001]
        separation = body.gap(q)[0] * 1000
        expected = saved["physics"][label]["nominal_proxy_separation_mm"]
        require(body.check_limits(q) and abs(separation - expected) < 0.001, "unexpected fixed pose")
    tmp = REPO / "tmp"
    tmp.mkdir(exist_ok=True)
    dst = Path(tempfile.mkdtemp(prefix="upper-fixed-", dir=tmp))
    script = dst / "fixed_lab.py"
    subprocess.run(
        ["patch", "--batch", "-o", str(script), str(HERE / "field_lab.py")],
        input=(REVIEW / "fixed-upper.patch").read_bytes(),
        cwd=dst,
        stdout=subprocess.DEVNULL,
        check=True,
    )
    require(digest(script) == cfg["sources"]["fixed_lab.py"], "unexpected simulation code")
    folders = paths()
    runs = {r: load_field(r, folders[r]) for r in ("cross17", "cross20")}
    prepare_inputs(dst, runs)
    for filename, expected in cfg["inputs"].items():
        require(digest(dst / "inputs" / filename) == expected, f"changed input: {filename}")
    spec = dst / "contract.json"
    spec.write_text(json.dumps(cfg, indent=2) + "\n")
    settings = cfg["controllers"]
    order = ("kp3", "t181", "base", "t305")
    for iteration in range(4):
        lanes = []
        for route, record in runs.items():
            for case in cfg["cases"]:
                for slot in (0, 1):
                    pair = len(lanes) // 2
                    key = order[(pair + iteration + 2 * slot) % len(order)]
                    label = ("carry", "low")[(pair + slot) % 2]
                    controller_spec(record.spec, settings[key], case["mirrored"])
                    lane = dict(case, name=route, setting=key, tune=settings[key], arm="current")
                    lane.update(case=f"{route}-{case['case']}-{label}", fixed_upper_deg_mm=poses[label])
                    lanes.append(lane)
        job = {
            "rig": cfg["rig"],
            "closed": True,
            "lanes": lanes,
            "duration_s": cfg["duration_s"],
            "contract": digest(spec),
        }
        name = f"panel-{iteration}"
        dest = dst / (name + ".json")
        dest.write_text(json.dumps(job, indent=2) + "\n")
        require(digest(dest) == saved["hashes"][name]["input_sha256"], f"job mismatch: {name}")
    print(dst.relative_to(REPO))


def score(folder):
    """Re-grade independent physical lanes. Different runs may have different output hashes."""
    saved = json.loads((REVIEW / "summary.json").read_text())
    cfg = saved["contract"]
    jobs = []
    archived = True
    for i in range(4):
        label = f"panel-{i}"
        spec = folder / f"{label}.json"
        hashes = saved["hashes"][label]
        require(digest(spec) == hashes["input_sha256"], f"unexpected job {label}")
        job = json.loads(spec.read_text())
        raw = folder / f"{label}.npz"
        archived &= digest(raw) == hashes["trace_sha256"]
        with np.load(raw, allow_pickle=False) as data:
            meta = json.loads(str(data["meta"]))
            trace = data["trace"]
        require(len(job["lanes"]) == len(trace) == 48, "incomplete batch")
        require(sorted(meta["order"]) == list(range(48)), "bad physical slot mapping")
        for key in ("fixed_upper_max_mm_deg", "fixed_upper_final_mm_deg"):
            pos, angle = meta[key]
            require(0 <= pos < 0.1 and 0 <= angle < 0.02, "arm moved relative to chassis")
        rows = []
        for j, lane in enumerate(job["lanes"]):
            filename = lane["name"] + ".json"
            path = folder / "inputs" / filename
            require(digest(path) == cfg["inputs"][filename], "route mismatch")
            plan = controller_spec(json.loads(path.read_text()), lane["tune"], lane["mirrored"])
            stop = meta["closed"][j]
            require(stop["arm"] == lane["setting"], "mismatched controller")
            scale = lane.get("chassis_load", {}).get("mass_scale", 1.0)
            expected_mass = 18.51665 + (scale - 1) * 9.984311
            require(abs(meta["lane_mass_kg"][j] - expected_mass) < 0.0001, "chassis load mismatch")
            row = metrics(lane, trace[j], stop, meta["failed"][j], plan["trajectory"])
            require(row["valid"] and row["reason"] != "incomplete", "invalid simulation output")
            rows.append(row)
        jobs.append((job["lanes"], rows))
    results = match_panel(jobs, cfg["controllers"])
    print("archived outputs" if archived else "new simulation outputs")
    fields = ["runs", "hard_stops", "timeouts", "settled", "both_fast", "returned", "success"]
    print("route pose setting", *fields)
    for route in ("cross17", "cross20"):
        for pose in (*cfg["poses_theta_deg_z_r_gripper_mm"], "both"):
            for name, group in results.items():
                subset = [
                    r
                    for r in group
                    if r["case"].startswith(route + "-")
                    and (pose == "both" or r["case"].split("/")[0].endswith("-" + pose))
                ]
                scores = summarize(subset)
                if archived:
                    previous = saved["groups"][route][pose][name]["score"]
                    require(all(scores[f] == previous[f] for f in fields), "archived score mismatch")
                print(route, pose, name, *(scores[f] for f in fields))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", type=Path, help="grade a folder of four completed fixed-arm jobs")
    args = parser.parse_args()
    if args.score is None:
        prepare()
    else:
        score(args.score)
