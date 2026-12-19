"""Build a short visual nightly brief and a reproducible Markdown evidence record."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
from urllib.error import URLError

from overnight_review import ask
from course_evidence import review_cycle, review_snapshot
from night_resources import save


def read(path):
    return json.loads(path.read_text())


def atomic(path, text):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text)
    temp.replace(path)


def comparisons(summary, probes):
    rows = []
    course = summary.get("course_comparison", {})
    for label, title in (("fixed_course", "コース方位補正"), ("cross_track", "方位＋横位置補正")):
        for direction, direction_label in (("forward", "前進"), ("reverse", "後退")):
            baseline = course.get("current", {}).get(direction, {}).get("mean", {})
            candidate = course.get(label, {}).get(direction, {}).get("mean", {})
            for metric, name, unit, scale in (
                ("peak_lateral_m", "平均ピーク横ずれ", "mm", 1000),
                ("cross_track_rms_m", "平均横ずれRMS", "mm", 1000),
                ("stop_error_m", "平均停止誤差", "mm", 1000),
            ):
                if metric in baseline and metric in candidate:
                    rows.append((f"{summary['rpm']} rpm・{direction_label}・{title}",
                                 name, unit, baseline[metric]*scale, candidate[metric]*scale))
    for probe in probes:
        result = probe["result"]
        if not result.get("probe") or result["status"] != "completed":
            continue
        direction, gain = result["probe"].split("/")
        direction_label = "前進" if direction == "forward" else "後退"
        course = result["course_comparison"]
        incumbent = result.get("reference_gains", (25, 25))[int(direction == "reverse")]
        phase = "独立検証" if result.get("validation") else "探索"
        for label, reference in (("fixed_course", 0), ("cross_track", incumbent)):
            if float(gain) == reference:
                continue
            baseline, candidate = (course[arm][direction] for arm in (label, "probe"))
            if baseline["failures"] or candidate["failures"]:
                continue
            for metric, title, unit, scale in (
                ("peak_lateral_m", "平均ピーク横ずれ", "mm", 1000),
                ("cross_track_rms_m", "平均横ずれRMS", "mm", 1000),
                ("stop_error_m", "平均停止誤差", "mm", 1000),
                ("peak_wheel_rpm", "平均ピーク輪速", "rpm", 1),
            ):
                condition = f"{phase} {result['rpm']} rpm・{direction_label}・{reference:g}→{gain}°/m"
                rows.append((condition, title, unit, baseline["mean"][metric]*scale,
                             candidate["mean"][metric]*scale))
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
    if summary.get("profile") == "f405_validation":
        for route, group in summary["comparison"].items():
            if not group["pairs"]:
                continue
            arms = group["arms"]
            for arm in ("176", "177"):
                title = f"{route}・#{arm}（共通完走 {group['common_success']}/{group['pairs']}）"
                for key, label, unit in (
                    ("stops", "停止・未収束", "回"), ("settle_timeouts", "うち終端時間切れ", "回"),
                    ("worst_rpm", "最大輪速", "rpm"),
                    ("cross_rms_mm", "横ずれRMS", "mm"), ("cross_peak_mm", "平均ピーク横ずれ", "mm"),
                    ("xy_rms_mm", "位置RMS", "mm"), ("end_mm", "終点誤差", "mm"),
                    ("odom_peak_mm", "平均ピーク推定誤差", "mm"), ("yaw_peak_deg", "平均ピークヨー", "°"),
                    ("progress_pct", "計画進捗", "%"), ("first2_cross_rms_mm", "開始2秒の横ずれRMS", "mm"),
                    ("wheel_cruise_s", "3輪の900 rpm維持時間", "秒"),
                    ("cruise_s", "巡航維持時間", "秒")):
                    if key in arms[arm]:
                        rows.append((title, label, unit, arms["current"][key], arms[arm][key]))
        return rows
    if summary.get("task_id") == "curve_tracking":
        base_m = (summary.get("baseline") or {}).get("metrics") or {}
        best_m = (summary.get("best") or {}).get("metrics") or {}
        curve_metrics = (
            ("mean_xy_rms_mm", "平均位置RMS誤差", "mm"),
            ("mean_xy_peak_mm", "平均位置ピーク誤差", "mm"),
            ("mean_yaw_rms_deg", "平均ヨーRMS誤差", "°"),
            ("mean_end_xy_mm", "平均終点誤差", "mm"),
            ("max_wheel_rpm", "最大輪速", "rpm"),
        )
        for key, label, unit in curve_metrics:
            if base_m.get(key) is not None and best_m.get(key) is not None:
                rows.append(("全コース集計", label, unit, float(base_m[key]), float(best_m[key])))
        for speed_key, base_s in (base_m.get("by_speed") or {}).items():
            best_s = (best_m.get("by_speed") or {}).get(speed_key) or {}
            for key, label, unit in curve_metrics:
                if base_s.get(key) is not None and best_s.get(key) is not None:
                    rows.append((f"速度 {speed_key} m/s", label, unit, float(base_s[key]), float(best_s[key])))
        for preset_key, base_p in (base_m.get("by_preset") or {}).items():
            best_p = (best_m.get("by_preset") or {}).get(preset_key) or {}
            for key, label, unit in curve_metrics:
                if base_p.get(key) is not None and best_p.get(key) is not None:
                    rows.append((preset_key, label, unit, float(base_p[key]), float(best_p[key])))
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
    for name in ("fixed-diagnostic.json", "parallel.json", "lab.json", "run-manifest.json", "course-plan.json", "pdca.json", "pdca-contract.json",
                 "resources.json", "resource-check.json",
                 "ground-launch/result.json", "matched-departure/comparison.json"):
        if (directory / name).is_file():
            inputs[name] = read(directory / name)
    follow_up = {path.parent.name: read(path) for path in sorted(directory.glob("follow-up/*/summary.json"))}
    if follow_up:
        inputs["follow_up"] = follow_up
    fingerprint = sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    state = output / "state.json"
    version = sha256(Path(__file__).read_bytes()).hexdigest()
    if (state.exists() and read(state) == {"digest": fingerprint, "renderer": version, "ai": True}
            and all((output / name).exists() for name in ("index.html", "evidence.md"))
            and (not summary.get("drift") or (output / "drift.json").exists())):
        return
    if summary.get("drift"):
        atomic(output / "drift.json", json.dumps(summary["drift"], ensure_ascii=False, indent=2) + "\n")
    rows = comparisons(summary, probes)
    brief = {"experiment": f"予定試験 {summary.get('completed_runs', 0)}走、追加比較 {len(probes)}組を記録。",
             "finding": "下表に基準設定と候補設定の実測値を示す。" if rows else "比較可能な組はまだない。",
             "next": "詳細記録の試験状態と未完了条件を確認する。"}
    analysis = "API所見未取得。実測値と判断履歴は以下を参照。"
    ai = False
    report_api = "missing_key"
    if os.getenv("OPENAI_API_KEY"):
        fields = [*brief, "analysis"]
        schema = {"type": "object", "properties": {k: {"type": "string"} for k in fields},
                  "required": fields, "additionalProperties": False}
        try:
            evidence = {
                "status": summary["status"], "backend": summary.get("backend"), "scheduled_runs": summary.get("completed_runs", 0),
                "rows": rows, "probes": probes, "pdca": inputs.get("pdca.json"),
                "resource_check": inputs.get("resource-check.json"), "latest_review": reviews[-1] if reviews else {},
                "sweep": summary.get("sweep"), "randomized": summary.get("randomized"), "ground_launch": inputs.get("ground-launch/result.json"),
                "conditions": summary.get("cases", []), "departure": inputs.get("matched-departure/comparison.json"),
            }
            options = {}
            if summary.get("profile") == "f405_validation":
                options = {"max_output_tokens": 3500, "timeout": 90}
                evidence = {"current": review_snapshot(summary),
                            "latest_review": reviews[-1].get("review") if reviews else None}
            if "course_comparison" in summary:
                evidence = {"current": review_snapshot(summary),
                            "pdca": review_cycle(inputs.get("pdca.json", {})),
                            "latest_review": reviews[-1].get("review") if reviews else None}
            if follow_up:
                evidence["follow_up"] = {
                    task: {key: result[key] for key in ("status", "completed_runs", "completed_trials", "baseline", "best")
                           if key in result}
                    for task, result in follow_up.items()
                }
            opinion = json.loads(ask(os.environ["OPENAI_API_KEY"],
                "夜間シムの技術編集者。experiment・finding・nextは人向け日本語各80字以内。"
                "改善と悪化（なければ観測範囲で明記）、条件、代償、次の一手を具体的に。"
                "analysisは後続AI用に、仮説と反証・検証限界・再試験条件を整理。未実施と測定を区別。"
                "実測表は条件・指標・単位・基準・候補の順。"
                "F405固定比較では現行のfield_reproductionを先に確認。数値はcurrentの集計を優先し、"
                "推定と物理真値の差と、推定と計画の停止判定距離を区別。実機ログの再現未確認の間は"
                "候補の採用を勧めず、シム成績のために物理モデルや停止条件を変更しない。", evidence, schema, **options))
            analysis = opinion.pop("analysis")
            brief = opinion
            ai = True
            report_api = "ok"
        except (URLError, OSError, ValueError, KeyError) as error:
            report_api = f"http_{error.code}" if hasattr(error, "code") else type(error).__name__
            if getattr(error, "reason", None) and type(error).__name__ == "IncompleteReview":
                report_api += f" ({error.reason})"
    counts = Counter(row.get("api_incomplete_reason") or row.get("api", "unknown") for row in reviews)
    failures = "、".join(f"{key} {n}件" for key, n in counts.items() if key != "ok")
    api_status = f"定例レビューAPI 成功 {counts['ok']}/{len(reviews)}件"
    if failures:
        api_status += f"（{failures}）"
    api_status += f"。朝レポートAPI {report_api}。"
    if "fixed-diagnostic.json" in inputs:
        api_status += f" Astra診断 {inputs['fixed-diagnostic.json']['api']}。"
    fixed_table = ""
    if summary.get("profile") == "f405_validation":
        cycle_note = ("F405推定で追従、PhysX真値で採点。現行・#176・#177を固定し、"
                      "停止数と最大輪速は全ペア、誤差は3設定共通完走で比較。"
                      "実機ログ再現は未確認。実機への採用判断は保留。")
        api_status += cycle_note
        matches = summary.get("field_reproduction", {})
        if matches:
            fixed_table = ("<h2>現行設定の実機ログ照合</h2><p>12月11日の実機は各1走が終端到達。"
                           "収束待ちの時間切れを含む終了イベントだけでは収束を判定しない。"
                           "下表は同じ経過時刻のF405位置と3輪の絶対輪速を照合した値。"
                           "RMSは最初の1秒を記録できた走行の中央値。途中停止以降は補完しない。</p>"
                           "<table><tr><th>経路</th><th>終端到達</th><th>照合時間の中央値</th>"
                           "<th>1秒以上</th><th>位置差RMS</th><th>輪速差RMS</th></tr>")
            for route, stats in matches.items():
                fixed_table += (f"<tr><td>{escape(route)}</td><td>{stats['arrivals']}/{stats['runs']}</td>"
                                f"<td>{stats['median_overlap_s']:.2f} 秒</td><td>{stats['first1_runs']}</td>")
                for key, unit in (("first1_xy_rms_mm", "mm"), ("first1_wheel_abs_rms_rpm", "rpm")):
                    value = stats.get("median_" + key)
                    fixed_table += "<td>—</td>" if value is None else f"<td>{value:.1f} {unit}</td>"
                fixed_table += "</tr>"
            fixed_table += "</table>"
        fixed_table += ("<h2>停止・未収束の件数</h2><p>3設定がそろった組のみ。"
                       "計画進捗と維持時間は停止を含み、開始2秒の横ずれは全設定で2秒以上の組を使用。</p>"
                       "<table><tr><th>条件</th><th>組数</th><th>現行</th><th>#176</th><th>#177</th></tr>")
        groups = list(summary["comparison"].items())
        for mu, condition in summary.get("by_friction", {}).items():
            if "arms" in condition:  # Pilot format pooled all four routes.
                groups.append((f"摩擦 {mu}", condition))
            else:
                groups.extend([(f"摩擦 {mu}・8の字", condition["eight"]),
                               (f"摩擦 {mu}・直線", condition["straight_900"])])
        for name, group in groups:
            arms = group["arms"]
            fixed_table += (f"<tr><td>{escape(name)}</td><td>{group['pairs']}</td>" +
                            "".join(f"<td>{arms[a]['stops']}</td>" for a in ("current","176","177")) + "</tr>")
        fixed_table += "</table>"
        stops = [(name, arm, row["guard"]) for name, group in summary["comparison"].items()
                 for arm, row in group["arms"].items() if "guard" in row]
        if stops:
            fixed_table += ("<h2>位置差で停止した時点の内訳</h2>"
                            "<p>各群の停止例の中央値。遅れは進行方向、横ずれは経路からの距離、"
                            "推定差はF405と物理真値の距離。停止判定にはF405と計画位置の距離を使う。</p>"
                            "<table><tr><th>条件</th><th>件数</th><th>遅れ</th><th>横ずれ</th>"
                            "<th>推定と真値</th><th>推定と計画</th></tr>")
            for name, arm, guard in stops:
                label = "現行" if arm == "current" else "#" + arm
                fixed_table += f"<tr><td>{escape(name)}・{escape(label)}</td><td>{guard['position_stops']}</td>"
                for key in ("lag_mm", "cross_mm", "odom_mm", "estimated_error_mm"):
                    val = guard["median"].get(key)
                    fixed_table += "<td>—</td>" if val is None else f"<td>{val:.1f} mm</td>"
                fixed_table += "</tr>"
            fixed_table += "</table>"
        paired = summary.get("candidate_pairs", {})
        if paired:
            fixed_table += ("<h2>候補同士の共通完走</h2><p>現行設定が停止した条件も含む参考値。"
                            "現行に対する改善判定には使わない。</p>"
                            "<table><tr><th>条件</th><th>組数</th><th>横ずれRMS<br>#176／#177</th>"
                            "<th>終点誤差<br>#176／#177</th></tr>")
            for name, group in paired.items():
                fixed_table += f"<tr><td>{escape(name)}</td><td>{group['pairs']}</td>"
                for metric in ("cross_rms_mm","end_mm"):
                    fixed_table += f"<td>{group['176'][metric]:.1f}／{group['177'][metric]:.1f} mm</td>"
                fixed_table += "</tr>"
            fixed_table += "</table>"
    title = f"{output.name} 夜間シム試験"
    relative = os.path.relpath(directory, output)
    markdown = [f"# {title}", f"状態 `{summary['status']}`。元ログ [{directory.name}]({relative}/)。",
                api_status, "## 解釈と次の実験", analysis, "## 比較表",
                "|条件|指標|単位|基準|候補|候補−基準|\n|---|---|---|---:|---:|---:|"]
    if rows:
        markdown[-1] += "\n" + "\n".join(f"|{t}|{m}|{u}|{a:.4f}|{b:.4f}|{b-a:+.4f}|" for t,m,u,a,b in rows)
    if summary.get("profile") == "f405_validation":
        markdown.append(f"[試験条件と入力ハッシュ]({relative}/validation-contract.json)・"
                        f"[個別集計]({relative}/runs.json)・[時系列]({relative}/batches/)")
    if "sweep" in summary:
        markdown.append(f"速度・角度・摩擦の[条件別指標と波形]({relative}/sweep/)。各ブロック内で同じレーンのゲイン0と比較。")
    if "randomized" in summary:
        markdown.append(f"[ドメインランダム化の乱数seed・条件・各走波形]({relative}/randomized/)。床と受動輪の摩擦を別々に標本化し、各レーンの速度・初期角を固定してゲイン間を比較。")
    if "fixed-diagnostic.json" in inputs:
        markdown.extend(["## 固定比較の停止診断", inputs["fixed-diagnostic.json"].get("review", "未取得")])
    markdown.append("## 追加実験の履歴")
    cycle = inputs.get("pdca.json", {})
    assessments = {row["source"]: row for row in cycle.get("rounds", [])}
    outcomes = {"exploring": "探索中", "no_candidate": "探索合格なし", "rejected": "独立検証で見送り",
                "validated": "独立検証を通過", "deadline_reached": "期限到達",
                "failed": "追加試験の実行を打ち切り"}
    cycle_status = outcomes.get(cycle.get("status"), "")
    if cycle_status:
        markdown.append(f"判定　{cycle_status}。")
    if cycle.get("status") == "validated":
        direction, gain = cycle["rounds"][-1]["plan"]["choice"].split("/")
        label = "前進" if direction == "forward" else "後退"
        markdown.append(f"翌晩のシム基準に反映　{label} {gain}°/m。")
    if cycle.get("pending_validation"):
        markdown.append("翌晩の独立検証待ち　" + "、".join(
            row["plan"]["choice"] for row in cycle["pending_validation"]))
    if cycle.get("aa_noise_floor_m"):
        markdown.append("A/A再現差の採点用ノイズ床　" + "、".join(
            f"{'前進' if direction == 'forward' else '後退'} {value * 1000:.2f} mm"
            for direction, value in cycle["aa_noise_floor_m"].items()))
    if summary.get("drift"):
        point = summary["drift"]["points"][-1]
        delta = point["mean_delta_m"]
        change = f"{delta * 1000:+.2f} mm" if delta is not None else "未算出"
        markdown.append(f"固定ホールドアウトでの初期25°/mからの横ずれ差　{change}。"
                        f"有効ペア {point['pairs']}/{point['planned_pairs']}。 [日別データ](drift.json)")
    for diagnostic in cycle.get("diagnostics", []):
        markdown.extend([f"### Astra 診断（{diagnostic['trigger']}）",
                         diagnostic.get("classification", diagnostic.get("error", "")),
                         diagnostic.get("reason", ""), diagnostic.get("next_check", "")])
    menu = cycle.get("day_validation_menu", {})
    if "steps" in menu:
        markdown.extend(["### 翌昼の実機検証メニュー", menu["purpose"],
                         "\n".join(f"- {step}" for step in menu["steps"]),
                         "**停止条件**", "\n".join(f"- {condition}" for condition in menu["stop_conditions"])])
    for error in cycle.get("errors", []):
        markdown.append(f"実験 {error['round']}・試行 {error['attempt']}　{error['message']}")
    for i, probe in enumerate(probes, 1):
        plan = probe["plan"]
        markdown.extend([f"### 実験 {i}（{plan['choice']}）", plan["hypothesis"],
                         "事前予測　" + plan["prediction"],
                         f"[条件・結果・波形の保存先]({relative}/{probe['source']}/)"])
        if probe["source"] in assessments:
            record = assessments[probe["source"]]
            phase = "探索" if record["plan"]["action"] == "explore" else "独立検証"
            evidence = record["evaluation"]
            decision = "通過" if evidence["passed"] else "見送り"
            reasons = "、".join(evidence["reasons"])
            markdown.append(f"{phase}　{decision}。{reasons}")
    markdown.append("## 並列数の判断履歴")
    for review in reviews:
        decision = review.get("worker_decision")
        if decision:
            markdown.append(f"- {review['at']}　実行中 {review['resources']['active']} → "
                            f"要求 {decision['workers']}。{decision['reason']} 次の確認　{decision['next_check']}")
    markdown += ["## 機械可読の試験条件と全測定値",
                 "summary は予定試験、probes は追加比較。source から条件別の結果を参照できる。",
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
        cost_delta = -delta if unit in ("秒", "%") else delta
        kind = "better" if cost_delta < 0 else "worse" if cost_delta > 0 else ""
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
    if inputs.get("follow_up"):
        resource_text += "<h2>後続タスク（残り時間枠の連続実行）</h2><ul>"
        for task_name, task_summary in sorted(inputs["follow_up"].items()):
            task_runs = task_summary.get("completed_runs", 0)
            task_status = task_summary.get("status", "unknown")
            extra_info = ""
            if isinstance(task_summary.get("high_rpm_optuna"), dict):
                opt = task_summary["high_rpm_optuna"]
                extra_info = f"（完了試行 {opt.get('completed_trials', 0)}、ペア組 {opt.get('paired_groups', 0)}）"
            elif task_summary.get("task_id") == "curve_tracking":
                best = (task_summary.get("best") or {}).get("metrics") or {}
                extra_info = (f"（完了試行 {task_summary.get('completed_trials', 0)}、"
                              f"最良XY RMS {best.get('mean_xy_rms_mm')} mm）")
            resource_text += (f"<li><code>{escape(task_name)}</code>: 状態 <code>{escape(str(task_status))}</code>、"
                              f"完了 {task_runs}走{escape(extra_info)}</li>")
        resource_text += "</ul>"
    backend = escape(str(summary.get("backend", "")))
    drift_link = '<p><a href="drift.json">固定ホールドアウトの日別データ</a></p>' if summary.get("drift") else ""
    html = f"""<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>
body{{max-width:860px;margin:3rem auto;padding:0 1rem;font:16px/1.65 system-ui;color:#182b35}}
h1{{font-size:1.75rem}}h2{{font-size:1.15rem;margin-top:1.8rem}}small,i{{display:block}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:.5em;border-bottom:1px solid #ccd7dc}}
td:nth-child(2){{width:16%}}i{{height:7px;margin:3px 0}}.base{{background:#91a5b1}}.candidate{{background:#28648a}}
.better{{color:#146648}}.worse{{color:#a53023}}a{{color:#125680}}</style>
<h1>{title}</h1><p>{escape(brief['experiment'])}</p>
<p>{escape(api_status)}</p><p>{escape(cycle_status)}</p>
{drift_link}{fixed_table}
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
    if (directory / "validation-contract.json").exists():
        line = (f"- [{date} F405追従の固定比較](nightly/{date}/index.html)・[詳細](nightly/{date}/evidence.md)"
                "　半径0.8 mの8の字・18 m直線、摩擦0.25〜0.45と0.65、現行・#176・#177。")
    catalog = index / "README.md"
    if line not in catalog.read_text():
        with catalog.open("a") as stream:
            stream.write("\n" + line + "\n")
