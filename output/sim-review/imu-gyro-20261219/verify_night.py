"""Read-only audit of the 1 kHz study. Recompute scores and the complete lane rotations."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "simulation/isaac_sim"))
from control_cases import controller_spec, layout, validation_cases
from control_metrics import metrics
from control_screen import (
    aggregate,
    match_panel,
    recommendation,
    shortlist,
    split_results,
    summarize,
)
from field_lab import COLUMNS

FOLDER = ROOT / "tmp/straight-f405-lab-20261219-night"


def read(p):
    return json.loads(p.read_text())


def digest(p):
    with p.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inspect_batch(folder, label, contract, expected, plan):
    p = folder / "batches" / label
    job = read(p.with_suffix(".json"))
    report = read(p.with_suffix(".result.json"))
    trace = p.with_suffix(".npz")
    assert job["closed"] and job["rig"] == "stowed_rollers" and job["contract"] == contract
    assert job["gyro_hz"] == report["gyro_hz"] == 1000
    assert job["lanes"] == expected
    assert digest(trace) == report["trace_sha256"]
    with np.load(trace, allow_pickle=False) as npz:
        meta = json.loads(str(npz["meta"]))
        a = npz["trace"]
        g = npz["gyro_z_rad_s"].astype(np.float64)
        assert a.shape == (len(expected), len(g[:, ::10].T), len(COLUMNS))
        assert meta["gyro_hz"] == 1000 and np.isfinite(a).all() and np.isfinite(g).all()
        assert sorted(meta["order"]) == list(range(len(expected)))
        np.testing.assert_allclose(
            a[:, :, 0], np.broadcast_to(np.arange(a.shape[1]) * 0.01, a[:, :, 0].shape)
        )
        np.testing.assert_allclose(np.degrees(g[:, ::10]), a[:, :, 22], atol=1e-5)
        windows = (g.shape[1] - 1) // 20
        means = g[:, 1 : 20 * windows + 1].reshape(len(g), -1, 20).mean(axis=2)
        np.testing.assert_allclose(means, npz["gyro_z_mean_rad_s"], atol=1e-6)
        np.testing.assert_array_equal(npz["gyro_mean_capture_us"], 10500 + 20000 * np.arange(windows))
        integrated = np.degrees(np.cumsum(g[:, :-1], axis=1)[:, 9::10] * 0.001)
        # A latched fault legitimately stops the estimator. Do not use that lane as an integration check.
        valid = np.logical_not(meta["failed"])
        error = float(abs(integrated[valid] - a[valid, 1:, 6]).max(initial=0))
        if error > 2e-5:
            raise ValueError(f"{label} gyro reintegration error {error} degrees")
    rows = []
    for i, lane in enumerate(expected):
        spec = controller_spec(plan, lane["tune"], lane["mirrored"])["trajectory"]
        row = metrics(lane, a[i], meta["closed"][i], meta["failed"][i], spec)
        if row != report["rows"][i]:
            raise ValueError(f"{label} score mismatch in slot {i}")
        rows.append(row)
    checks = {
        "error_deg": error,
        "samples": int(g.size),
        "windows": int(means.size),
        "invalid": int(sum(meta["failed"])),
        "rows": len(rows),
    }
    return rows, checks


def audit(folder, partial):
    manifest = read(folder / "run-manifest.json")
    data = read(folder / "control-contract.json")
    state = read(folder / "summary.json")
    assert partial or state["status"] == "completed"
    pin = digest(folder / "control-contract.json")
    assert pin == state["contract"] and data["columns"] == COLUMNS and data["pose_hz"] == 100
    assert data["gyro_hz"] == manifest["gyro_hz"] == state["gyro_hz"] == 1000
    assert data["dt_s"] == 0.001 and manifest["fw_ver"] == "cbc11e52"
    assert manifest["fixed_upper_deg_mm"] == data["fixed_upper_deg_mm"] == state["fixed_upper_deg_mm"]
    assert manifest["seed"] == data["seed"]
    plan = read(folder / "batches/inputs/cross20.json")
    assert len(state["batches"]) == len(set(state["batches"]))
    records = []
    choices = state.get("controllers", {})
    if choices:
        assert digest(folder / "shortlist.json") == state["shortlist_sha256"]
        assert read(folder / "shortlist.json") == choices
    validation = {k: [] for k in choices}
    panels = {}
    counts = []
    ntrain = 0
    stats = {}
    for label in state["batches"]:
        tokens = label.split("-")
        group = int(tokens[1])
        if label.startswith("search-"):
            selected = {"base": data["reference"], "repeat": data["reference"]}
            proposed = read(folder / "search" / f"ask-{group:03d}.json")
            selected.update({"t" + str(v["number"]): v["gains"] for v in proposed})
            scenarios = data["training"]
            rotation = group
        else:
            assert label.startswith("panel-") and choices
            selected = choices
            scenarios = validation_cases(manifest["seed"], group)
            rotation = int(tokens[2])
        lanes = layout(scenarios, selected, rotation)
        for lane in lanes:
            lane["fixed_upper_deg_mm"] = data["fixed_upper_deg_mm"]
        rows, checks = inspect_batch(folder, label, pin, lanes, plan)
        counts.append(checks)
        if label.startswith("search-"):
            ntrain += len(rows)
            grouped = split_results(lanes, rows)
            scorefile = folder / "search" / f"scores-{group:03d}.json"
            if partial and not scorefile.is_file():
                continue
            saved = read(scorefile)
            assert summarize(grouped["base"]) == saved["reference"]
            assert summarize(grouped["repeat"]) == saved["repeat"]
            for a, b in zip(proposed, saved["trials"], strict=True):
                result = a | {"score": summarize(grouped["t" + str(a["number"])])}
                assert result == b
                records.append(result)
        else:
            panels.setdefault(group, []).append((lanes, rows))
    if not partial:
        assert state["completed_trials"] == len(records)
        assert shortlist(records) == choices
    for i in range(state["panels"]):
        paired = match_panel(panels[i], choices)
        assert read(folder / f"panel-{i:02d}.json") == aggregate(paired)
        for name, values in paired.items():
            validation[name].extend(values)
    if state["panels"]:
        stats = aggregate(validation)
        assert stats == state["validation"]
        if not partial:
            assert recommendation(stats) == state["review_candidates"]
    assert sum(a["rows"] for a in counts) == state["completed_runs"]
    return {
        "input_contract": pin,
        "status": state["status"],
        "started_at": state["started_at"],
        "finished_at": state.get("finished_at"),
        "gyro_hz": 1000,
        "pose_hz": 100,
        "batches": len(counts),
        "completed_runs": state["completed_runs"],
        "completed_trials": len(records),
        "search_runs": ntrain,
        "complete_panels": state["panels"],
        "unpaired_runs_excluded": state["completed_runs"] - ntrain - sum(map(len, validation.values())),
        "faulted_lanes": sum(a["invalid"] for a in counts),
        "gyro_samples": sum(a["samples"] for a in counts),
        "complete_windows": sum(a["windows"] for a in counts),
        "reintegrated_max_error_deg": max(a["error_deg"] for a in counts),
        "decision": state["decision"],
        "controllers": choices,
        "validation": stats,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--partial", action="store_true", help="inspect a snapshot without writing a final report"
    )
    args = ap.parse_args()
    result = audit(FOLDER, args.partial)
    print(json.dumps({k: v for k, v in result.items() if k not in ("controllers", "validation")}, indent=2))
    if not args.partial:
        (HERE / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
