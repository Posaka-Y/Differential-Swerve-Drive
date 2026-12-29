"""Check the F405 sampling change on matching closed-loop Isaac Lab lane slots only."""

import hashlib
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
NEW = HERE.parents[2] / "tmp/straight-f405-lab-20261219-night"
OLD = NEW.with_name(NEW.name + "-50hz")


def read(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(folder, group, hz):
    root = folder / "batches" / f"search-{group:03d}"
    job = read(root.with_suffix(".json"))
    score = read(root.with_suffix(".result.json"))
    assert job["contract"] == sha(folder / "control-contract.json")
    assert job.get("gyro_hz", 50) == score.get("gyro_hz", 50) == hz
    assert sha(root.with_suffix(".npz")) == score["trace_sha256"]
    assert len(job["lanes"]) == len(score["rows"]) == 48
    with np.load(root.with_suffix(".npz"), allow_pickle=False) as data:
        traces = data["trace"]
        meta = json.loads(str(data["meta"]))
        assert meta.get("gyro_hz", 50) == hz and not any(meta["failed"])
        assert len(traces) == len(job["lanes"])
        assert all(r["valid"] and r["motion_s"] > 2.0 for r in score["rows"])
        np.testing.assert_allclose(traces[0, :201, 0], np.arange(201) * 0.01, atol=1e-10)
        checks = {}
        if hz == 1000:
            gyro = data["gyro_z_rad_s"].astype(float)
            np.testing.assert_allclose(np.degrees(gyro[:, ::10]), traces[:, :, 22], atol=1e-5)
            means = data["gyro_z_mean_rad_s"]
            n = (gyro.shape[1] - 1) // 20
            np.testing.assert_equal(data["gyro_mean_capture_us"], np.arange(n) * 20000 + 10500)
            np.testing.assert_allclose(
                means, gyro[:, 1 : 20 * n + 1].reshape(len(gyro), n, 20).mean(axis=2), atol=1e-6
            )
            # Zero-order hold. A sample at time t cannot change the yaw integrated up to t.
            yaw = np.degrees(np.cumsum(gyro[:, :-1], axis=1)[:, 9::10] * 0.001)
            checks["reintegrated_max_error_deg"] = float(np.max(abs(yaw - traces[:, 1:, 6])))
            assert checks["reintegrated_max_error_deg"] < 2e-5
            checks["gyro_samples_per_lane"] = gyro.shape[1]
            checks["windows_per_lane"] = n
            # Isolate the sample-and-hold effect on exactly the same physical motion.
            # First 2 s of every new lane, no feedback from this alternate pose.
            rates = gyro[:, :2000]
            held = np.repeat(rates[:, ::20], 20, axis=1)
            for key, inputs in (("counterfactual_50", held), ("observed_1000", rates)):
                delta = np.degrees(np.cumsum(inputs, axis=1)[:, 9::10] * 0.001) - traces[:, 1:201, 3]
                checks[key] = np.sqrt(np.sum(delta**2, axis=1) / 201)
        else:
            np.testing.assert_allclose(traces[:, ::2, 22][:, : traces.shape[1] // 2], traces[:, 1::2, 22])
    return job, score["rows"], traces, checks


def paired_stats(pairs):
    result = {"pairs": len(pairs)}
    for side in ("50", "1000"):
        rows = [pair[side] for pair in pairs]
        rms = np.array([r["start_yaw_rms_deg"] for r in rows])
        result[side] = {
            "settled": sum(r["settled"] for r in rows),
            "finished": sum(r["finished"] for r in rows),
            "success": sum(r["success"] for r in rows),
            "median_start_yaw_rms_deg": float(np.median(rms)),
            "worst_start_yaw_rms_deg": float(max(rms)),
        }
    common = [p for p in pairs if p["50"]["finished"] and p["1000"]["finished"]]
    result.update(
        yaw_rms_lower=sum(p["1000"]["start_yaw_rms_deg"] < p["50"]["start_yaw_rms_deg"] for p in pairs),
        success_lost=sum(p["50"]["success"] and not p["1000"]["success"] for p in pairs),
        success_gained=sum(p["1000"]["success"] and not p["50"]["success"] for p in pairs),
        both_finished=len(common),
    )
    if common:
        for side in ("50", "1000"):
            result[side]["median_common_end_mm"] = float(np.median([p[side]["truth_end_mm"] for p in common]))
    return result


def compare():
    old, new = [read(p / "control-contract.json") for p in (OLD, NEW)]
    assert read(OLD / "interruption.json")["completed_runs"] == 288
    assert new["gyro_hz"] == 1000 and old.get("gyro_hz", 50) == 50
    differences = {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)}
    assert differences == {"sources", "started_at", "gyro_hz", "gyro_source", "pose_hz"}
    pairs, groups = [], []
    replay = {"counterfactual_50": [], "observed_1000": []}
    for group in range(6):
        before, after = fetch(OLD, group, 50), fetch(NEW, group, 1000)
        for key in ("rig", "duration_s", "closed"):
            assert before[0][key] == after[0][key]
        matches = 0
        for i, (a, b) in enumerate(zip(before[0]["lanes"], after[0]["lanes"], strict=True)):
            # The TPE paths diverge. Never pair by trial number alone.
            if a != b:
                continue
            pair = {"batch": group, "lane": i, "case": a["case"], "setting": a["setting"]}
            for source, side in ((before, "50"), (after, "1000")):
                row, trace = source[1][i], source[2][i]
                assert a["case"] == row["case"] and a["setting"] == row["setting"]
                yaw = trace[:201, 6] - trace[:201, 3]
                data = {k: row.get(k) for k in ("settled", "success", "finished", "truth_end_mm", "reason")}
                pair[side] = dict(data, start_yaw_rms_deg=float(np.sqrt(np.mean(yaw**2))))
            pairs.append(pair)
            matches += 1
        for key, sample_list in replay.items():
            sample_list.extend(after[3].pop(key).tolist())
        groups.append(dict(group=group, matches=matches, **after[3]))
    same = {key: float(np.median(values)) for key, values in replay.items()}
    same["lower_at_1000"] = int(np.sum(np.array(replay["observed_1000"]) < replay["counterfactual_50"]))
    same["pairs"] = len(replay["counterfactual_50"])
    return {
        "old": sha(OLD / "control-contract.json"),
        "new": sha(NEW / "control-contract.json"),
        "groups": groups,
        "all_matches": paired_stats(pairs),
        "same_trace_median_start_yaw_rms_deg": same,
        "first_three_batches": paired_stats([p for p in pairs if p["batch"] < 3]),
        "matched_controllers": paired_stats([p for p in pairs if p["setting"].startswith("t")]),
        "note": "Same case, lane, gains, direction and timing. Repeated baselines. Search only.",
    }


if __name__ == "__main__":
    result = compare()
    text = json.dumps(result, indent=2)
    (HERE / "matching.json").write_text(text + "\n")
    print(text)
