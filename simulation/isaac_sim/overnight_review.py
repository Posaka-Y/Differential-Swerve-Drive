"""Review one snapshot from the paired overnight trials and carry it to the next review."""
import argparse
from datetime import datetime
import fcntl
import json
import os
import hashlib
import sqlite3
from contextlib import closing
import subprocess
import time
from night_resources import save
from pathlib import Path
from urllib.error import HTTPError, URLError
from night_review_api import DIAGNOSTIC_MODEL, IncompleteReview, REVIEW_MODEL, ask
from course_evidence import review_cycle, review_snapshot
from course_pdca import run_cycle
from night_pdca import record_failure


def investigate(directory, snapshot, key, deadline):
    """Persist each decision before running its pair so retries use the same plan."""
    root = directory / "api-probes"
    root.mkdir(exist_ok=True)
    observation = directory / "summary.json"
    if snapshot["stage"] == "feedback":
        observation = Path(snapshot["observation"])
    cases = json.loads(observation.read_text())["cases"]
    options = {f"{i}-{gain}" for i, row in enumerate(cases) if row.get("observed")
               for gain in (25, 50, 70)}
    if snapshot["stage"] == "feedback":
        options -= {f"{i}-70" for i, row in enumerate(snapshot["cases"]) if "on" in row}
    if not options:
        return "観測許容値を満たす条件なし。"
    history = []
    for number in range(1, 4):
        run = root / f"round-{number}"
        run.mkdir(exist_ok=True)
        plan_file = run / "plan.json"
        if deadline and time.time() >= deadline.timestamp() and not (run / "summary.json").exists():
            break
        if not plan_file.exists():
            schema = {"type": "object", "properties": {
                "choice": {"type": "string", "enum": sorted(options)},
                "hypothesis": {"type": "string"}, "prediction": {"type": "string"}},
                "required": ["choice", "hypothesis", "prediction"], "additionalProperties": False}
            plan = json.loads(ask(key,
                "横ずれ改善の仮説を1つ選ぶ。choiceは観測配列の0始まり番号-ゲイン百分率。"
                "履歴があれば結果を根拠に反証または別条件で検証する。理由と、"
                "OFF/ONのピーク横ずれ・走行距離・交差回数について検証可能な予測を日本語で。",
                {"observations": cases, "scheduled_results": snapshot["cases"],
                 "parameter_sweep": snapshot.get("sweep"), "randomized": snapshot.get("randomized"), "history": history}, schema))
            if plan["choice"] not in options:
                raise ValueError("Invalid probe choice")
            tmp = plan_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(plan, ensure_ascii=False))
            tmp.replace(plan_file)
        plan = json.loads(plan_file.read_text())
        options.remove(plan["choice"])
        index, gain = plan["choice"].split("-")
        result = run / "summary.json"
        if not result.exists() or json.loads(result.read_text())["status"] != "completed":
            here = Path(__file__).resolve().parent
            env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y")
            env.pop("OPENAI_API_KEY", None)
            env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(here.parents[1]), env.get("PYTHONPATH"))))
            remaining = deadline.timestamp() - time.time() if deadline else None
            if remaining is not None and remaining <= 0:
                break
            lab = snapshot.get("backend") == "Isaac Lab CUDA"
            env["OPENBLAS_NUM_THREADS"] = "1"
            interpreter = env["DSD_LAB_PYTHON" if lab else "ISAAC_PYTHON"]
            subprocess.run([interpreter, str(here / "lateral_nights.py"), "feedback",
                            str(run), "--observation", str(observation),
                            "--probe", index, gain, *(["--lab"] if lab else [])], env=env, cwd=here.parents[1], timeout=remaining, check=True)
        history.append({"plan": plan, "result": json.loads(result.read_text())})
        if not options:
            break
    return ask(key, "各仮説の予測をOFF/ON実測値と照合。横ずれをmmで示し、"
               "前進距離の犠牲、交差回数、悪化条件を検討。各組1回のシムという範囲で"
               "支持・反証・未判定と次の検証条件を簡潔に日本語で報告。",
               history)


