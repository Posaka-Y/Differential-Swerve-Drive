"""Persistent supervised sessions shared by the SimSync motion forms."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import threading
from uuid import uuid4

from experiment import STORE

FIELDS = {"mode", "motion", "direction", "rpm", "seconds", "distance_m", "body", "drive_tag", "prediction",
          "spin_rpm", "spin_direction"}
METRICS = ("final_x_mm", "final_y_mm", "final_yaw_deg")


def settings():
    path = STORE / "motion-session.json"
    if not path.exists():
        return {}
    config = json.loads(path.read_text())
    return validate_config(config)


def validate_config(config):
    if not isinstance(config, dict) or not isinstance(config.get("host"), str):
        raise ValueError("接続設定の host を確認してください。mini PC上で実行する場合は空文字です。")
    if config["host"] and not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*", config["host"]):
        raise ValueError("SSH接続名を確認してください")
    if not isinstance(config.get("repo"), str) or not Path(config["repo"]).is_absolute():
        raise ValueError("運転チェックアウトの絶対パスを設定してください")
    if any(c in config["repo"] for c in "\r\n\0"):
        raise ValueError("運転チェックアウトのパスを確認してください")
    return config


CONFIG_FIELDS = {"host", "repo", "body", "drive_tag", "wall_m", "normal_deg", "launcher_sha256",
                 "launcher_drive_tag", "site_id", "test_stage", "drive_origin", "drive_polarity"}


def configure(data):
    if not isinstance(data, dict) or data.keys() - CONFIG_FIELDS:
        raise ValueError("設定項目を確認してください")
    config = validate_config(data)
    if not isinstance(config.get("body"), str) or not config["body"].strip() or len(config["body"]) > 120:
        raise ValueError("機体構成を120文字以内で入力してください")
    if not re.fullmatch(r"[0-9a-f]{8}", str(config.get("drive_tag", ""))):
        raise ValueError("照合する駆動タグは8桁の16進数です")
    if any(k in config for k in ("wall_m", "normal_deg", "launcher_sha256", "launcher_drive_tag")):
        from distance_session import validate_distance_installation
        validate_distance_installation({**config, "drive_tag": config.get("launcher_drive_tag")})
    STORE.mkdir(parents=True, exist_ok=True)
    path = STORE / "motion-session.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n")
    tmp.chmod(0o600)
    tmp.replace(path)


def load_jobs():
    jobs = [json.loads(p.read_text()) for p in (STORE / "motion").glob("*/session-state.json")]
    return sorted(jobs, key=lambda j: datetime.fromisoformat(j["created"]), reverse=True)


def status(lock):
    try:
        config = settings()
        message = "" if config else "接続設定 motion-session.json が必要です"
    except (OSError, ValueError) as error:
        config, message = {}, str(error)
    return dict(jobs=load_jobs(), busy=lock.locked(), configured=bool(config),
                configuration_message=message,
                distance_configured=all(config.get(k) is not None for k in
                                        ("wall_m", "normal_deg", "launcher_sha256", "launcher_drive_tag")),
                defaults={k: config.get(k, "") for k in ("body", "drive_tag")})


def write_state(directory, job):
    temp = directory / "session-state.tmp"
    temp.write_text(json.dumps(job, ensure_ascii=False, allow_nan=False))
    temp.replace(directory / "session-state.json")


def recover():
    for job in load_jobs():
        if job["phase"] == "running":
            job.update(phase="interrupted", message="SimSyncが中断されました。現地の停止状態を確認してください。")
            write_state(STORE / "motion" / job["id"], job)


def validate_request(data):
    if not isinstance(data, dict) or data.keys() - FIELDS:
        raise ValueError("足回り試験の入力項目を確認してください")
    if not isinstance(data.get("body"), str) or not 0 < len(data["body"].strip()) <= 120 or any(c in data["body"] for c in "\r\n\0"):
        raise ValueError("機体構成を入力してください")
    if not re.fullmatch(r"[0-9a-f]{8}", str(data.get("drive_tag", ""))):
        raise ValueError("照合する駆動タグを8桁の16進数で指定してください")
    if data.get("mode") not in ("timed", "distance"):
        raise ValueError("試験の終了条件を選んでください")
    values = data.get("prediction")
    if values is not None:
        if not isinstance(values, dict) or not isinstance(values.get("source"), str) or not values["source"].strip() or len(values["source"]) > 160:
            raise ValueError("Sim予測の出典を指定してください")
        metrics = values.get("metrics")
        if not isinstance(metrics, dict) or not metrics or metrics.keys() - set(METRICS):
            raise ValueError("予測する終端変位を指定してください")
        if any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 1e7 for v in metrics.values()):
            raise ValueError("予測値の数値を確認してください")


RUNNER_STAGES = {
    "lidar_start": "wall_ready",
    "straight_waiting_for_options": "waiting_for_options",
    "manual_waiting_for_options": "waiting_for_options",
    "straight_power_requested": "power_requested",
    "manual_power_requested": "power_requested",
    "straight_ready": "power_requested",
    "straight_arm_accepted": "power_requested",
    "straight_armed": "aligning",
    "manual_armed": "aligning",
    "straight_motion_requested": "moving",
    "float_profile_start": "moving",
    "straight_end": "finishing",
    "manual_end": "finishing",
}


def runner_stage(line):
    if line.startswith("Idle and power OFF verified"):
        return "checking_robot"
    if line.startswith("Applied ") and " power 0" in line:
        return "checking_sensors"
    if not line.startswith("{"):
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(line)
    except ValueError:
        return None
    return RUNNER_STAGES.get(data.get("event")) if isinstance(data, dict) else None


def start(data, lock, *, config=None, job_id=None, context=None, on_finished=None):
    validate_request(data)
    config = settings() if config is None else config
    if not config:
        raise ValueError("運転チェックアウトの接続設定が必要です")
    args = {**config, **data}
    if data["mode"] == "timed":
        from ground_session import build_ground_plan, run_ground as runner
        build_ground_plan(args)
    else:
        from distance_session import validate_distance, validate_distance_installation, run_distance as runner
        validate_distance_installation(args)
        validate_distance(args)
    job_id = job_id or uuid4().hex
    directory = STORE / "motion" / job_id
    directory.mkdir(parents=True)
    args["run_dir"] = str(directory)
    job = dict(id=job_id, created=datetime.now(timezone.utc).isoformat(), phase="running",
               request=data, runner_stage="connecting", message="現地ランナーを起動中", **(context or {}))
    write_state(directory, job)

    def execute():
        def log(message):
            line = str(message).strip()
            stage = runner_stage(line)
            if stage:
                job["runner_stage"] = stage
            job["message"] = line[-800:]
            write_state(directory, job)
        try:
            result = runner(args, log)
            job["runner_stage"] = "finishing"
            write_state(directory, job)
            from motion_review import inspect_run
            from motion_trace import inspect_trace
            for key, inspect in (("inspection", inspect_run), ("trace", inspect_trace)):
                try:
                    job[key] = inspect(directory, result, args)
                except Exception as error:
                    job[key] = {"issues": [str(error)], "status": "unavailable"}
            job.update(phase="done", message=result.get("stop_reason", ""), result=result)
        except Exception as error:
            job.update(phase="error", message=str(error))
        finally:
            transferred = False
            try:
                write_state(directory, job)
                if on_finished is not None:
                    transferred = on_finished(job)
            finally:
                if not transferred:
                    lock.release()

    threading.Thread(target=execute, daemon=False).start()
    return job_id
