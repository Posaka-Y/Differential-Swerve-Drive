"""Review aggregates from a field identification night. Standard library only."""

import fcntl
import hashlib
import json
import os
import re
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.error import HTTPError

from night_resources import save
from night_review_api import DIAGNOSTIC_MODEL, REVIEW_MODEL, IncompleteReview, ask

CATALOG = Path(__file__).resolve().parents[2] / "output/sim-review"
LABELS = {
    "axes": "座標と接触モデル",
    "drive": "駆動輪",
    "encoder": "測定輪",
    "validation": "独立検証",
    "residual": "追加同定（未検証）",
    "controllers": "制御比較",
    "preparing": "入力確認",
    "complete": "集計終了",
    "search": "制御候補の探索",
    "confirmation": "別条件で比較",
    "diagnosis": "追加診断",
}
INSTRUCTIONS = (
    "Isaac Labの実機照合。日本語で、最も大きな不一致と次に反証可能な比較を短く報告する。"
    "事実と仮説を区別し、単位を明記。入力は集計値。ファイル名、実機操作、設定の自動変更は不要。"
    "学習は直進・横移動・旋回、8の字5走は独立検証。追加同定は採用候補に繰り上げない。"
    "座標は前がX正、左がY正、左回転が正。速度はF405、床位置は静止LiDARを使う。"
    "実機の横ずれの再現と原点への復帰精度を分ける。精度改善や実機への採用は断定しない。"
)


CONTROL_INSTRUCTIONS = (
    "2 m/sの8の字で制御設定を比較したシム内の試験。設定別の整定・両直線速度・帰着・"
    "全条件成立の件数、直線出口の先行、横ずれ、停止後の移動、ステアの振れを日本語で簡潔に示す。"
    "validationは同一条件・物理レーンでの未使用条件の比較。繰り返しは独立実走ではない。"
    "途中停止、時間切れ、未観測を区別する。共通の到達例がないとき帰着差の改善を主張しない。"
    "単独の物理モデルは実機の帰着を再現できていない。モデル別の成績で物理条件を選別せず、"
    "実機で反証できる1変更と評価方法を提案する。実機採用や自動実行を決定しない。"
)


def read(path):
    return json.loads(path.read_text())


def evidence(state):
    """No raw packets, host identifiers, filenames or API material in the request."""
    keys = (
        "phase",
        "status",
        "completed_trials",
        "completed_runs",
        "gyro_hz",
        "axes",
        "rolling_hypothesis",
        "ablation",
        "studies",
        "validation",
        "gate",
        "decision",
        "triggers",
        "error",
        "latest",
        "profile",
        "panels",
        "screen_best",
        "baseline",
        "aa_reference",
        "plateau_groups",
        "review_candidates",
        "controllers",
        "incomplete_panel",
    )
    data = {key: state[key] for key in keys if key in state}
    if state.get("comparisons"):
        data["last_comparison"] = state["comparisons"][-1]

    def rounded(v):
        if isinstance(v, dict):
            return {k: rounded(a) for k, a in v.items()}
        if isinstance(v, list):
            return [rounded(a) for a in v]
        return round(v, 5) if isinstance(v, float) else v

    return rounded(data)


def request(key, model, snapshot, reasons):
    result = {"model": model, "triggers": reasons}
    if not key:
        return result | {"api": "missing_key"}
    diagnostic = model == DIAGNOSTIC_MODEL
    context = CONTROL_INSTRUCTIONS if snapshot.get("profile") == "control_screen" else INSTRUCTIONS
    instruction = context + (
        "頭打ちか再現失敗の根拠を調べ、構造・範囲・実測不足を切り分ける。"
        if diagnostic
        else "計画の進捗、比較数、最大の課題を3点以内でまとめる。"
    )
    try:
        answer = ask(
            key,
            instruction,
            {"summary": snapshot, "diagnose": reasons},
            model=model,
            max_output_tokens=3500 if diagnostic else 2000,
            timeout=90,
        )
        result.update(api="ok", review=answer)
    except IncompleteReview as exc:
        result.update(api="incomplete", api_incomplete_reason=exc.reason)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        result["api"] = f"http_{exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
    return result


def atomic(path, text):
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(text)
    tmp.replace(path)


