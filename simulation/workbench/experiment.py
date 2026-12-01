"""One fixed-fixture experiment. Compare steady-state observations in wheel coordinates."""
import hashlib
import json
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ISAAC = HERE.parent / "isaac_sim"
ROOT = ISAAC.parents[1]
STORE = ROOT / ".local/sim-real-lab"
PYTHON = Path(os.environ.get("DSD_ISAAC_PYTHON", Path.home() / "projects/IsaacLab-6.1/.venv/bin/python"))
PROFILE = ISAAC / "steer_tune_envelope_2026-11-29.json"
sys.path.insert(0, str(ISAAC))
from drive import DEFAULT_ASSET, DRIVE_RATIO

LOGS = [
    "staircase-long-highrpm-constraint-2026-07-07T04-49-46-624Z.log",
    "staircase-reverse-representative-2026-07-07T04-55-26-552Z.log",
]
SAMPLE = re.compile(r"^run=1 step=(\d+) .*? i1=(-?\d+) .*? i2=(-?\d+) .*? driveMode=-?\d+/(-?\d+) .*? wheel=(-?\d+)$")


def parse_logs(files):
    result = []
    for name, lines in files:
        groups = {}
        complete = set()
        records = lines.decode().splitlines()
        if sum(line.startswith("START:") for line in records) != 1 or not any(line.startswith("STOP:") for line in records):
            raise ValueError(f"{name} は開始・停止を含む1回分の空転階段試験ログを選んでください")
        for line in records:
            if line.startswith("STEP_OK:"):
                step_match = re.match(r"STEP_OK: step=(\d+) ", line)
                if not step_match:
                    raise ValueError(f"{name} の完了行を読み取れません")
                complete.add(int(step_match[1]))
            match = SAMPLE.match(line)
            if match:
                step, a, b, speed, cmd = map(int, match.groups())
                groups.setdefault(step, []).append((cmd / 1000, speed / 1000 * DRIVE_RATIO, abs(a - b) / 2))
        for step in sorted(complete):
            window = groups.get(step, [])[-50:]
            if len(window) != 50:
                raise ValueError(f"{name} step {step} の定速記録が不足しています")
            rpm, speed, current = map(statistics.mean, zip(*window))
            if abs(rpm) >= 499:
                result.append(dict(rpm=round(rpm, 3), speed=speed, current=current, source=name,
                                   sha256=hashlib.sha256(lines).hexdigest(), samples=len(window)))
    if (len(result) != 7 or sum(row["rpm"] > 0 for row in result) != 5
            or len({row["rpm"] for row in result}) != 7
            or any(abs(row["rpm"]) > 469 * DRIVE_RATIO for row in result)):
        raise ValueError("定速7条件の記録がそろっていません")
    return result


def workspace(dataset):
    if dataset == "original":
        return STORE
    if not re.fullmatch("[a-f0-9]{64}", dataset):
        raise ValueError("ログの識別子が不正です")
    path = STORE / "datasets" / dataset
    if not (path / "observations.json").is_file():
        raise ValueError("ログが見つかりません")
    return path


def measured(dataset="original"):
    if dataset == "original":
        return parse_logs((name, (ROOT / "firmware/logs" / name).read_bytes()) for name in LOGS)
    return json.loads((workspace(dataset) / "observations.json").read_text())


def import_logs(files):
    files = sorted(files, key=lambda item: hashlib.sha256(item[1]).hexdigest())
    observations = parse_logs(files)
    key = hashlib.sha256(b"".join(hashlib.sha256(body).digest() for _, body in files)).hexdigest()
    parent = STORE / "datasets"
    parent.mkdir(exist_ok=True, parents=True)
    destination = parent / key
    if not destination.exists():
        with tempfile.TemporaryDirectory(dir=parent) as temp:
            folder = Path(temp) / "bundle"
            folder.mkdir()
            for i, (_, body) in enumerate(files):
                (folder / f"source-{i+1}.log").write_bytes(body)
            (folder / "observations.json").write_text(json.dumps(observations))
            folder.rename(destination)
    return key