def inspect_pairs(directory, condition):
    """Match stock and steer in the same worker, group and seed; split by contact conditions."""
    sensor, direction, rpm = condition.split("/")
    totals = {}
    for path in sorted(directory.glob("worker-*/runs.sqlite3")):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            has_optuna = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='optuna_pairs'").fetchone()
            ordinary_groups = ("AND a.group_id NOT IN (SELECT group_id FROM optuna_pairs WHERE phase IN ('train','holdout'))"
                               if has_optuna else "")
            rows = db.execute(f"""
                SELECT a.friction, a.initial_steer_offset_deg, count(*),
                       sum((b.lateral-a.lateral)*1000), sum(b.yaw-a.yaw),
                       sum(b.lateral>a.lateral)
                FROM runs a JOIN runs b ON a.group_id=b.group_id AND a.seed=b.seed
                WHERE a.profile=? AND b.profile=? AND a.direction=? AND a.rpm=? {ordinary_groups}
                GROUP BY a.friction, a.initial_steer_offset_deg
            """, (sensor + "_stock", sensor + "_steer", int(direction), int(rpm)))
            for friction, steer, *values in rows:
                bucket = totals.setdefault((friction, steer), [0, 0., 0., 0])
                for i, value in enumerate(values):
                    bucket[i] += value
    return [dict(friction=f, initial_steer_deg=s, pairs=n,
                 mean_change_lateral_mm=round(y/n, 3), mean_change_yaw_deg=round(a/n, 4),
                 worsened_lateral_pairs=w) for (f,s), (n,y,a,w) in sorted(totals.items())]


