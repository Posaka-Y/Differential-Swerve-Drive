"""Compare locked, retracted arm directions in the offline T181 bench."""

import argparse
import json
from pathlib import Path
from statistics import median

import numpy as np
from control_cases import controller_spec
from control_metrics import metrics, paired, summarize
from rebuild import REVIEW, digest, require

POSES = {"plus90": [-110, -156, 305, 0], "low": [-200, -156, 305, 0], "minus90": [-290, -156, 305, 0]}


BATCH_SHA256 = (
    "0a2cc710f9b0cb3e344ac9ba1da88905898a84e247d29cd27cdc32d061104566",
    "b7b0f91ad66ae3b4566649175ce1cba9c7eefc0e49372c808a2ba39527a5a2da",
)


def read(path):
    return json.loads(path.read_text())


def prepare(base):
    """Use a separate directory and the verified simulator and inputs from rebuild.py."""
    saved = read(REVIEW / "summary.json")
    cfg = saved["contract"]
    require(digest(base / "panel-0.json") == saved["hashes"]["panel-0"]["input_sha256"], "changed reference")
    require(cfg == read(base / "contract.json"), "wrong original contract")
    require(digest(base / "fixed_lab.py") == cfg["sources"]["fixed_lab.py"], "changed simulator")
    require(POSES["low"] == cfg["poses_theta_deg_z_r_gripper_mm"]["low"], "changed stowed pose")
    for name, h in cfg["inputs"].items():
        require(digest(base / "inputs" / name) == h, "changed reference data")
    dst = base / "low-yaw"
    dst.mkdir()
    (dst / "inputs").symlink_to((base / "inputs").resolve(), target_is_directory=True)
    control = cfg["controllers"]["t181"]
    settings = cfg | {
        "poses_theta_deg_z_r_gripper_mm": POSES,
        "controllers": {"t181": control},
        "parent_contract": digest(base / "contract.json"),
        "description": "Compare the same stowed arm in three directions. Pair each perturbation with -200 at its exact slot. No commanded arm motion.",
    }
    (dst / "contract.json").write_text(json.dumps(settings, indent=2) + "\n")
    original = read(base / "panel-0.json")
    for index in range(2):
        lanes = []
        for i, lane in enumerate(original["lanes"]):
            # One lane per direction. Swap reference and perturbation between batches.
            shift = "plus90" if i % 2 == 0 else "minus90"
            tag = "low" if (i // 2 + i % 2 + index) % 2 else shift
            lanes.append(
                lane
                | {
                    "setting": "t181",
                    "tune": control,
                    "fixed_upper_deg_mm": POSES[tag],
                    "case": lane["case"].rsplit("-", 1)[0] + "-" + tag,
                }
            )
        job = original | {"lanes": lanes, "contract": digest(dst / "contract.json")}
        dest = dst / f"panel-{index}.json"
        dest.write_text(json.dumps(job, indent=2) + "\n")
        require(digest(dest) == BATCH_SHA256[index], "changed batch")
    print(dst)


def grade(folder, index):
    path = folder / f"panel-{index}.json"
    require(digest(path) == BATCH_SHA256[index], "changed batch")
    job = read(path)
    contract = read(folder / "contract.json")
    require(
        job["contract"] == digest(folder / "contract.json")
        and job["rig"] == "stowed_rollers"
        and job["closed"],
        "unexpected job",
    )
    expected = read(REVIEW / "summary.json")["contract"]
    require(contract["controllers"] == {"t181": expected["controllers"]["t181"]}, "unexpected controller")
    for name, h in expected["inputs"].items():
        require(digest(folder / "inputs" / name) == h, "changed input")
    raw = path.with_suffix(".npz")
    with np.load(raw, allow_pickle=False) as f:
        meta = json.loads(str(f["meta"]))
        traces = f["trace"]
    require(
        len(job["lanes"]) == len(traces) == 48 and sorted(meta["order"]) == list(range(48)), "invalid batch"
    )
    require(not any(meta["failed"]) and np.isfinite(traces).all(), "invalid lane")
    for field in ("fixed_upper_max_mm_deg", "fixed_upper_final_mm_deg"):
        dist, angle = meta[field]
        require(0 <= dist < 0.1 and 0 <= angle < 0.02, "arm transform mismatch")
    rows = []
    for i, lane in enumerate(job["lanes"]):
        base, tag = lane["case"].rsplit("-", 1)
        require(
            POSES[tag] == lane["fixed_upper_deg_mm"] and lane["tune"] == expected["controllers"]["t181"],
            "changed pose or gains",
        )
        stop = meta["closed"][i]
        scale = lane.get("chassis_load", {}).get("mass_scale", 1)
        mass = 18.51665 + 9.984311 * (scale - 1)
        require(
            abs(meta["lane_mass_kg"][i] - mass) < 0.0001 and stop["arm"] == lane["setting"] == "t181",
            "load or arm mismatch",
        )
        spec = controller_spec(
            read(folder / "inputs" / (lane["name"] + ".json")), lane["tune"], lane["mirrored"]
        )
        row = metrics(lane, traces[i], stop, meta["failed"][i], spec["trajectory"])
        require(row["valid"] and row["reason"] != "incomplete", "incomplete lane")
        rows.append(row | {"slot": i, "pose": tag, "case": base, "route": lane["name"]})
    return (
        job["lanes"],
        rows,
        {
            "input_sha256": digest(path),
            "trace_sha256": digest(raw),
            "initial_pose_mm_deg": meta["fixed_upper_max_mm_deg"],
            "final_pose_mm_deg": meta["fixed_upper_final_mm_deg"],
        },
    )


def sensitivity(pairs):
    """Compare end-distance magnitudes at matched slots. Never extrapolate after a stop."""
    diffs = [abs(a["truth_end_mm"] - b["truth_end_mm"]) for a, b in pairs if a["finished"] and b["finished"]]
    return {
        "pairs": len(pairs),
        "both_finished": len(diffs),
        "pass_changes": sum(a["success"] != b["success"] for a, b in pairs),
        "median_abs_distance_change_mm": median(diffs) if diffs else None,
    }


def compare(folder):
    runs = [grade(folder, i) for i in (0, 1)]
    info = {"poses_theta_deg_z_r_gripper_mm": POSES, "controller": "t181", "batches": [x[2] for x in runs]}
    directions = {"plus90": [], "minus90": []}
    for slot in range(48):
        lanes = [
            {k: v for k, v in item[0][slot].items() if k not in ("case", "fixed_upper_deg_mm")}
            for item in runs
        ]
        require(lanes[0] == lanes[1], "changed environment")
        a, b = sorted([item[1][slot] for item in runs], key=lambda r: r["pose"] != "low")
        require(a["pose"] == "low" and a["case"] == b["case"], "unmatched trial")
        directions[b["pose"]].append((a, b))
    # Batch zero assigns -200 to exactly the original low-pose slots. Other lanes differ.
    original = read(REVIEW / "scores.json")["t181"]
    repeats = {key: [] for key in ("cross17", "cross20")}
    for old in original:
        if old["pose"] != "low":
            continue
        new = runs[0][1][old["slot"]]
        require(
            new["pose"] == "low" and old["case"] == f"{new['case']}-low/{new['slot']}",
            "unexpected reference lane",
        )
        repeats[new["route"]].append((old, new))
    require(all(len(rows) == 12 for rows in repeats.values()), "missing reference lanes")
    info["original_vs_batch_zero"] = {k: sensitivity(rows) for k, rows in repeats.items()}
    info["groups"] = {}
    for route in ("cross17", "cross20"):
        group = info["groups"][route] = {}
        for tag, entries in directions.items():
            subset = [pair for pair in entries if pair[0]["route"] == route]
            require(len(subset) == 12 and len({x["case"] for x, y in subset}) == 12, "missing scenarios")
            refs, candidates = map(list, zip(*subset, strict=True))
            fields = [
                "case",
                "slot",
                "reason",
                "rest_fault",
                "finished",
                "settled",
                "both_fast",
                "returned",
                "success",
                "truth_end_mm",
                "truth_end_deg",
                "f405_end_mm",
                "truth_cross_rms_mm",
            ]
            group[tag] = {
                "reference": summarize(refs),
                "changed": summarize(candidates),
                "paired": paired(refs, candidates),
                "sensitivity": sensitivity(subset),
                "cases": [[{key: r.get(key) for key in fields} for r in item] for item in subset],
            }
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path, help="original input folder created by rebuild.py")
    mode.add_argument("--score", type=Path, help="folder of two completed low-arm batches")
    args = ap.parse_args()
    if args.prepare:
        prepare(args.prepare)
    else:
        print(json.dumps(compare(args.score), indent=2, allow_nan=False))
