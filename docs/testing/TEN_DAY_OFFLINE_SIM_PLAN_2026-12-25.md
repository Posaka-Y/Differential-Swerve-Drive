# 実機不在10日間・自律シミュレーション計画（2026-12-25〜2027-01-04）

作成: 2026-12-25 / 対象ブランチ: `t3/plan-sim-during-hardware-break`

## 1. 目的と方針

実機に触れられない10日間を使い、**案1（足回り制御・上半身回収・自己位置・SIL）をメイン**、**案2（開幕4球→第3トレンチ進入→道中回収の大会シーケンス通し）をサブ**として、放置運用で最大限のオフライン検証を進める。

- **自走優先**: 再開可能なキューランナー（`simulation/isaac_sim/ten_day_queue.py`）が状態ファイル（`state.json`）を保持し、1ジョブが失敗してもログを残して次へ進む。
- **夜間枠の活用**: 夜間（00:00〜06:00 JST）は GPU 専有の大型バッチ（Isaac Lab Optuna / 定例 F405 高 rpm 直進 / 側面押し掃引）を回し、昼間は単発〜中規模の PhysX 結合・解析・SIL を順次消化する。
- **設定の自動変更はしない**: 見つかった制御候補や `day-tests.json` はすべて検証結果・候補ファイルとして保存し、実機再開後に人間が確認してから反映する。
- **成果物の集約**: 実行ごとの要約を `output/sim-review/ten-day-20261225/SUMMARY.md` に自動追記し、Tailscale + T3 Code から進捗・数値・図表リンクをいつでも確認できるようにする。

## 2. 10日間のジョブ計画

### Day 1（2026-12-26）
- **昼（メイン）**:
  1. `day1_unit_baseline`: 既存の自己位置・上半身・シム・SimSync・中央安全契約のホスト単体テスト一括実行（回帰基準の固定）
  2. `day1_04a_speed_sweep`: サプライ回収 04a（`pickup_hold_trial.py --speeds 0.05 0.10 0.15 0.20 0.25 0.30 0.40`）で制動中 5 mm 以内の限界速度を特定
  3. `day1_upper_homing`: 上半身原点出しホストテスト（`upper_homing_test`）＋ PhysX 検証（`homing_physx.py`）
- **夜（メイン・0〜6時）**:
  - `night1_lab_translation_120`: Isaac Lab 並進8方向 Optuna（120 rpm・3 m、`--objective translation --envs 8 --trials 24 --device cuda:0`）

### Day 2（2026-12-27）
- **昼（メイン）**:
  1. `day2_04b_05_pickup_braking`: サプライ回収 04b/05（`pickup_braking_trials.py` ＋ `pickup_descent_gate` 単体・結合検証）
  2. `day2_map_sweep_verify`: `map_sweep` 複合プラン（360°旋回＋直進往復）の予測・PhysX 挙動検証
- **夜（メイン・0〜6時）**:
  - `night2_lab_ramp_120`: Isaac Lab 加減速ランプ Optuna（120 rpm・3 m、`--objective distance-ramp --envs 6 --trials 24 --device cuda:0`）

### Day 3（2026-12-28）
- **昼（メイン＋サブ）**:
  1. `day3_red11_short_physx` **【サブ】**: Red11 短縮プラン（`opening_four_ball_plan_red11_short.json`、計 185.8 mm 短縮）の統合 PhysX 検証（4球収納・静止判定・非対象球移動 0 mm 確認）
  2. `day3_opening_margin_sweep` **【サブ】**: 開幕4球の投入余裕感度試験（`opening_to_trench_chain.py` で X/Y/yaw/θ/R/Z 垂れを掃引）
- **夜（メイン・0〜6時）**:
  - `night3_f405_high_rpm`: 定例 F405 高 rpm 直進（`parallel_overnight.py`、300〜1200 rpm・2ワーカー、12/06 仮説検証）

### Day 4（2026-12-29）
- **昼（サブ）**:
  1. `day4_opening_baseline_repeat` **【サブ】**: 開幕4球標準プラン（`opening_four_ball_plan.json`）との再現比較＋動画生成（`opening_four_ball_video.py`）
  2. `day4_trench_turn_physx` **【サブ】**: 第3トレンチ旋回・後ろ向き進入の PhysX 試験（`trench_turn_trial.py`）
- **夜（メイン・0〜6時）**:
  - `night4_f405_high_rpm_2`: 定例 F405 高 rpm 直進 2日目（`parallel_overnight.py`、ホールドアウト・別シード確認）

### Day 5（2026-12-30）
- **昼（メイン＋サブ）**:
  1. `day5_trench_entry_suite` **【サブ】**: 開幕完了→第3トレンチ後ろ向き進入の境界条件一括検証（`trench_entry.py`）
  2. `day5_trench_lines_eval` **【メイン】**: 第3トレンチ木枠直線照合（`eval_trench_lines.py`）および `localization_corridor_trials.py --gain-sweep`
- **夜（メイン・0〜6時）**:
  - `night5_lab_translation_200`: Isaac Lab 並進8方向 Optuna 速度拡大（200 rpm・3 m、`--objective translation --envs 8 --trials 24 --device cuda:0`）

