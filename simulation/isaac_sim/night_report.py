"""Build a short visual nightly brief and a reproducible Markdown evidence record."""
from datetime import datetime
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
from urllib.error import URLError

from overnight_review import ask
from night_resources import save


def read(path):
    return json.loads(path.read_text())


def atomic(path, text):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text)
    temp.replace(path)


def comparisons(summary, probes):
    rows = []
    for label, data in [("予定試験", summary), *((f"追加{i}", p["result"]) for i, p in enumerate(probes, 1))]:
        for case in data.get("cases", []):
            if "off" not in case or "on" not in case:
                continue
            title = f"{label}　{case['speed_m_s']:+g} m/s・{case['angle_deg']:+g}°・ゲイン{data.get('lateral_gain', .7):g}"
            for metric, label, unit, scale in [("peak_lateral_m", "ピーク横ずれ", "mm", 1000),
                                              ("peak_estimation_error_m", "推定誤差ピーク", "mm", 1000),
                                              ("crossings", "基準線交差", "回", 1)]:
                rows.append((title, label,
                             unit, case["off"][metric]*scale, case["on"][metric]*scale))
    aggregate = {(r["profile"], r["rpm"], r["direction"]): r for r in summary.get("by_direction_rpm", [])}
    for (profile, rpm, direction), row in aggregate.items():
        if not profile.endswith("_stock"):
            continue
        other = aggregate.get((profile.replace("_stock", "_steer"), rpm, direction))
        if other:
            title = f"{rpm} rpm・{'前進' if direction == 1 else '後退'}・{profile.split('_')[0]}"
            for metric, label, unit, scale in [("mean_peak_lateral_cm", "平均ピーク横ずれ", "mm", 10),
                                              ("mean_peak_yaw_deg", "平均ピークヨー", "°", 1)]:
                rows.append((title, label, unit, row[metric]*scale, other[metric]*scale))
    return rows