def render(out, state, journal, diagnoses, cutoff):
    out.mkdir(exist_ok=True, parents=True)
    status = state["status"]
    phase = LABELS.get(state.get("phase"), "準備")
    if cutoff and status != "completed":
        status = "期限までに未完了"
    decision = {
        "diagnose_only": "再現未達。追加同定の結果は未検証。候補比較は保留。",
        "paired_controller_simulation_only": "独立検証通過。制御比較はシム内に限定。",
        "insufficient_time_for_pair": "独立検証通過。3設定の比較時間が不足。",
    }.get(state.get("decision"), "独立検証前。制御候補の判定は保留。")
    title = "実機ログとシムの照合"
    body = [
        f"{phase}　{status}　{state.get('completed_runs', 0)}走・{state.get('completed_trials', 0)}試行",
        decision,
        "上半身なし・駆動 cbc11e52。物理刻み1 ms。原型との比較のみ上半身付き。実機への変更なし。",
    ]
    if state.get("error"):
        body.append("実行エラー　" + state["error"])
    axes = state.get("axes")
    if axes:
        body.extend(
            [
                "",
                "## 輪の対応",
                (
                    f"照合{axes['combinations']}通り。最小RMS {1000 * axes['best']['rms_mps']:.1f} mm/s、"
                    f"次点 {1000 * axes['second_rms_mps']:.1f} mm/s。旋回方向を含む判定 {axes['matched']}。"
                ),
            ]
        )
    if state.get("rolling_hypothesis"):
        values = state["rolling_hypothesis"]["candidate"]
        body.append(
            "実効方向差の初期仮説（度）　"
            + " / ".join(str(values[k]) for k in ("toe1", "toe2", "toe3"))
            + "。横滑りも含み、実機の原点補正には使わない。"
        )
    body.extend(["", "## 駆動と測定輪", "各候補のRMSは6走の平均。測定輪は生カウントを名目径58 mmで換算。"])
    for key, stats in state.get("ablation", {}).items():
        if stats["complete"] != stats["total"]:
            body.append(f"- {key}　観測不足")
            continue
        body.append(
            f"- {key}　舵角 {stats['steer_rms_deg']:.2f}°、輪速 {stats['speed_rms_rpm']:.1f} rpm、"
            "J4 / J5 / J6 " + " / ".join(f"{v:.1f}" for v in stats["encoder_rms_mm"]) + " mm"
        )
    for key, row in state.get("studies", {}).items():
        hit = row.get("selected", row["best"])
        stats = hit["metrics"]
        if stats["complete"] != stats["total"]:
            body.append(f"- {LABELS[key]}　有効な比較不足")
            continue
        body.append(
            f"- {LABELS[key]}　{row['trials']}試行。損失 {hit['loss']:.3f}。"
            f"舵角 {stats['steer_rms_deg']:.2f}°、輪速 {stats['speed_rms_rpm']:.1f} rpm、"
            "J4 / J5 / J6 " + " / ".join(f"{v:.1f}" for v in stats["encoder_rms_mm"]) + " mm"
        )
        body.append("  " + json.dumps(hit["params"], ensure_ascii=False))
        if "retest" in row:
            c = row["retest"]
            body.append(
                f"再比較の損失中央値は基準 {c['anchor']:.3f}、候補 {c['candidate']:.3f}。"
                f"必要な差 {c['minimum_gain']:.3f}。" + ("候補を選択。" if c["changed"] else "基準を維持。")
            )
    body.extend(["", "## 検証", "出発から1秒と停止後の物理位置をLiDARと比較。横ずれの符号は左が正。"])
    for mode, rows in state.get("validation", {}).items():
        body.append({"checks": "未使用の直進", "replay": "記録指令を再生", "feedback": "現行制御で追従"}[mode])
        for r in rows:
            line = f"- {r['trial']}　" + (r.get("terminal") or "記録指令")
            if r.get("errors"):
                err = r["errors"]
                line += f"　1秒の位置差 {err['start_mm']:.1f} mm、方位差 {err['start_deg']:.2f}°。"
                line += f"静止後の位置差 {err['end_mm']:.1f} mm、実機Y {r['field_end'][1]:+.1f} mm、シムY {r['end'][1]:+.1f} mm。"
            elif not r["valid"] or not r["full"]:
                line += "　比較区間が不足"
            elif r.get("end"):
                line += f"　シム終点 X {r['end'][0]:+.1f} / Y {r['end'][1]:+.1f} mm"
            if r.get("lateral_sensitivity_mm"):
                line += (
                    "　側壁横ずれの再現差RMS（−25 / 0 / +25 ms） "
                    + " / ".join(f"{v:.1f}" for v in r["lateral_sensitivity_mm"])
                    + " mm"
                )
            if r.get("estimated_end_mm") is not None:
                line += f"　F405終点同士の差 {r['estimated_end_mm']:.1f} mm / {r['estimated_end_deg']:.2f}°"
            body.append(line)
    if "gate" in state:
        body.extend(["", "## 再現判定"] + ["- " + issue for issue in state["gate"]["issues"]])
    for i, v in enumerate(state.get("comparisons", [])):
        body.append(f"制御比較 {i + 1}　共有完走{len(v['common'])}走。共通完走なしの場合は順位を付けない。")
        body.append(json.dumps(v, ensure_ascii=False))
    write_report(out, state, journal, diagnoses, title, body)


