"""Generate side-by-side comparison videos (.mp4), results.json, and interactive index.html."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np


def _court_to_px(xy: np.ndarray, ox: int, oy: int, scale: float) -> tuple[int, int]:
    # Court X in [0, 2.0], Y in [0, 3.45]; map +X right, +Y up
    px = int(round(ox + xy[0] * scale))
    py = int(round(oy - xy[1] * scale))
    return px, py


def _draw_panel(
    canvas: np.ndarray,
    x0: int,
    w: int,
    h: int,
    title: str,
    frame: dict,
    res: dict,
    cam_img: np.ndarray | None,
    accent: tuple[int, int, int],
):
    # Background
    cv2.rectangle(canvas, (x0, 0), (x0 + w, h), (22, 24, 30), -1)
    # Header bar
    cv2.rectangle(canvas, (x0, 0), (x0 + w, 54), (34, 38, 48), -1)
    cv2.putText(canvas, title, (x0 + 16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (245, 247, 250), 2, cv2.LINE_AA)

    # Status badge
    ok = bool(res.get("success"))
    phase = str(frame.get("phase", ""))
    badge_txt = f"{'PASS' if ok else 'FAIL'} | {phase}"
    badge_col = (60, 175, 95) if ok else (70, 75, 210)
    cv2.rectangle(canvas, (x0 + w - 210, 12), (x0 + w - 14, 42), badge_col, -1)
    cv2.putText(canvas, badge_txt, (x0 + w - 200, 33), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 1, cv2.LINE_AA)

    # Top-down court panel on left side of this half
    scale = 170.0
    ox = x0 + 30
    oy = 665
    # Court outline (2.0 x 3.45 m)
    p_tl = _court_to_px(np.array([0.0, 3.45]), ox, oy, scale)
    p_br = _court_to_px(np.array([2.0, 0.0]), ox, oy, scale)
    cv2.rectangle(canvas, p_tl, p_br, (45, 50, 62), -1)
    cv2.rectangle(canvas, p_tl, p_br, (130, 140, 160), 2)
    # Trench entrance marker at y ~ 2.65..3.35, x ~ 1.95..2.0
    t_tl = _court_to_px(np.array([1.92, 3.35]), ox, oy, scale)
    t_br = _court_to_px(np.array([2.0, 2.55]), ox, oy, scale)
    cv2.rectangle(canvas, t_tl, t_br, (90, 150, 210), 2)

    # Draw balls
    balls = frame.get("balls", [])
    for bi, b in enumerate(balls):
        bp = _court_to_px(np.array(b[:2]), ox, oy, scale)
        col = (70, 90, 240) if bi < 3 else (110, 115, 130)
        rad = 6 if bi < 3 else 4
        cv2.circle(canvas, bp, rad, col, -1, cv2.LINE_AA)

    # Draw robot chassis + heading + tip
    pose = frame.get("pose", [1.0, 2.0, 0.0])
    tip = frame.get("tip", [1.0, 2.0, 0.1])
    rp = _court_to_px(np.array(pose[:2]), ox, oy, scale)
    tp = _court_to_px(np.array(tip[:2]), ox, oy, scale)
    yaw = float(pose[2])
    r_px = int(0.32 * scale)
    cv2.circle(canvas, rp, r_px, accent, 2, cv2.LINE_AA)
    hx = int(round(rp[0] + r_px * np.cos(yaw)))
    hy = int(round(rp[1] - r_px * np.sin(yaw)))
    cv2.line(canvas, rp, (hx, hy), (235, 235, 235), 2, cv2.LINE_AA)
    cv2.line(canvas, rp, tp, (250, 210, 80), 2, cv2.LINE_AA)
    cv2.circle(canvas, tp, 5, (80, 240, 240), -1, cv2.LINE_AA)

    # Estimate marker if active
    est = frame.get("estimate")
    if est is not None:
        ep = _court_to_px(np.array(est), ox, oy, scale)
        cv2.drawMarker(canvas, ep, (80, 255, 120), cv2.MARKER_CROSS, 12, 2)

    # Right column inside half: Wrist synthetic RGB camera + telemetry
    rx = x0 + 390
    ry = 76
    cam_w, cam_h = 232, 174
    cv2.rectangle(canvas, (rx - 2, ry - 2), (rx + cam_w + 2, ry + cam_h + 2), (90, 95, 110), 1)
    if cam_img is not None:
        resized = cv2.resize(cam_img, (cam_w, cam_h), interpolation=cv2.INTER_AREA)
        canvas[ry : ry + cam_h, rx : rx + cam_w] = resized
    else:
        cv2.rectangle(canvas, (rx, ry), (rx + cam_w, ry + cam_h), (30, 32, 38), -1)
        cv2.putText(canvas, "Camera Standby", (rx + 42, ry + 92), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (140, 145, 160), 1, cv2.LINE_AA)
    cv2.putText(canvas, "Synthetic Wrist RGB", (rx, ry - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (190, 200, 215), 1, cv2.LINE_AA)

    # Telemetry box
    ty = ry + cam_h + 30
    vel = frame.get("velocity", [0, 0, 0])
    v_body = float(np.hypot(vel[0], vel[1])) * 1000.0
    v_ball_vec = frame.get("velocity_ball", [0, 0, 0])
    v_ball = float(np.hypot(v_ball_vec[0], v_ball_vec[1])) * 1000.0
    lines = [
        f"t_local : {frame.get('t', 0.0):6.2f} s",
        f"Phase   : {phase}",
        f"Held    : {bool(frame.get('held', False))}",
        f"Target  : {res.get('target') or '-'}",
        f"V_body  : {v_body:6.1f} mm/s",
        f"V_ball  : {v_ball:6.1f} mm/s",
        f"Tip Z   : {tip[2]*1000.0:6.1f} mm",
        "--- Trial Summary ---",
        f"Contact : {res.get('contact_error_mm', float('nan')):.2f} mm" if res.get("contact_error_mm") is not None else "Contact : -",
        f"Peak Err: {res.get('peak_error_mm', 0.0):.2f} mm",
        f"Lift Drf: {res.get('peak_lift_drift_mm', 0.0):.2f} mm (<5.0)",
        f"Reason  : {res.get('reason') or 'none'}",
    ]
    for k, line in enumerate(lines):
        col = (180, 220, 255) if line.startswith("---") else (225, 230, 240)
        cv2.putText(canvas, line, (rx, ty + k * 24), cv2.FONT_HERSHEY_SIMPLEX, 0.47, col, 1, cv2.LINE_AA)


def render_paired_video(
    rule_dir: Path,
    rl_dir: Path,
    out_mp4: Path,
    *,
    title_left: str = "Rule-Based (Adaptive+Prior+EarlyCam)",
    title_right: str = "DR-PPO (Selected Policy)",
    fps: int = 30,
) -> dict:
    """Render side-by-side 1280x720 H.264 MP4 and decode-verify every frame with ffmpeg."""
    tr_l = json.loads((rule_dir / "intercept.json").read_text())
    tr_r = json.loads((rl_dir / "intercept.json").read_text())
    frames_l, frames_r = tr_l["frames"], tr_r["frames"]
    res_l, res_r = tr_l["result"], tr_r["result"]

    def _cam_index(tr: dict, base_dir: Path):
        out = []
        for c in tr.get("camera", []):
            fn = c.get("file")
            if fn:
                p = base_dir / "eye/images" / fn
                if p.is_file():
                    out.append((float(c["t"]), p))
        return out

    cams_l = _cam_index(tr_l, rule_dir)
    cams_r = _cam_index(tr_r, rl_dir)
    t_end = max(frames_l[-1]["t"], frames_r[-1]["t"])
    n_frames = int(np.ceil(t_end * fps)) + 1

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        "1280x720",
        "-pix_fmt",
        "bgr24",
        "-r",
        str(fps),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "20",
        "-preset",
        "medium",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def _frame_at(frames: list[dict], t: float) -> dict:
        idx = min(len(frames) - 1, max(0, int(round(t * 100))))
        return frames[idx]

    def _cam_at(cams: list[tuple[float, Path]], t: float, cache: dict):
        chosen = None
        for ct, p in cams:
            if ct <= t + 1e-6:
                chosen = p
            else:
                break
        if chosen is None:
            return None
        if chosen not in cache:
            cache.clear()
            cache[chosen] = cv2.imread(str(chosen))
        return cache[chosen]

    cache_l, cache_r = {}, {}
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for fi in range(n_frames):
        t = fi / fps
        fl = _frame_at(frames_l, t)
        fr = _frame_at(frames_r, t)
        _draw_panel(canvas, 0, 640, 720, title_left, fl, res_l, _cam_at(cams_l, t, cache_l), (95, 175, 255))
        _draw_panel(canvas, 640, 640, 720, title_right, fr, res_r, _cam_at(cams_r, t, cache_r), (110, 235, 145))
        cv2.line(canvas, (640, 0), (640, 720), (100, 108, 125), 2)
        proc.stdin.write(canvas.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg encoding failed with rc={rc}")

    # Full-frame decode verification
    chk = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(out_mp4), "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if chk.returncode != 0 or chk.stderr.strip():
        raise RuntimeError(f"ffmpeg decode verification failed: {chk.stderr}")
    return {
        "file": out_mp4.name,
        "frames": n_frames,
        "duration_s": round(t_end, 2),
        "bytes": out_mp4.stat().st_size,
        "decode_verified": True,
    }


def write_html(out_dir: Path, results: dict, videos: list[dict]) -> Path:
    """Generate a self-contained interactive comparison index.html."""
    data_json = json.dumps(results, ensure_ascii=False)
    vids_json = json.dumps(videos, ensure_ascii=False)
    html = f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DR-PPO vs ルールベース 走行回収対決 (2026-12-28)</title>
<style>
  :root {{ --bg:#0f1218; --card:#171c26; --fg:#e8edf5; --muted:#9aa6ba; --acc:#4ade80; --rule:#60a5fa; --warn:#f87171; --border:#273042; }}
  body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--fg); line-height:1.55; }}
  main {{ max-width:1180px; margin:0 auto; padding:24px; }}
  h1,h2,h3 {{ margin-top:0; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:16px; margin:16px 0 24px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; }}
  .kpi {{ font-size:1.7rem; font-weight:700; margin:4px 0; }}
  .sub {{ color:var(--muted); font-size:0.9rem; }}
  table {{ width:100%; border-collapse:collapse; margin:12px 0 24px; font-size:0.92rem; }}
  th,td {{ border-bottom:1px solid var(--border); padding:8px 10px; text-align:right; }}
  th:first-child, td:first-child {{ text-align:left; }}
  th {{ color:var(--muted); font-weight:600; }}
  .tabs {{ display:flex; gap:8px; margin-bottom:12px; flex-wrap:wrap; }}
  button {{ background:#222a3a; color:var(--fg); border:1px solid var(--border); border-radius:8px; padding:8px 14px; cursor:pointer; font-size:0.9rem; }}
  button.active {{ background:#2c3a54; border-color:var(--acc); color:#fff; }}
  video {{ width:100%; border-radius:10px; border:1px solid var(--border); background:#000; }}
  .bar-wrap {{ display:flex; align-items:center; gap:8px; margin:6px 0; }}
  .bar-label {{ width:180px; font-size:0.88rem; color:var(--muted); }}
  .bar-track {{ flex:1; height:18px; background:#202736; border-radius:9px; overflow:hidden; }}
  .bar-fill {{ height:100%; border-radius:9px; }}
</style>
</head>
<body>
<main>
  <h1>ドメインランダム化 PPO vs ルールベース 走行回収対決</h1>
  <p class="sub">開発288条件＋ドメインランダム化（実測LiDAR揺れ・合成AR(1)揺れ・転がり抵抗ばらつき・遅延・車体揺れ）で3シード学習し、未使用ホールドアウト288条件と3輪駆動＋合成RGB物理シムで公平に対決。</p>

  <div class="grid" id="kpis"></div>

  <div class="card">
    <h2>未使用ホールドアウト 288 条件 対決結果</h2>
    <div class="tabs">
      <button class="active" onclick="showCond('recorded', this)">実測LiDAR揺れ (288件)</button>
      <button onclick="showCond('normal', this)">通常観測 (288件)</button>
    </div>
    <div id="bars"></div>
    <table id="holdout-table"></table>
    <div id="paired-summary" class="sub"></div>
  </div>

  <div class="card" style="margin-top:20px;">
    <h2>3輪駆動＋合成RGB 物理シム（Isaac Sim）ペア比較</h2>
    <table id="physics-table"></table>
    <div class="tabs" id="video-tabs"></div>
    <video id="player" controls playsinline></video>
    <p id="video-meta" class="sub"></p>
  </div>
</main>
<script>
const R = {data_json};
const V = {vids_json};
const sel = R.holdout.selected_rl_key;

function renderKPIs() {{
  const norm = R.holdout.conditions.normal;
  const rec = R.holdout.conditions.recorded;
  const items = [
    ["通常ホールドアウト (288)", `${{norm.methods[sel].held}} vs ${{norm.methods.rule_adaptive.held}}`, `DR-PPO (動球 ${{norm.methods[sel].moving}}) vs ルール (動球 ${{norm.methods.rule_adaptive.moving}})`],
    ["実測揺れホールドアウト (288)", `${{rec.methods[sel].held}} vs ${{rec.methods.rule_combined.held}}`, `DR-PPO (動球 ${{rec.methods[sel].moving}}) vs ルール併用 (動球 ${{rec.methods.rule_combined.moving}})`],
    ["ペア勝敗 (実測揺れ)", `+${{rec.paired_vs_combined.won}} / -${{rec.paired_vs_combined.lost}}`, `純増 ${{rec.paired_vs_combined.net >= 0 ? '+' : ''}}${{rec.paired_vs_combined.net}} 件 (同一シード・同一揺れ)`],
    ["3輪RGB物理シム", `${{R.physics.filter(p => p.rl.success).length}}/${{R.physics.length}} 合格`, `最大持ち上げずれ ${{Math.max(...R.physics.map(p => p.rl.peak_lift_drift_mm || 0)).toFixed(2)}} mm (< 5.0 mm)`]
  ];
  document.getElementById("kpis").innerHTML = items.map(([t,v,s]) =>
    `<div class="card"><div class="sub">${{t}}</div><div class="kpi">${{v}}</div><div class="sub">${{s}}</div></div>`
  ).join("");
}}

function showCond(cond, btn) {{
  document.querySelectorAll(".tabs button").forEach(b => {{ if (b.parentElement === btn.parentElement) b.classList.remove("active"); }});
  btn.classList.add("active");
  const c = R.holdout.conditions[cond];
  const rows = [
    ["ルール: 広域探索 (adaptive)", c.methods.rule_adaptive, "var(--rule)"],
    ["ルール: 併用 (prior+early)", c.methods.rule_combined, "#818cf8"],
    [`DR-PPO 最良 (${{sel}})`, c.methods[sel], "var(--acc)"],
  ];
  for (const k of Object.keys(c.methods)) {{
    if (k.startsWith("rl_") && k !== sel) rows.push([`DR-PPO (${{k}})`, c.methods[k], "#22c55e"]);
  }}
  document.getElementById("bars").innerHTML = rows.map(([name, m, col]) => `
    <div class="bar-wrap">
      <div class="bar-label">${{name}}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${{(m.held/288*100).toFixed(1)}}%;background:${{col}}"></div></div>
      <div style="width:110px;text-align:right;font-size:0.88rem">${{m.held}}/288 (動球 ${{m.moving}})</div>
    </div>`).join("");
  document.getElementById("holdout-table").innerHTML = `
    <thead><tr><th>方式</th><th>保持進入</th><th>うち動球</th><th>停止球</th><th>直行</th><th>安全中止</th><th>着座ずれ中央値</th><th>最大ずれ中央値</th></tr></thead>
    <tbody>${{rows.map(([name, m]) => `<tr>
      <td>${{name}}</td><td><b>${{m.held}}</b></td><td>${{m.moving}}</td><td>${{m.still}}</td>
      <td>${{m.bypassed}}</td><td>${{m.safety_aborts}}</td>
      <td>${{m.contact_error_mm_p50_p90_max ? m.contact_error_mm_p50_p90_max[0].toFixed(2)+' mm' : '-'}}</td>
      <td>${{m.peak_error_mm_p50_p90_max ? m.peak_error_mm_p50_p90_max[0].toFixed(2)+' mm' : '-'}}</td>
    </tr>`).join("")}}</tbody>`;
  const p = c.paired_vs_primary;
  document.getElementById("paired-summary").textContent =
    `ペア比較 (${{sel}} vs ${{p.baseline_key}}): 新規成功 +${{p.won}} 件 / 悪化 -${{p.lost}} 件 (純増 ${{p.net >= 0 ? '+' : ''}}${{p.net}} 件) | 3シード統計: 保持 ${{c.rl_multi_seed_stats.held_mean}} ± ${{c.rl_multi_seed_stats.held_std}}, 動球 ${{c.rl_multi_seed_stats.moving_mean}} ± ${{c.rl_multi_seed_stats.moving_std}}`;
}}

function renderPhysics() {{
  document.getElementById("physics-table").innerHTML = `
    <thead><tr><th>条件</th><th>色</th><th>ルール結果</th><th>ルール着座/持上ずれ</th><th>DR-PPO結果</th><th>DR-PPO着座/持上ずれ</th><th>DR-PPO球速</th></tr></thead>
    <tbody>${{R.physics.map(p => `<tr>
      <td>${{p.label}}</td><td>${{p.blue ? '青' : '赤'}}</td>
      <td>${{p.rule.success ? '合格' : (p.rule.reason || p.rule.final)}}</td>
      <td>${{p.rule.contact_error_mm != null ? p.rule.contact_error_mm.toFixed(2) : '-'}} / ${{(p.rule.peak_lift_drift_mm||0).toFixed(2)}} mm</td>
      <td><b>${{p.rl.success ? '合格' : (p.rl.reason || p.rl.final)}}</b></td>
      <td>${{p.rl.contact_error_mm != null ? p.rl.contact_error_mm.toFixed(2) : '-'}} / ${{(p.rl.peak_lift_drift_mm||0).toFixed(2)}} mm</td>
      <td>${{p.rl.contact_ball_m_s != null ? (p.rl.contact_ball_m_s*1000).toFixed(1)+' mm/s' : '-'}}</td>
    </tr>`).join("")}}</tbody>`;
  const vt = document.getElementById("video-tabs");
  vt.innerHTML = V.map((v, i) => `<button class="${{i===0?'active':''}}" onclick="selectVideo(${{i}}, this)">${{v.title}}</button>`).join("");
  if (V.length) selectVideo(0, vt.children[0]);
}}

function selectVideo(i, btn) {{
  document.querySelectorAll("#video-tabs button").forEach(b => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  const v = V[i];
  const pl = document.getElementById("player");
  pl.src = v.file;
  document.getElementById("video-meta").textContent = `${{v.file}} — ${{v.duration_s}} 秒 (${{v.frames}} フレーム, ffmpeg全フレームデコード検証済み)`;
}}

renderKPIs();
showCond("recorded", document.querySelector(".tabs button"));
renderPhysics();
</script>
</body>
</html>
"""
    path = out_dir / "index.html"
    path.write_text(html)
    return path