### Day 6（2026-12-31）
- **昼（メイン）**:
  1. `day6_drive_envelope_check`: 車輪・ステア同時指令の回転数包絡（`drive_envelope.py`、通常 422.1 rpm / 保護 469 rpm・3 ms 遅延）
  2. `day6_steer_tune_delay`: 駆動基板ステア追従・遅延比較（`steer_tune.py`、0〜3 ms 遅延条件）
- **夜（メイン・0〜6時）**:
  - `night6_lab_ramp_200`: Isaac Lab 加減速ランプ Optuna 速度拡大（200 rpm・3 m、`--objective distance-ramp --envs 6 --trials 24 --device cuda:0`）

### Day 7（2027-01-01）
- **昼（メイン）**:
  1. `day7_upper_actuator_dynamics`: 上半身動力学・モーター出力制約試験（`upper_actuator.py`）
  2. `day7_upper_motion_clearance`: 上半身可動域・禁止領域グリッド照合（`upper_motion.py`）
- **夜（サブ・0〜6時）**:
  - `night7_opening_side_push_sweep` **【サブ】**: 開幕側面押しパラメータ掃引（`opening_side_push.py --seeds 32`）

### Day 8（2027-01-02）
- **昼（サブ）**:
  1. `day8_ball_pickup_bench` **【サブ】**: 球捕球ベンチ（`ball_pickup_bench.py`）およびかご投入ベンチ（`camp_deposit_bench.py`）
  2. `day8_diamond_planner_bench` **【サブ】**: 差動スワーブ曲線経路・計算時間ベンチ（`diamond_runtime_bench.py`）
- **夜（メイン・0〜6時）**:
  - `night8_lab_command_scale`: Isaac Lab 速度指令倍率 Optuna（`--objective command-scale --envs 24 --trials 30 --device cuda:0`）

### Day 9（2027-01-03）
- **昼（メイン＋サブ）**:
  1. `day9_central_sil_ctest`: 中央ファームウェア安全契約 SIL（`central_firmware` host CMake + `ctest`）および `host-usb/1` 全テスト
  2. `day9_competition_localization`: 大会フィールド自己位置推定・オクルージョン試験（`timber_occlusion_survey.py`）
- **夜（メイン・0〜6時）**:
  - `night9_lab_holdout_batch`: 全主要条件の Isaac Lab ドメインランダム化一括採点（`lab_batch.py --device cuda:0 --num-envs 32 --randomize --seed 2027`）

### Day 10（2027-01-04）
- **昼（総括）**:
  1. `day10_final_summary`: 全ジョブの合否・主要数値・生成資料・実機再開初日チェックリストを `output/sim-review/ten-day-20261225/SUMMARY.md` へ最終出力

## 3. 安全条件・運用ルール

- **ディスク空き容量ガード**: 空き容量が 30 GiB を下回ったら新規ジョブの起動を停止し、サマリーに警告を記録する。
- **ジョブ単体タイムアウト**: 昼ジョブは既定 45〜120 分、夜ジョブは最大 5.5 時間（`05:45` 目安で完了）で打ち切る。
- **既存タイマーの復帰**: 10日間の自走キュー稼働中は `dsd-f405-nightly.timer` との GPU 競合を避けるため一時停止し、終了後に元の定例タイマーへ復帰する。

## 4. 確認・操作コマンド（Tailscale / T3 Code 用）

- 進捗サマリー閲覧: `output/sim-review/ten-day-20261225/SUMMARY.md`
- 状態確認: `python3 simulation/isaac_sim/ten_day_queue.py status`
- サービス状態確認: `systemctl --user status dsd-ten-day-queue.service`
- 失敗ジョブの再投入: `python3 simulation/isaac_sim/ten_day_queue.py reset --job <job_id>`
- **10日後の元タイマー復帰**:
  ```bash
  systemctl --user disable --now dsd-ten-day-queue.service
  systemctl --user enable --now dsd-f405-nightly.timer dsd-f405-nightly-review.timer
  ```

## 5. コンテキスト付き API レビュー（Sol / Astra）

- **実装**: `simulation/isaac_sim/ten_day_review.py`（`~/.config/dsd-f405-review.env` の `OPENAI_API_KEY` を使用、`store=False`）
- **自動読込みコンテキスト**:
  - 共通: 本計画書、`docs/ARCHITECTURE_DECISIONS.md`、`PROGRESS.md`、直近6件の過去レビュー要約
  - 領域別: 上半身回収は `SUPPLY_PICKUP_MILESTONES.md`、足回り/Optunaは `NIGHT_SIM_WORKFLOW.md`＋`LAB_DISTANCE_RAMP_OPTUNA.md`、開幕/トレンチは `output/sim-review/README.md`、安全契約は `OPERATION_AND_SIM_CONTRACT.md`
- **モデル使い分けと出力**:
  - 通常完了ジョブ: `gpt-6.2-sol`、失敗/タイムアウト/最終総括: `gpt-6.2-astra`
  - 各ジョブ終了ごとに `output/sim-review/ten-day-20261225/reviews/<job_id>.md`（判定・仕様照合・リスク・次実験・実機再開チェックリスト・反証可能仮説）を自動生成し、`SUMMARY.md` に集約
  - Lab Optuna 走行中も `--monitor-every 8 --monitor-minutes 15` で Sol/Astra 監視を有効化
  - Day 10 の最終ジョブで全レビューを束ねた `FINAL_AI_BRIEF.md` を Astra が生成