def upper_line(pose):
    if not pose:
        return "上半身なし"
    theta, z, r, grip = pose
    return f"上半身固定（θ {theta:g}°、Z {z:+g} mm、R {r:+g} mm、グリッパー {grip:g} mm、無積載）"


def control_report(out, state, journal, diagnoses, cutoff):
    out.mkdir(exist_ok=True, parents=True)
    title = "2 m/sの8の字　制御設定の比較"
    phase = LABELS.get(state.get("phase"), "準備")
    status = "未完了" if cutoff and state["status"] != "completed" else state["status"]
    body = [
        f"{phase}　{status}　{state.get('completed_runs', 0)}走、探索{state.get('completed_trials', 0)}候補。",
        upper_line(state.get("fixed_upper_deg_mm"))
        + "、駆動 cbc11e52、1 ms刻み。物理条件を共通にして制御設定を比較。実機の帰着精度は未検証。",
        f"F405ジャイロ入力 {state.get('gyro_hz', 50)} Hz、姿勢配信100 Hz。模擬角速度を使用。"
        + ("dev.14の積分周期に対応。20 ms平均は記録専用。" if state.get("gyro_hz") == 1000 else ""),
        "両直線で物理真値とF405の100 ms速度ピークが各2 m/s以上、整定、静止後の真値30 mm・2°以内を全て満たす走行を数える。",
    ]
    if state.get("error"):
        body.append("実行エラー　" + state["error"])
    best = state.get("screen_best")
    if best:
        body.extend(
            [
                "## 探索中の最小損失",
                f"t{best['number']}　{best['score']['loss']:.3f}　"
                + json.dumps(best["gains"], ensure_ascii=False),
            ]
        )
    body.extend(
        [
            "## 未使用条件での再比較",
            (
                f"完了した比較は{state.get('panels', 0)}組。各組は6条件の正逆鏡像を全設定でレーンを入れ替えて測定。"
                "途中の組は判定に含めない。"
            ),
        ]
    )
    for name, item in state.get("validation", {}).items():
        a, delta = item["score"], item["vs_base"]
        body.append(f"{name}　" + json.dumps(state["controllers"][name], ensure_ascii=False))
        body.append(
            f"全{a['runs']}走中、途中停止{a['hard_stops']}、整定時間切れ{a['timeouts']}、整定{a['settled']}、"
            f"両直線速度達成{a['both_fast']}、帰着範囲内{a['returned']}、全条件成立{a['success']}。"
        )
        for k, label in (
            ("truth_end_mm", "帰着差 mm"),
            ("rest_shift_mm", "停止後の移動 mm"),
            ("truth_cross_rms_mm", "経路横ずれRMS mm"),
            ("steer_hp_deg", "舵角の高周波成分 °"),
            ("peak_rpm", "実測輪速ピーク rpm"),
            ("f405_slower_peak_mps", "両直線ピークの小さい方 m/s"),
        ):
            if k in a:
                v = a[k]
                body.append(f"- {label}　{v['n']}走の中央値 {v['median']:.3f}、最悪値 {v['worst']:.3f}")
        if name != "base":
            entry = delta["truth_approach_mm"]
            body.append(
                f"共に終端到達 {delta['both_finished']}件、途中停止を回避 {delta['avoided_stops']}件、"
                f"新たな途中停止 {delta['new_stops']}件。"
            )
            if entry["n"]:
                body.append(
                    f"1本目の出口手前での先行量差（候補−現行）　{entry['n']}組の中央値 {entry['median']:+.1f} mm。"
                )
    names = state.get("review_candidates", [])
    body.extend(
        [
            "## 実機比較に向けた判断",
            "検討対象　" + ", ".join(names) if names else "候補の推奨は保留。",
            "シムの候補を実機には自動反映しない。現行と同じ経路で、追従と停止後のLiDAR帰着差を別に照合する。",
        ]
    )
    write_report(out, state, journal, diagnoses, title, body)


