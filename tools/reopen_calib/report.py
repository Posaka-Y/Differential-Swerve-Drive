"""Self-contained comparison HTML report generator (inline SVG, dark theme).

Follows the visual style of simulation/isaac_sim/upper_sysid.py with zero
external JS/CSS dependencies so the report opens cleanly offline on any machine.
"""

from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


def _svg_rolling(res: Dict[str, Any], width: int = 880, height: int = 230) -> str:
    trials = res["plot_data"]["representative_trials"]
    if not trials:
        return ""
    pad_l, pad_r, pad_t, pad_b = 54, 18, 30, 28
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    t_max = max(0.5, max(max(tr["t_s"]) for tr in trials if tr["t_s"]))
    s_max = max(0.2, max(max(max(tr["s_obs_m"]), max(tr["s_pred_m"])) for tr in trials if tr["s_obs_m"])) * 1.08

    colors = ["#38bdf8", "#34d399", "#f59e0b", "#a78bfa"]
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" xmlns="http://www.w3.org/2000/svg">']
    parts.append(f'<text x="{pad_l}" y="18" fill="#e2e8f0" font-size="13" font-family="sans-serif">Rolling Trajectory: Observed (dots) vs Fitted Constant-Decel Model (dashed)</text>')
    for i in range(5):
        yg = pad_t + ph * i / 4.0
        sv = s_max * (1.0 - i / 4.0)
        parts.append(f'<line x1="{pad_l}" y1="{yg:.1f}" x2="{width - pad_r}" y2="{yg:.1f}" stroke="#334155" stroke-width="1"/>')
        parts.append(f'<text x="6" y="{yg + 4:.1f}" fill="#94a3b8" font-size="11" font-family="sans-serif">{sv:.2f}m</text>')

    lx = pad_l + 6
    for idx, tr in enumerate(trials[:4]):
        col = colors[idx % len(colors)]
        pts = []
        for ti, sp in zip(tr["t_s"], tr["s_pred_m"]):
            xk = pad_l + pw * (ti / t_max)
            yk = pad_t + ph * (1.0 - max(0.0, min(s_max, sp)) / s_max)
            pts.append(f"{xk:.1f},{yk:.1f}")
        parts.append(f'<polyline fill="none" stroke="{col}" stroke-width="2" stroke-dasharray="5,4" points="{" ".join(pts)}"/>')
        step = max(1, len(tr["t_s"]) // 60)
        for k in range(0, len(tr["t_s"]), step):
            xk = pad_l + pw * (tr["t_s"][k] / t_max)
            yk = pad_t + ph * (1.0 - max(0.0, min(s_max, tr["s_obs_m"][k])) / s_max)
            parts.append(f'<circle cx="{xk:.1f}" cy="{yk:.1f}" r="2.1" fill="{col}" fill-opacity="0.75"/>')
        tag = f"{tr['trial_id']} ({tr['split']})"
        parts.append(f'<rect x="{lx}" y="{height - 15}" width="9" height="9" fill="{col}"/>')
        parts.append(f'<text x="{lx + 13}" y="{height - 7}" fill="#cbd5e1" font-size="11" font-family="sans-serif">{html.escape(tag)}</text>')
        lx += 165
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_suction(res: Dict[str, Any], width: int = 440, height: int = 340) -> str:
    pd = res["plot_data"]
    pts = pd["points"]
    if not pts:
        return ""
    max_r = max(15.0, max(max(abs(p["dx_mm"]), abs(p["dy_mm"])) for p in pts) * 1.15)
    pad = 40
    size = min(width - 2 * pad, height - 2 * pad - 18)
    cx0 = width / 2.0
    cy0 = (height + 14) / 2.0
    scale = (size / 2.0) / max_r

    def tx(x_mm: float) -> float:
        return cx0 + x_mm * scale

    def ty(y_mm: float) -> float:
        return cy0 - y_mm * scale

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" xmlns="http://www.w3.org/2000/svg">']
    parts.append('<text x="16" y="18" fill="#e2e8f0" font-size="13" font-family="sans-serif">Suction Capture Envelope (dx, dy [mm]) — 50% &amp; 90% Safe Ellipses</text>')
    # Axes
    parts.append(f'<line x1="{cx0 - size/2:.1f}" y1="{cy0:.1f}" x2="{cx0 + size/2:.1f}" y2="{cy0:.1f}" stroke="#334155" stroke-width="1"/>')
    parts.append(f'<line x1="{cx0:.1f}" y1="{cy0 - size/2:.1f}" x2="{cx0:.1f}" y2="{cy0 + size/2:.1f}" stroke="#334155" stroke-width="1"/>')

    # Points
    for p in pts:
        col = "#34d399" if p["success"] else "#f87171"
        stroke = "#e2e8f0" if p["split"] == "holdout" else "none"
        parts.append(f'<circle cx="{tx(p["dx_mm"]):.1f}" cy="{ty(p["dy_mm"]):.1f}" r="3.4" fill="{col}" fill-opacity="0.8" stroke="{stroke}" stroke-width="1"/>')

    # Ellipses
    bx, by = pd["center_bias_mm"]
    ang = -pd["angle_deg"]  # SVG Y is inverted
    for axes, color, dash, label in (
        (pd["semi_axes_50_mm"], "#f59e0b", "5,4", "P=50%"),
        (pd["semi_axes_90_mm"], "#38bdf8", "", "P=90% Safe"),
    ):
        if axes is None:
            continue
        rx, ry = axes[0] * scale, axes[1] * scale
        da = f' stroke-dasharray="{dash}"' if dash else ""
        parts.append(
            f'<ellipse cx="{tx(bx):.1f}" cy="{ty(by):.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
            f'transform="rotate({ang:.2f} {tx(bx):.1f} {ty(by):.1f})" fill="none" stroke="{color}" stroke-width="2"{da}/>'
        )
    parts.append(f'<circle cx="{tx(bx):.1f}" cy="{ty(by):.1f}" r="3.5" fill="#38bdf8"/>')
    parts.append(f'<text x="16" y="{height - 8}" fill="#94a3b8" font-size="11" font-family="sans-serif">Green=Success · Red=Fail · White ring=Holdout · Blue=90% Safe · Amber=50%</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_gyro(res: Dict[str, Any], width: int = 880, height: int = 220) -> str:
    turns = res["plot_data"]["turns"]
    if not turns:
        return ""
    pad_l, pad_r, pad_t, pad_b = 56, 20, 30, 32
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    max_err = max(1.0, max(max(abs(t["raw_err_deg"]), abs(t["cal_err_deg"])) for t in turns) * 1.15)
    y0 = pad_t + ph / 2.0

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" xmlns="http://www.w3.org/2000/svg">']
    parts.append(f'<text x="{pad_l}" y="18" fill="#e2e8f0" font-size="13" font-family="sans-serif">Gyro 180° Round-Trip Residual Error [deg]: Raw (amber) vs Calibrated (cyan)</text>')
    for frac in (-1.0, -0.5, 0.0, 0.5, 1.0):
        yg = y0 - frac * (ph / 2.0)
        val = frac * max_err
        parts.append(f'<line x1="{pad_l}" y1="{yg:.1f}" x2="{width - pad_r}" y2="{yg:.1f}" stroke="#334155" stroke-width="{1.5 if frac == 0 else 1}"/>')
        parts.append(f'<text x="6" y="{yg + 4:.1f}" fill="#94a3b8" font-size="11" font-family="sans-serif">{val:+.1f}°</text>')

    n = len(turns)
    slot = pw / max(1, n)
    bw = min(18.0, slot * 0.34)
    for i, t in enumerate(turns):
        xc = pad_l + (i + 0.5) * slot
        for err, col, dx in ((t["raw_err_deg"], "#f59e0b", -bw), (t["cal_err_deg"], "#38bdf8", 1.5)):
            h_bar = (err / max_err) * (ph / 2.0)
            y_top = y0 - h_bar if h_bar >= 0 else y0
            parts.append(f'<rect x="{xc + dx:.1f}" y="{y_top:.1f}" width="{bw:.1f}" height="{abs(h_bar):.1f}" fill="{col}"/>')
        lbl = f"{t['direction'][0]}{i+1}{'*' if t['split']=='holdout' else ''}"
        parts.append(f'<text x="{xc:.1f}" y="{height - 10}" text-anchor="middle" fill="#cbd5e1" font-size="10" font-family="sans-serif">{lbl}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_hand_eye(res: Dict[str, Any], width: int = 440, height: int = 340) -> str:
    poses = res["plot_data"]["poses"]
    if not poses:
        return ""
    max_e = max(5.0, max(max(abs(p["raw_ex_mm"]), abs(p["raw_ey_mm"]), abs(p["cal_ex_mm"]), abs(p["cal_ey_mm"])) for p in poses) * 1.15)
    pad = 40
    size = min(width - 2 * pad, height - 2 * pad - 18)
    cx0 = width / 2.0
    cy0 = (height + 14) / 2.0
    scale = (size / 2.0) / max_e

    def tx(v: float) -> float:
        return cx0 + v * scale

    def ty(v: float) -> float:
        return cy0 - v * scale

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" xmlns="http://www.w3.org/2000/svg">']
    parts.append('<text x="16" y="18" fill="#e2e8f0" font-size="13" font-family="sans-serif">Hand-Eye Residuals [mm]: Raw (amber) → Calibrated (cyan)</text>')
    parts.append(f'<line x1="{cx0 - size/2:.1f}" y1="{cy0:.1f}" x2="{cx0 + size/2:.1f}" y2="{cy0:.1f}" stroke="#334155" stroke-width="1"/>')
    parts.append(f'<line x1="{cx0:.1f}" y1="{cy0 - size/2:.1f}" x2="{cx0:.1f}" y2="{cy0 + size/2:.1f}" stroke="#334155" stroke-width="1"/>')
    # 3 mm reference ring
    r3 = 3.0 * scale
    parts.append(f'<circle cx="{cx0:.1f}" cy="{cy0:.1f}" r="{r3:.1f}" fill="none" stroke="#34d399" stroke-width="1.2" stroke-dasharray="4,3"/>')

    for p in poses:
        parts.append(
            f'<line x1="{tx(p["raw_ex_mm"]):.1f}" y1="{ty(p["raw_ey_mm"]):.1f}" '
            f'x2="{tx(p["cal_ex_mm"]):.1f}" y2="{ty(p["cal_ey_mm"]):.1f}" stroke="#475569" stroke-width="1"/>'
        )
        parts.append(f'<circle cx="{tx(p["raw_ex_mm"]):.1f}" cy="{ty(p["raw_ey_mm"]):.1f}" r="2.8" fill="#f59e0b" fill-opacity="0.75"/>')
        stroke = "#e2e8f0" if p["split"] == "holdout" else "none"
        parts.append(f'<circle cx="{tx(p["cal_ex_mm"]):.1f}" cy="{ty(p["cal_ey_mm"]):.1f}" r="3.2" fill="#38bdf8" stroke="{stroke}" stroke-width="1"/>')
    parts.append(f'<text x="16" y="{height - 8}" fill="#94a3b8" font-size="11" font-family="sans-serif">Green dashed=3 mm gate · White ring=Holdout · Axis ±{max_e:.1f} mm</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def render_comparison_html(
    out_path: Path,
    results: Dict[str, Dict[str, Any]],
    candidate_json: Dict[str, Any],
    *,
    title: str = "Day-1 Reopen Calibration & Validation Report",
    rehearsal_accuracy: Optional[Dict[str, Any]] = None,
) -> None:
    """Render a self-contained HTML comparison report across all executed modules."""
    all_pass = bool(results) and all(r["gate_pass"] for r in results.values())
    status_cls = "pass" if all_pass else "fail"
    status_txt = "ALL MODULES PASS" if all_pass else "ACTION REQUIRED (SEE FAILED GATES)"

    cards: List[str] = []
    quality_rows: List[str] = []

    if "rolling" in results:
        r = results["rolling"]
        p, v, q = r["parameters"], r["validation"], r["data_quality"]
        badge = "PASS" if r["gate_pass"] else "FAIL"
        cards.append(
            f'<div class="card"><div class="lbl">1. Rolling Resistance [{badge}]</div>'
            f'<div class="val">a={p["rolling_decel_m_s2"]:.3f} m/s² (μ={p["rolling_mu"]:.4f})</div>'
            f'<div class="sub">Holdout stop RMSE {v["holdout_stop_rmse_mm"]:.1f} mm · p95 {v["holdout_stop_p95_mm"]:.1f} mm</div></div>'
        )
        quality_rows.append(
            f'<tr><td>Rolling Resistance</td><td>{q["raw_records"]}</td><td>{q["dropped_missing"]}</td>'
            f'<td>{q["rejected_outlier_samples"]}</td><td>{q["train_trials"]} / {q["holdout_trials"]}</td>'
            f'<td class="{"ok" if r["gate_pass"] else "ng"}">{badge}</td></tr>'
        )

    if "suction" in results:
        r = results["suction"]
        p, v, q = r["parameters"], r["validation"], r["data_quality"]
        badge = "PASS" if r["gate_pass"] else "FAIL"
        prec_s = "—" if v["safe_zone_90_precision"] is None else f"{v['safe_zone_90_precision']*100:.1f}%"
        cards.append(
            f'<div class="card"><div class="lbl">2. Suction Envelope [{badge}]</div>'
            f'<div class="val">r_safe90={p["r_safe_90_mm"]:.2f} mm (aniso {p["anisotropy_ratio"]:.2f})</div>'
            f'<div class="sub">Holdout acc {v["holdout_accuracy"]*100:.1f}% · Safe90 prec {prec_s}</div></div>'
        )
        quality_rows.append(
            f'<tr><td>Suction Envelope</td><td>{q["raw_records"]}</td><td>{q["dropped_missing"]}</td>'
            f'<td>{q["downweighted_label_outliers"]}</td><td>{q["train_trials"]} / {q["holdout_trials"]}</td>'
            f'<td class="{"ok" if r["gate_pass"] else "ng"}">{badge}</td></tr>'
        )

    if "gyro" in results:
        r = results["gyro"]
        p, v, q = r["parameters"], r["validation"], r["data_quality"]
        badge = "PASS" if r["gate_pass"] else "FAIL"
        cards.append(
            f'<div class="card"><div class="lbl">3. Gyro 180° Scale [{badge}]</div>'
            f'<div class="val">scale={p["scale_factor"]:.5f} · bias={p["bias_deg_s"]:+.3f}°/s</div>'
            f'<div class="sub">Holdout RMSE {v["raw_holdout_rmse_deg"]:.2f}° → {v["cal_holdout_rmse_deg"]:.2f}° · asym {p["asymmetry_pct"]:+.2f}%</div></div>'
        )
        quality_rows.append(
            f'<tr><td>Gyro 180° Scale</td><td>{q["raw_records"]}</td><td>{q["dropped_missing"]}</td>'
            f'<td>{q["rejected_spikes"]} spikes / {q["dropout_gaps"]} gaps</td><td>{q["train_turns"]} / {q["holdout_turns"]}</td>'
            f'<td class="{"ok" if r["gate_pass"] else "ng"}">{badge}</td></tr>'
        )

    if "hand_eye" in results:
        r = results["hand_eye"]
        p, v, q = r["parameters"], r["validation"], r["data_quality"]
        badge = "PASS" if r["gate_pass"] else "FAIL"
        cards.append(
            f'<div class="card"><div class="lbl">4. Hand-Eye Alignment [{badge}]</div>'
            f'<div class="val">RMSE {v["raw_holdout_rmse_mm"]:.2f} → {v["cal_holdout_rmse_mm"]:.2f} mm</div>'
            f'<div class="sub">Mount ({p["mount_offset_r_mm"]:+.1f}, {p["mount_offset_t_mm"]:+.1f}) mm · Δθ={p["theta_zero_offset_deg"]:+.2f}°</div></div>'
        )
        quality_rows.append(
            f'<tr><td>Hand-Eye Check</td><td>{q["raw_records"]}</td><td>{q["dropped_missing"]}</td>'
            f'<td>{q["downweighted_outlier_poses"]} poses</td><td>{q["train_poses"]} / {q["holdout_poses"]}</td>'
            f'<td class="{"ok" if r["gate_pass"] else "ng"}">{badge}</td></tr>'
        )

    plots_html: List[str] = []
    if "rolling" in results:
        plots_html.append('<div class="box">' + _svg_rolling(results["rolling"]) + "</div>")
    if "suction" in results or "hand_eye" in results:
        pair = []
        if "suction" in results:
            pair.append('<div class="box">' + _svg_suction(results["suction"]) + "</div>")
        if "hand_eye" in results:
            pair.append('<div class="box">' + _svg_hand_eye(results["hand_eye"]) + "</div>")
        plots_html.append('<div class="two-col">' + "".join(pair) + "</div>")
    if "gyro" in results:
        plots_html.append('<div class="box">' + _svg_gyro(results["gyro"]) + "</div>")

    rehearsal_section = ""
    if rehearsal_accuracy:
        acc_rows = []
        for mod, checks in rehearsal_accuracy.get("checks", {}).items():
            for name, info in checks.items():
                ok = "ok" if info["pass"] else "ng"
                acc_rows.append(
                    f"<tr><td>{html.escape(mod)}</td><td>{html.escape(name)}</td>"
                    f"<td>{info['truth']:.4f}</td><td>{info['estimated']:.4f}</td>"
                    f"<td>{info['abs_error']:.4f}</td><td>{info['tolerance']:.4f}</td>"
                    f'<td class="{ok}">{"PASS" if info["pass"] else "FAIL"}</td></tr>'
                )
        rehearsal_section = (
            '<div class="box"><h2>Synthetic Rehearsal Ground-Truth Recovery</h2>'
            "<table><thead><tr><th>Module</th><th>Parameter</th><th>Truth</th><th>Estimated</th>"
            "<th>Abs Error</th><th>Tolerance</th><th>Gate</th></tr></thead>"
            f'<tbody>{"".join(acc_rows)}</tbody></table></div>'
        )

    cand_pretty = html.escape(json.dumps(candidate_json, indent=2, ensure_ascii=False))

    doc = f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0; margin: 20px auto; max-width: 1020px; padding: 0 12px; }}
h1 {{ font-size: 21px; margin: 0 0 6px; }}
h2 {{ font-size: 15px; margin: 0 0 10px; color: #cbd5e1; }}
p {{ color: #94a3b8; font-size: 13px; margin: 0 0 14px; }}
.banner {{ padding: 10px 14px; border-radius: 8px; font-weight: 700; font-size: 13px; margin-bottom: 14px; }}
.banner.pass {{ background: #064e3b; border: 1px solid #10b981; color: #a7f3d0; }}
.banner.fail {{ background: #7f1d1d; border: 1px solid #ef4444; color: #fecaca; }}
.warn {{ background: #451a03; border: 1px solid #f59e0b; color: #fde68a; padding: 8px 12px; border-radius: 6px; font-size: 12px; margin-bottom: 14px; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(225px, 1fr)); gap: 10px; margin-bottom: 14px; }}
.two-col {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 12px; }}
.card {{ background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 11px 14px; }}
.card .lbl {{ font-size: 12px; color: #94a3b8; }}
.card .val {{ font-size: 16px; font-weight: 700; color: #38bdf8; margin-top: 3px; }}
.card .sub {{ font-size: 12px; color: #34d399; margin-top: 3px; }}
.box {{ background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 12px; margin-bottom: 14px; }}
table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
th, td {{ border-bottom: 1px solid #334155; padding: 6px 8px; text-align: right; }}
th:first-child, td:first-child, th:nth-child(2), td:nth-child(2) {{ text-align: left; }}
th {{ color: #94a3b8; }}
.ok {{ color: #34d399; font-weight: 700; }}
.ng {{ color: #f87171; font-weight: 700; }}
pre {{ background: #020617; border: 1px solid #334155; border-radius: 6px; padding: 10px; font-size: 12px; overflow-x: auto; color: #cbd5e1; }}
</style></head><body>
<h1>{html.escape(title)}</h1>
<p>One-shot offline identification &amp; holdout validation pipeline (tools/reopen_calib)</p>
<div class="banner {status_cls}">{status_txt}</div>
<div class="warn">CANDIDATE ONLY: This pipeline NEVER modifies config/robot_constants.json or config/camera_calibration.json automatically. Review holdout gates before manual promotion.</div>
<div class="grid">{"".join(cards)}</div>
{"".join(plots_html)}
<div class="box"><h2>Data Quality &amp; Anomaly Summary (TEST_POLICY.md)</h2>
<table><thead><tr><th>Module</th><th>Raw Records</th><th>Dropped Missing/NaN</th><th>Outliers / Glitches</th><th>Train / Holdout</th><th>Gate</th></tr></thead>
<tbody>{"".join(quality_rows)}</tbody></table></div>
{rehearsal_section}
<div class="box"><h2>Candidate Sim/Control Parameter Patch (candidate_sim_params.json)</h2>
<pre>{cand_pretty}</pre></div>
</body></html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8")