def compare(report, real):
    cases = {case["wheel_rpm"]: case for case in report["cases"] if case["steer_rpm"] == 0}
    rows = []
    for obs in real:
        case = cases[obs["rpm"]]
        speed = case["cruise_mean_rpm"][1]
        current = case["cruise_mean_drive_current_raw"]
        rows.append(dict(**obs, sim_speed=speed, sim_current=current, gap=current - obs["current"]))
    rms = lambda values: math.sqrt(statistics.mean(x*x for x in values))
    return dict(load=report["wheel_load_nm"], rows=rows,
                fit=rms(r["gap"] for r in rows if r["rpm"] > 0),
                check=rms(r["gap"] for r in rows if r["rpm"] < 0))


def models(dataset="original"):
    real = measured(dataset)
    reports = json.loads((HERE / "reference.json").read_text()) if dataset == "original" else []
    for path in sorted(workspace(dataset).glob("runs/*/result.json")):
        reports.append(json.loads(path.read_text()))
    return [compare(report, real) for report in reports]


def options(history):
    used = {round(m["load"], 4) for m in history}
    best = min(history, key=lambda m: m["fit"])["load"]
    remaining = [v / 1000 for v in range(81) if v / 1000 not in used]
    neighbors = sorted(remaining, key=lambda v: abs(v - best))[:6]
    # Also let the planner test a region far from the current training optimum.
    coverage = sorted(remaining, key=lambda v: min(abs(v-u) for u in used), reverse=True)
    return list(dict.fromkeys([*neighbors, *coverage[:2]]))


def plan(history):
    candidates = options(history)[:8]
    if not candidates:
        raise ValueError("探索範囲の候補をすべて試しました")
    payload = dict(history=[{"load": m["load"], "fit_rms": m["fit"]} for m in history],
                   choices=candidates)
    # Invoke the existing constrained Codex CLI adapter under the Isaac environment.
    run = subprocess.run([str(PYTHON), str(HERE / "planner.py")], input=json.dumps(payload),
                         capture_output=True, text=True, timeout=120, cwd=ROOT)
    if run.returncode == 0:
        value = json.loads(run.stdout.strip().splitlines()[-1])
        if value.get("load") in candidates and isinstance(value.get("reason"), str) and value["reason"].strip():
            return dict(**value, author="Codex")
    return dict(load=candidates[0], author="規則ベース",
                reason="Codexを利用できないため、正転の電流指令誤差が最小のモデルに最も近い未試験の抵抗を試します。")


def simulate(proposal, directory, real):
    args = [str(PYTHON), str(ISAAC / "drive_envelope.py"), "--visualizer", "none", "--device", "cpu",
            "--steer-cap", "full", "--gain-profile", str(PROFILE), "--wheel-tuning", ".75", "1.5", ".15", "8",
            "--ramp-seconds", "2.4", "--cruise-seconds", "2", "--wheel-load", str(proposal["load"]),
            "--wheel-sweep", *[str(row["rpm"]) for row in real], "--output", str(directory / "pending.json")]
    (directory / "inputs.json").write_text(json.dumps(dict(command=args, observations=real,
        sim_inputs={str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in (DEFAULT_ASSET, PROFILE, ROOT / "tmp/isaac-steer-control-build/libdsd_sim_control.so",
                                 *(ISAAC / name for name in ("drive.py", "steer_tune.py", "drive_envelope.py", "lab_batch.py")))}), indent=2))
    with (directory / "isaac.log").open("w") as log:
        subprocess.run(args, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600,
                       env={**os.environ, "OMNI_KIT_ACCEPT_EULA": "YES", "ACCEPT_EULA": "Y"})
    result = json.loads((directory / "pending.json").read_text())
    compare(result, real)
    (directory / "pending.json").replace(directory / "result.json")
