"""Run one saved SimSync feedback experiment in Isaac Sim only."""
from datetime import datetime, timezone
import fcntl
import json
import math
from pathlib import Path
import tempfile

from experiment import STORE
from motion_predict import predict

CANDIDATES = {
    "heading_less": "方位を保つ補正の比例ゲインを25%下げる",
    "heading_more": "方位を保つ補正の比例ゲインを25%上げる",
    "contact_045": "床との摩擦係数を静止・動摩擦ともに0.45で固定する",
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
    if read(directory):
        raise ValueError("この比較は深夜シムに登録済みです。")
    proposal = series.get("proposal") or {}
    _write(directory / "nightly.json", dict(phase="queued", created=datetime.now(timezone.utc).isoformat(),
                                           choice=choice, label=CANDIDATES[choice],
                                           condition=series["condition"], body=series["body"], real=real,
                                           reference="F405の自己位置推定", raw_imu_samples=series.get("raw_imu_samples"),
                                           proposal={k: proposal[k] for k in ("hypothesis", "experiment", "measurement")
                                                     if k in proposal}))


def _compare(result, real):
    metrics = result["metrics"]
    errors = {key: round(abs(metrics[key] - real[key]), 2) for key in AXES}
    errors["final_yaw_deg"] = round(abs(math.remainder(metrics["final_yaw_deg"] - real["final_yaw_deg"], 360)), 3)
    return dict(outcome=result["outcome"], errors=errors, metrics=metrics, physics=result["physics"])


def run_one(store=STORE, *, series_id=None):
    root = Path(store) / "motion-series"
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
            if entry and entry.get("phase") in ("queued", "running"):
                queued.append((entry["created"], path, entry))
        if not queued:
            return
        _, path, entry = min(queued)
        entry.update(phase="running")
        _write(path, entry)
        try:
            condition = {**entry["condition"], "body": entry["body"]}
            # Recompute both cases with the same model build and keep outputs private.
            baseline = predict(condition, path.parent / "nightly-baseline")
            if not baseline["physics"]:
                raise ValueError("基準条件をPhysXで実行できませんでした。")
            candidate = predict(condition, path.parent / "nightly-candidate", variation=entry["choice"])
            if baseline["physics"] != candidate["physics"]:
                raise ValueError("比較中にシムの車体モデルまたは制御ビルドが変わりました。")
            entry.update(phase="done", baseline=_compare(baseline, entry["real"]),
                         candidate=_compare(candidate, entry["real"]))
        except Exception as error:
            entry.update(phase="error", message=str(error))
        _write(path, entry)
        print(path.parent.name, entry["phase"], entry.get("message", ""), flush=True)


if __name__ == "__main__":
    run_one()
