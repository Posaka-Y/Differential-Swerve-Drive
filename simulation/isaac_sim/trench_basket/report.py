"""Generate results.json, trials.csv, interactive review.html, and README.md."""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path

import numpy as np


def aggregate_results(trials: list[dict], video_meta: dict | None = None) -> dict:
    """Compute quantitative benchmark summary across all executed trials."""
    success_trials = [t for t in trials if t["outcome"] == "success"]
    abort_trials = [t for t in trials if t["outcome"] == "safe_abort"]
    fail_trials = [t for t in trials if t["outcome"] == "failure"]
    matched = sum(1 for t in trials if t["matched_expectation"])

    lidar_errs = [t["lidar_error_mm"] for t in success_trials if t["lidar_error_mm"] is not None]
    grasp_radials = [t["grasp_radial_mm"] for t in success_trials if t["grasp_radial_mm"] is not None]
    elapsed_succ = [t["elapsed_sim_s"] for t in success_trials]
    peak_xy = [t["peak_xy_err_mm"] for t in success_trials]
    peak_yaw = [t["peak_yaw_err_deg"] for t in success_trials]

    expected_success = sum(1 for t in trials if t["expected_outcome"] == "success")
    expected_abort = sum(1 for t in trials if t["expected_outcome"] == "safe_abort")

    return {
        "date": "2026-12-28",
        "total_trials": len(trials),
        "expected_success": expected_success,
        "expected_safe_abort": expected_abort,
        "success_count": len(success_trials),
        "safe_abort_count": len(abort_trials),
        "failure_count": len(fail_trials),
        "matched_expectation_count": matched,
        "success_rate_on_feasible": round(len(success_trials) / max(1, expected_success), 4),
        "guard_rate_on_unsafe": round(
            sum(1 for t in abort_trials if t["expected_outcome"] == "safe_abort") / max(1, expected_abort), 4
        ),
        "lidar_error_mm": {
            "median": round(float(np.median(lidar_errs)), 3) if lidar_errs else None,
            "p95": round(float(np.quantile(lidar_errs, 0.95)), 3) if lidar_errs else None,
            "max": round(float(np.max(lidar_errs)), 3) if lidar_errs else None,
        },
        "grasp_radial_mm": {
            "median": round(float(np.median(grasp_radials)), 3) if grasp_radials else None,
            "max": round(float(np.max(grasp_radials)), 3) if grasp_radials else None,
        },
        "cycle_time_s": {
            "min": round(float(np.min(elapsed_succ)), 2) if elapsed_succ else None,
            "median": round(float(np.median(elapsed_succ)), 2) if elapsed_succ else None,
            "max": round(float(np.max(elapsed_succ)), 2) if elapsed_succ else None,
        },
        "three_wheel_tracking": {
            "max_peak_xy_err_mm": round(float(np.max(peak_xy)), 2) if peak_xy else None,
            "max_peak_yaw_err_deg": round(float(np.max(peak_yaw)), 2) if peak_yaw else None,
        },
        "video": video_meta,
        "trials": trials,
    }


def write_csv(trials: list[dict], out_csv: Path) -> None:
    cols = [
        "name",
        "lane",
        "dx_mm",
        "dy_mm",
        "yaw_deg",
        "cargo_count",
        "occluder",
        "opponent",
        "basket_moving_mm",
        "range_bias",
        "expected_outcome",
        "outcome",
        "matched_expectation",
        "abort_reason",
        "failure_reason",
        "elapsed_sim_s",
        "lidar_error_mm",
        "oblique_yaw_deg",
        "grasp_radial_mm",
        "grasp_tangent_deg",
        "peak_xy_err_mm",
        "peak_yaw_err_deg",
        "peak_tilt_deg",
        "peak_current_raw",
        "min_wood_clearance_mm",
        "final_head_margin_mm",
        "cargo_contained",
        "exit_clearance_mm",
    ]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for row in trials:
            w.writerow(row)


