"""Run a deterministic nominal chassis simulation from a supervised session plan."""
import csv
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import tempfile

from distance_session import _plan, validate_distance
from ground_session import MM_PER_RPM_S, MODULE_RADIUS_M, SPIN_MODE_DWELL_S, build_ground_plan
from motion_model import artifact_hashes, physical_parameters

TRACE_PERIOD_S = 0.020
# AutoStraight's neutral R1 sample interval.
DISTANCE_NEUTRAL_S = 0.15
# The auto runner calculates the wheel target as reference_rpm/1.1.
DISTANCE_RPM_SCALE = 1.1
STEER_OFFSET_LIMIT_DEG = 5.0
STEER_OFFSET_VARIATIONS = {
    "steer_offset_p048": 0.48,
    "steer_offset_p050": 0.50,
    "steer_offset_p096": 0.96,
    "steer_offset_n096": -0.96,
}


def _validate_steer_offset(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("斜行角オフセットは -5.0〜+5.0° の有限な数値で指定してください")
    if not -STEER_OFFSET_LIMIT_DEG <= value <= STEER_OFFSET_LIMIT_DEG or not math.isfinite(value):
        raise ValueError("斜行角オフセットは -5.0〜+5.0° の有限な数値で指定してください")
    return float(value)


CSV_FIELDS = (
    "time_s", "phase", "x_mm", "y_mm", "yaw_deg",
    "vx_mm_s", "vy_mm_s", "yaw_deg_s", "wheel_reference_rpm",
)
FRAME = "開始車体座標 +X 前、+Y 左、+yaw 反時計回り"
BASE_METHOD = (
    "実機と共通の計画から無滑りの車体運動学を積分。公称輪径65 mm、旋回時のユニット半径250 mm。"
    "摩擦、床の段差、舵の応答と追従誤差、制動、センサー雑音を含めていない。"
)
TIMED_METHOD = (
    "タイマーは動作ステップの始めから計時。旋回のモード切替待ち0.15秒を含み、"
    "公称方位が120°に達した場合はそこで停止。並進計画は実機と共通の公称距離制限で検証。"
)
DISTANCE_METHOD = (
    "計画の静止待ちと各脚の中立待ち後に目標距離まで進み、同じ公称経路で原点へ戻る。"
    "速度には運転側の1/1.1係数を適用。実機の先行停止、LiDAR監視と方位補正の過渡は省略。"
)


def _phase(kind, seconds, rpm=0.0, degrees=0.0):
    return dict(kind=kind, seconds=seconds, rpm=rpm, deg=degrees)


def _timed_phases(plan):
    for step in plan["steps"]:
        kind = step["kind"]
        duration = step["seconds"]
        if kind == "spin":
            dwell = min(SPIN_MODE_DWELL_S, duration)
            yield _phase("spin_mode_dwell", dwell)
            yield _phase("spin", duration - dwell, step["rpm"])
        else:
            yield _phase(kind, duration, step.get("rpm", 0.0), step.get("deg", 0.0))


def _distance_phases(plan):
    trial, = plan["trials"]
    reference = trial["wheel_rpm"] / DISTANCE_RPM_SCALE
    travel_s = trial["leg_m"] * 1000 / (reference * MM_PER_RPM_S)
    yield _phase("settle", plan["dwell_s"])
    yield _phase("out_neutral", DISTANCE_NEUTRAL_S)
    yield _phase("out", travel_s, reference)
    yield _phase("dwell_out", plan["dwell_s"])
    yield _phase("back_neutral", DISTANCE_NEUTRAL_S)
    yield _phase("back", travel_s, -reference)
    yield _phase("dwell_back", plan["dwell_s"])


def _rates(phase, yaw):
    speed = phase["rpm"] * MM_PER_RPM_S
    if phase["kind"] == "spin":
        # The deployed Central V2 RC reference is positive clockwise.
        return 0.0, 0.0, -math.degrees(speed / (MODULE_RADIUS_M * 1000))
    heading = math.radians(yaw + phase["deg"])
    return speed * math.cos(heading), speed * math.sin(heading), 0.0


def _integrate(phases, trace, yaw_limit):
    time, x, y, yaw = 0.0, 0.0, 0.0, 0.0
    trace.writerow((time, "start", x, y, yaw, 0, 0, 0, 0))
    reason = None
    for phase in phases:
        duration = phase["seconds"]
        vx, vy, turn = _rates(phase, yaw)
        crosses_guard = bool(turn and yaw_limit is not None and abs(yaw + turn * duration) >= yaw_limit)
        if crosses_guard:
            boundary = math.copysign(yaw_limit, turn)
            duration = (boundary - yaw) / turn

        for sample in range(1, math.ceil(duration / TRACE_PERIOD_S) + 1):
            elapsed = min(sample * TRACE_PERIOD_S, duration)
            trace.writerow((
                round(time + elapsed, 9), phase["kind"], round(x + vx * elapsed, 6),
                round(y + vy * elapsed, 6), round(yaw + turn * elapsed, 6),
                round(vx, 6), round(vy, 6), round(turn, 6), phase["rpm"],
            ))
        time += duration
        x += vx * duration
        y += vy * duration
        yaw += turn * duration
        if crosses_guard:
            yaw = boundary
            reason = f"公称旋回が方位上限 {yaw_limit:g}° に到達"
            break

    final = dict(final_x_mm=round(x, 6), final_y_mm=round(y, 6), final_yaw_deg=round(yaw, 6))
    return final, round(time, 6), reason


def _physics_environment():
    from experiment import PYTHON
    from pull_straight import ROOT

    # The Desktop checkout owns generated CAD and firmware libraries while
    # worktrees may only have source. An explicit override takes precedence.
    desktop = Path.home() / "Desktop/Differential-Swerve-Drive"
    files = (
        ("DSD_MOTION_USD", "output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda"),
        ("DSD_MOTION_LIBRARY", "tmp/isaac-sim-control-build/libdsd_sim_control.so"),
    )
    paths = [PYTHON]
    missing = ["Isaac LabのPython"] if not PYTHON.is_file() else []
    for key, relative in files:
        default = ROOT / relative if (ROOT / relative).is_file() else desktop / relative
        path = Path(os.environ.get(key, default)).expanduser().resolve()
        paths.append(path)
        if not path.is_file():
            missing.append(key)
    return paths, missing


def _run_physics(environment, folder, mode, plan, cap, body, friction=None, steer_offset_deg=None):
    python, usd, library = environment
    worker = Path(__file__).with_name("motion_physx.py")
    log = folder / "physx-runner.log"
    request_data = dict(mode=mode, plan=plan, wheel_cap_rpm=cap, body=body,
                        friction=friction, steer_offset_deg=steer_offset_deg)
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        scratch = Path(temporary)
        request = scratch / "request.json"
        request.write_text(json.dumps(request_data, ensure_ascii=False), encoding="utf-8")
        command = [str(python), str(worker), str(request), str(usd), str(library), str(scratch)]
        with log.open("w", encoding="utf-8") as output:
            env = {**os.environ, "OMNI_KIT_ACCEPT_EULA": "YES", "ACCEPT_EULA": "Y"}
            with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                  env=env, start_new_session=True) as process:
                try:
                    status = process.wait(timeout=480)
                except subprocess.TimeoutExpired as error:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                    raise ValueError(f"Isaac Sim の実行が8分で時間切れになりました。詳細は {log}") from error
        report = scratch / "physx-output.json"
        trace = scratch / "simulation-trace.csv"
        if status != 0 or not report.is_file() or not trace.is_file():
            raise ValueError(f"Isaac Sim の物理予測を完了できませんでした。詳細は {log}")
        result = json.loads(report.read_text(encoding="utf-8"))
        trace.replace(folder / trace.name)
        return result, log


