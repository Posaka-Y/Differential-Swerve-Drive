"""One-command CLI for Day-1 real-robot calibration & sim-candidate generation.

Usage:
  python3 -m tools.reopen_calib run --input-dir <dir> --output-dir <out>
  python3 -m tools.reopen_calib rehearsal --output-dir <out>

Never modifies config/robot_constants.json or config/camera_calibration.json.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import SCHEMA_VERSION
from .gyro_scale import identify_gyro_scale
from .hand_eye_check import identify_hand_eye
from .io_loaders import discover_module_inputs
from .rehearsal import evaluate_rehearsal_accuracy, generate_rehearsal_dataset
from .report import render_comparison_html
from .rolling_resistance import identify_rolling_resistance
from .suction_envelope import identify_suction_envelope


def run_pipeline(
    module_inputs: Dict[str, Optional[Path]],
    output_dir: Path,
    *,
    title: str = "Day-1 Reopen Calibration & Validation Report",
    rehearsal_gt: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute all provided calibration modules and emit candidate JSON, summary & HTML."""
    output_dir.mkdir(parents=True, exist_ok=True)
    runners = {
        "rolling": identify_rolling_resistance,
        "suction": identify_suction_envelope,
        "gyro": identify_gyro_scale,
        "hand_eye": identify_hand_eye,
    }

    results: Dict[str, Dict[str, Any]] = {}
    for mod in ("rolling", "suction", "gyro", "hand_eye"):
        p = module_inputs.get(mod)
        if p is None:
            continue
        results[mod] = runners[mod](Path(p))

    if not results:
        raise ValueError("No calibration input files were provided or discovered")

    all_pass = all(r["gate_pass"] for r in results.values())
    generated_at = datetime.now(timezone.utc).isoformat()

    candidate_patch_merged: Dict[str, Any] = {}
    for r in results.values():
        candidate_patch_merged.update(r["candidate_patch"])

    candidate_doc = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at,
        "auto_apply": False,
        "notice": "CANDIDATE ONLY — review validation_summary.json and comparison_report.html before updating config/*.json.",
        "all_gates_pass": all_pass,
        "candidate_sim_params": candidate_patch_merged,
    }

    summary_modules = {
        mod: {
            "gate_pass": r["gate_pass"],
            "gates": r["gates"],
            "data_quality": r["data_quality"],
            "parameters": r["parameters"],
            "validation": {
                k: v for k, v in r["validation"].items() if k not in {"turns", "poses", "holdout_predictions"}
            },
        }
        for mod, r in results.items()
    }

    summary_doc: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at,
        "all_gates_pass": all_pass,
        "executed_modules": list(results.keys()),
        "modules": summary_modules,
    }

    rehearsal_acc: Optional[Dict[str, Any]] = None
    if rehearsal_gt is not None:
        rehearsal_acc = evaluate_rehearsal_accuracy(results, rehearsal_gt)
        summary_doc["rehearsal_accuracy"] = rehearsal_acc
        (output_dir / "rehearsal_accuracy.json").write_text(
            json.dumps(rehearsal_acc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    cand_path = output_dir / "candidate_sim_params.json"
    sum_path = output_dir / "validation_summary.json"
    html_path = output_dir / "comparison_report.html"

    cand_path.write_text(json.dumps(candidate_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    sum_path.write_text(json.dumps(summary_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    render_comparison_html(
        html_path,
        results,
        candidate_doc,
        title=title,
        rehearsal_accuracy=rehearsal_acc,
    )

    return {
        "all_gates_pass": all_pass,
        "candidate_path": str(cand_path),
        "summary_path": str(sum_path),
        "html_path": str(html_path),
        "summary": summary_doc,
        "candidate": candidate_doc,
        "rehearsal_accuracy": rehearsal_acc,
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="python3 -m tools.reopen_calib",
        description="One-shot Day-1 calibration pipeline (rolling, suction, gyro, hand-eye).",
    )
    sub = ap.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Run calibration on recorded CSV/JSONL/MCAP inputs")
    p_run.add_argument("--input-dir", type=Path, default=None, help="Directory with manifest.json or standard filenames")
    p_run.add_argument("--rolling", type=Path, default=None, help="Override path for rolling resistance data")
    p_run.add_argument("--suction", type=Path, default=None, help="Override path for suction envelope data")
    p_run.add_argument("--gyro", type=Path, default=None, help="Override path for gyro 180-deg round-trip data")
    p_run.add_argument("--hand-eye", dest="hand_eye", type=Path, default=None, help="Override path for hand-eye pose data")
    p_run.add_argument("--output-dir", type=Path, required=True, help="Output directory for candidate JSON & HTML")
    p_run.add_argument("--title", type=str, default="Day-1 Reopen Calibration & Validation Report")
    p_run.add_argument("--strict", action="store_true", help="Exit with code 2 if any module fails its gate")

    p_reh = sub.add_parser("rehearsal", help="Generate synthetic noisy/outlier data and run full end-to-end rehearsal")
    p_reh.add_argument("--output-dir", type=Path, required=True, help="Output directory for rehearsal report & JSON")
    p_reh.add_argument("--data-dir", type=Path, default=None, help="Optional directory to store synthetic inputs (default: <output-dir>/synthetic_inputs)")
    p_reh.add_argument("--seed", type=int, default=20261228, help="Deterministic RNG seed")
    p_reh.add_argument("--strict", action="store_true", help="Exit with code 2 if any gate or truth recovery fails")
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "rehearsal":
        data_dir = args.data_dir or (args.output_dir / "synthetic_inputs")
        gt = generate_rehearsal_dataset(data_dir, seed=args.seed)
        inputs = discover_module_inputs(data_dir)
        out = run_pipeline(
            inputs,
            args.output_dir,
            title="Day-1 Reopen Calibration — Full Synthetic Rehearsal",
            rehearsal_gt=gt,
        )
        print(
            json.dumps(
                {
                    "all_gates_pass": out["all_gates_pass"],
                    "all_recovery_pass": out["rehearsal_accuracy"]["all_recovery_pass"],
                    "candidate_path": out["candidate_path"],
                    "summary_path": out["summary_path"],
                    "html_path": out["html_path"],
                },
                indent=2,
            )
        )
        if args.strict and (not out["all_gates_pass"] or not out["rehearsal_accuracy"]["all_recovery_pass"]):
            return 2
        return 0

    # command == "run"
    inputs: Dict[str, Optional[Path]] = {"rolling": None, "suction": None, "gyro": None, "hand_eye": None}
    if args.input_dir is not None:
        inputs.update(discover_module_inputs(args.input_dir))
    for mod in ("rolling", "suction", "gyro", "hand_eye"):
        override = getattr(args, mod, None)
        if override is not None:
            inputs[mod] = override

    out = run_pipeline(inputs, args.output_dir, title=args.title)
    print(
        json.dumps(
            {
                "all_gates_pass": out["all_gates_pass"],
                "executed_modules": out["summary"]["executed_modules"],
                "candidate_path": out["candidate_path"],
                "summary_path": out["summary_path"],
                "html_path": out["html_path"],
            },
            indent=2,
        )
    )
    if args.strict and not out["all_gates_pass"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