def generate(directory, output, cutoff=False):
    output.mkdir(parents=True, exist_ok=True)
    summary_path = directory / "summary.json"
    summary = read(summary_path) if summary_path.exists() else {"status": "no_summary"}
    journal = directory / "monitor.jsonl"
    reviews = [json.loads(line) for line in journal.read_text().splitlines() if line] if journal.exists() else []
    probes = []
    for plan in sorted(directory.glob("api-probes/round-*/plan.json")):
        result = plan.with_name("summary.json")
        probes.append(dict(plan=read(plan), result=read(result) if result.exists() else {},
                           source=str(plan.parent.relative_to(directory))))
    inputs = {"summary": summary, "probes": probes, "reviews": reviews, "cutoff": cutoff}
    for name in ("parallel.json", "lab.json", "resources.json", "resource-check.json", "ground-launch/result.json", "matched-departure/comparison.json"):
        if (directory / name).is_file():
            inputs[name] = read(directory / name)
    fingerprint = sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    state = output / "state.json"
    version = sha256(Path(__file__).read_bytes()).hexdigest()
    if (state.exists() and read(state) == {"digest": fingerprint, "renderer": version, "ai": True}
            and all((output / name).exists() for name in ("index.html", "evidence.md"))):
        return
    rows = comparisons(summary, probes)
    brief = {"experiment": f"予定試験 {summary.get('completed_runs', 0)}走、追加比較 {len(probes)}組を記録。",
             "finding": "下表に基準設定と候補設定の実測値を示す。" if rows else "比較可能な組はまだない。",
             "next": "詳細記録の試験状態と未完了条件を確認する。"}
    analysis = "API所見未取得。実測値と判断履歴は以下を参照。"
    ai = False
    if os.getenv("OPENAI_API_KEY"):
        fields = [*brief, "analysis"]
        schema = {"type": "object", "properties": {k: {"type": "string"} for k in fields},
                  "required": fields, "additionalProperties": False}
        try:
            opinion = json.loads(ask(os.environ["OPENAI_API_KEY"],
                "夜間シムの技術編集者。experiment・finding・nextは人向け日本語各80字以内。"
                "改善と悪化（なければ観測範囲で明記）、条件、代償、次の一手を具体的に。"
                "analysisは後続AI用に、仮説と反証・検証限界・再試験条件を整理。未実施と測定を区別。"
                "実測表は条件・指標・単位・基準・候補の順。", {
                    "status": summary["status"], "backend": summary.get("backend"), "scheduled_runs": summary.get("completed_runs", 0),
                    "rows": rows, "probes": probes, "resource_check": inputs.get("resource-check.json"), "latest_review": reviews[-1] if reviews else {},
                    "sweep": summary.get("sweep"), "randomized": summary.get("randomized"), "ground_launch": inputs.get("ground-launch/result.json"),
                    "conditions": summary.get("cases", []), "departure": inputs.get("matched-departure/comparison.json")
                }, schema))
            analysis = opinion.pop("analysis")
            brief = opinion
            ai = True
        except (URLError, OSError, ValueError, KeyError):
            pass
    title = f"{output.name} 夜間シム試験"
    relative = os.path.relpath(directory, output)
    markdown = [f"# {title}", f"状態 `{summary['status']}`。元ログ [{directory.name}]({relative}/)。",
                "## 解釈と次の実験", analysis, "## 比較表",
                "|条件|指標|単位|基準|候補|候補−基準|\n|---|---|---|---:|---:|---:|"]
    markdown += [f"|{t}|{m}|{u}|{a:.4f}|{b:.4f}|{b-a:+.4f}|" for t,m,u,a,b in rows]
    if "sweep" in summary:
        markdown.append(f"速度・角度・摩擦の[条件別指標と波形]({relative}/sweep/)。各ブロック内で同じレーンのゲイン0と比較。")
    if "randomized" in summary:
        markdown.append(f"[ドメインランダム化の乱数seed・条件・各走波形]({relative}/randomized/)。床と受動輪の摩擦を別々に標本化し、各レーンの速度・初期角を固定してゲイン間を比較。")
    markdown.append("## 追加実験の履歴")
    for i, probe in enumerate(probes, 1):
        plan = probe["plan"]
        markdown.extend([f"### 実験 {i}（{plan['choice']}）", plan["hypothesis"],
                         "事前予測　" + plan["prediction"],
                         f"[条件・結果・波形の保存先]({relative}/{probe['source']}/)"])
    markdown.append("## 並列数の判断履歴")
    for review in reviews:
        decision = review.get("worker_decision")
        if decision:
            markdown.append(f"- {review['at']}　実行中 {review['resources']['active']} → "
                            f"要求 {decision['workers']}。{decision['reason']} 次の確認　{decision['next_check']}")
    markdown += ["## 機械可読の試験条件と全測定値",
                 "summary は予定試験、probes は独立した追加比較。各追加比較の source にOFF/ONの時系列がある。",
                 "```json\n" + json.dumps(inputs, ensure_ascii=False, indent=2) + "\n```"]
    atomic(output / "evidence.md", "\n\n".join(markdown) + "\n")
    # Keep favorable and unfavorable cases for each metric; never rank across different units.
    selected = []
    for metric in dict.fromkeys(row[1] for row in rows):
        group = sorted((r for r in rows if r[1] == metric), key=lambda r: r[4]-r[3])
        selected.append(group[0])
        if group[-1][4]-group[-1][3] != group[0][4]-group[0][3]:
            selected.append(group[-1])
    table = []
    for title_case, metric, unit, a, b in selected:
        delta = b-a
        kind = "better" if delta < 0 else "worse" if delta > 0 else ""
        scale = max(a, b, 1e-9)
        bars = "".join(f'<i class="{c}" style="width:{100*v/scale:.1f}%"></i>' for c,v in (("base",a),("candidate",b)))
        precision = 0 if unit == "回" else 2
        table.append(f'<tr><td>{escape(title_case)}<small>{metric}</small></td><td>{bars}</td>'
                     f'<td>{a:.{precision}f} → {b:.{precision}f} {unit}</td><td class="{kind}">{delta:+.{precision}f} {unit}</td></tr>')
    if not table:
        table.append('<tr><td colspan="4">完了した対比較はありません。</td></tr>')
    hardware = inputs.get("resources.json")
    resource_text = (f"<p>並列数　開始 {inputs.get('parallel.json', {}).get('workers', '不明')}、"
                     f"最終サンプル {hardware['active']}、設定上限 {hardware['maximum']}。</p>"
                     if hardware else "")
    for key, heading in (("sweep", "速度・初期角・床摩擦の比較"), ("randomized", "ドメインランダム化")):
        sweep = summary.get(key)
        if not sweep:
            continue
        resource_text += (f"<h2>{heading}</h2><p>{sweep['completed_runs']}走、"
                          f"観測条件による除外 {sweep['skipped_runs']}走。ピーク横ずれが補正OFFより"
                          f"減少 {sweep['improved']}件、増加 {sweep['worsened']}件、同値 {sweep['equal']}件。</p>")
        if "lanes_per_worker" in sweep:
            remaining = sweep["planned_runs"]-sweep["completed_runs"]-sweep["skipped_runs"]
            resource_text += (f"<p>並列設定 {sweep['workers']}プロセス × {sweep['lanes_per_worker']}レーン。"
                              f"集計時点の実績 {sweep.get('runs_per_hour', 0)}走/時、未実行枠 {remaining}走。"
                              + ("時間枠の終了に合わせて集計。" if sweep.get("time_limited") else "") + "</p>")
        if sweep.get("worker_warning"):
            resource_text += "<p>副プロセス停止後、確定済みの結果から集計しました。</p>"
        if sweep.get("by_gain"):
            resource_text += "<table><tr><th>ゲイン</th><th>比較組数</th><th>横ずれ平均差</th><th>悪化件数</th></tr>"
            for gain, group in sorted(sweep["by_gain"].items()):
                resource_text += (f"<tr><td>{escape(gain)}</td><td>{group['pairs']}</td>"
                                  f"<td>{group['mean_change_mm']:+.2f} mm</td><td>{group['worsened']}</td></tr>")
            resource_text += "</table>"
        for key, label in (("minimum_change", "最小差"), ("maximum_change", "最大差")):
            if key in sweep:
                c = sweep[key]
                domain = (f"、受動輪摩擦{c['roller_mu']:.3f}、seed {c['seed']}・レーン{c['lane']}"
                          if c.get("seed") is not None else "")
                resource_text += (f"<p>{label} {c['delta_mm']:+.2f} mm　{c['speed_m_s']:+.3f} m/s、"
                                  f"{c['angle_deg']:+.2f}°、床摩擦{c['friction']:.3f}、ゲイン{c['gain']}{domain}</p>")
    check = inputs.get("resource-check.json")
    if check:
        decisions = " → ".join(str(n) for n in check["worker_targets"])
        resource_text += f"<p>別試験の並列数　{decisions}。完了 {check['runs']}走。</p>"
    launch = inputs.get("ground-launch/result.json")
    if launch and launch.get("status") == "completed":
        m = launch["metrics"]
        resource_text += ("<h2>実機100 rpmログの発進照合</h2>"
                          f"<p>検証3走目の発進ピーク平均絶対誤差　既存 {m['baseline_peak_mae_rpm']:.1f} → "
                          f"再同定 {m['fitted_peak_mae_rpm']:.1f} rpm。2走の応答範囲内は "
                          f"{m['covered_peaks']}/{m['total_peaks']}件。"
                          f"区間変位モデルとLiDARの前後平均絶対差 {m['model_lidar_x_mae_mm']:.1f} mm。</p>")
    elif launch:
        resource_text += "<p>実機100 rpmログの発進照合は未完了。</p>"
    backend = escape(str(summary.get("backend", "")))
    html = f"""<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>
body{{max-width:860px;margin:3rem auto;padding:0 1rem;font:16px/1.65 system-ui;color:#182b35}}
h1{{font-size:1.75rem}}h2{{font-size:1.15rem;margin-top:1.8rem}}small,i{{display:block}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:.5em;border-bottom:1px solid #ccd7dc}}
td:nth-child(2){{width:16%}}i{{height:7px;margin:3px 0}}.base{{background:#91a5b1}}.candidate{{background:#28648a}}
.better{{color:#146648}}.worse{{color:#a53023}}a{{color:#125680}}</style>
<h1>{title}</h1><p>{escape(brief['experiment'])}</p>
<h2>改善・悪化</h2><p>{escape(brief['finding'])}</p>
<table><tr><th>条件・指標</th><th>基準／候補</th><th>実測値</th><th>差</th></tr>{''.join(table)}</table>
<small>各指標で差の最小・最大を掲載。棒の長さは行内で比較。全条件は詳細記録へ。</small>
{resource_text}<h2>次に試すこと</h2><p>{escape(brief['next'])}</p>
<p>試験状態 <code>{escape(summary['status'])}</code>　{backend}　<a href="evidence.md">AI向け詳細記録・元データ</a></p></html>"""
    atomic(output / "index.html", html)
    save(state, {"digest": fingerprint, "renderer": version, "ai": ai})


def nightly(directory, cutoff=False):
    match = re.fullmatch(r"straight-f405(?:-lab)?-(\d{8})-night", directory.name)
    if not match:
        return
    date = datetime.strptime(match[1], "%Y%m%d").date()
    index = Path(__file__).resolve().parents[2] / "output/sim-review"
    output = index / "nightly" / date.isoformat()
    generate(directory, output, cutoff)
    line = (f"- [{date} 夜間シム](nightly/{date}/index.html)・[AI向け詳細](nightly/{date}/evidence.md)"
            "　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。")
    catalog = index / "README.md"
    if line not in catalog.read_text():
        with catalog.open("a") as stream:
            stream.write("\n" + line + "\n")
