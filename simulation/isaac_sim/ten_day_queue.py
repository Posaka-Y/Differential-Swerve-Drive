#!/usr/bin/env python3
"""Resumable 10-day autonomous simulation queue runner (Main + Sub tracks)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import ten_day_review

TOKYO = ZoneInfo("Asia/Tokyo")
ROOT = Path(__file__).resolve().parents[2]
ISAAC_PYTHON = Path(os.environ.get("ISAAC_SIM_PYTHON", str(Path.home() / "isaacsim-env/bin/python")))
LAB_PYTHON = Path(os.environ.get("DSD_LAB_PYTHON", str(Path.home() / "projects/IsaacLab-6.1/.venv/bin/python")))
BUILD_DIR = ROOT / "tmp/isaac-sim-control-build"
UPPER_LIB = ROOT / "tmp/upper-path/host/libupper_arm_path.so"
CONTROL_LIB = BUILD_DIR / "libdsd_sim_control.so"
F405_LIB = BUILD_DIR / "libdsd_sim_f405.so"
HOMING_LIB = BUILD_DIR / "libupper_homing_physx.so"
HOMING_TEST_BIN = BUILD_DIR / "upper_homing_test"

DEFAULT_RUN_ROOT = ROOT / "tmp/ten-day-sim-20261225"
DEFAULT_REVIEW_DIR = ROOT / "output/sim-review/ten-day-20261225"
MIN_FREE_DISK_GIB = 30.0


@dataclass(frozen=True)
class SimJob:
    job_id: str
    day: int
    slot: str  # "day" | "night"
    track: str  # "main" | "sub"
    title: str
    cmd: list[str]
    timeout_s: int
    output_path: str
    env: dict[str, str] = field(default_factory=dict)
    depends_on: tuple[str, ...] = ()
    dynamic_until_0550: bool = False


def common_isaac_env() -> dict[str, str]:
    return {
        "OMNI_KIT_ACCEPT_EULA": "YES",
        "ACCEPT_EULA": "Y",
        "OMNI_KIT_DISABLE_TELEMETRY": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "PYTHONUNBUFFERED": "1",
    }


def build_default_jobs(run_root: Path = DEFAULT_RUN_ROOT) -> list[SimJob]:
    """Return the ordered 10-day Main (Track 1) + Sub (Track 2) job catalog."""
    ip = str(ISAAC_PYTHON)
    lp = str(LAB_PYTHON)
    py = sys.executable or "python3"
    ie = common_isaac_env()

    def out(rel: str) -> str:
        return str(run_root / rel)

    jobs = [
        # --- Day 1 ---
        SimJob(
            job_id="day1_unit_baseline",
            day=1,
            slot="day",
            track="main",
            title="ホスト単体テスト一括回帰確認（自己位置・上半身・シム・SimSync・USB）",
            cmd=[
                ip, "-m", "unittest",
                "tools.localization.test_localization",
                "tools.localization.test_timber_lines",
                "tools.localization.test_scan_map",
                "tools.usb.test_host_usb_v1",
                "simulation.isaac_sim.test_pickup_descent_gate",
                "simulation.isaac_sim.test_opening_to_trench",
                "simulation.isaac_sim.test_trench_entry",
                "simulation.workbench.test_ground_session",
                "simulation.workbench.test_motion_predict",
            ],
            timeout_s=900,
            output_path=out("logs/day1_unit_baseline.log"),
            env={"PYTHONUNBUFFERED": "1"},
        ),
        SimJob(
            job_id="day1_04a_speed_sweep",
            day=1,
            slot="day",
            track="main",
            title="サプライ回収 04a 速度スイープ（0.05〜0.40 m/s、5 mm限界速度特定）",
            cmd=[
                ip, "simulation/isaac_sim/pickup_hold_trial.py",
                "--library", str(UPPER_LIB),
                "--speeds", "0.05", "0.10", "0.15", "0.20", "0.25", "0.30", "0.40",
                "--output", out("day1/04a-speed-sweep.json"),
            ],
            timeout_s=3600,
            output_path=out("day1/04a-speed-sweep.json"),
            env=ie,
        ),
        SimJob(
            job_id="day1_upper_homing",
            day=1,
            slot="day",
            track="main",
            title="上半身原点出し ホスト試験＋PhysX検証",
            cmd=[
                "bash", "-lc",
                f'"{HOMING_TEST_BIN}" && "{ip}" simulation/isaac_sim/homing_physx.py '
                f'--library "{HOMING_LIB}" --output "{out("day1/upper-homing-physx.json")}"',
            ],
            timeout_s=2700,
            output_path=out("day1/upper-homing-physx.json"),
            env=ie,
        ),
        SimJob(
            job_id="night1_lab_translation_120",
            day=1,
            slot="night",
            track="main",
            title="Lab 並進8方向 Optuna（120 rpm・3 m・F405横ずれ操舵ゲイン探索）",
            cmd=[
                lp, "simulation/isaac_sim/campaign.py", "night",
                out("night1/lab-translation-120"),
                "--objective", "translation",
                "--cruise-rpm", "120",
                "--distance-m", "3",
                "--envs", "8",
                "--trials", "24",
                "--hours", "5.2",
                "--device", "cuda:0",
                "--library", str(CONTROL_LIB),
                "--f405-library", str(F405_LIB),
                "--monitor-every", "8",
                "--monitor-minutes", "15",
            ],
            timeout_s=19800,
            output_path=out("night1/lab-translation-120"),
            env=ie,
        ),

        # --- Day 2 ---
        SimJob(
            job_id="day2_04b_05_pickup_braking",
            day=2,
            slot="day",
            track="main",
            title="サプライ回収 04b/05 カメラ＋オドメトリ結合・制動捕球 PhysX",
            cmd=[
                ip, "simulation/isaac_sim/pickup_braking_trials.py",
                "--library", str(UPPER_LIB),
                "--speeds", "0.10", "0.20", "0.30", "0.40",
                "--phases", "0", "1",
                "--fine", "--execute-arm",
                "--output", out("day2/pickup-braking-04b-05.json"),
            ],
            timeout_s=5400,
            output_path=out("day2/pickup-braking-04b-05.json"),
            env=ie,
        ),
        SimJob(
            job_id="night2_lab_ramp_120",
            day=2,
            slot="night",
            track="main",
            title="Lab 加減速ランプ Optuna（120 rpm・3 m・発進/制動勾配 50〜100 rpm/s）",
            cmd=[
                lp, "simulation/isaac_sim/campaign.py", "night",
                out("night2/lab-distance-ramp-120"),
                "--objective", "distance-ramp",
                "--cruise-rpm", "120",
                "--distance-m", "3",
                "--envs", "6",
                "--trials", "24",
                "--hours", "5.2",
                "--device", "cuda:0",
                "--library", str(CONTROL_LIB),
                "--f405-library", str(F405_LIB),
                "--monitor-every", "8",
                "--monitor-minutes", "15",
            ],
            timeout_s=19800,
            output_path=out("night2/lab-distance-ramp-120"),
            env=ie,
        ),

        # --- Day 3 ---
        SimJob(
            job_id="day3_red11_short_physx",
            day=3,
            slot="day",
            track="sub",
            title="【サブ】Red11 短縮プラン（-185.8 mm）統合 PhysX 4球収納検証",
            cmd=[
                ip, "simulation/isaac_sim/opening_four_ball.py",
                "--library", str(UPPER_LIB),
                "--plan", "simulation/isaac_sim/opening_four_ball_plan_red11_short.json",
                "--output", out("day3/opening-red11-short"),
            ],
            timeout_s=5400,
            output_path=out("day3/opening-red11-short"),
            env=ie,
        ),
        SimJob(
            job_id="day3_opening_margin_sweep",
            day=3,
            slot="day",
            track="sub",
            title="【サブ】開幕4球 投入余裕感度・第3トレンチ接続照合",
            cmd=[
                ip, "simulation/isaac_sim/opening_to_trench_chain.py",
                "--library", str(UPPER_LIB),
                "--recording", out("day3/opening-red11-short"),
            ],
            timeout_s=1800,
            output_path=str(ROOT / "tmp/track-c/trench-handoff.json"),
            env=ie,
            depends_on=("day3_red11_short_physx",),
        ),
        SimJob(
            job_id="night3_f405_high_rpm",
            day=3,
            slot="night",
            track="main",
            title="定例 F405 高 rpm 直進（300〜1200 rpm・2ワーカー・12/06仮説追試）",
            cmd=[
                ip, "simulation/isaac_sim/parallel_overnight.py",
                "--output", out("night3/straight-f405-night"),
                "--workers", "2",
                "--cpu-threads", "2",
            ],
            timeout_s=20400,
            output_path=out("night3/straight-f405-night/summary.json"),
            env=ie,
            dynamic_until_0550=True,
        ),

        # --- Day 4 ---
        SimJob(
            job_id="day4_opening_video_and_trench_turn",
            day=4,
            slot="day",
            track="sub",
            title="【サブ】Red11短縮 動画生成＋第3トレンチ旋回/後ろ向き進入 PhysX",
            cmd=[
                "bash", "-lc",
                f'"{ip}" simulation/isaac_sim/opening_four_ball_video.py '
                f'"{out("day3/opening-red11-short/trace.jsonl")}" "{out("day4/opening-red11-short.mp4")}" '
                f'&& "{ip}" simulation/isaac_sim/trench_turn_trial.py plan "{out("day4/trench-turn")}" '
                f'&& "{ip}" simulation/isaac_sim/trench_turn_trial.py run "{out("day4/trench-turn")}"',
            ],
            timeout_s=5400,
            output_path=out("day4/trench-turn"),
            env=ie,
            depends_on=("day3_red11_short_physx",),
        ),
        SimJob(
            job_id="night4_f405_high_rpm_2",
            day=4,
            slot="night",
            track="main",
            title="定例 F405 高 rpm 直進 2日目（別シード・ホールドアウト追試）",
            cmd=[
                ip, "simulation/isaac_sim/parallel_overnight.py",
                "--output", out("night4/straight-f405-night-2"),
                "--workers", "2",
                "--cpu-threads", "2",
            ],
            timeout_s=20400,
            output_path=out("night4/straight-f405-night-2/summary.json"),
            env=ie,
            dynamic_until_0550=True,
        ),

        # --- Day 5 ---
        SimJob(
            job_id="day5_trench_entry_suite",
            day=5,
            slot="day",
            track="sub",
            title="【サブ】開幕完了→第3トレンチ後ろ向き進入 境界条件検証",
            cmd=[
                ip, "simulation/isaac_sim/trench_entry.py",
                "--trench", "3",
                "--motor-rpm", "60",
                "--output", out("day5/trench-entry-red3.json"),
            ],
            timeout_s=2400,
            output_path=out("day5/trench-entry-red3.json"),
            env=ie,
        ),
        SimJob(
            job_id="day5_trench_lines_and_corridor",
            day=5,
            slot="day",
            track="main",
            title="第3トレンチ木枠直線照合評価＋平行壁部分補正ゲインスイープ",
            cmd=[
                "bash", "-lc",
                f'"{ip}" -m tools.localization.eval_trench_lines > "{out("day5/trench-lines-eval.txt")}" '
                f'&& "{ip}" -m simulation.isaac_sim.localization_corridor_trials --gain-sweep '
                f'> "{out("day5/corridor-gain-sweep.txt")}"',
            ],
            timeout_s=2400,
            output_path=out("day5/trench-lines-eval.txt"),
            env={"PYTHONUNBUFFERED": "1"},
        ),
        SimJob(
            job_id="night5_lab_translation_200",
            day=5,
            slot="night",
            track="main",
            title="Lab 並進8方向 Optuna 速度拡大（200 rpm・3 m）",
            cmd=[
                lp, "simulation/isaac_sim/campaign.py", "night",
                out("night5/lab-translation-200"),
                "--objective", "translation",
                "--cruise-rpm", "200",
                "--distance-m", "3",
                "--envs", "8",
                "--trials", "24",
                "--hours", "5.2",
                "--device", "cuda:0",
                "--library", str(CONTROL_LIB),
                "--f405-library", str(F405_LIB),
                "--monitor-every", "8",
                "--monitor-minutes", "15",
            ],
            timeout_s=19800,
            output_path=out("night5/lab-translation-200"),
            env=ie,
        ),

        # --- Day 6 ---
        SimJob(
            job_id="day6_drive_envelope_and_steer_delay",
            day=6,
            slot="day",
            track="main",
            title="車輪・ステア同時回転数包絡（469 rpm・3 ms遅延）＋ステア遅延比較",
            cmd=[
                "bash", "-lc",
                f'"{lp}" simulation/isaac_sim/drive_envelope.py --visualizer none --device cpu '
                f'--library "{CONTROL_LIB}" '
                f'--steer-cap full --grid 7 --motor-budget 469 --delay-ms 3 '
                f'--steer-load .12 --wheel-load .07 --ramp-seconds 1.8 --cruise-seconds .8 '
                f'--gain-profile simulation/isaac_sim/steer_tune_envelope_2026-11-29.json '
                f'--wheel-tuning .75 1.5 .10 8 --output "{out("day6/drive-envelope-469.json")}" '
                f'&& "{lp}" simulation/isaac_sim/steer_tune.py --visualizer none --device cpu '
                f'--library "{CONTROL_LIB}" '
                f'--cases simulation/isaac_sim/steer_tune_delay_cases_2026-11-29.json '
                f'--gain-profile simulation/isaac_sim/steer_tune_response_2026-11-29.json '
                f'--output "{out("day6/steer-tune-delay.json")}"',
            ],
            timeout_s=5400,
            output_path=out("day6/drive-envelope-469.json"),
            env=ie,
        ),
        SimJob(
            job_id="night6_lab_ramp_200",
            day=6,
            slot="night",
            track="main",
            title="Lab 加減速ランプ Optuna 速度拡大（200 rpm・3 m・12レーン・S字加減速）",
            cmd=[
                lp, "simulation/isaac_sim/campaign.py", "night",
                out("night6/lab-distance-ramp-200"),
                "--objective", "distance-ramp",
                "--cruise-rpm", "200",
                "--distance-m", "3",
                "--envs", "12",
                "--s-curve-max", "0.5",
                "--trials", "24",
                "--hours", "5.2",
                "--device", "cuda:0",
                "--library", str(CONTROL_LIB),
                "--f405-library", str(F405_LIB),
                "--monitor-every", "8",
                "--monitor-minutes", "15",
            ],
            timeout_s=19800,
            output_path=out("night6/lab-distance-ramp-200"),
            env=ie,
        ),

        # --- Day 7 ---
        SimJob(
            job_id="day7_upper_actuator_and_motion",
            day=7,
            slot="day",
            track="main",
            title="上半身 動力学試験＋可動域・禁止領域グリッド照合",
            cmd=[
                "bash", "-lc",
                f'"{ip}" simulation/isaac_sim/upper_actuator.py '
                f'--config simulation/isaac_sim/upper_actuator_demo.json '
                f'--output "{out("day7/upper-actuator-dynamics.json")}" '
                f'&& "{ip}" simulation/isaac_sim/upper_motion.py '
                f'--config simulation/isaac_sim/upper_motion_example.json --grid 9 '
                f'--output "{out("day7/upper-motion-reconciled.usda")}" '
                f'--physics-output "{out("day7/upper-motion-physx.usda")}"',
            ],
            timeout_s=3600,
            output_path=out("day7/upper-actuator-dynamics.json"),
            env=ie,
        ),
        SimJob(
            job_id="night7_opening_side_push_sweep",
            day=7,
            slot="night",
            track="sub",
            title="【サブ】開幕側面押し パラメータ掃引（32シード・球散らばり分布）",
            cmd=[
                ip, "simulation/isaac_sim/opening_side_push.py",
                "--seeds", "32",
                "--output", out("night7/opening-side-push-32.csv"),
            ],
            timeout_s=18000,
            output_path=out("night7/opening-side-push-32.csv"),
            env=ie,
        ),

        # --- Day 8 ---
        SimJob(
            job_id="day8_pickup_and_deposit_bench",
            day=8,
            slot="day",
            track="sub",
            title="【サブ】球捕球ベンチ＋赤/青かご投入ベンチ",
            cmd=[
                "bash", "-lc",
                f'"{ip}" simulation/isaac_sim/ball_pickup_bench.py --library "{UPPER_LIB}" '
                f'> "{out("day8/ball-pickup-bench.txt")}" '
                f'&& "{ip}" simulation/isaac_sim/camp_deposit_bench.py --library "{UPPER_LIB}" '
                f'--team both --count 4 --output "{out("day8/camp-deposit-both.json")}"',
            ],
            timeout_s=5400,
            output_path=out("day8/camp-deposit-both.json"),
            env=ie,
        ),
        SimJob(
            job_id="night8_lab_command_scale",
            day=8,
            slot="night",
            track="main",
            title="Lab 速度指令倍率 Optuna（24環境・30試行・マルチ方向）",
            cmd=[
                lp, "simulation/isaac_sim/campaign.py", "night",
                out("night8/lab-command-scale"),
                "--objective", "command-scale",
                "--envs", "24",
                "--trials", "30",
                "--hours", "5.2",
                "--device", "cuda:0",
                "--library", str(CONTROL_LIB),
                "--f405-library", str(F405_LIB),
                "--monitor-every", "8",
                "--monitor-minutes", "15",
            ],
            timeout_s=19800,
            output_path=out("night8/lab-command-scale"),
            env=ie,
        ),

        # --- Day 9 ---
        SimJob(
            job_id="day9_central_sil_and_occlusion",
            day=9,
            slot="day",
            track="main",
            title="中央安全契約 SIL（host CTest）＋大会木枠オクルージョン調査",
            cmd=[
                "bash", "-lc",
                f'cmake -S central_firmware -B "{out("day9/central-host-build")}" -DCMAKE_BUILD_TYPE=Release '
                f'&& cmake --build "{out("day9/central-host-build")}" --parallel '
                f'&& ctest --test-dir "{out("day9/central-host-build")}" --output-on-failure '
                f'&& "{ip}" simulation/isaac_sim/timber_occlusion_survey.py --repeats 8 '
                f'--output "{out("day9/timber-occlusion.json")}"',
            ],
            timeout_s=3600,
            output_path=out("day9/timber-occlusion.json"),
            env=ie,
        ),
        SimJob(
            job_id="night9_lab_holdout_batch",
            day=9,
            slot="night",
            track="main",
            title="最終ホールドアウト Isaac Lab ドメインランダム化一括採点（32環境・seed 2027）",
            cmd=[
                lp, "simulation/isaac_sim/lab_batch.py",
                "--visualizer", "none",
                "--device", "cuda:0",
                "--library", str(CONTROL_LIB),
                "--num-envs", "32",
                "--randomize",
                "--seed", "2027",
                "--friction-range", "0.25", "0.85",
                "--torque-scale-range", "0.90", "1.10",
                "--output", out("night9/lab-holdout-32.json"),
            ],
            timeout_s=14400,
            output_path=out("night9/lab-holdout-32.json"),
            env=ie,
        ),

        # --- Day 10 ---
        SimJob(
            job_id="day10_final_summary",
            day=10,
            slot="day",
            track="main",
            title="10日間総括・Astra最終ブリーフ＆実機再開チェックリスト生成",
            cmd=[
                py, "simulation/isaac_sim/ten_day_queue.py", "summary",
                "--run-root", str(run_root),
                "--final-brief",
            ],
            timeout_s=600,
            output_path=str(DEFAULT_REVIEW_DIR / "FINAL_AI_BRIEF.md"),
            env={"PYTHONUNBUFFERED": "1"},
        ),
    ]
    return jobs


def current_slot(now: datetime) -> str:
    """Return 'night' during 00:00-05:55 JST, 'buffer' during 23:45-23:59, else 'day'."""
    local = now.astimezone(TOKYO)
    hm = local.hour * 60 + local.minute
    if hm < 5 * 60 + 55:
        return "night"
    if hm >= 23 * 60 + 45:
        return "buffer"
    return "day"


def next_0550_iso(now: datetime) -> str:
    local = now.astimezone(TOKYO)
    target = local.replace(hour=5, minute=50, second=0, microsecond=0)
    if target <= local:
        target += timedelta(days=1)
    return target.isoformat()


def free_disk_gib(path: Path) -> float:
    path.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(path)
    return usage.free / (1024 ** 3)


def load_state(state_path: Path) -> dict:
    if state_path.exists():
        return json.loads(state_path.read_text(encoding="utf-8"))
    return {"created_at": datetime.now(TOKYO).isoformat(), "jobs": {}}


def save_state(state_path: Path, state: dict) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = datetime.now(TOKYO).isoformat()
    tmp = state_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(state_path)


def dependencies_met(job: SimJob, state: dict) -> bool:
    records = state.get("jobs", {})
    return all(records.get(dep, {}).get("status") == "done" for dep in job.depends_on)


def select_next_job(
    jobs: list[SimJob],
    state: dict,
    *,
    allowed_slot: str,
    ignore_window: bool,
    only_job_id: str | None = None,
    now: datetime | None = None,
) -> SimJob | None:
    now = now or datetime.now(TOKYO)
    records = state.get("jobs", {})
    window_slot = current_slot(now)
    today_iso = now.astimezone(TOKYO).date().isoformat()
    night_ran_today = any(
        j.slot == "night"
        and records.get(j.job_id, {}).get("started_at", "")[:10] == today_iso
        and records.get(j.job_id, {}).get("status") in ("done", "failed", "timeout")
        for j in jobs
    )

    for job in jobs:
        if only_job_id and job.job_id != only_job_id:
            continue
        status = records.get(job.job_id, {}).get("status", "pending")
        if status in ("done", "failed", "timeout", "skipped_dep"):
            continue
        if allowed_slot != "any" and job.slot != allowed_slot:
            continue
        if not ignore_window:
            if window_slot == "buffer":
                continue
            if job.slot != window_slot:
                continue
            if job.slot == "night" and night_ran_today:
                continue
        if not dependencies_met(job, state):
            # If any dependency failed/timed out, mark skipped_dep later; otherwise wait.
            continue
        return job
    return None


def mark_blocked_jobs(jobs: list[SimJob], state: dict) -> bool:
    changed = False
    records = state.setdefault("jobs", {})
    for job in jobs:
        cur = records.get(job.job_id, {}).get("status", "pending")
        if cur != "pending":
            continue
        for dep in job.depends_on:
            dep_status = records.get(dep, {}).get("status")
            if dep_status in ("failed", "timeout", "skipped_dep"):
                records[job.job_id] = {
                    "status": "skipped_dep",
                    "reason": f"dependency {dep} ended with {dep_status}",
                    "updated_at": datetime.now(TOKYO).isoformat(),
                }
                changed = True
                break
    return changed


def ensure_native_libs() -> None:
    main_output = Path.home() / "Desktop/Differential-Swerve-Drive/output"
    full_28 = ROOT / "output/isaac-sim-2026-11-28-full"
    if not full_28.exists() and (main_output / "isaac-sim-2026-11-28-full").exists():
        full_28.parent.mkdir(parents=True, exist_ok=True)
        full_28.symlink_to(main_output / "isaac-sim-2026-11-28-full")
    catcher_usdc = ROOT / "output/isaac-sim-2026-11-29-lidar/catcher_mount.usdc"
    src_catcher = main_output / "isaac-sim-2026-11-29-lidar/catcher_mount.usdc"
    if not catcher_usdc.exists() and src_catcher.exists():
        catcher_usdc.parent.mkdir(parents=True, exist_ok=True)
        catcher_usdc.symlink_to(src_catcher)
    if CONTROL_LIB.exists() and F405_LIB.exists() and UPPER_LIB.exists() and HOMING_LIB.exists() and HOMING_TEST_BIN.exists():
        return
    subprocess.run(
        ["cmake", "-S", "simulation/isaac_sim", "-B", str(BUILD_DIR), "-DCMAKE_BUILD_TYPE=Release"],
        cwd=ROOT,
        check=True,
    )
    subprocess.run(["cmake", "--build", str(BUILD_DIR), "--parallel"], cwd=ROOT, check=True)
    subprocess.run(["cmake", "--build", str(BUILD_DIR), "--target", "upper_homing_test"], cwd=ROOT, check=True)
    UPPER_LIB.parent.mkdir(parents=True, exist_ok=True)
    if not UPPER_LIB.exists():
        UPPER_LIB.symlink_to(BUILD_DIR / "libupper_arm_path.so")


def tail_lines(path: Path, count: int = 12) -> str:
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-count:])


def write_summary(jobs: list[SimJob], state: dict, run_root: Path, review_dir: Path) -> Path:
    review_dir.mkdir(parents=True, exist_ok=True)
    summary_path = review_dir / "SUMMARY.md"
    records = state.get("jobs", {})
    counts = {"done": 0, "failed": 0, "timeout": 0, "skipped_dep": 0, "running": 0, "pending": 0}
    for job in jobs:
        st = records.get(job.job_id, {}).get("status", "pending")
        counts[st] = counts.get(st, 0) + 1

    free_gb = free_disk_gib(run_root)
    lines = [
        "# 10日間 自律シミュレーション進捗サマリー（2026-12-25〜）",
        "",
        f"- 更新時刻: {datetime.now(TOKYO).strftime('%Y-%m-%d %H:%M:%S JST')}",
        f"- 完了: **{counts['done']} / {len(jobs)}** （失敗: {counts['failed']} / タイムアウト: {counts['timeout']} / 依存スキップ: {counts['skipped_dep']} / 実行中: {counts['running']} / 待機: {counts['pending']}）",
        f"- ディスク空き容量: {free_gb:.1f} GiB",
        f"- 作業ディレクトリ: `{run_root}`",
        "",
        "| Day | 枠 | 系統 | ジョブID | 内容 | 状態 | 所要(分) | AIレビュー | 主出力 |",
        "|---:|---|---|---|---|---|---:|---|---|",
    ]
    reopen_items: list[str] = []
    for job in jobs:
        rec = records.get(job.job_id, {})
        st = rec.get("status", "pending")
        dur = rec.get("duration_s")
        dur_str = f"{dur / 60:.1f}" if isinstance(dur, (int, float)) else "-"
        track_label = "メイン" if job.track == "main" else "サブ"
        slot_label = "夜" if job.slot == "night" else "昼"
        verdict = rec.get("review_verdict")
        review_md = review_dir / "reviews" / f"{job.job_id}.md"
        if verdict and review_md.exists():
            rev_cell = f"[`{verdict}`](reviews/{job.job_id}.md)"
        elif review_md.exists():
            rev_cell = f"[詳細](reviews/{job.job_id}.md)"
        else:
            rev_cell = "-"
        review_json = review_dir / "reviews" / f"{job.job_id}.json"
        if review_json.exists():
            try:
                rj = json.loads(review_json.read_text(encoding="utf-8"))
                for item in rj.get("review", {}).get("hardware_reopen_checklist", []):
                    if item not in reopen_items:
                        reopen_items.append(item)
            except Exception:
                pass
        lines.append(
            f"| {job.day} | {slot_label} | {track_label} | `{job.job_id}` | {job.title} | `{st}` | {dur_str} | {rev_cell} | `{job.output_path}` |"
        )

    if reopen_items:
        lines.extend(["", "## 実機再開時の確認チェックリスト（AIレビュー集約）", ""])
        for item in reopen_items:
            lines.append(f"- [ ] {item}")

    final_brief = review_dir / "FINAL_AI_BRIEF.md"
    if final_brief.exists():
        lines.extend(["", "## 最終AIブリーフ", "", "- [FINAL_AI_BRIEF.md](FINAL_AI_BRIEF.md)"])

    failures = [
        (job, records.get(job.job_id, {}))
        for job in jobs
        if records.get(job.job_id, {}).get("status") in ("failed", "timeout", "skipped_dep")
    ]
    if failures:
        lines.extend(["", "## 失敗・スキップ詳細", ""])
        for job, rec in failures:
            lines.append(f"### `{job.job_id}` (`{rec.get('status')}`)")
            if rec.get("reason"):
                lines.append(f"- 理由: {rec['reason']}")
            if rec.get("log_path"):
                lines.append(f"- ログ: `{rec['log_path']}`")
                excerpt = tail_lines(Path(rec["log_path"]), 10)
                if excerpt:
                    lines.extend(["```text", excerpt, "```"])
            lines.append("")

    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary_path


def run_single_job(
    job: SimJob,
    state: dict,
    state_path: Path,
    jobs: list[SimJob],
    run_root: Path,
    review_dir: Path,
    *,
    dry_run: bool = False,
) -> str:
    cmd = list(job.cmd)
    if job.dynamic_until_0550:
        cmd.extend(["--until", next_0550_iso(datetime.now(TOKYO))])

    log_dir = run_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{job.job_id}.log"

    # Ensure parent directory of declared output_path exists without pre-creating target dir/file itself.
    out_p = Path(job.output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    if dry_run:
        print(f"[DRY-RUN] {job.job_id} ({job.slot}/{job.track}): {' '.join(cmd)}")
        return "dry_run"

    started = time.monotonic()
    started_iso = datetime.now(TOKYO).isoformat()
    state.setdefault("jobs", {})[job.job_id] = {
        "status": "running",
        "started_at": started_iso,
        "cmd": cmd,
        "log_path": str(log_path),
    }
    save_state(state_path, state)
    write_summary(jobs, state, run_root, review_dir)

    env = os.environ.copy()
    py_paths = [str(ROOT), str(ROOT / "simulation/isaac_sim"), str(ROOT / "simulation/workbench")]
    if env.get("PYTHONPATH"):
        py_paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(py_paths)
    env.update(job.env)

    proc: subprocess.Popen[str] | None = None
    interrupted = False

    def _handle_signal(signum, _frame):
        nonlocal interrupted
        interrupted = True
        if proc and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    prev_sigterm = signal.signal(signal.SIGTERM, _handle_signal)
    prev_sigint = signal.signal(signal.SIGINT, _handle_signal)

    status = "failed"
    rc = -1
    reason = ""
    try:
        with log_path.open("w", encoding="utf-8") as log_file:
            log_file.write(f"# job_id: {job.job_id}\n# started_at: {started_iso}\n# cmd: {cmd}\n\n")
            log_file.flush()
            proc = subprocess.Popen(
                cmd,
                cwd=ROOT,
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
            try:
                rc = proc.wait(timeout=job.timeout_s)
                if interrupted:
                    status = "pending"
                    reason = "interrupted by signal; will resume"
                elif rc == 0:
                    status = "done"
                else:
                    status = "failed"
                    reason = f"exit code {rc}"
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=15)
                except Exception:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                status = "timeout"
                reason = f"exceeded timeout {job.timeout_s}s"
    finally:
        signal.signal(signal.SIGTERM, prev_sigterm)
        signal.signal(signal.SIGINT, prev_sigint)

    duration_s = round(time.monotonic() - started, 1)
    entry = {
        "status": status,
        "started_at": started_iso,
        "finished_at": datetime.now(TOKYO).isoformat(),
        "duration_s": duration_s,
        "returncode": rc,
        "reason": reason,
        "cmd": cmd,
        "log_path": str(log_path),
    }
    if status in ("done", "failed", "timeout") and job.job_id != "day10_final_summary":
        rev_record = ten_day_review.review_job(
            job_id=job.job_id,
            day=job.day,
            slot=job.slot,
            track=job.track,
            title=job.title,
            job_status=status,
            duration_s=duration_s,
            output_path=Path(job.output_path),
            log_path=log_path,
            review_dir=review_dir,
        )
        entry["review_verdict"] = rev_record.get("review", {}).get("verdict", "unknown")
        entry["review_model"] = rev_record.get("model")

    state["jobs"][job.job_id] = entry
    mark_blocked_jobs(jobs, state)
    save_state(state_path, state)
    write_summary(jobs, state, run_root, review_dir)
    return status


def all_finished(jobs: list[SimJob], state: dict) -> bool:
    records = state.get("jobs", {})
    return all(
        records.get(job.job_id, {}).get("status") in ("done", "failed", "timeout", "skipped_dep")
        for job in jobs
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)

    for name in ("status", "summary", "run", "loop", "reset", "review"):
        sp = sub.add_parser(name)
        sp.add_argument("--run-root", type=Path, default=DEFAULT_RUN_ROOT)
        sp.add_argument("--review-dir", type=Path, default=DEFAULT_REVIEW_DIR)
        if name == "summary":
            sp.add_argument("--final-brief", action="store_true")
        if name in ("run", "loop"):
            sp.add_argument("--slot", choices=("any", "day", "night"), default="any")
            sp.add_argument("--ignore-window", action="store_true")
            sp.add_argument("--dry-run", action="store_true")
        if name == "run":
            sp.add_argument("--max-jobs", type=int, default=0, help="0 means unlimited")
            sp.add_argument("--job", help="Run a specific job_id only")
        if name == "loop":
            sp.add_argument("--poll-seconds", type=int, default=60)
        if name in ("reset", "review"):
            sp.add_argument("--job", required=True)

    args = parser.parse_args(argv)
    run_root: Path = args.run_root
    review_dir: Path = args.review_dir
    state_path = run_root / "state.json"
    jobs = build_default_jobs(run_root)
    state = load_state(state_path)

    if args.action == "status":
        win = current_slot(datetime.now(TOKYO))
        print(f"Window: {win} | Free disk: {free_disk_gib(run_root):.1f} GiB")
        for job in jobs:
            st = state.get("jobs", {}).get(job.job_id, {}).get("status", "pending")
            print(f"  Day {job.day:2d} [{job.slot:5s}/{job.track:4s}] {job.job_id:32s} {st}")
        return 0

    if args.action == "summary":
        if args.final_brief:
            brief = ten_day_review.generate_final_brief(review_dir)
            print(f"Wrote {brief}")
        path = write_summary(jobs, state, run_root, review_dir)
        print(f"Wrote {path}")
        return 0

    if args.action == "review":
        job_map = {j.job_id: j for j in jobs}
        if args.job not in job_map:
            print(f"Unknown job_id: {args.job}", file=sys.stderr)
            return 1
        job = job_map[args.job]
        rec = state.get("jobs", {}).get(job.job_id, {})
        rev_record = ten_day_review.review_job(
            job_id=job.job_id,
            day=job.day,
            slot=job.slot,
            track=job.track,
            title=job.title,
            job_status=rec.get("status", "unknown"),
            duration_s=float(rec.get("duration_s", 0.0)),
            output_path=Path(job.output_path),
            log_path=Path(rec.get("log_path", run_root / "logs" / f"{job.job_id}.log")),
            review_dir=review_dir,
        )
        if job.job_id in state.get("jobs", {}):
            state["jobs"][job.job_id]["review_verdict"] = rev_record.get("review", {}).get("verdict", "unknown")
            state["jobs"][job.job_id]["review_model"] = rev_record.get("model")
            save_state(state_path, state)
        write_summary(jobs, state, run_root, review_dir)
        print(json.dumps(rev_record.get("review", {}), indent=2, ensure_ascii=False))
        return 0

    if args.action == "reset":
        if args.job in state.get("jobs", {}):
            del state["jobs"][args.job]
            save_state(state_path, state)
            write_summary(jobs, state, run_root, review_dir)
            print(f"Reset {args.job}")
        else:
            print(f"{args.job} was already pending")
        return 0

    # Lock for run / loop
    run_root.mkdir(parents=True, exist_ok=True)
    lock_file = (run_root / "queue.lock").open("a")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("Another ten_day_queue.py instance is already running.", file=sys.stderr)
        return 2

    try:
        if not args.dry_run:
            ensure_native_libs()

        if args.action == "run":
            executed = 0
            while True:
                if args.max_jobs and executed >= args.max_jobs:
                    break
                if not args.dry_run and free_disk_gib(run_root) < MIN_FREE_DISK_GIB:
                    print(f"Disk space below {MIN_FREE_DISK_GIB} GiB; halting.", file=sys.stderr)
                    write_summary(jobs, state, run_root, review_dir)
                    return 3
                mark_blocked_jobs(jobs, state)
                job = select_next_job(
                    jobs,
                    state,
                    allowed_slot=args.slot,
                    ignore_window=args.ignore_window or bool(args.job),
                    only_job_id=args.job,
                )
                if job is None:
                    break
                res = run_single_job(job, state, state_path, jobs, run_root, review_dir, dry_run=args.dry_run)
                executed += 1
                if args.dry_run or args.job:
                    break
                if res == "pending":
                    # Interrupted by signal; stop cleanly.
                    break
            write_summary(jobs, state, run_root, review_dir)
            return 0

        if args.action == "loop":
            stop_requested = False

            def _stop(_sig, _frame):
                nonlocal stop_requested
                stop_requested = True

            signal.signal(signal.SIGTERM, _stop)
            signal.signal(signal.SIGINT, _stop)

            while not stop_requested:
                mark_blocked_jobs(jobs, state)
                if all_finished(jobs, state):
                    write_summary(jobs, state, run_root, review_dir)
                    print("All 10-day queue jobs finished.")
                    return 0
                if not args.dry_run and free_disk_gib(run_root) < MIN_FREE_DISK_GIB:
                    write_summary(jobs, state, run_root, review_dir)
                    print(f"Low disk space (<{MIN_FREE_DISK_GIB} GiB); sleeping.", file=sys.stderr)
                    time.sleep(max(args.poll_seconds, 300))
                    continue
                job = select_next_job(
                    jobs,
                    state,
                    allowed_slot=args.slot,
                    ignore_window=args.ignore_window,
                )
                if job is None:
                    write_summary(jobs, state, run_root, review_dir)
                    time.sleep(args.poll_seconds)
                    continue
                res = run_single_job(job, state, state_path, jobs, run_root, review_dir, dry_run=args.dry_run)
                if args.dry_run or res == "pending":
                    break
            return 0
    finally:
        fcntl.flock(lock_file, fcntl.LOCK_UN)
        lock_file.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
