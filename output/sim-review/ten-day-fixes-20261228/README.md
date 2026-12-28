# 10日間自律シム（`ten_day_queue.py`）失敗5ジョブ 原因解析・修正レポート（2026-12-28）

対象ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/*.log`
検証環境: CPU完結（Isaac Sim / Isaac Lab のGPU実行は未実施）

---

## 1. 失敗5ジョブ（＋依存スキップ2ジョブ）の根本原因と修正内容

### 1.1 `day3_red11_short_physx`（および依存スキップ `day3_opening_margin_sweep` / `day4_opening_video_and_trench_turn`）
- **現象**: `simulation/isaac_sim/opening_four_ball.py:285` で `FileExistsError: [Errno 17] File exists: '.../day3/opening-red11-short'`。
- **根本原因**: 初回実行（12/25）時の `output_path` 親ディレクトリ作成で空ディレクトリ `day3/opening-red11-short/` が生成済みだったが、`opening_four_ball.py:285` が `args.output.mkdir(parents=True)` を `exist_ok=True` なしで呼んでいたため、再実行時に即失敗した。
- **修正**: `simulation/isaac_sim/opening_four_ball.py:285` を `args.output.mkdir(parents=True, exist_ok=True)` に変更（出力ファイル `summary.json` / `trace.jsonl` は上書き書込みのため再実行安全）。

### 1.2 `day6_drive_envelope_and_steer_delay`（＋予防修正 `night9_lab_holdout_batch`）
- **現象**: `simulation/isaac_sim/drive_envelope.py:255` で `FileNotFoundError: '.../tmp/isaac-steer-control-build'`。
- **根本原因**: `drive_envelope.py` と `steer_tune.py` の既定 `--library` は `tmp/isaac-steer-control-build/libdsd_sim_control.so` だが、`ten_day_queue.py` が `ensure_native_libs()` でビルドしている同一CMakeターゲットの正本は `tmp/isaac-sim-control-build/libdsd_sim_control.so`（`CONTROL_LIB`、`dsd_sim_get_steer_tuning` / `dsd_sim_set_steer_tuning` 公開済み）であり、`day6` コマンドで `--library` を明示していなかった。
  - 同様の未指定が `night9_lab_holdout_batch`（`lab_batch.py` の既定 `tmp/isaac-lab-control-build/libdsd_sim_control.so`）にもあったため併せて予防修正。
- **修正**: `simulation/isaac_sim/ten_day_queue.py` の `day6_drive_envelope_and_steer_delay`（`drive_envelope.py`・`steer_tune.py` 両方）および `night9_lab_holdout_batch`（`lab_batch.py`）に `--library "{CONTROL_LIB}"` を明示追加。

### 1.3 `day8_pickup_and_deposit_bench`
- **現象**: `simulation/isaac_sim/ball_pickup_bench.py:233` で `AssertionError: assert ('base approach' in io.events) == expected_base`（`distance=0.48, color='red', expected_base=False` で `'base approach'` が発生）。
- **根本原因**: **仕様（CAD）更新に伴うベンチ陳腐化**（`arm_path.c` / `ball_pickup.py` の実装バグではない）。
  - `Bench.__init__` は初期姿勢を `theta=-200 deg` に置き、`d=0.48`（`r=0.29`）を車体移動なしで直接捕球できる前提で試験していた。
  - ところが低位置LiDAR対応の `firmware/upper_body/arm_model.inc`（`b0d29472`）では、床球捕球高さ（`base_z=0.0338` → `z_joint=-0.1554`）において `theta=-200 deg` は `r=0.14〜0.29` の全範囲でシャーシ干渉マップに抵触する（回避可能は `z >= -0.1420`）。そのため `plan_catch()` が正当に拒否し、`reposition()`（車体移動→`theta=-160 deg, r=0.22`）へフォールバックしていた。
  - 加えて後半の `camp_deposit_bench.py` は `--output` にJSONファイルを書き込む仕様だが、`ten_day_queue.py` が `day8/camp-deposit-both`（12/25に作成済みの空ディレクトリと衝突）を渡しており、前半通過後に `IsADirectoryError` になる潜在バグもあった。
- **修正**:
  1. `simulation/isaac_sim/ball_pickup_bench.py`: `Bench.__init__` に既定値 `-200` の `theta_deg` 引数を追加（`test_ball_pickup.py` 等の後方互換を維持）し、`main()` の2ケース試験は床球高さ `r=0.29` で干渉クリアな `theta_deg=-110` を指定。
  2. `simulation/isaac_sim/ten_day_queue.py`: `day8_pickup_and_deposit_bench` の `camp_deposit_bench.py` 出力先と `output_path` を `day8/camp-deposit-both.json` に修正。

### 1.4 `day9_central_sil_and_occlusion`
- **現象**: `cmake -S central_firmware -B ... -DCMAKE_BUILD_TYPE=Release` ビルドで `can_fault_policy_test.c` / `drive_can_test.c` が `-Werror=unused-variable` / `-Werror=unused-but-set-variable` / `-Werror=uninitialized` で失敗（`Error 2`）。
- **根本原因**: `Release` ビルドでは `-DNDEBUG` が定義され `assert(...)` が消去される。`central_firmware/CMakeLists.txt` の一部テスト（`*_v3_app_test` 等）には `-UNDEBUG` が付いていたが、`can_fault_policy_test`・`drive_can_test` を含む9つのテストターゲットに `-UNDEBUG` が欠落していた（Release時にビルド失敗するだけでなく、`assert` が無効化される問題もあった）。
- **修正**: `central_firmware/CMakeLists.txt` の全テストターゲット（`swerve_coordinator_test`, `operation_controller_test`, `drive_can_test`, `host_bin_v3_test`, `central_rt_core_test`, `central_fusion_test`, `can_fault_policy_test`, `can1_compact_v2b_test`, `upper_canonical_core_test`）に `-UNDEBUG` を追加。

### 1.5 `night2_lab_ramp_120`
- **現象**: 全24試行（`trial-00000`〜`trial-00023`）は正常完走した直後、最終ホールドアウト `holdout-baseline` で `lab_batch.py` が exit code 139 (`SIGSEGV`) で終了。
- **根本原因**: `night2/lab-distance-ramp-120/holdout-baseline.log` の Breakpad バックトレースから原因を特定：
  - `appState = 'startup'`, `UptimeSeconds = '0'`（Kit起動直後）
  - `libc.so.6!getenv+0x56` ← `libX11.so.6!XOpenDisplay+0x6a` ← `libomni.platforminfo.plugin.so` ← `libomni.kit.telemetry.plugin.so` ← `libcarb.tasking.plugin.so`
  - Omniverse Kit 起動時に `omni.kit.telemetry` のバックグラウンドタスクが `omni.platforminfo` → `XOpenDisplay` → `getenv()` を呼ぶタイミングと、メインスレッド側の環境変数更新（`setenv`/`putenv`）が競合する一過性SIGSEGV（同系統の `libomni.platforminfo.plugin.so` 起動競合は `trial-00015.log` でも非致命的循環依存エラーとして観測）。
  - また `campaign.py` の探索ループには例外捕捉がある一方、最終ホールドアウトの `run_batch()` 呼び出しにはリトライ機構がなく、47分間の探索完了直後に1回の起動競合でジョブ全体が失敗していた。
- **修正**:
  1. `simulation/isaac_sim/campaign.py`: `run_batch()` にシグナル終了（`returncode < 0` または `returncode >= 128`、例: 139 SIGSEGV / 134 SIGABRT）に対する最大2回リトライ（計3試行、2秒待機、失敗試行ログを `{label}.attempt{n}.log` に退避、残タイムアウト予算を厳守）を追加。通常エラー（exit 1 等）は即座に送出。
  2. `simulation/isaac_sim/ten_day_queue.py`: `common_isaac_env()` に `OMNI_KIT_DISABLE_TELEMETRY=1` を追加し、ヘッドレス起動時のテレメトリ経路を抑制。

---

## 2. CPU検証テスト実行結果

| 検証項目 | 実行コマンド | 結果 |
|---|---|---|
| `day9` `central_firmware` Releaseビルド＋CTest | `cmake -S central_firmware -B /tmp/dsd-day9-central-release-test -DCMAKE_BUILD_TYPE=Release && cmake --build ... --parallel && ctest --test-dir ... --output-on-failure` | **PASS**（28/28 テスト通過、1.88 s） |
| `day8` `ball_pickup_bench.py` CPU実行 | `.../isaacsim-env/bin/python simulation/isaac_sim/ball_pickup_bench.py --library .../libupper_arm_path.so` | **PASS**（`red`: `travel 0.000 m, err 1.01 mm` / `blue`: `base approach, travel 0.300 m, err 0.69 mm`） |
| `day8` `test_ball_pickup.py` 回帰 | `.../isaacsim-env/bin/python -m unittest simulation.isaac_sim.test_ball_pickup` | **PASS**（12/12 テスト通過、5.05 s） |
| `day8` `camp_deposit_bench.py` CPUスモーク | `.../isaacsim-env/bin/python simulation/isaac_sim/camp_deposit_bench.py --library .../libupper_arm_path.so --team Red --count 1 --output /tmp/dsd-day8-camp-test.json` | **PASS**（`Red 1 [4.67]`） |
| `day6` `libdsd_sim_control.so` シンボル照合 | `nm -D .../tmp/isaac-sim-control-build/libdsd_sim_control.so \| grep dsd_sim_.*steer_tuning` | **PASS**（`dsd_sim_get_steer_tuning`, `dsd_sim_set_steer_tuning` 確認） |
| `night2` `campaign.run_batch` SIGSEGVリトライ単体試験 | モック `run_simulation` で exit 139→成功（2試行・`attempt1.log`保存）と exit 1→非リトライを検証 | **PASS** |
| Python構文・キュー生成チェック | `python3 -m py_compile ...` ＋ `ten_day_queue.build_default_jobs()` 検証 | **PASS** |

---

## 3. 統合後の親ブランチでの再投入手順

変更を親ブランチ（キュー実行worktree）へ統合した後、以下を実行して失敗5ジョブ＋依存スキップ2ジョブを再投入する。

> **注意（`night2_lab_ramp_120`）**: `campaign.py` は自身（`Path(__file__)`）の SHA-256 を `campaign.json` に記録するため、既存の `tmp/ten-day-sim-20261225/night2/lab-distance-ramp-120` が残ったまま再実行すると `ValueError: Use a new directory when changing campaign configuration or code` が発生する。再投入前に既存ディレクトリを退避すること。

```bash
# 1. night2 の旧ディレクトリを退避（campaign.py の SHA-256 変更による不一致回避）
mv tmp/ten-day-sim-20261225/night2/lab-distance-ramp-120 \
   tmp/ten-day-sim-20261225/night2/lab-distance-ramp-120.bak-20261228

# 2. 失敗5ジョブ＋依存スキップ2ジョブ（＋必要に応じて day10_final_summary）を reset
for job in \
  day3_red11_short_physx \
  day3_opening_margin_sweep \
  day4_opening_video_and_trench_turn \
  day6_drive_envelope_and_steer_delay \
  day8_pickup_and_deposit_bench \
  day9_central_sil_and_occlusion \
  night2_lab_ramp_120 \
  day10_final_summary; do
  python3 simulation/isaac_sim/ten_day_queue.py reset --job "$job"
done
```