def write_report(out, state, journal, diagnoses, title, body):
    body.extend(
        [
            "",
            "## レビュー",
            f"定期 {REVIEW_MODEL}　成功 {sum(x['api'] == 'ok' for x in journal)}/{len(journal)}",
        ]
    )
    if journal:
        latest = journal[-1]
        body.append(latest.get("review", latest["api"]))
    for row in diagnoses:
        body.append(f"{row['model']}　{', '.join(row['triggers'])}　{row['api']}")
        body.append(row.get("review", ""))
    body.extend(
        [
            "",
            "## 照合条件",
            "入力契約のSHA-256　" + state.get("contract", "未確定"),
            (
                "比較設定のSHA-256　" + state.get("shortlist_sha256", "未確定")
                if state.get("profile") == "control_screen"
                else "検証モデルのSHA-256　" + state.get("frozen_model_sha256", "未確定")
            ),
        ]
    )
    atomic(out / "evidence.md", "# " + title + "\n\n" + "\n\n".join(body) + "\n")
    html = "".join(
        "<h2>" + escape(t[3:]) + "</h2>" if t.startswith("## ") else "<p>" + escape(t) + "</p>"
        for t in body
        if t
    )
    atomic(
        out / "index.html",
        '<!doctype html><html lang="ja"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><title>'
        + title
        + "</title><style>:root{color-scheme:light dark}body{font:16px/1.75 system-ui;max-width:950px;"
        "margin:2em auto;padding:0 18px;overflow-wrap:anywhere}p{white-space:pre-wrap}h2{margin-top:1.6em;"
        "border-bottom:1px solid #8887}</style><main><h1>" + title + "</h1>" + html + "</main></html>",
    )


def review(folder, *, cutoff=False):
    """The timer and completion notifications can race. Persist each diagnostic once."""
    with (folder / "review.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        p = folder / "summary.json"
        if not p.exists() and not cutoff:
            return
        state = read(p) if p.exists() else {"status": "missing", "error": "missing_summary"}
        if state.get("smoke"):
            return
        snapshot = evidence(state)
        fingerprint = hashlib.sha256(
            json.dumps([snapshot, cutoff and state["status"] != "completed"], sort_keys=True).encode()
        ).hexdigest()
        monitor = folder / "monitor.jsonl"
        history = [json.loads(line) for line in monitor.read_text().splitlines()] if monitor.exists() else []
        diag = folder / "field-diagnostic.json"
        diagnoses = read(diag) if diag.exists() else []
        key = os.getenv("OPENAI_API_KEY")
        if not history or history[-1].get("fingerprint") != fingerprint or history[-1]["api"] != "ok":
            entry = request(key, REVIEW_MODEL, snapshot, [])
            runs = state.get("completed_runs", 0)
            entry.update(
                at=datetime.now().astimezone().isoformat(),
                runs=runs,
                delta_runs=runs - (history[-1]["runs"] if history else 0),
                status=state["status"],
                fingerprint=fingerprint,
            )
            history.append(entry)
            atomic(monitor, "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in history))
        done = {trigger for d in diagnoses if d["api"] == "ok" for trigger in d["triggers"]}
        pending = [
            trigger
            for trigger in state.get("triggers", [])
            if trigger not in done and sum(trigger in d["triggers"] for d in diagnoses) < 2
        ]
        if pending:
            diagnoses.append(request(key, DIAGNOSTIC_MODEL, snapshot, pending))
            save(diag, diagnoses)
        match = re.fullmatch(r"straight-f405-lab-(\d{8})-night", folder.name)
        if match and folder.parent.resolve() == CATALOG.parents[1] / "tmp":
            day = datetime.strptime(match[1], "%Y%m%d").date().isoformat()
            out = CATALOG / "nightly" / day
            screen = state.get("profile") == "control_screen"
            reporter = control_report if screen else render
            reporter(out, state, history, diagnoses, cutoff)
            line = (
                f"- [{day} 実機ログとシムの照合](nightly/{day}/index.html)・"
                f"[採点詳細](nightly/{day}/evidence.md)　駆動 cbc11e52、測定輪3本、8の字5走。"
            )
            if screen:
                line = (
                    f"- [{day} 2 m/sの8の字・制御比較](nightly/{day}/index.html)・"
                    f"[採点詳細](nightly/{day}/evidence.md)　駆動 cbc11e52、未使用の外乱と鏡像で再比較。"
                )
            index = CATALOG / "README.md"
            if line not in index.read_text():
                with index.open("a") as stream:
                    stream.write("\n" + line + "\n")