def _trajectory(path):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = [[round(float(row[key]), 6) for key in ("time_s", "x_mm", "y_mm", "yaw_deg")]
                for row in csv.DictReader(stream)]
    if len(rows) > 140:
        return [rows[round(index * (len(rows) - 1) / 139)] for index in range(140)]
    return rows


def predict(condition, directory, *, variation=None, model=None):
    """Simulate the selected plan and save its initial-condition prediction."""
    mode = condition.get("mode")
    if mode == "timed":
        plan, wheel_cap = build_ground_plan(condition)
        phases = _timed_phases(plan)
        # A 180° bound means the plan intentionally turns past any heading guard.
        yaw_limit = None if plan["max_yaw_deg"] >= 180 else plan["max_yaw_deg"]
        method = BASE_METHOD + TIMED_METHOD
    elif mode == "distance":
        plan = _plan(validate_distance(condition))
        wheel_cap = plan["trials"][0]["wheel_rpm"]
        phases = _distance_phases(plan)
        yaw_limit = None
        method = BASE_METHOD + DISTANCE_METHOD
    else:
        raise ValueError("事前予測の終了条件に時間または距離を指定してください")

    friction = physical_parameters(model).get("friction", {}).get("center") if model is not None else None
    steer_offset_deg = model.get("steer_offset_deg") if model is not None else None
    if variation == "heading_less":
        plan["trials"][0]["hold"]["kp"] *= .75
    elif variation == "heading_more":
        plan["trials"][0]["hold"]["kp"] *= 1.25
    elif variation in ("contact_035", "contact_045", "contact_060"):
        friction = int(variation[-3:]) / 100
    elif variation in STEER_OFFSET_VARIATIONS:
        steer_offset_deg = STEER_OFFSET_VARIATIONS[variation]
    elif variation is not None:
        raise ValueError("未知のシム試験条件です")
    steer_offset_deg = _validate_steer_offset(steer_offset_deg)
    environment, missing = _physics_environment()
    inactive_model = None
    if model and not missing:
        hashes = artifact_hashes(model)
        for key, path in zip(("usd", "library"), environment[1:]):
            expected = hashes.get(key)
            if expected and sha256(path.read_bytes()).hexdigest() != expected:
                inactive_model, model = model["version"], None
                friction = friction if (variation or "").startswith("contact_") else None
                steer_offset_deg = STEER_OFFSET_VARIATIONS.get(variation)
                break

    folder = Path(directory).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    trace_path = folder / "simulation-trace.csv"
    report_path = folder / "simulation-prediction.json"
    paths = {path.name: str(path) for path in (trace_path, report_path)}
    if missing and (variation is not None or model is not None):
        raise ValueError("深夜の比較にはIsaac Simが必要です")
    if missing and mode == "distance" and condition["rpm"] >= 100:
        raise ValueError("100 rpm以上の往復予測にはIsaac Simが必要です")
    if missing:
        with trace_path.open("w", encoding="utf-8", newline="") as stream:
            trace = csv.writer(stream)
            trace.writerow(CSV_FIELDS)
            final, seconds, guard_stop = _integrate(phases, trace, yaw_limit)
        source = "物理モデル未使用・CPU公称運動学"
        method = f"Isaac Sim の要件不足（{', '.join(missing)}）。" + method
        physics = None
    else:
        arguments = (environment, folder, mode, plan, wheel_cap, condition.get("body") or "")
        physics_kwargs = {}
        if friction is not None:
            physics_kwargs["friction"] = friction
        if steer_offset_deg is not None:
            physics_kwargs["steer_offset_deg"] = steer_offset_deg
        physical, log = _run_physics(*arguments, **physics_kwargs)
        final, seconds, guard_stop = physical["metrics"], physical["duration_s"], physical["stop"]
        source = "Isaac Sim / PhysX・CADモデル"
        hardware = "車体のみ" if physical["chassis_only"] else "全体CAD"
        method = (
            f"{hardware}の平面接触で共有のホスト操舵コアと車輪制御コアを実行。"
            "実機と共通の動作計画、1 ms制御・5 msの物理更新（制御区間内のセンサー値保持）、"
            "PhysXの車体姿勢を使用。現地の摩擦、機体の個体差、LiDAR壁・障害物、通信は模擬範囲外。"
        )
        if not physical["chassis_only"]:
            method += "入力した機体名に合わせた部品や質量の調整は行わず、全体CADで予測。"
        if mode == "distance":
            method += "車体の前後位置で往路の停止と原点への復帰を判定。"
        physics = {key: physical[key] for key in
                   ("chassis_only", "physics_step_ms", "usd_sha256", "firmware_sha256")}
        if model and any(physics.get(key) != expected for key, expected in model.get("physics", {}).items()):
            raise ValueError("実行中の車体モデルまたは制御ビルドが採用時と一致しません。")
        paths[log.name] = str(log)

    result = dict(source=source, metrics=final, method=method, frame=FRAME, plan=plan,
                  wheel_cap_rpm=wheel_cap, duration_s=seconds, outcome="stopped" if guard_stop else "completed",
                  stop_reason=guard_stop or ("物理モデルで計画を完了" if physics else "公称計画を完了"),
                  paths=paths, physics=physics, trajectory=_trajectory(trace_path),
                  model_version=model["version"] if model else None, floor_friction=friction,
                  steer_offset_deg=steer_offset_deg)
    if inactive_model:
        result["inactive_model_version"] = inactive_model
    report_path.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                           encoding="utf-8")
    return result
