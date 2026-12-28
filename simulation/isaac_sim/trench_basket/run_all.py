"""CLI runner: executes the 3-wheel PhysX benchmark sweep on GPU, renders video, and writes review artifacts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ISAAC_DIR = Path(__file__).resolve().parents[1]
if str(ISAAC_DIR) not in sys.path:
    sys.path.insert(0, str(ISAAC_DIR))

from .config import build_benchmark_scenarios
from .report import aggregate_results, write_csv, write_review_html, write_readme
from .sim_physx import run_single_trial_in_stage
from .video import render_trace_to_mp4


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--control-lib", type=Path, required=True, help="Path to libdsd_sim_control.so")
    ap.add_argument("--arm-lib", type=Path, required=True, help="Path to libupper_arm_path.so")
    ap.add_argument("--out", type=Path, required=True, help="Output directory (e.g. output/sim-review/trench-basket-20261228)")
    ap.add_argument("--only", type=str, default=None, help="Run only scenario name matching substring")
    ap.add_argument("--no-video", action="store_true", help="Skip MP4 video rendering")
    args = ap.parse_args()

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    scenarios = build_benchmark_scenarios()
    if args.only:
        scenarios = [s for s in scenarios if args.only in s.name]
        if not scenarios:
            ap.error(f"No scenario matched --only={args.only}")

    from drive import start_app

    app = start_app(cpu_threads=4)
    exit_code = 1
    try:
        trials: list[dict] = []
        video_trace_path: Path | None = None
        for idx, cfg in enumerate(scenarios, 1):
            trace_path = (out_dir / f"{cfg.name}_trace.json") if (cfg.record_video and not args.no_video) else None
            print(f"[{idx}/{len(scenarios)}] Running {cfg.name} ({cfg.description}) ...", flush=True)
            res = run_single_trial_in_stage(cfg, args.control_lib.resolve(), args.arm_lib.resolve(), trace_out=trace_path)
            trials.append(res)
            print(
                f"  -> outcome={res['outcome']} (expected={res['expected_outcome']}) "
                f"lidar_err={res['lidar_error_mm']}mm grasp_r={res['grasp_radial_mm']}mm "
                f"peak_xy={res['peak_xy_err_mm']}mm sim_t={res['elapsed_sim_s']}s wall={res['wall_s']}s "
                f"reason={res['abort_reason'] or res['failure_reason'] or 'ok'}",
                flush=True,
            )
            if trace_path is not None and trace_path.is_file():
                video_trace_path = trace_path

        video_meta = None
        video_filename = None
        if video_trace_path is not None and not args.no_video:
            video_filename = "trench_basket_displaced_3wheel.mp4"
            out_mp4 = out_dir / video_filename
            print(f"Rendering representative video to {out_mp4} ...", flush=True)
            video_meta = render_trace_to_mp4(video_trace_path, out_mp4)
            print(f"Video verified: {video_meta}", flush=True)
            # Remove bulky raw trace JSON after rendering to keep repo clean
            video_trace_path.unlink(missing_ok=True)

        results = aggregate_results(trials, video_meta=video_meta)
        (out_dir / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
        write_csv(trials, out_dir / "trials.csv")
        write_review_html(results, out_dir / "review.html", video_filename=video_filename)
        write_readme(results, out_dir, video_filename=video_filename)

        print(
            f"DONE: total={results['total_trials']} success={results['success_count']} "
            f"safe_abort={results['safe_abort_count']} failure={results['failure_count']}",
            flush=True,
        )
        exit_code = 0 if results["failure_count"] == 0 else 1
    except Exception:
        import traceback

        traceback.print_exc()
    finally:
        app.close(exit_code=exit_code)


if __name__ == "__main__":
    main()
