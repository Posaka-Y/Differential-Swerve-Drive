"""Freeze one simulation and compare it against three explicitly started runs."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import logging
import re
import statistics
import threading
from datetime import datetime, timezone
from uuid import uuid4

import motion_jobs
import motion_model
import motion_nightly
import motion_proposal
import motion_refinement
from distance_session import _plan, validate_distance, validate_distance_installation
from ground_session import build_ground_plan
from motion_predict import predict


def _directory(series_id):
    if not isinstance(series_id, str) or not re.fullmatch("[a-f0-9]{32}", series_id):
        raise ValueError("比較が見つかりません。新しい条件を選んでください。")
    return motion_jobs.STORE / "motion-series" / series_id


def _save(series):
    path = _directory(series["id"]) / "series.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(series, ensure_ascii=False, allow_nan=False))
    tmp.replace(path)


def _read(series_id):
    directory = _directory(series_id)
    try:
        return json.loads((directory / "series.json").read_text())
    except FileNotFoundError:
        raise ValueError("この比較が見つかりません。新しい条件を選んでください。") from None


def _plan_for(condition):
    if not isinstance(condition, dict):
        raise ValueError("試験条件を選んでください")
    distance = condition.get("mode") == "distance"
    fields = {"motion", "mode", "direction", "rpm", "distance_m" if distance else "seconds"}
    if condition.keys() != fields or condition["mode"] not in ("distance", "timed"):
        raise ValueError("試験の種類と終了条件を選んでください")
    if distance:
        return _plan(validate_distance(condition))
    return build_ground_plan(condition)[0]


def simulate(condition, lock):
    _plan_for(condition)
    try:
        config = motion_jobs.settings()
    except (OSError, ValueError):
        config = {}
    body = config.get("body") or "上半身なし"
    series_id = uuid4().hex
    directory = _directory(series_id)
    directory.mkdir(parents=True)
    series = dict(id=series_id, condition=condition, body=body, created=datetime.now(timezone.utc).isoformat(),
                  sim_phase="running", sim_message="シミュレーターで走行中です", simulation=None)
    _save(series)

    def run():
        try:
            model = motion_model.resolve(motion_jobs.STORE, condition, body, config)
            prediction = predict({**condition, "body": body}, directory, model=model)
            if prediction["plan"] != _plan_for(condition):
                raise ValueError("シミュレーターが受け取った条件が異なります")
            if not all(math.isfinite(prediction["metrics"][k]) for k in motion_jobs.METRICS):
                raise ValueError("シミュレーターから有効な結果を取得できませんでした")
            series.update(sim_phase="done", sim_message="", simulation=prediction)
        except Exception as error:
            series.update(sim_phase="error", sim_message=f"シミュレーションを完了できませんでした。{error}")
        finally:
            try:
                _save(series)
            finally:
                lock.release()

    threading.Thread(target=run, daemon=False).start()
    return series_id


def recover():
    for path in (motion_jobs.STORE / "motion-series").glob("*/series.json"):
        series = json.loads(path.read_text())
        if series["sim_phase"] == "running":
            series.update(sim_phase="error", sim_message="シミュレーションが中断されました。もう一度お試しください。")
            _save(series)


def _setup_key(config, distance):
    keys = {"repo", "host", "body", "drive_tag", "site_id", "test_stage", "drive_origin", "drive_polarity"}
    if distance:
        keys.update(("wall_m", "normal_deg", "launcher_drive_tag", "launcher_sha256"))
    values = {k: config.get(k) for k in keys}
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _series_jobs(series_id):
    # A series owns at most three successful runs. Read only that series' attempts.
    paths = (motion_jobs.STORE / "motion").glob(f"{series_id}-*/session-state.json")
    return sorted((json.loads(p.read_text()) for p in paths), key=lambda j: j["attempt"])


def _analysis(series, jobs):
    finished = [job for job in jobs if job.get("result", {}).get("outcome") == "completed"]
    measured = [j.get("inspection", {}).get("metrics", {}) for j in finished
                if j.get("inspection", {}).get("valid_for_repeats", True)]
    prediction = (series["simulation"] or {}).get("metrics", {})
    metrics = {}
    for key, sim in prediction.items():
        values = [m[key] for m in measured if isinstance(m.get(key), (int, float)) and math.isfinite(m[key])]
        differences = [v - sim for v in values]
        if key == "final_yaw_deg":
            differences = [math.remainder(v, 360) for v in differences]
        error = statistics.mean(differences) if differences else None
        avg = error + sim if error is not None else None
        metrics[key] = dict(n=len(values), mean=avg, sample_sd=statistics.stdev(differences) if len(values) > 1 else None,
                            sim=sim, error=error)
    return dict(completed=len(finished), valid=sum(all(k in m for k in motion_jobs.METRICS) for m in measured),
                metrics=metrics)


# Independent of the motion lock: analyzing logs never delays the next trial.
_analysis_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="motion-analysis")
_analysis_pending = set()
_analysis_guard = threading.Lock()


def _background_analysis(series_id, jobs):
    completed = [j for j in jobs if j.get("result", {}).get("outcome") == "completed"]
    if len(completed) != 3:
        return None
    report = _directory(series_id) / "identification.json"
    with _analysis_guard:
        if report.is_file():
            existing = json.loads(report.read_text())
            if existing.get("version") == 2:
                return existing
        if series_id not in _analysis_pending:
            _analysis_pending.add(series_id)
            _analysis_worker.submit(_analyze_and_save, series_id, completed, report)
    return {"phase": "running"}


def _analyze_and_save(series_id, completed, report):
    try:
        try:
            from motion_identification import analyze
            result = analyze(motion_jobs.STORE / "motion", completed)
            data = {"phase": "done", **result}
        except Exception:
            logging.exception("Unable to analyze motion series %s", series_id)
            data = {"phase": "error", "message": "保存したログから詳しい解析ができませんでした。"}
        data["version"] = 2
        tmp = report.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False))
        tmp.replace(report)
    finally:
        with _analysis_guard:
            _analysis_pending.discard(series_id)


def _blocked(series, jobs, config):
    if series["sim_phase"] != "done":
        return "先にシミュレーションを完了してください。"
    if series["simulation"]["outcome"] != "completed":
        return "シミュレーションが途中で停止しました。条件を変更してください。"
    if not config:
        return "最初に機体の接続設定をしてください。"
    if series["body"] != config.get("body"):
        return "試す機体の構成が変わりました。「別の条件を試す」からもう一度予測してください。"
    distance = series["condition"]["mode"] == "distance"
    if jobs and _setup_key(config, distance) != jobs[0]["setup_key"]:
        return "機体の設定が変わりました。新しい条件でシミュレーションから始めてください。"
    if distance:
        try:
            validate_distance_installation(config)
        except ValueError:
            return "往復試験の壁の設定と、使う機体の設定を確認してください。"
    if _plan_for(series["condition"]) != series["simulation"]["plan"]:
        return "試験の動きが更新されました。新しくシミュレーションを実行してください。"
    return ""


def state(series_id, lock):
    if not series_id:
        paths = list((motion_jobs.STORE / "motion-series").glob("*/series.json"))
        series_id = max(paths, key=lambda p: p.stat().st_mtime_ns).parent.name if paths else None
    try:
        config = motion_jobs.settings()
    except (OSError, ValueError):
        config = {}
    response = dict(configured=bool(config), busy=lock.locked(), series=None,
                    distance_configured=all(config.get(k) is not None for k in
                                            ("wall_m", "normal_deg", "launcher_drive_tag", "launcher_sha256")))
    if series_id:
        series = _read(series_id)
        jobs = _series_jobs(series_id)
        analysis = _analysis(series, jobs)
        cards = [dict(id=j["id"], phase=j["phase"], message=j["message"], runner_stage=j.get("runner_stage"),
                      result={k: j.get("result", {}).get(k) for k in ("outcome", "stop_reason")})
                 for j in jobs]
        directory = _directory(series_id)
        comparison = motion_nightly.read(directory)
        adoptable = bool(comparison and comparison["phase"] == "done"
                         and motion_refinement.adoptable(motion_jobs.STORE, directory))
        response["series"] = dict(**series, jobs=cards, analysis=analysis, complete=analysis["completed"] >= 3,
                                  model_adoptable=adoptable,
                                  refinement=motion_refinement.status(motion_jobs.STORE, directory),
                                  identification=_background_analysis(series_id, jobs),
                                  nightly=motion_nightly.read(_directory(series_id)),
                                  nightly_candidates=motion_nightly.CANDIDATES if analysis["valid"] == 3
                                  and series["condition"]["mode"] == "distance" else None,
                                  proposal=motion_proposal.status(_directory(series_id)) if analysis["completed"] == 3 else None,
                                  blocked_reason=_blocked(series, jobs, config))
    return response


def queue_nightly(payload, lock):
    if (not isinstance(payload, dict) or not {"id", "choice"} <= payload.keys() <= {"id", "choice", "now"}
            or not isinstance(payload["choice"], str) or type(payload.get("now", False)) is not bool):
        raise ValueError("深夜シムに渡す試験と変更項目を選んでください。")
    series_id = payload["id"]
    directory = _directory(series_id)
    entry = state(series_id, lock)["series"]
    completed = [j for j in _series_jobs(series_id) if j.get("result", {}).get("outcome") == "completed"]
    scope_fields = (*motion_model.SCOPE_FIELDS, "control", "alignment_hash")
    scopes = [{k: j.get("inspection", {}).get("identity", {}).get(k) for k in scope_fields} for j in completed]
    entry["model_scope"] = scopes[0] if scopes and all(scope == scopes[0] for scope in scopes) else None
    entry["raw_imu_samples"] = sum(j.get("inspection", {}).get("sensors", {}).get("imu", 0)
                                   for j in completed)
    existing = motion_nightly.read(directory)
    immediate = payload.get("now", False)
    if not (immediate and existing and existing["phase"] == "queued" and existing["choice"] == payload["choice"]):
        motion_nightly.queue(directory, entry, payload["choice"])
    if not immediate:
        return False
    motion_nightly.request_when_idle(directory)

    def execute():
        try:
            motion_nightly.run_one(motion_jobs.STORE, series_id=series_id)
        finally:
            lock.release()

    threading.Thread(target=execute, daemon=False).start()
    return True


def adopt_model(payload):
    if not isinstance(payload, dict) or payload.keys() != {"id"}:
        raise ValueError("採用する比較を選んでください。")
    motion_refinement.adopt(motion_jobs.STORE, _directory(payload["id"]))


def propose(payload, lock):
    if not isinstance(payload, dict) or payload.keys() != {"id"}:
        raise ValueError("提案する試験を選んでください。")
    series_id = payload["id"]
    directory = _directory(series_id)
    entry = state(series_id, lock)["series"]
    motion_proposal.start(directory, entry)


def next_run(payload, lock):
    if not isinstance(payload, dict) or payload.keys() != {"id", "attempt"} or type(payload["attempt"]) is not int:
        raise ValueError("試験の進み具合を再表示してください。")
    series = _read(payload["id"])
    jobs = _series_jobs(series["id"])
    attempt = len(jobs) + 1
    config = motion_jobs.settings()
    reason = _blocked(series, jobs, config)
    if reason:
        raise ValueError(reason)
    if attempt != payload["attempt"] or any(j["phase"] == "running" for j in jobs):
        raise ValueError("この操作はすでに受け付けています。試験状況を確認してください。")
    if _analysis(series, jobs)["completed"] >= 3:
        raise ValueError("実機3回の比較は完了しました。")
    series["batch_message"] = ""
    _save(series)
    return _dispatch(series, config, attempt, lock)


def _dispatch(series, config, attempt, lock):
    condition = series["condition"]

    def advance(job):
        # Only a live, successful supervised run can prepare another Options wait.
        # Reading/restoring historical states never calls this continuation.
        try:
            jobs = _series_jobs(series["id"])
            result = job.get("result", {})
            if result.get("outcome") != "completed" or not result.get("idle_verified"):
                reason = "ここで実機試験を止めました。機体の状態を確認してから再開してください。"
            elif _analysis(series, jobs)["completed"] >= 3:
                _background_analysis(series["id"], jobs)
                return False
            else:
                current = motion_jobs.settings()
                reason = _blocked(series, jobs, current)
                if not reason:
                    _dispatch(series, current, attempt + 1, lock)
                    return True
        except Exception as error:
            reason = f"次の回の準備を中断しました。{error}"
        series["batch_message"] = reason
        _save(series)
        return False

    reference = {key: series["simulation"][key] for key in ("source", "metrics")}
    request = dict(**condition, body=config["body"], drive_tag=config["drive_tag"], prediction=reference)
    context = dict(series_id=series["id"], attempt=attempt,
                   setup_key=_setup_key(config, condition["mode"] == "distance"))
    return motion_jobs.start(request, lock, config=config, job_id=f'{series["id"]}-{attempt}',
                             on_finished=advance, context=context)
