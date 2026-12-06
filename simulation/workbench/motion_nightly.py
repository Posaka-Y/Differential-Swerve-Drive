"""Run one saved SimSync feedback experiment in Isaac Sim only."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import math
import subprocess
from pathlib import Path
import tempfile

from experiment import STORE
import motion_model
from motion_predict import predict

CANDIDATES = {
    "heading_less": "方位を保つ補正の比例ゲインを25%下げる",
    "heading_more": "方位を保つ補正の比例ゲインを25%上げる",
    "contact_035": "床との摩擦係数を静止・動摩擦ともに0.35で固定する",
    "contact_060": "床との摩擦係数を静止・動摩擦ともに0.60で固定する",
    "contact_045": "床との摩擦係数を静止・動摩擦ともに0.45で固定する",
    "steer_offset_p048": "全輪の斜行角オフセットを +0.48° に設定する",
    "steer_offset_p050": "全輪の斜行角オフセットを +0.50° に設定する",
    "steer_offset_p096": "全輪の斜行角オフセットを +0.96° に設定する",
    "steer_offset_n096": "全輪の斜行角オフセットを -0.96° に設定する",
}
AXES = ("final_x_mm", "final_y_mm", "final_yaw_deg")


def _write(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        json.dump(data, file, ensure_ascii=False, allow_nan=False)
        temporary = Path(file.name)
    temporary.replace(path)


def read(directory):
    path = directory / "nightly.json"
    return json.loads(path.read_text()) if path.is_file() else None


def queue(directory, series, choice):
    if choice not in CANDIDATES:
        raise ValueError("深夜のシムで比較する項目を選んでください。")
    if not series.get("complete") or series["condition"].get("mode") != "distance":
        raise ValueError("3回完走した距離往復の比較を選んでください。")
    comparison = series["analysis"]["metrics"]
    real = {key: comparison[key]["mean"] for key in AXES if comparison.get(key, {}).get("n") == 3}
    if len(real) != len(AXES):
        raise ValueError("3回分の帰着位置が測れた比較を選んでください。")
    identification = series.get("identification") or {}
    out_endpoint = ((identification.get("lateral") or {}).get("out_endpoint") or {})
    if identification.get("phase") == "done" and out_endpoint.get("n") == 3 and out_endpoint.get("mean_mm") is not None:
        real["out_y_mm"] = out_endpoint["mean_mm"]
    previous = read(directory)
    if previous and (previous["phase"] not in ("done", "error")
                     or (previous["phase"] == "done" and previous["choice"] == choice)):
        raise ValueError("この条件の比較は登録済みです。")
    if previous and previous["phase"] == "done":
        history = directory / "nightly-history"
        history.mkdir(exist_ok=True)
        _write(history / (previous["choice"] + ".json"), previous)
    proposal = series.get("proposal") or {}
    _write(directory / "nightly.json", dict(phase="queued", created=datetime.now(timezone.utc).isoformat(),
                                           choice=choice, label=CANDIDATES[choice], model_scope=series.get("model_scope"),
                                           condition=series["condition"], body=series["body"], real=real,
                                           reference="F405の自己位置推定", raw_imu_samples=series.get("raw_imu_samples"),
                                           proposal={k: proposal[k] for k in ("hypothesis", "experiment", "measurement")
                                                     if k in proposal}))


def request_when_idle(directory):
    path = directory / "nightly.json"
    entry = read(directory)
    if entry and entry.get("phase") == "queued":
        entry["waiting_for_resources"] = True
        _write(path, entry)


def _compare(result, real):
    metrics = result["metrics"]
    errors = {key: round(abs(metrics[key] - real[key]), 2) for key in AXES}
    errors["final_yaw_deg"] = round(abs(math.remainder(metrics["final_yaw_deg"] - real["final_yaw_deg"], 360)), 3)
    if "out_y_mm" in real and metrics.get("out_y_mm") is not None:
        errors["out_y_mm"] = round(abs(metrics["out_y_mm"] - real["out_y_mm"]), 2)
    details = {key: result[key] for key in ("model_version", "floor_friction", "steer_offset_deg", "inactive_model_version")
               if key in result}
    return dict(outcome=result["outcome"], errors=errors, metrics=metrics, physics=result["physics"], **details)


def resources_available():
    """Defer immediate pairs when an Isaac worker or substantial GPU load is present."""
    try:
        query = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, check=True, text=True, timeout=3,
        )
        gpu = [tuple(map(int, line.split(","))) for line in query.stdout.splitlines()]
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    if not gpu or not any(util < 20 and used < total * .75 for util, used, total in gpu):
        return False
    task_names = ("motion_physx.py", "lab_batch.py", "lateral_nights.py", "steer_tune.py", "drive_envelope.py",
                  "overnight_straight_trials.py", "lab_overnight.py")
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            arguments = path.read_bytes().split(b"\0")
        except OSError:
            continue
        if any(Path(arg.decode(errors="ignore")).name in task_names for arg in arguments):
            return False
    return True


def run_one(store=STORE, *, series_id=None, waiting_only=False):
    root = Path(store) / "motion-series"
    if (series_id is not None or waiting_only) and not resources_available():
        if series_id is not None:
            request_when_idle(root / series_id)
        return
    if not root.is_dir():
        return
    with (root / "nightly.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        queued = []
        paths = root.glob("*/nightly.json") if series_id is None else (root / series_id / "nightly.json",)
        for path in paths:
            entry = read(path.parent)
            if (entry and entry.get("phase") in ("queued", "running")
                    and (not waiting_only or entry.get("waiting_for_resources"))):
                queued.append((entry["created"], path, entry))
        if not queued:
            return
        _, path, entry = min(queued)
        entry.pop("waiting_for_resources", None)
        entry.update(phase="running")
        _write(path, entry)
        try:
            condition = {**entry["condition"], "body": entry["body"]}
            # Recompute both cases with the same model build and keep outputs private.
            output = path.parent / "nightly-pairs" / entry["choice"]
            model = motion_model.resolve(store, entry["condition"], entry["body"], entry.get("model_scope"))
            model_arg = {"model": model} if model else {}
            baseline = predict(condition, output / "baseline", **model_arg)
            if not baseline["physics"]:
                raise ValueError("基準条件をPhysXで実行できませんでした。")
            candidate = predict(condition, output / "candidate", variation=entry["choice"], **model_arg)
            if (baseline["physics"] != candidate["physics"]
                    or baseline.get("model_version") != candidate.get("model_version")):
                raise ValueError("比較中にシムの車体モデルまたは制御ビルドが変わりました。")
            entry.update(phase="done", baseline=_compare(baseline, entry["real"]),
                         candidate=_compare(candidate, entry["real"]))
        except Exception as error:
            entry.update(phase="error", message=str(error))
        _write(path, entry)
        print(path.parent.name, entry["phase"], entry.get("message", ""), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--waiting-only", action="store_true")
    run_one(waiting_only=parser.parse_args().waiting_only)