def write_review_html(results: dict, out_html: Path, video_filename: str | None = None) -> None:
    data_json = json.dumps(results, ensure_ascii=False)
    video_section = ""
    if video_filename:
        video_section = f"""
        <section class="card">
          <h2>代表成功ケース通し動画（LiDAR再計測 → 斜め把持 → 搬送・設置 → 脱出）</h2>
          <video controls preload="metadata" style="width:100%;max-width:960px;border-radius:8px;background:#000;">
            <source src="{html.escape(video_filename)}" type="video/mp4">
          </video>
          <p class="muted">3輪駆動PhysX（FirmwareControl + SwervePlant + RollerContact）＋低位置LiDAR（網目混在画素・+2%倍率偏り）＋上半身Z/R/θ＋動的3球。</p>
        </section>
        """

    doc = f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>トレンチ進入後〜かご再計測・斜め把持・設置・脱出 3輪物理シム検証 (2026-12-28)</title>
<style>
  :root {{ --bg:#0f1720; --card:#17222e; --border:#2b3a4a; --text:#edf3f8; --muted:#9fb0c0; --mint:#65e1ce; --amber:#ffca69; --red:#ff897b; --blue:#80baff; }}
  body {{ margin:0; padding:24px; background:var(--bg); color:var(--text); font-family:"Noto Sans CJK JP","Hiragino Sans",system-ui,sans-serif; line-height:1.5; }}
  h1,h2 {{ margin:0 0 12px; }}
  .wrap {{ max-width:1200px; margin:0 auto; display:flex; flex-direction:column; gap:18px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; }}
  .kpi-label {{ color:var(--muted); font-size:13px; }}
  .kpi-val {{ font-size:28px; font-weight:700; color:var(--mint); margin-top:4px; }}
  .muted {{ color:var(--muted); font-size:13px; }}
  .controls {{ display:flex; gap:8px; flex-wrap:wrap; margin-bottom:12px; }}
  button {{ background:#223244; color:var(--text); border:1px solid var(--border); border-radius:6px; padding:6px 12px; cursor:pointer; }}
  button.active {{ background:var(--mint); color:#0c171d; font-weight:700; border-color:var(--mint); }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th,td {{ padding:8px 6px; border-bottom:1px solid var(--border); text-align:right; }}
  th:first-child,td:first-child,th:nth-child(2),td:nth-child(2) {{ text-align:left; }}
  .badge {{ padding:2px 8px; border-radius:999px; font-weight:700; font-size:11px; display:inline-block; }}
  .ok {{ background:#1b4d3e; color:#7cf2c8; }}
  .abort {{ background:#4d3b1b; color:#ffd479; }}
  .fail {{ background:#542222; color:#ff9d94; }}
  svg {{ width:100%; height:220px; background:#111a24; border-radius:8px; }}
</style>
</head>
<body>
<div class="wrap">
  <div>
    <h1>トレンチ進入後〜ずれたかご再計測・斜め把持・設置・脱出（3輪PhysX通し検証）</h1>
    <p class="muted">2026-12-28 | Isaac Sim PhysX 500 Hz + FirmwareControl + 低位置LiDAR網目混在モデル + 上半身Z/R/θ</p>
  </div>

  <div class="grid" id="kpis"></div>
  {video_section}

  <section class="card">
    <h2>LiDAR推定誤差・斜め把持残差・サイクル時間（成功ケース）</h2>
    <svg id="chart" viewBox="0 0 960 220"></svg>
  </section>

  <section class="card">
    <h2>定量スイープ一覧</h2>
    <div class="controls">
      <button class="active" data-filter="all">すべて</button>
      <button data-filter="success">成功のみ</button>
      <button data-filter="safe_abort">安全中止のみ</button>
      <button data-filter="failure">失敗のみ</button>
    </div>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>ケース</th><th>説明</th><th>結果</th><th>ずれ (dx,dy,yaw)</th><th>球数</th>
            <th>LiDAR誤差 mm</th><th>縁残差 mm</th><th>追従最大 mm</th><th>時間 s</th><th>中止/失敗理由</th>
          </tr>
        </thead>
        <tbody id="tbody"></tbody>
      </table>
    </div>
  </section>
</div>
<script>
const DATA = {data_json};
const kpis = [
  ["総試行数", DATA.total_trials + " 件"],
  ["成功", DATA.success_count + " / " + DATA.expected_success],
  ["安全中止（ガード）", DATA.safe_abort_count + " / " + DATA.expected_safe_abort],
  ["失敗", DATA.failure_count + " 件"],
  ["LiDAR誤差 中央/p95", (DATA.lidar_error_mm.median ?? "-") + " / " + (DATA.lidar_error_mm.p95 ?? "-") + " mm"],
  ["サイクル時間 中央値", (DATA.cycle_time_s.median ?? "-") + " s"]
];
document.getElementById("kpis").innerHTML = kpis.map(([k,v]) =>
  `<div class="card"><div class="kpi-label">${{k}}</div><div class="kpi-val">${{v}}</div></div>`
).join("");

function renderTable(filter) {{
  const rows = DATA.trials.filter(t => filter === "all" || t.outcome === filter);
  document.getElementById("tbody").innerHTML = rows.map(t => {{
    const cls = t.outcome === "success" ? "ok" : (t.outcome === "safe_abort" ? "abort" : "fail");
    const reason = t.abort_reason || t.failure_reason || "-";
    return `<tr>
      <td><code>${{t.name}}</code></td>
      <td>${{t.description}}</td>
      <td><span class="badge ${{cls}}">${{t.outcome}}</span></td>
      <td>${{t.dx_mm}}, ${{t.dy_mm}} mm / ${{t.yaw_deg}}°</td>
      <td>${{t.cargo_count}}</td>
      <td>${{t.lidar_error_mm ?? "-"}}</td>
      <td>${{t.grasp_radial_mm ?? "-"}}</td>
      <td>${{t.peak_xy_err_mm ?? "-"}}</td>
      <td>${{t.elapsed_sim_s}}</td>
      <td style="text-align:left;color:var(--muted)">${{reason}}</td>
    </tr>`;
  }}).join("");
}}
document.querySelectorAll("button[data-filter]").forEach(btn => {{
  btn.onclick = () => {{
    document.querySelectorAll("button[data-filter]").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderTable(btn.dataset.filter);
  }};
}});
renderTable("all");

// Simple bar chart of LiDAR error (cyan) & grasp radial residual (amber) for successful runs
const succ = DATA.trials.filter(t => t.outcome === "success");
const svg = document.getElementById("chart");
if (succ.length) {{
  const padL = 50, padB = 45, padT = 20, w = 960 - padL - 20, h = 220 - padT - padB;
  const maxVal = Math.max(12, ...succ.map(t => Math.max(t.lidar_error_mm || 0, t.grasp_radial_mm || 0)));
  const step = w / succ.length;
  let out = `<line x1="${{padL}}" y1="${{padT+h}}" x2="${{padL+w}}" y2="${{padT+h}}" stroke="#4b5c6e"/>`;
  [0, 5, 10].forEach(v => {{
    const y = padT + h - (v / maxVal) * h;
    out += `<line x1="${{padL}}" y1="${{y}}" x2="${{padL+w}}" y2="${{y}}" stroke="#263442" stroke-dasharray="3,3"/>`;
    out += `<text x="${{padL-6}}" y="${{y+4}}" fill="#9fb0c0" font-size="11" text-anchor="end">${{v}}mm</text>`;
  }});
  succ.forEach((t, i) => {{
    const x = padL + i * step + step * 0.15;
    const bw = step * 0.30;
    const h1 = ((t.lidar_error_mm || 0) / maxVal) * h;
    const h2 = ((t.grasp_radial_mm || 0) / maxVal) * h;
    out += `<rect x="${{x}}" y="${{padT+h-h1}}" width="${{bw}}" height="${{h1}}" fill="#65e1ce"><title>${{t.name}} LiDAR: ${{t.lidar_error_mm}} mm</title></rect>`;
    out += `<rect x="${{x+bw+2}}" y="${{padT+h-h2}}" width="${{bw}}" height="${{h2}}" fill="#ffca69"><title>${{t.name}} Rim: ${{t.grasp_radial_mm}} mm</title></rect>`;
    out += `<text x="${{x+bw}}" y="${{padT+h+14}}" fill="#9fb0c0" font-size="9" text-anchor="middle">${{t.name.replace("t1_","").replace("t2_","T2_").slice(0,12)}}</text>`;
  }});
  out += `<text x="${{padL+10}}" y="15" fill="#65e1ce" font-size="11">■ LiDAR推定誤差 (mm)</text>`;
  out += `<text x="${{padL+160}}" y="15" fill="#ffca69" font-size="11">■ 把持時 縁半径残差 (mm)</text>`;
  svg.innerHTML = out;
}}
</script>
</body>
</html>
"""
    out_html.write_text(doc, encoding="utf-8")


def write_readme(results: dict, out_dir: Path, video_filename: str | None = None) -> None:
    v_link = f"[代表成功ケース動画]({video_filename})" if video_filename else "動画なし"
    lines = [
        "# トレンチ進入後〜ずれたかご再計測・斜め把持・設置・脱出（3輪PhysX通し検証）",
        "",
        f"2026-12-28　{v_link}　/　[インタラクティブ確認HTML](review.html)　/　[集計JSON](results.json)　/　[試行CSV](trials.csv)",
        "",
        "## 目的と検証範囲",
        "",
        "開幕4球〜道中回収〜トレンチ進入の次工程として、トレンチ入口待機点から以下の全工程を **3輪物理駆動PhysX（Isaac Sim）＋低位置LiDAR（網目混在画素モデル）＋上半身Z/R/θ** で一気通貫検証した。",
        "",
        "1. トレンチ入口での180°旋回・160 mm後退・3走査静止による低位置LiDAR再計測（木枠レジストレーション＋網目混在モデル＋手前遮蔽・相手機通路阻害ガード）",
        "2. 推定中心のみを用いた斜め把持経路生成（`displaced.route(..., method='pivot')`）と多段安全中止ガード（余裕不足・木枠干渉・把持前追従誤差超過時は無理に掴まず安全退避）",
        "3. 3輪駆動（`FirmwareControl` + `SwervePlant` + `RollerContact`）と上半身Z/R/θ（F405 `arm_path.c` + `KeyboardArm`）による斜め接近・把持・30 mm持上げ・旋回復帰・中央搬送・相手側ヘッド設置・把持解除・収納・トレンチ脱出（動的球入り条件含む）",
        "",
        "## 定量スイープ集計結果",
        "",
        f"- **総試行数**: {results['total_trials']} 件（成立期待 {results['expected_success']} 件 / 安全中止期待 {results['expected_safe_abort']} 件）",
        f"- **成功**: **{results['success_count']} / {results['expected_success']}**（成立期待条件の成功率 {results['success_rate_on_feasible']*100:.1f}%）",
        f"- **安全中止（ガード発動）**: **{results['safe_abort_count']} / {results['expected_safe_abort']}**（異常条件の安全中止率 {results['guard_rate_on_unsafe']*100:.1f}%）",
        f"- **失敗**: **{results['failure_count']} 件**",
        f"- **LiDAR中心推定誤差（成功ケース）**: 中央値 {results['lidar_error_mm']['median']} mm / p95 {results['lidar_error_mm']['p95']} mm / 最大 {results['lidar_error_mm']['max']} mm（+2%距離倍率偏り込み）",
        f"- **把持時の縁半径残差（3輪追従誤差込み）**: 中央値 {results['grasp_radial_mm']['median']} mm / 最大 {results['grasp_radial_mm']['max']} mm",
        f"- **3輪追従最大誤差（全工程）**: XY最大 {results['three_wheel_tracking']['max_peak_xy_err_mm']} mm / ヨー最大 {results['three_wheel_tracking']['max_peak_yaw_err_deg']}°",
        f"- **所要時間（入口待機〜設置〜トレンチ脱出）**: 最小 {results['cycle_time_s']['min']} s / 中央値 {results['cycle_time_s']['median']} s / 最大 {results['cycle_time_s']['max']} s",
        "",
        "| ケース | 列 | ずれ (dx, dy, yaw) | 球数 | 期待 | 結果 | LiDAR誤差 mm | 縁残差 mm | 追従最大 mm | 時間 s | 備考 |",
        "|---|---:|---|---:|---|---|---:|---:|---:|---:|---|",
    ]
    for t in results["trials"]:
        note = t["abort_reason"] or t["failure_reason"] or (f"head余裕 {t['final_head_margin_mm']} mm" if t["final_head_margin_mm"] is not None else "-")
        lines.append(
            f"| `{t['name']}` | T{t['lane']} | ({t['dx_mm']:+.0f}, {t['dy_mm']:+.0f} mm, {t['yaw_deg']:+.0f}°) | {t['cargo_count']} | {t['expected_outcome']} | **{t['outcome']}** | {t['lidar_error_mm'] if t['lidar_error_mm'] is not None else '-'} | {t['grasp_radial_mm'] if t['grasp_radial_mm'] is not None else '-'} | {t['peak_xy_err_mm']} | {t['elapsed_sim_s']} | {note} |"
        )

    if results.get("video"):
        vm = results["video"]
        lines.extend([
            "",
            "## 動画検証",
            "",
            f"- ファイル: `{video_filename}`（{vm['width']}×{vm['height']}, {vm['fps']} fps, {vm['decoded_frames']} frames, {vm['duration_s']} s, {vm['size_bytes']:,} bytes）",
            f"- ffmpegによる全フレーム連続デコード検証: **PASS**（末尾フレームまで破損なし）",
        ])

    lines.extend([
        "",
        "## シミュレーション条件と限界（未同定項目・仮想拘束）",
        "",
        "1. **把持の仮想拘束**: 縁把持後の持ち上げ〜搬送〜設置区間（`LIFT`〜`LOWER_PLACE`）では、実機グリッパー爪の接触力・網目変形・荷重による傾きはモデル化せず、**3輪PhysX車体の実測姿勢＋上半身Z実測位置に追従する仮想剛体拘束**を用いている。把持成否は把持直前の縁半径残差（仮ウィンドウ 12 mm / 接線角 6°）で判定した。かご内の球（1〜3球）は全区間フリーの動的剛体としてPhysXで解いている。",
        "2. **測位フィードバック**: 走行追従の車体自己位置はPhysXの理想姿勢を用いている（LiDAR再計測時は木枠レジストレーションで姿勢・倍率を毎回独立推定し、真値は推定器に渡していない）。",
        "3. **LiDAR光学仮定**: 網目縦線ピッチ 9〜16 mm、混在係数 0.05〜0.20、距離雑音 1.5 mm、距離倍率偏り +2% の合成モデル（12/26同定の感度条件）。実機UTM-30LXの内部フィルタ特性および実かごの横線・傾きは未計測。",
        "4. **上半身と駆動系**: R軸・Z軸は12/17ベンチの等価追従＋Z静的沈み込み8.8 mm補償、θ軸は仮定速度上限。3輪は12/7 RC比較コア＋摩擦係数0.45の平面床（`GroundContact`）。",
        "",
        "## 実機再開時の確認事項",
        "",
        "1. **低位置LiDARの実かご3走査検証**: 空・1球・3球・手前床球ありの条件で、木枠基準レジストレーションと `foreground_center(strict=True)` / `isolated_center` の実測中心誤差・保留率を確認する。",
        "2. **爪の把持許容ウィンドウ実測**: 斜め把持時の縁半径方向許容幅（今回仮値 12 mm）と接線角許容幅（仮値 6°）を無励磁→台上→床上の順で実測し、安全中止ガードの閾値を更新する。",
        "3. **3輪旋回復帰時の荷重滑り**: 3球入りかごを30 mm持ち上げた状態での `PIVOT_ALIGN`（0.75 rad/s）でタイヤ滑り・車体傾き・球の飛び出しがないことを低速から段階確認する。",
    ])
    (out_dir / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
