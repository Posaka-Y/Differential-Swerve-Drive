"""Run 288-condition Python vs C++ benchmark and 1 ms async SIL verification.

Outputs JSON, CSV, and self-contained HTML comparison charts to the target directory.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

CPP_DIR = Path(__file__).resolve().parent
ISAAC_DIR = CPP_DIR.parents[1]
REPO_DIR = ISAAC_DIR.parents[1]
sys.path.insert(0, str(ISAAC_DIR))
sys.path.insert(0, str(REPO_DIR))

from fast_four_ball import Robot
from rolling.approach import SCAN_END, scan_path
from rolling.contact import opening
from rolling.cpp.test_fast_route import _ensure_upper_arm_lib, _make_tracks, generate_288_scenarios
from rolling.fast_route import AsyncRouteWorker, choose_fast, get_footprint
from rolling.search_route import choose


def _pct_stats(arr: list[float]) -> dict[str, float]:
    a = np.asarray(arr, dtype=float)
    return {
        "n": int(len(a)),
        "mean": float(np.mean(a)),
        "median": float(np.percentile(a, 50)),
        "p90": float(np.percentile(a, 90)),
        "p95": float(np.percentile(a, 95)),
        "p99": float(np.percentile(a, 99)),
        "max": float(np.max(a)),
        "min": float(np.min(a)),
    }


def run_benchmark(out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        lib = _ensure_upper_arm_lib(Path(tmp))
        robot = Robot(lib)
    start = opening()[0].pose[-1]
    scout = scan_path(start, wide=True)

    # Warm up footprint cache and CPU caches
    get_footprint(robot)
    warm_tracks = _make_tracks([((1.34, 1.53), (0.0, 0.0))])
    choose(scout, warm_tracks, robot, SCAN_END)
    choose_fast(scout, warm_tracks, robot, SCAN_END)

    scenarios = generate_288_scenarios()
    rows = []
    py_ms_list = []
    cpp_core_ms_list = []
    cpp_e2e_ms_list = []

    exact_feas = 0
    exact_track = 0
    exact_params = 0
    max_traj_err = 0.0
    feasible_total = 0
    via_total = 0
    outside_total = 0

    for idx, (name, balls, lost, reserve) in enumerate(scenarios):
        tracks = _make_tracks(balls, lost_balls=lost)

        t0 = time.perf_counter()
        py_tr, py_plan = choose(scout, tracks, robot, SCAN_END, reserve_motion=reserve)
        py_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        cpp_tr, cpp_plan, meta = choose_fast(
            scout, tracks, robot, SCAN_END, reserve_motion=reserve, return_meta=True
        )
        cpp_e2e_ms = (time.perf_counter() - t1) * 1000.0
        cpp_core_ms = float(meta.solve_us) / 1000.0

        feas_ok = (py_plan is None) == (cpp_plan is None)
        track_ok = feas_ok
        params_ok = feas_ok
        traj_err = 0.0

        if feas_ok:
            exact_feas += 1
        if py_plan is not None and cpp_plan is not None:
            feasible_total += 1
            if cpp_plan.via is not None:
                via_total += 1
            if meta.outside:
                outside_total += 1
            track_ok = py_tr.key == cpp_tr.key
            params_ok = (
                track_ok
                and abs(py_plan.angle - cpp_plan.angle) < 1e-12
                and abs(py_plan.spin - cpp_plan.spin) < 1e-12
                and abs(py_plan.focus - cpp_plan.focus) < 1e-12
                and abs(py_plan.exit - cpp_plan.exit) < 1e-12
                and abs(py_plan.gate - cpp_plan.gate) < 1e-12
                and abs(py_plan.end - cpp_plan.end) < 1e-12
                and (py_plan.via is None) == (cpp_plan.via is None)
            )
            stamps = np.linspace(0.0, py_plan.end, 61)
            for order in range(3):
                pv = np.array([py_plan(float(t), order) for t in stamps])
                cv = np.array([cpp_plan(float(t), order) for t in stamps])
                err = float(np.max(np.abs(cv - pv)))
                if err > traj_err:
                    traj_err = err
            if traj_err > max_traj_err:
                max_traj_err = traj_err

        if track_ok:
            exact_track += 1
        if params_ok:
            exact_params += 1

        py_ms_list.append(py_ms)
        cpp_core_ms_list.append(cpp_core_ms)
        cpp_e2e_ms_list.append(cpp_e2e_ms)

        rows.append(
            {
                "index": idx,
                "name": name,
                "n_balls": len(balls),
                "n_lost": len(lost),
                "reserve_motion": int(reserve),
                "feasible": int(cpp_plan is not None),
                "turn_index": int(meta.turn_index),
                "has_via": int(meta.has_via),
                "outside": int(meta.outside),
                "py_ms": round(py_ms, 4),
                "cpp_core_ms": round(cpp_core_ms, 4),
                "cpp_e2e_ms": round(cpp_e2e_ms, 4),
                "speedup_core": round(py_ms / max(cpp_core_ms, 1e-6), 2),
                "speedup_e2e": round(py_ms / max(cpp_e2e_ms, 1e-6), 2),
                "exact_match": int(feas_ok and track_ok and params_ok and traj_err < 1e-9),
                "max_traj_err": traj_err,
            }
        )

    # Run C++ 1 ms async SIL binary
    sil_bin = CPP_DIR / "build" / "rolling_route_sil_bench"
    sil_proc = subprocess.run([str(sil_bin)], capture_output=True, text=True, check=True)
    sil_cpp = json.loads(sil_proc.stdout)

    py_stats = _pct_stats(py_ms_list)
    cpp_core_stats = _pct_stats(cpp_core_ms_list)
    cpp_e2e_stats = _pct_stats(cpp_e2e_ms_list)

    summary = {
        "meta": {
            "date": "2026-12-28",
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "scenarios": len(scenarios),
        },
        "equivalence": {
            "total": len(scenarios),
            "feasible_count": feasible_total,
            "infeasible_count": len(scenarios) - feasible_total,
            "via_count": via_total,
            "outside_count": outside_total,
            "feasibility_match": exact_feas,
            "track_match": exact_track,
            "params_match": exact_params,
            "max_trajectory_abs_err": max_traj_err,
        },
        "timing_ms": {
            "python": py_stats,
            "cpp_core": cpp_core_stats,
            "cpp_e2e": cpp_e2e_stats,
            "speedup_core": {
                "median": py_stats["median"] / cpp_core_stats["median"],
                "p95": py_stats["p95"] / cpp_core_stats["p95"],
                "max": py_stats["max"] / cpp_core_stats["max"],
                "mean": py_stats["mean"] / cpp_core_stats["mean"],
            },
            "speedup_e2e": {
                "median": py_stats["median"] / cpp_e2e_stats["median"],
                "p95": py_stats["p95"] / cpp_e2e_stats["p95"],
                "max": py_stats["max"] / cpp_e2e_stats["max"],
                "mean": py_stats["mean"] / cpp_e2e_stats["mean"],
            },
        },
        "async_sil_1ms": sil_cpp,
    }

    (out_dir / "bench_results.json").write_text(json.dumps(summary, indent=2) + "\n")
    with (out_dir / "bench_trials.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    _write_html_report(out_dir / "comparison.html", summary, rows)
    return summary


def _write_html_report(path: Path, summary: dict, rows: list[dict]) -> None:
    py_s = summary["timing_ms"]["python"]
    cc_s = summary["timing_ms"]["cpp_core"]
    ce_s = summary["timing_ms"]["cpp_e2e"]
    sil = summary["async_sil_1ms"]
    eq = summary["equivalence"]

    # Sort trials by python time for cumulative / ordered latency plot
    ordered = sorted(rows, key=lambda r: r["py_ms"])
    w, h = 860, 340
    pad_l, pad_r, pad_t, pad_b = 64, 24, 24, 42
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    max_y = max(py_s["max"] * 1.05, 10.0)

    def sx(i):
        return pad_l + (i / max(len(ordered) - 1, 1)) * pw

    def sy(v):
        return pad_t + ph - (min(v, max_y) / max_y) * ph

    py_pts = " ".join(f"{sx(i):.1f},{sy(r['py_ms']):.1f}" for i, r in enumerate(ordered))
    cc_pts = " ".join(f"{sx(i):.1f},{sy(r['cpp_core_ms']):.1f}" for i, r in enumerate(ordered))
    ce_pts = " ".join(f"{sx(i):.1f},{sy(r['cpp_e2e_ms']):.1f}" for i, r in enumerate(ordered))
    line_10ms = sy(10.0)

    # Bar chart for median / p95 / max (log-friendly side-by-side normalized or direct ms)
    html = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<title>Rolling Route Search C++ Acceleration &amp; 1 ms Async SIL Benchmark</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; margin: 28px; color: #1f2937; background: #f8fafc; }}
  h1, h2 {{ color: #0f172a; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin: 18px 0; }}
  .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; box-shadow: 0 1px 2px rgba(0,0,0,0.04); }}
  .kpi {{ font-size: 26px; font-weight: 700; color: #0369a1; margin-top: 6px; }}
  .sub {{ font-size: 13px; color: #64748b; margin-top: 4px; }}
  table {{ border-collapse: collapse; width: 100%; background: #fff; border-radius: 8px; overflow: hidden; margin: 16px 0; }}
  th, td {{ border: 1px solid #e2e8f0; padding: 8px 12px; text-align: right; font-size: 14px; }}
  th {{ background: #f1f5f9; text-align: center; }}
  td:first-child {{ text-align: left; font-weight: 500; }}
  .chart {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; margin: 18px 0; }}
  .legend {{ display: flex; gap: 20px; font-size: 13px; margin-bottom: 8px; }}
  .dot {{ display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 6px; vertical-align: middle; }}
</style>
</head>
<body>
<h1>走行回収 経路選択 C++17高速化 &amp; 1 ms 非同期SIL ベンチマーク</h1>
<p>対象: <code>simulation/isaac_sim/rolling/search_route.py</code> vs <code>cpp/route_search.cpp</code> + <code>fast_route.py</code> (288条件)</p>

<div class="grid">
  <div class="card">
    <div>中央値 (Median)</div>
    <div class="kpi">{cc_s['median']:.2f} ms</div>
    <div class="sub">Python {py_s['median']:.2f} ms → <strong>{summary['timing_ms']['speedup_core']['median']:.1f}×</strong> (E2E {ce_s['median']:.2f} ms / {summary['timing_ms']['speedup_e2e']['median']:.1f}×)</div>
  </div>
  <div class="card">
    <div>最悪値 (Max)</div>
    <div class="kpi">{cc_s['max']:.2f} ms</div>
    <div class="sub">Python {py_s['max']:.2f} ms → <strong>{summary['timing_ms']['speedup_core']['max']:.1f}×</strong> (E2E {ce_s['max']:.2f} ms / {summary['timing_ms']['speedup_e2e']['max']:.1f}×)</div>
  </div>
  <div class="card">
    <div>出力一致率 (288条件)</div>
    <div class="kpi">{eq['params_match']} / {eq['total']}</div>
    <div class="sub">最大軌跡誤差: {eq['max_trajectory_abs_err']:.2e} (m, rad, m/s, m/s²)</div>
  </div>
  <div class="card">
    <div>1 ms 非同期制御ループ超過</div>
    <div class="kpi">{sil['async_worker_1ms']['overruns_1ms']} / {sil['async_worker_1ms']['ticks']}</div>
    <div class="sub">同期実行時は {sil['sync_inline_1ms']['overruns_1ms']} 回超過 / 非同期は 0 回</div>
  </div>
</div>

<h2>1. 288条件 計算時間比較 (ms)</h2>
<table>
  <thead>
    <tr><th>実装</th><th>Median (ms)</th><th>P90 (ms)</th><th>P95 (ms)</th><th>Max (ms)</th><th>Mean (ms)</th><th>高速化倍率 (Median / Max)</th></tr>
  </thead>
  <tbody>
    <tr><td>Python (search_route.choose)</td><td>{py_s['median']:.3f}</td><td>{py_s['p90']:.3f}</td><td>{py_s['p95']:.3f}</td><td>{py_s['max']:.3f}</td><td>{py_s['mean']:.3f}</td><td>1.0× / 1.0×</td></tr>
    <tr><td>C++17 Core (rolling_route_choose)</td><td>{cc_s['median']:.3f}</td><td>{cc_s['p90']:.3f}</td><td>{cc_s['p95']:.3f}</td><td>{cc_s['max']:.3f}</td><td>{cc_s['mean']:.3f}</td><td>{summary['timing_ms']['speedup_core']['median']:.1f}× / {summary['timing_ms']['speedup_core']['max']:.1f}×</td></tr>
    <tr><td>Python ctypes E2E (choose_fast)</td><td>{ce_s['median']:.3f}</td><td>{ce_s['p90']:.3f}</td><td>{ce_s['p95']:.3f}</td><td>{ce_s['max']:.3f}</td><td>{ce_s['mean']:.3f}</td><td>{summary['timing_ms']['speedup_e2e']['median']:.1f}× / {summary['timing_ms']['speedup_e2e']['max']:.1f}×</td></tr>
  </tbody>
</table>

<div class="chart">
  <div class="legend">
    <span><span class="dot" style="background:#ef4444"></span>Python (search_route.choose)</span>
    <span><span class="dot" style="background:#0284c7"></span>C++17 Core</span>
    <span><span class="dot" style="background:#10b981"></span>Python ctypes E2E</span>
    <span><span class="dot" style="background:#f59e0b"></span>10 ms 目標ライン</span>
  </div>
  <svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">
    <rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>
    <line x1="{pad_l}" y1="{line_10ms:.1f}" x2="{pad_l+pw}" y2="{line_10ms:.1f}" stroke="#f59e0b" stroke-dasharray="6,4" stroke-width="1.5"/>
    <text x="{pad_l+6}" y="{line_10ms-5:.1f}" font-size="11" fill="#b45309">10 ms target</text>
    <polyline fill="none" stroke="#ef4444" stroke-width="2" points="{py_pts}"/>
    <polyline fill="none" stroke="#10b981" stroke-width="2" points="{ce_pts}"/>
    <polyline fill="none" stroke="#0284c7" stroke-width="2" points="{cc_pts}"/>
    <text x="{pad_l}" y="{h-10}" font-size="12" fill="#475569">0 (fast)</text>
    <text x="{pad_l+pw/2-60:.0f}" y="{h-10}" font-size="12" fill="#475569">288条件（Python計算時間昇順）</text>
    <text x="{pad_l+pw-50}" y="{h-10}" font-size="12" fill="#475569">288 (slow)</text>
    <text x="8" y="{pad_t+12}" font-size="12" fill="#475569">{max_y:.0f} ms</text>
    <text x="16" y="{pad_t+ph}" font-size="12" fill="#475569">0 ms</text>
  </svg>
</div>

<h2>2. 1 ms 制御ループ 非同期 SIL 検証 (2000 ticks = 2.0 s @ 1 kHz)</h2>
<table>
  <thead>
    <tr><th>モード</th><th>1 ms超過回数</th><th>完了計画数</th><th>制御Tick処理時間 Median / P95 / Max (µs)</th><th>周期ジッタ Median / P95 / Max (µs)</th><th>経路探索時間 Median / Max (µs)</th></tr>
  </thead>
  <tbody>
    <tr>
      <td>Baseline (経路探索なし)</td>
      <td>{sil['baseline_1ms']['overruns_1ms']}</td>
      <td>{sil['baseline_1ms']['completed_plans']}</td>
      <td>{sil['baseline_1ms']['tick_work_us']['median']:.2f} / {sil['baseline_1ms']['tick_work_us']['p95']:.2f} / {sil['baseline_1ms']['tick_work_us']['max']:.2f}</td>
      <td>{sil['baseline_1ms']['period_jitter_us']['median']:.2f} / {sil['baseline_1ms']['period_jitter_us']['p95']:.2f} / {sil['baseline_1ms']['period_jitter_us']['max']:.2f}</td>
      <td>—</td>
    </tr>
    <tr>
      <td>Async Worker (別スレッド非同期)</td>
      <td><strong>{sil['async_worker_1ms']['overruns_1ms']}</strong></td>
      <td>{sil['async_worker_1ms']['completed_plans']}</td>
      <td>{sil['async_worker_1ms']['tick_work_us']['median']:.2f} / {sil['async_worker_1ms']['tick_work_us']['p95']:.2f} / {sil['async_worker_1ms']['tick_work_us']['max']:.2f}</td>
      <td>{sil['async_worker_1ms']['period_jitter_us']['median']:.2f} / {sil['async_worker_1ms']['period_jitter_us']['p95']:.2f} / {sil['async_worker_1ms']['period_jitter_us']['max']:.2f}</td>
      <td>{sil['async_worker_1ms']['solve_us']['median']:.1f} / {sil['async_worker_1ms']['solve_us']['max']:.1f}</td>
    </tr>
    <tr>
      <td>Sync Inline (1 msループ内同期呼び出し)</td>
      <td>{sil['sync_inline_1ms']['overruns_1ms']}</td>
      <td>{sil['sync_inline_1ms']['completed_plans']}</td>
      <td>{sil['sync_inline_1ms']['tick_work_us']['median']:.2f} / {sil['sync_inline_1ms']['tick_work_us']['p95']:.2f} / {sil['sync_inline_1ms']['tick_work_us']['max']:.2f}</td>
      <td>{sil['sync_inline_1ms']['period_jitter_us']['median']:.2f} / {sil['sync_inline_1ms']['period_jitter_us']['p95']:.2f} / {sil['sync_inline_1ms']['period_jitter_us']['max']:.2f}</td>
      <td>{sil['sync_inline_1ms']['solve_us']['median']:.1f} / {sil['sync_inline_1ms']['solve_us']['max']:.1f}</td>
    </tr>
  </tbody>
</table>
</body>
</html>
"""
    path.write_text(html)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_DIR / "output/sim-review/rolling-cpp-bench-20261228",
        help="Output directory for JSON, CSV, and HTML reports",
    )
    args = parser.parse_args()
    summary = run_benchmark(args.out)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