def manage_workers(directory, snapshot, previous, entry, key):
    stats = json.loads((directory / "resources.json").read_text())
    maximum = stats["maximum"]
    previous_resource = previous.get("resources")
    interval = (stats["sampled_at"] - previous_resource["sampled_at"]) if previous_resource else 0
    current_rate = (round(entry["delta_runs"] * 3600 / interval) if interval > 0 else None)
    schema = {"type": "object", "properties": {
        "workers": {"type": "integer", "enum": list(range(1, maximum + 1))},
        "reason": {"type": "string"}, "next_check": {"type": "string"}},
        "required": ["workers", "reason", "next_check"], "additionalProperties": False}
    conditions = sorted({f"{row['profile'].split('_')[0]}/{row['direction']}/{row['rpm']}"
                         for row in snapshot.get("by_direction_rpm", [])})
    if conditions:
        schema["properties"]["inspect"] = {"type": "string", "enum": conditions}
        schema["required"].append("inspect")
    proposal = json.loads(ask(key, "独立したシムの並列数を選ぶ。直近の走数/時、CPU負荷、"
        "GPU使用率、空きRAM・VRAM・ディスクと前回判断を比較。未検証の並列数は余力があれば"
        "1段階試し、処理量が落ちるか他作業と競合すれば戻す。過去にこのPCでは2並列でGPU中央値93%。"
        "日本語で判断理由、次回に戻す条件を示す。inspectは標準対候補の悪化・逆転を調べる条件を選ぶ。",
        {"host": stats, "runs": entry["runs"], "interval_runs_per_hour": current_rate,
         "mean_runs_per_hour": snapshot.get("runs_per_hour"), "previous": previous.get("worker_decision"),
         "aggregate": snapshot.get("by_direction_rpm"),
         "previous_rate": previous.get("interval_runs_per_hour")}, schema))
    if type(proposal["workers"]) is not int or not 1 <= proposal["workers"] <= maximum:
        raise ValueError("Invalid worker count")
    entry.update(resources=stats, interval_runs_per_hour=current_rate, worker_decision=proposal)
    save(directory / "resource-decision.json", proposal)
    if conditions:
        entry["paired_condition"] = proposal["inspect"]
        entry["paired_comparison"] = inspect_pairs(directory, proposal["inspect"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--deadline", type=datetime.fromisoformat)
    args = parser.parse_args()
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "review.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        review(directory, args.deadline)


def fixed_diagnostic(directory, snapshot, key):
    """One separate model diagnosis after both frozen candidates fail all figure eights."""
    if snapshot.get("profile") != "f405_validation" or snapshot["status"] != "completed" or not key:
        return None
    groups = [v for k,v in snapshot["comparison"].items() if k.startswith("eight_")]
    if not groups or not all(g["pairs"] and all(g["arms"][a]["stops"] == g["pairs"]
                                             for a in ("176","177")) for g in groups):
        return None
    path = directory/"fixed-diagnostic.json"
    if path.exists():
        return json.loads(path.read_text())
    record = dict(trigger="both_candidates_stopped_on_all_eights", model=DIAGNOSTIC_MODEL)
    try:
        record["review"] = ask(key,
            "F405推定入力で両候補とも全8の字が未完走。12月11日の実機現行3走は終端まで到達。"
            "横加速度上限2.6、2.8、3.2 m/s²の順で終了時の推定位置差11.92、2.30、6.92 mm。"
            "実機のdoneは収束待ち時間切れも含むため、3走すべての収束を仮定しない。"
            "シムの接触・制御・推定の要因を切り分け、反証可能な比較を日本語で1つ提案する。"
            "測定済みと推測を分ける。現行と実機の照合を優先し、成績向上を目的に"
            "物理モデルや停止条件を調整しない。候補の実機採用は保留。",
            review_snapshot(snapshot), model=record["model"], max_output_tokens=3500, timeout=90)
        record["api"] = "ok"
    except IncompleteReview as error:
        record["api"] = error.reason or "incomplete"
    except (URLError, OSError, ValueError) as error:
        record["api"] = f"http_{error.code}" if isinstance(error,HTTPError) else type(error).__name__
    save(path, record)
    return record


def review(directory, deadline):
    journal = directory / "monitor.jsonl"
    previous = {}
    if journal.exists():
        for line in journal.read_text().splitlines():
            previous = json.loads(line)
    source = directory / "summary.json"
    snapshot = json.loads(source.read_text()) if source.exists() else {"status": "awaiting_summary"}
    runs = snapshot.get("completed_runs", 0)
    entry = {"at": datetime.now().astimezone().isoformat(), "status": snapshot["status"],
             "runs": runs, "delta_runs": runs - previous.get("runs", 0),
             "summary_updated": source.stat().st_mtime if source.exists() else None}
    course = "course_comparison" in snapshot and snapshot["status"] == "completed" and not snapshot.get("smoke")
    state_file = directory / "pdca.json"
    cycle = json.loads(state_file.read_text()) if course and state_file.exists() else {}
    key = os.getenv("OPENAI_API_KEY")
    cutoff = deadline is not None and time.time() >= deadline.timestamp()
    manifest = directory / "run-manifest.json"
    optuna = course and manifest.exists() and json.loads(manifest.read_text()).get("search_engine") == "optuna"
    if course and cycle.get("status") != "failed" and (key or cutoff or optuna):
        try:
            cycle = run_cycle(directory, snapshot, key, deadline)
        except (URLError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            error_type = f"http_{error.code}" if isinstance(error, HTTPError) else type(error).__name__
            message = str(error)
            if key:
                message = message.replace(key, "[redacted]")
            entry["course_probe_error"] = error_type
            entry["course_probe_error_detail"] = message[:1000]
            if state_file.exists():
                cycle = json.loads(state_file.read_text())
            cycle = record_failure(directory, cycle, error_type, entry["course_probe_error_detail"])
    if course:
        entry["pdca_status"] = cycle.get("status", "awaiting_experiment")
        entry["course_probes"] = len(cycle.get("rounds", []))
    # Ignore timing/throughput fields which change even without any new trials.
    evidence_for_hash = {k: v for k, v in snapshot.items()
                         if k not in ("elapsed_seconds", "runs_per_hour", "database_mib")}
    if course:
        evidence_for_hash["pdca"] = cycle
    fingerprint = hashlib.sha256(json.dumps(evidence_for_hash, sort_keys=True).encode()).hexdigest()
    managing = snapshot["status"] == "running" and (directory / "resources.json").exists()
    if (not managing and "course_probe_error" not in entry
            and previous.get("fingerprint") == fingerprint and previous.get("api") == "ok"):
        print("Already reviewed this evidence")
        return
    entry["fingerprint"] = fingerprint
    diagnosis = fixed_diagnostic(directory, snapshot, key)
    if diagnosis:
        entry["diagnostic_api"] = diagnosis["api"]
    if not key:
        entry["api"] = "missing_key"
    else:
        try:
            if managing:
                manage_workers(directory, snapshot, previous, entry, key)
            lateral = snapshot.get("stage") == "observe" or (
                snapshot.get("stage") == "feedback" and "observation" in snapshot)
            if lateral and snapshot["status"] == "completed" and not snapshot["smoke"]:
                entry["review"] = investigate(directory, snapshot, key, deadline)
            else:
                instructions = ("日本語で新しい試験結果を比較し、条件と単位、"
                                "悪化条件、次に反証できる仮説を示す。")
                options = {}
                if snapshot.get("profile") == "f405_validation":
                    options = {"max_output_tokens": 3500, "timeout": 90}
                    instructions += ("500字以内。全表を列挙せず、現行のfield_reproductionを先に確認。実機未再現の間は候補採用を保留。"
                                     "シム成績を改善する目的で接触形状・物理パラメータ・停止条件を変えない。"
                                     "8の字のprofile_yawは全走行で開始時から10°の外側判定、追従器のヨー差15°と区別。"
                                     "実機現行3走は終端到達、2走は終了時に位置差6 mmを超過。"
                                     "位置ガード時のguardは各群の停止例の記述統計。lag_mm正は物理位置の進行方向の遅れ、"
                                     "cross_mmは物理横ずれ絶対値。推定誤差はf405_to_physx_distance_mm。"
                                     "f405_to_plan_stop_distance_mmは計画との距離で停止判定用。区別し単純加算しない。"
                                     "candidate_pairsは両候補完走の参考値。現行との比較に流用しない。"
                                     "開始2秒のRMSは3設定が2秒以上走った組のみ。"
                                     "現行・176・177の固定比較。停止率と維持時間は全ペア、全経路の誤差は3設定共通完走のみ。"
                                     "停止と収束タイムアウトを分け、推定誤差・物理横ずれ・直線維持時間を確認。"
                                     "同一条件のレーン反復を乱数シードと呼ばない。実機採用は未判定。")
                if snapshot.get("high_rpm_optuna"):
                    instructions += ("Optunaの完了試行数、現行との差、悪化した条件を扱い、"
                                     "探索中の候補と別シード照合の結果を区別する。")
                if snapshot.get("course_comparison"):
                    instructions += ("3 mの前後進を方向と同一条件のペアで比較。"
                                     "横ずれ・停止誤差・輪速の悪化を確認し、"
                                     "横位置推定誤差と補正舵角が後退時の悪化に関連する条件を挙げ、"
                                     "注入した斜行角はシム上の外乱として扱う。")
                evidence = {"current": review_snapshot(snapshot), "previous_review": previous.get("review"),
                            "paired_condition": entry.get("paired_condition"),
                            "steer_minus_stock": entry.get("paired_comparison")}
                if course:
                    instructions += ("追加試験の事前予測と固定基準による判定を比較し、"
                                     "探索と独立検証、翌晩のシム基準への反映可否を示す。")
                    evidence["pdca"] = review_cycle(cycle)
                entry["model"] = REVIEW_MODEL
                entry["review"] = ask(key, instructions, evidence, **options)
            entry["api"] = "ok"
        except HTTPError as error:
            entry["api"] = f"http_{error.code}"
        except IncompleteReview as error:
            entry["api"] = "ValueError"
            entry["api_response_status"] = error.status
            entry["api_incomplete_reason"] = error.reason
            entry["api_usage"] = error.usage
        except (URLError, OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
            entry["api"] = type(error).__name__
    with journal.open("a") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"{entry['status']} runs={runs} API={entry['api']}")


if __name__ == "__main__":
    main()
