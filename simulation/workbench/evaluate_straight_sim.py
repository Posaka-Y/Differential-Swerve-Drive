"""Convert one right_wall_straight case for the mini PC trajectory evaluator."""
import argparse
import json
from pathlib import Path
import sys
import tempfile


def convert(case, evaluator_dir):
    sys.path.insert(0, str(evaluator_dir.resolve()))
    from trajectory_evaluate import evaluate, jsonl

    events = json.loads((case / "events.json").read_text())
    summary = json.loads((case.parent / "summary.json").read_text())
    case_info = next((r for r in summary["cases"] if r["case"] == case.name), None)
    if case_info is None:
        raise ValueError("Case not found in summary.json")
    # The evaluator uses straight_end to close the final stationary window.
    if case_info["terminal_s"] is not None:
        events.append(dict(t=case_info["terminal_s"], event="straight_end",
                           reason=case_info["reason"] or "automatic plan completed"))
    with tempfile.TemporaryDirectory() as tmp:
        drive = Path(tmp) / "drive.jsonl"
        with drive.open("w") as out:
            for event in events:
                print(json.dumps(event), file=out)
            for sample in jsonl(case / "timeline.jsonl"):
                value = dict(x_mm=sample["odom_x_mm"], y_mm=sample["odom_y_mm"],
                             yaw_deg=round(sample["yaw_deg"], 2), validity=7)
                print(json.dumps(dict(t=sample["t"], odom_rec=dict(id="0x304", boot=1,
                      frame_epoch=1, config_revision=1, value=value))), file=out)
        lidar = Path(tmp) / "lidar.jsonl"
        with lidar.open("w") as out:
            for scan in jsonl(case / "lidar.jsonl"):
                wall = dict(d_m=scan["wall0_d_m"], normal_deg=scan["right_wall_normal_deg"])
                print(json.dumps(dict(t=scan["t"], walls={"wall0": wall})), file=out)
        # The runner already rotates fitted normals into the body frame.
        mount = summary.get("sensor_mount_body_m", summary.get("map", {}).get("laser_pose", [0, 0, 0]))
        report = evaluate(drive, lidar, mount=mount[:2])
    report["simsync"] = dict(source="PhysX", case=case.name, runner=summary["source"])
    if "inverted" in summary:
        report["simsync"]["inverted"] = summary["inverted"]
        report["simsync"]["sensor_mount_body_m"] = summary["sensor_mount_body_m"]
        report["simsync"]["scan_height_m"] = summary["scan_height_m"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("--evaluator-dir", type=Path,
                        default=Path(__file__).resolve().parents[2] / "tools/linux")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = convert(args.case, args.evaluator_dir)
    with args.output.open("x") as stream:
        json.dump(result, stream, allow_nan=False)
