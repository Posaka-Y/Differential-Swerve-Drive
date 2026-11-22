# 試験コース用 自己位置推定フレームワーク（Codex引継ぎ用設計）

2026-11-22 Claude作成。状態: **仕様策定のみ**。実装・ビルド・実機検証はすべて未実施。
6 m直動試験コースの完成を受け、試験ごとに個別に書いていた位置の扱い（始動線基準のODOM、壁距離差、
`local_pose.py` の原点復帰）を一つの推定器へ集約し、以後の試験・評価・シミュレーションで共通に使う。

関連: [ROS 2 自己位置推定とXY表示](ROS2_LOCALIZATION_AND_TRAJECTORY.md)（TF・時刻・表示の上位設計）、
[運転・Sim-to-Real契約](../communication/OPERATION_AND_SIM_CONTRACT.md#6-sim-to-realで共通にする境界)、
[データ仕様v2 ODOM_STATE](../communication/DATA_MODEL_V2.md)、[ODOM推定初版](../communication/ODOMETRY_STATE_V1.md)、
[自動直進試験](../testing/AUTO_STRAIGHT_LOOP.md)、[6 m直動評価](../testing/ODOMETRY_IMU_EVALUATION_PLAN.md#6-m直動治具での並進評価)。

## 1. 目的と範囲

| やること | やらないこと |
|---|---|
| 試験コース座標での車体姿勢 (x, y, yaw) と共分散・状態を、ODOM＋LiDAR壁から100 Hzで出す | 運転許可・停止判定（推定器はガードではない） |
| 再起動・ODOM世代が変わっても、コースの物理位置に戻れる（測量済みコース） | 汎用SLAM・任意環境の地図作成 |
| ライブ／記録再生／合成シミュレーションで**同じcore**を動かす | F405ファーム・中央ファームの変更 |
| 試験ツール（自動直進、原点復帰、区間解析、XY表示）へ共通の推定値を供給 | 既存試験ツールの挙動を検証前に置き換えること |

前提: mini PCで動く。中央TeensyはLiDARを持たないため、本推定器はmini PC側core（Python、numpyのみ、ROS非依存）とする。
中央が将来コース座標を必要とした場合は、推定値を新kindの外部定位として送る（DATA_MODEL_V2の「LOCALIZATION等の新kind」方針。pose yawを転用しない）。
**この言語・配置の選択は提案であり、ARCHITECTURE_DECISIONSへは未登録**。ユーザー了承後に登録する。

## 2. 座標系

REP 105 に合わせ `course → odom → base_link → laser`。既存文書の `map` をこの試験では `course` と呼ぶ（実体は同じ役割）。

| frame | 定義 | 持ち主 |
|---|---|---|
| course | コース定義ファイルで固定。+X＝コース進行方向（始点印→終点印）、+Y左、yaw CCW正、原点＝始点印 | コース定義（測量値） |
| odom | F405 ODOM_STATE の座標。boot/frame_epoch/config_revision の世代ごとに別物 | F405 |
| base_link | 機体中心、+X前、+Y左 | 機体設定 |
| laser | Hokuyo `laser` frame | 機体設定の取付 (x, y, yaw)。現状 yaw 0° のみユーザー確認、x/y は未実測 |

推定器の状態は **course frame での base_link 姿勢**。odom は予測入力としてのみ使い、`course→odom` 変換は出力時に算出する（ROS TFを出す段階でそのまま配信できる）。

## 3. 構成

```
             adapters（差し替え）                       core（共通・純関数的）                 consumers
┌──────────────────────────────┐   OdomSample   ┌─────────────────────────────┐  Estimate  ┌────────────────────┐
│ live: Central V2 USB(OdomFeed)│──────────────▶│ CourseLocalizer.step(now,…) │──────────▶│ AutoStraight/Return │
│ replay: run log odom_rec      │               │  - predict: ODOM増分        │           │ runlog/区間解析     │
│ sim: 合成ODOM                 │   WallObs     │  - update: 既知壁の線観測   │           │ XYビューア/ROS TF   │
│ live: /scan→壁抽出(別プロセス)│──────────────▶│  - gate, 状態, 世代管理      │           │ ログ(JSONL)         │
│ replay: lidar JSONL           │               └─────────────────────────────┘           └────────────────────┘
│ sim: 壁へのレイキャスト        │                      ▲ CourseMap / RobotConfig / LocalizerConfig（版・hash付き）
└──────────────────────────────┘
```

- coreは `step(now, odom_samples, wall_obs, events) -> Estimate` のみを公開。sleep・OS時計・ファイル/ソケットI/Oを持たない（契約§6）。
- LiDARの線抽出は既存 `lidar_walls.py` を再利用。抽出は特徴量（法線角・距離・rms・点数・沿壁範囲）までで、どの壁かの対応付けはcoreが予測姿勢で行う（既知壁の対応付けは推定と同じ場所に置く）。
- 実行形態: 既存の `canable_rc.py` が中央USBを専有しているため、**ランナー内でライブラリとして呼ぶ**（ODOMは既存 `OdomFeed.on_record`、LiDAR特徴は既存のguard UDPに壁特徴を追加）。単独の再生CLIでも同じcoreを呼ぶ。別プロセス化はROS TF配信を始める段階で検討。

## 4. 入力契約

### OdomSample（F405 0x304から）
`t_host_s`（受信monotonic）、`capture_us`、`generation=(boot, frame_epoch, config_revision)`、`sequence`、`x_m, y_m, yaw_rad`（odom）、`vx, vy, yaw_rate`、`validity`、`flags`。
- 予測には**連続する2サンプルの増分**だけを使い、絶対値はcourse座標へ持ち込まない。
- 世代変化・XY/yaw invalid・sequence欠落・間隔>50 ms のときは増分を捨て、`segment_id` を進め状態を `LOST` にする（§7）。

### WallObs（1スキャン分、laser frame）
`t_scan_s`、`walls=[{normal_rad, d_m, rms_m, n, s_min_m, s_max_m}]`、`scan_valid`。
- 時刻: 当面は受信monotonic＋設定の固定遅延 `scan_latency_s`。時刻対応の誤差は未評価として `age` をログに残す（ROS2文書の方針）。

### events
`set_origin`（静止中の初期化要求）、`mark{id}`（作業者が印通過・停止位置を入力した評価用の真値。既定では推定に使わない）。

## 5. コース定義（course-v1）

測量値は個体・現場情報なので `.local/courses/<name>.json`。リポジトリには例 `tools/linux/localization/course.example.json` だけ置く。

```json
{
  "schema": "course-v1",
  "name": "straight-6m",
  "anchor": "surveyed",
  "walls": [
    {"id": "right", "p0": [-0.3, -1.65], "p1": [6.3, -1.65], "observes": ["yaw", "y"]},
    {"id": "end",   "p0": [6.40, -1.0], "p1": [6.40, 1.0],  "observes": ["x"]}
  ],
  "marks": [{"id": "start", "x": 0.0, "y": 0.0}, {"id": "m6", "x": 5.998, "y": 0.0}],
  "measured": {"date": "YYYY-MM-DD", "method": "巻尺・印間実測", "uncertainty_m": 0.003}
}
```

- 壁は線分（端点付き）。対応付けで「予測位置から見えるはずか」を判定する。
- `anchor: "session"`: 測量なしの簡易モード。`set_origin` 時の右壁を+X方向、その時点の位置を原点とする（現行 `local_pose.py` 相当）。セッションをまたいだ再現性はない。
- `anchor: "surveyed"`: 測量済み壁・印を使う。ODOM世代が変わっても `set_origin` で壁から y/yaw、端壁または始点印への設置で x を再取得できる。

**可観測性の注意**: 側壁だけでは進行方向 x は観測できない（平らな壁は沿壁方向に特徴がない）。x はODOM積算のみになり、6 mで距離スケール誤差がそのまま残る。
x を観測するには終端の平板（端壁）が前方の視野に入る必要がある。LiDAR後方±45°は死角なので、復路では端壁は使えず始点側の目標も見えない。
終端・始点への反射板や板の追加は試験場の変更なので、**設置の要否はユーザー判断**とする（推定器は端壁が無くても動作し、x を `DEAD_RECKONING` 扱いで報告する）。
`lidar_walls.MAX_RANGE_M=6.0` は端壁の観測には短いので、端壁用に上限を設定可能にする（UTM-30LXの仕様範囲内で）。

## 6. 推定則（EKF、状態 [x, y, yaw]、course frame）

### 予測（ODOM増分）
odom増分 `(dx_o, dy_o, dyaw)` を前サンプルのodom yawで機体座標へ回して `(ds_x, ds_y)` とし、course状態に合成する。
プロセス雑音は移動量比例: `σx = k_long·|ds|`, `σy = k_lat·|ds|`, `σyaw = k_yaw_s·|ds| + k_yaw_r·|dyaw|`。
初期値は暫定（`k_long=0.005`, `k_lat=0.005`, `k_yaw_s=0.2°/m`, `k_yaw_r=1%`）、6 m直動・回頭試験の結果で置き換える。
F405のyawはジャイロ融合済み。ジャイロを独立観測として二重に使わない。

### 更新（既知壁の線観測）
course壁 `n_c·p = d_c`（`n_c`は角 φ_c）、取付 `(l_x, l_y, l_ψ)`、laser原点 `o = (x, y) + R(yaw)(l_x, l_y)` に対し、
- 予測法線角: `φ_l = φ_c − yaw − l_ψ`
- 予測距離: `d_l = d_c − n_c·o`（laserが壁の原点側にある前提。符号は対応付けで確認）

ヤコビアン（φ_l, d_l をそれぞれ x, y, yaw で微分）は解析的に書ける。観測雑音は
`σd = max(σd_floor, rms/√n)`, `σφ = max(σφ_floor, c·rms/(length·√n))`、floorは暫定2 mm／0.05°（停止時実測 0.57 mm／0.057°から余裕を持たせた値）。
壁の `observes` に含まれない成分は使わない（端壁は x だけ、等）。

### 遅延スキャンの扱い
スキャン時刻の姿勢を「現在推定 ∘ (スキャン時刻→現在のodom増分)の逆」で求め、その姿勢で予測観測を作る。odom履歴は1 s分のリングバッファ。1 sより古い観測は捨てる。
2 m/sではスキャン遅延25 msが約50 mmに相当するため、高速試験の前に必須。

### 対応付け・ゲート
予測姿勢から見える壁だけを候補にし、マハラノビス距離 χ²(2自由度, 99%) でゲート。棄却はログに残し、連続棄却が `max_rejects`（例40スキャン≈1 s）を超えたら `DEGRADED`。
ゲート外れを無理に当てはめない（反射物・人・機体の映り込みを既に経験している）。

### 初期化 `set_origin`
条件: 静止（既存の stationary 判定）、ODOM有効、対象壁が `min_scans` 連続で追跡できている。
- `surveyed`: 壁から y, yaw。x は端壁があれば端壁、無ければ「始点印に置いた」という作業者の宣言で 0（印位置の不確かさを初期共分散へ）。
- `session`: 右壁法線で yaw=0、位置0。
初期化前は `UNINIT` を返し、推定値を出さない。

## 7. 出力（Estimate）と状態

`t, x_m, y_m, yaw_rad, cov(3×3), status, segment_id, generation, course_name, course_hash, last_update_age_s, used_walls, rejected, odom_to_course(x, y, yaw)`。

| status | 条件 | consumerの扱い（提案） |
|---|---|---|
| UNINIT | `set_origin` 前 | 推定値を使わない |
| OK | 直近 `ok_age_s`（例0.5 s）以内に壁更新があり、σy・σyaw が閾値内 | 原点復帰・横補償に使ってよい |
| DEAD_RECKONING | ODOMは正常だが壁更新が途切れた／x が観測されていない | 表示・評価は可。位置決めに使うなら利用側で停止 |
| DEGRADED | 連続棄却、または共分散が閾値超 | 自動動作は停止要求 |
| LOST | 世代変化・ODOM invalid・欠落 | 停止。再開は静止中の `set_origin` のみ（自動で再初期化しない） |

推定器は運転許可・停止を**直接**行わない。既存ガード（LiDAR前方空き、ODOM横逸脱、操作者入力、通信途絶）は推定器と独立に残す。
推定値の欠落や状態悪化を「補正0で走り続ける」理由に使わず、推定値に依存する動作は利用側でSTOPにする（「古い指令や復旧で勝手に再始動しない」方針）。

## 8. ログ・再生

- ランナーのJSONLへ `{"localization": {...Estimate, innovations:[{wall, dφ, dd, d²M, accepted}]}}` を推定周期で追記。
- セッション先頭に `localization_start`: course/robot/localizer設定のhash、git commit、anchor。
- `localization_replay.py RUN_DIR [--course ...]`: 既存のランナーログ（`odom_rec` 行）とLiDAR JSONL（`walls`／`ranges_mm`）から推定を再計算し、`estimate.jsonl` と要約（印での誤差、壁との横・方位誤差、状態遷移）を出す。ライブと同じ結果になることを確認する（浮動小数点は許容差、状態遷移は完全一致）。
- XYビューアは `source=localization` 系列として既存の共通描画（ROS2文書のsegment_id仕様）に接続。

## 9. 合成シミュレーション（sim adapter）

`localization/sim.py`: コース定義から真値軌跡（直進往復・停止・その場旋回）を作り、
- ODOM: 100 Hz、距離スケール誤差（例+0.8%）、yawドリフト、量子化、欠落・世代変化の注入。
- スキャン: 40 Hz、既知壁へのレイキャスト（UTM-30LXの0.25°分解能、距離雑音、後方±45°死角、遅延、混入物）。
を同じcoreへ流す。真値は評価専用で、coreへ渡さない（契約§6「表示用ground truthと制御へ渡すセンサー値を分離」）。

## 10. 既存コードとの関係・移行

| 既存 | 扱い |
|---|---|
| `tools/linux/local_pose.py`（Codex 2026-11-22） | `anchor: "session"` の特殊ケースとして新coreで再現し、同じログで結果を比較。一致を確認後に `AutoReturn` を新coreへ切替。切替までは変更しない |
| `tools/linux/lidar_walls.py` | 線抽出・追跡として再利用。coreからは純関数として呼ぶ |
| `tools/linux/lidar_wall_capture.py` guard UDP | 既存フィールドを維持し、`walls`特徴を追加フィールドとして載せる（後方互換） |
| `tools/linux/odom_feedback.py` | `OdomFeed.on_record` からOdomSampleを生成するadapterを追加。既存のyaw制御経路は変更しない |
| `runlog.py` の壁ベース横変位 | 移行期間は併記し、推定器の横位置と比較する |

## 11. Codex向け実装タスク（順番どおり、各段で止められる）

**すべて実機・Flash書込み不要。試験中の実行プロセスやUSBに触れないこと。**ランナー変更（M3以降）は実機試験のない時間帯にユーザー了承を取ってから入れる。

| 段 | 内容 | 受入条件 |
|---|---|---|
| M0 | `tools/linux/localization/` パッケージ雛形、`course.py`（course-v1の読込・検証・hash）、`config.py`（取付・雑音・閾値、nominal/uncalibrated表示）、例ファイル | 不正なコース（端点同一、未知のobserves、非有限値）を拒否する単体テスト |
| M1 | `core.py` の `CourseLocalizer`（予測・壁更新・ゲート・状態・世代管理・遅延補償） | 下記の合成テストがすべて通る |
| M2 | `sim.py` と `localization_replay.py`。既存の右壁直進ログ（2026-11-22のGit外ログ）を再生 | 再生で `local_pose.py` の停止位置（前方267 mm・左6.5 mm・方位+3.1°）との差を報告できる。差の大小は合否にしない（比較材料） |
| M3 | シャドーモード: `canable_rc.py` で推定を計算・ログのみ（挙動は一切変えない） | 既存Pythonテスト全PASS、ライブログと再生結果が許容差内で一致 |
| M4 | 利用側の切替: `AutoReturn` を `status==OK` 必須で新推定へ。その後、横補償・往復の始点管理へ | 6 m直動で原点復帰を現地監視付きで確認（ユーザー立会い） |
| M5 | ROS: `/odom/wheel`・`course→odom` TF・XYビューア接続（ROS2文書の実装順2〜3） | rosbag再生とビューア表示 |

M1の合成テスト（`test_localization.py`、`scripts/check.sh` のPython一覧へ追加）:
1. 誤差なしODOM＋壁で真値に一致（x, y < 1 mm、yaw < 0.01°）。
2. ODOMスケール+0.8%・yawドリフト0.5°/minで6 m往復: 側壁のみで |y| < 5 mm、|yaw| < 0.1°、x誤差は残り status が `DEAD_RECKONING`（x非可観測を正しく報告する）。
3. 端壁ありの往路で x 誤差 < 5 mm。
4. 壁の手前に点群の塊を混入しても棄却し推定が乱れない。
5. ODOM世代変化で `LOST`、`segment_id` 増加、自動再初期化しない。
6. スキャン遅延50 ms・2 m/sで、遅延補償ありの横誤差が補償なしより小さい。
7. 静止していない／壁未追跡の `set_origin` を拒否。
8. 同じ入力列で2回実行して出力が完全一致（決定性）。

数値閾値はすべて暫定。6 m直動の実測（ODOMスケール、壁のrms、LiDAR取付）で更新する。

## 12. 校正・計測が必要な値（未確認）

| 値 | 現状 | 取り方 |
|---|---|---|
| LiDAR取付 x, y | 未実測（yaw 0°のみユーザー確認） | 機体中心からの実測。旋回中の壁距離変化から検証 |
| ODOM距離スケール | 設計値 | 6 m直動の印間実測（`odom_leg_analysis.py`） |
| ODOM yaw誤差 | 未評価 | 回頭ピボット試験、または右壁に対する往復 |
| 壁の真直度・位置 | 未測量 | 巻尺で端点2点以上。測量不確かさを `measured` に記録 |
| スキャン遅延 | 未評価 | 停止→発進時の壁距離変化とODOMの時刻差 |

## 13. 未決事項（ユーザー判断）

- 端壁・始点側目標の設置（x 観測の有無を決める）。
- 本推定器を mini PC 側Python coreとして確定するか（§1）。
- M4で原点復帰・横補償を新推定へ切り替える時期。
