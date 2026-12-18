# ROS 2 ノード構成・入出力インターフェース契約書 v3

作成: 2026-12-19  
状態: **設計契約書（初版・レビュー対象）**  
上位正本: [中央・ホスト境界契約書 v3](CENTRAL_HOST_BOUNDARY_V3.md) / [運転・通信ライフサイクル](OPERATION_AND_SIM_CONTRACT.md) / [単一正本定数](../../config/robot_constants.json) / [確定事項](../ARCHITECTURE_DECISIONS.md)

本書は、mini PC 上の ROS 2 Jazzy ハイブリッド層（`ros2_ws/`）について、**ノード責務・TF ツリー・時刻基準・トピック命名・メッセージ型・QoS・カメラ／LiDAR 規約・`rosbag2` 録画プロファイル**を固定する契約書である。

---

## 1. 基本原則と責務境界

1. **非リアルタイム上位処理に徹する**  
   200 Hz 軌道追従・3輪 IK/FF・150 ms 入力ウォッチドッグ・非常停止・再 ARM コイル制御は中央 G474 の専任とする。ROS 2 側で追従ループや車輪配分を重複実装しない。
2. **Sim ⇄ 実機 ⇄ `rosbag2` リプレイで上位ノードを無改変共用する**  
   差し替えるのは「層 1（ハードウェア／Sim ドライバ）」のみとする。検出・統合・定位・軌道生成・競技シーケンスは、入力元が実機でも Isaac Sim でも MCAP リプレイでも完全同一トピック・同一コードで動作させる。
3. **センサー生データと認識処理を分離する**  
   カメラ／LiDAR ドライバノードに OpenCV 認識や背景差分を混ぜない。生スキャン・圧縮画像を `rosbag2` に残し、知覚・定位アルゴリズムだけを何度でもオフライン再生・検証できる構造を守る。
4. **物理定数・単位・座標系の単一正本化**  
   - 座標系は **REP-103**（`+X` 前、`+Y` 左、`+Z` 上、`+yaw` CCW）に統一する（カメラ光学フレームのみ REP-103 光学系 `+Z` 光軸前方、`+X` 右、`+Y` 下）。
   - ROS 2 トピック上の物理量はすべて **SI 単位（`m`, `rad`, `m/s`, `rad/s`, `s`）** に統一する。ファーム固有単位（`mm`, `deg`, URDF 反転）との変換は `dsd_central_bridge` 1 か所だけに閉じ込める。
   - 機体寸法・駆動／測位／上半身の機械定数は [config/robot_constants.json](../../config/robot_constants.json)（STM32 `CONSTANTS_HASH` 対象）、カメラ内部／外部・露出遅延は [config/camera_calibration.json](../../config/camera_calibration.json)（ホスト専任。カメラ再校正でマイコン 4 枚のファーム書込みを不要にするため分離）を唯一の正本とし、各ノードへの直書きを禁止する。

---

## 2. ノード構成（4 層分離）

```mermaid
flowchart LR
  subgraph L1["層1: ドライバ / 環境境界 (実機 ⇄ Sim で差替)"]
    Bridge["dsd_central_bridge\n(USB host-bin/3 唯一窓口\nSim時は pipe/sim_bridge)"]
    Urg["urg_node2_nl\n(Hokuyo UTM-30LX)"]
    Cam["dsd_camera\n(OV4689 V4L2)"]
    Teleop["dsd_teleop\n(DualSense evdev)"]
    RSP["robot_state_publisher\n(URDF + /joint_states → TF)"]
  end

  subgraph L2["層2: 単体知覚・定位 (実機 / Sim / bag 完全共通)"]
    LDet["dsd_lidar_detector\n(床球・かご円検出)"]
    CDet["dsd_camera_detector\n(色・球・かご上縁検出)"]
    Loc["dsd_localization\n(既知地図照合 map→odom)"]
  end

  subgraph L3["層3: 世界モデル・意思決定・軌道生成 (完全共通)"]
    WM["dsd_world_model\n(LiDAR+Camera 時刻同期統合\n位置・速度トラック管理)"]
    Mission["dsd_mission\n(競技シーケンス / 試験ルート FSM)"]
    Plan["dsd_planner\n(実現可能軌道チャンク生成\n+ 上半身協調目標)"]
  end

  subgraph L4["層4: 記録・監視 (Read-only)"]
    Bag["rosbag2 (MCAP\nプロファイル別記録)"]
    Viz["Foxglove / RViz2\n/ スマホ監視API"]
  end

  Bridge -->|"/odom /tf /imu/data_raw /joint_states\n/central/state /state/* /diagnostics"| L2
  Bridge -->|"/joint_states"| RSP
  Bridge -->|"/odom /central/state /state/*"| L3
  Urg -->|"/scan"| LDet
  Urg -->|"/scan"| Loc
  Cam -->|"/camera/image_raw\n/camera/camera_info"| CDet
  Loc -->|"/tf (map→odom)\n/localization/*"| WM
  Loc -->|"/localization/*"| Plan
  Plan -->|"/planner/status"| Mission
  LDet -->|"/perception/lidar_detections"| WM
  CDet -->|"/perception/camera_detections"| WM
  WM -->|"/perception/targets"| Mission
  WM -->|"/perception/targets"| Plan
  WM -->|"/viz/perception_markers"| Viz
  Mission -->|"Goal / Action"| Plan
  Plan -->|"/cmd/trajectory_chunk\n/cmd/upper_goal /cmd/mode_req"| Bridge
  Teleop -->|"/cmd/teleop_input\n/cmd/upper_goal /cmd/mode_req"| Bridge
  Bridge --> Bag
  Urg --> Bag
  WM --> Bag
  Loc --> Bag
  Cam -.->|"/camera/image_raw/compressed\n(visionプロファイルのみ)"| Bag
  Bridge --> Viz
```

### 各ノードの単一責務

| 層 | ノード名 | 責務 | 禁止事項 |
|---|---|---|---|
| 1 | `dsd_central_bridge` | `host-bin/3` 唯一の所有者、`TIME_SYNC`、中央テレメトリ⇄構造化 ROS メッセージ変換、ファーム単位⇄SI 変換 | 制御計算、軌道補間、複数プロセスからのポート共有 |
| 1 | `urg_node2_nl` | UTM-30LX 生スキャン配信（`/scan`, `lidar_link`） | 物体検出、地図差分、独自座標反転 |
| 1 | `dsd_camera` | OV4689 V4L2 取得、固定露出／WB 制御、`CameraInfo` 生成、露出遅延補正済みスタンプ付与、圧縮画像配信 | OpenCV 物体検出、球色判定、TF 投影計算 |
| 1 | `dsd_teleop` | DualSense 読取、OB 会切替・中立判定、心拍送信、常時最優先 `STOP` 発行 | 自律軌道の生成、ファーム生単位の独自逆算 |
| 1 | `robot_state_publisher` | URDF と `/joint_states` から車輪・上半身・センサーの動的／静的 TF を一元配信 | ノードごとの個別 Static TF 乱立 |
| 2 | `dsd_lidar_detector` | `/scan`＋過去時刻 TF から自己遮蔽除去・背景／地図差分・デスクew・円フィット（ボール／かご） | `MarkerArray` を計画用インターフェースにすること |
| 2 | `dsd_camera_detector` | `/camera/image_raw`＋`camera_info`＋過去時刻 `camera_optical_frame` TF（Z/θ/R 連動）から色付きボール・かご上縁を検出 | 最新 `/joint_states` の流用、固定 Z 高さの仮定 |
| 2 | `dsd_localization` | `/scan`＋`/odom`＋`/map` から `map→odom` を推定。平行壁などの 2DOF 部分補正を状態明示して配信 | `publish_tf:=false` 時の勝手な TF 配信 |
| 3 | `dsd_world_model` | LiDAR 検出（広角・距離高精度・無色）とカメラ検出（近距離高精度・色あり）を `odom`/`map` 座標で対応付け、静止／転がり球の速度付きトラックを維持 | 制御指令の直接発行 |
| 3 | `dsd_mission` | 開幕 4 球・トレンチ選択・回収・投入・試験パターン（`figure8`/`straight`/`axis_cycle`）の状態遷移と目標発行 | 多項式チャンク生成、200 Hz 追従 |
| 3 | `dsd_planner` | 目標ウェイポイント／回収ターゲットと機体差動 rpm 制約から時刻付き `TrajectoryChunk` と `UpperGoal` を 20〜50 Hz で生成 | 競技ルール判断、ハードウェア直接通信 |

---

## 3. TF2 ツリー・座標・単位契約

### 3.1 TF2 ツリー（正本）

```text
map
 └─ odom                         (dsd_localization; publish_tf:=true 時のみ)
     └─ base_link                (dsd_central_bridge: 中央 TIME_SYNC 済み /odom)
         ├─ lidar_link           (static TF: 反転取付 roll=π を含む)
         ├─ imu_link             (static TF: IMU センサー軸 → base_link)
         ├─ steering_link_{1..3} → wheel_link_{1..3}   (robot_state_publisher)
         └─ arm_theta (link)     (robot_state_publisher: 上半身 θ 旋回)
             └─ arm_z (z_link)   (robot_state_publisher: Z 昇降)
                 └─ arm_r (r_link_3) (robot_state_publisher: R スライダー)
                     ├─ camera_link → camera_optical_frame  (static TF: OV4689 取付＋傾き)
                     ├─ catcher_link                        (static TF: Vortex Catcher 吸着口中心)
                     └─ gripper_link                        (robot_state_publisher: かご把持)
```

### 3.2 現行実装の 3 つのズレに対する固定ルール

1. **カメラの親リンクは `arm_r (r_link_3)` とする**  
   実機 OV4689 カメラは R スライダー先端側（`r_link_3`）に搭載され、θ・Z・R に連動して移動する（[upper_camera.py](../../simulation/isaac_sim/upper_camera.py)・[ak_camera.py](../../simulation/isaac_sim/perception/ak_camera.py)）。旧契約書図の `base_link → camera_link (static TF)` は廃止し、`arm_r → camera_link → camera_optical_frame` に統一する。  
   - 2026-12-16 確定の Z スイープ校正値（`f=1420.66 px`, `cx=1345.26`, `cy=781.34`, `k1=-0.107900`, `k2=+0.074337`, `H0=158.51 mm`, `tilt_rx=-0.313°`, `tilt_ry=+0.851°`）および実測照合後の R オフセットは [config/camera_calibration.json](../../config/camera_calibration.json) へ集約する（STM32 の `CONSTANTS_HASH` と分離）。
2. **LiDAR 上下反転の正規化を一本化する（二重反転の禁止）**  
   - `/scan` は **`lidar_link` の生スキャン角度・順序のまま**配信する。
   - 反転取付（`roll = π`, `rotation_to_base = diag(1, -1, -1)`）は **`base_link → lidar_link` の Static TF のみ**で表現する。
   - 下流ノード（`dsd_localization`, `dsd_lidar_detector`）がコード内で独自に `-angle_min, -angle_increment` 反転することを禁止する（必ず `base_link ← lidar_link` の TF 変換、または `config/robot_constants.json` 由来の一元変換ヘルパを通す）。
3. **上半身 Z / R / θ の単位と符号を ROS 側で SI 統一する**  
   - ROS 2 トピックおよび `/joint_states` 以降の全ノードは **SI 単位**（`z_m`, `r_m`, `theta_rad`）のみを扱う。
   - 物理方向の定義（正本）：
     - `z_m`: 下限リミット（J503）基準 `0.0 m` → 上昇が `+`（上限 `~0.3595 m`）
     - `r_m`: 収納端（J505）基準 `0.0 m` → 伸展が `+`
     - `theta_rad`: CAD 負側連続角（`-358.6° .. -91.4°` を rad 換算）
     - `gripper_state`: `0=UNKNOWN/HOLD`, `1=CLOSED`, `2=OPEN`
   - ファーム生値（`mm / deg`）や URDF 関節原点オフセットとの相互変換は `dsd_central_bridge` 1 か所だけに閉じ込め、`dsd_teleop` や `dsd_planner` で二重換算しない。

---

## 4. 時刻基準・タイムスタンプ・モーション歪み規約

1. **クロック統一**  
   全ノードは `use_sim_time` に対応し、`self.get_clock().now()` のみを使用する。Python の `time.time()` をメッセージの `header.stamp` に使うことを禁止する。
2. **センサー種別ごとのタイムスタンプ規則**
   - **中央 G474 由来（`/odom`, `/imu/data_raw`, `/joint_states`, `/central/*`, `/state/*`）**:  
     `central_time_us` を `TIME_SYNC`（同期残差 `≤ 1 ms`）で ROS 時刻へ写像した値を `header.stamp` に付与する。
   - **カメラ（`/camera/image_raw`, `/camera/camera_info`）**:  
     V4L2 カーネルバッファ取得時刻（取得不可時はフレーム到着時刻）から、キャリブ済み遅延定数 **`exposure_delay_ms`**（露出時間/2 ＋ USB 転送遅延）を差し引いた**露出中心時刻**を付与する。`Image` と `CameraInfo` の `header.stamp` と `frame_id`（`camera_optical_frame`）は厳密一致させる。
   - **LiDAR（`/scan`）**:  
     スキャン開始時刻を `header.stamp` とし、`scan_time`（約 `0.025 s`）および `time_increment` を正しく埋める。
3. **過去時刻 TF 参照の強制（走行中回収の必須条件）**  
   `dsd_camera_detector`・`dsd_lidar_detector`・`dsd_world_model`・`dsd_localization` は、「最新の `/odom`」や「最新の `/joint_states`」を使ってはならない。必ず `tf2_ros.Buffer`（キャッシュ長 `≥ 5.0 s`）に対して **`msg.header.stamp` の時刻で `lookup_transform()`** を実行する。
4. **LiDAR モーション歪み補正（Deskew）**  
   2 m/s 走行時の 1 スキャン（25 ms）で機体は 50 mm 移動する。`dsd_lidar_detector` と `dsd_localization` は、`header.stamp + i * time_increment` と `/odom` の並進・角速度（または TF 補間）を用いて各ビームをスキャン基準時刻へデスクewできる前提で入力を扱う。

---

## 5. QoS プロファイル規約

| プロファイル名 | Reliability | Durability | History | 用途 |
|---|---|---|---|---|
| `QOS_SENSOR` | `BEST_EFFORT` | `VOLATILE` | `KEEP_LAST(5)`（画像は `1`） | `/scan`, `/camera/*`, `/imu/data_raw` |
| `QOS_STATE` | `BEST_EFFORT` | `VOLATILE` | `KEEP_LAST(10)` | 高頻度テレメトリ（`/odom`, `/joint_states`, `/central/state`, `/state/*`） |
| `QOS_CMD_STREAM` | `BEST_EFFORT` | `VOLATILE` | `KEEP_LAST(1)` | 周期指令（`/cmd/trajectory_chunk`, `/cmd/teleop_input`, `/cmd/upper_goal`）。古い指令を絶対に溜めない |
| `QOS_EVENT` | `RELIABLE` | `VOLATILE` | `KEEP_LAST(10)` | エッジ要求・重要イベント（`/cmd/mode_req`, `/diagnostics`, `/perception/*`, `/localization/*`） |
| `QOS_LATCHED` | `RELIABLE` | `TRANSIENT_LOCAL` | `KEEP_LAST(1)` | 静的地図・設定（`/map`, `/tf_static`, `/robot_description`） |

> 注: `QOS_STATE` で `rosbag2` や低遅延ノード間の確実受信を優先したい場合、`RELIABLE` + `KEEP_LAST(10)` としてもよいが、購読側との QoS ミスマッチを防ぐため全ノードで共通定数モジュール（`dsd_ros2/qos.py`）から参照する。

---

## 6. トピック一覧（正本）

### 6.1 センサー生データ（層 1 出力）

| トピック名 | メッセージ型 | 発行者 | 周期 | `frame_id` | QoS | 備考 |
|---|---|---|---|---|---|---|
| `/scan` | `sensor_msgs/LaserScan` | `urg_node2_nl` | 40 Hz | `lidar_link` | `QOS_SENSOR` | 生スキャン（独自反転なし） |
| `/camera/image_raw` | `sensor_msgs/Image` | `dsd_camera` | 15〜30 Hz | `camera_optical_frame` | `QOS_SENSOR(1)` | `bgr8` / `rgb8`、露出中心スタンプ。**通常録画対象外** |
| `/camera/camera_info` | `sensor_msgs/CameraInfo` | `dsd_camera` | 15〜30 Hz | `camera_optical_frame` | `QOS_SENSOR(1)` | `robot_constants.json` 由来、解像度連動 |
| `/camera/image_raw/compressed` | `sensor_msgs/CompressedImage` | `dsd_camera` | 10〜30 Hz | `camera_optical_frame` | `QOS_SENSOR(1)` | JPEG（Foxglove・`vision` 録画用） |
| `/imu/data_raw` | `sensor_msgs/Imu` | `dsd_central_bridge` | 50〜100 Hz | `imu_link` | `QOS_SENSOR` | `orientation_covariance[0] = -1` |

### 6.2 機体状態・TF・診断（層 1 出力）

| トピック名 | メッセージ型 | 発行者 | 周期 | `frame_id` | QoS | 備考 |
|---|---|---|---|---|---|---|
| `/odom` | `nav_msgs/Odometry` | `dsd_central_bridge` | 100 Hz | `odom` → `base_link` | `QOS_STATE` | 中央融合 pose/twist |
| `/joint_states` | `sensor_msgs/JointState` | `dsd_central_bridge` | 50 Hz | — | `QOS_STATE` | 駆動 6 軸＋上半身 4 軸（SI 単位） |
| `/central/state` | `dsd_msgs/CentralState` | `dsd_central_bridge` | 100 Hz | `base_link` | `QOS_STATE` | `UInt64MultiArray` を置換 |
| `/state/drive` | `dsd_msgs/DriveState` | `dsd_central_bridge` | 50 Hz | `base_link` | `QOS_STATE` | 3 輪舵角・輪速・電流・CAN TEC/REC・異常理由 |
| `/state/upper` | `dsd_msgs/UpperState` | `dsd_central_bridge` | 50 Hz | `base_link` | `QOS_STATE` | SI 単位 Z/R/θ、リミット、グリッパー、干渉ガード |
| `/state/power` | `dsd_msgs/PowerState` | `dsd_central_bridge` | 10 Hz | `base_link` | `QOS_STATE` | INA228 2 系統 V/I、ドロップ数（スマホ監視・Foxglove 用） |
| `/diagnostics` | `diagnostic_msgs/DiagnosticArray` | 各ノード | 1〜10 Hz | — | `QOS_EVENT` | 健全性・FW ハッシュ・カメラ／LiDAR FPS 監視 |
| `/tf`, `/tf_static` | `tf2_msgs/TFMessage` | `dsd_central_bridge`, `robot_state_publisher`, `dsd_localization` | 随時 | — | 標準 TF2 | 静的 TF は `QOS_LATCHED` |

### 6.3 定位・知覚・世界モデル（層 2〜3 出力）

| トピック名 | メッセージ型 | 発行者 | 周期 | `frame_id` | QoS | 備考 |
|---|---|---|---|---|---|---|
| `/map` | `nav_msgs/OccupancyGrid` | 地図配信ノード | 静的 | `map` | `QOS_LATCHED` | 既知フィールド地図 |
| `/localization/pose` | `geometry_msgs/PoseWithCovarianceStamped` | `dsd_localization` | 40〜100 Hz | `map` | `QOS_EVENT` | 共分散付き `map_T_base`（影モード含む） |
| `/localization/status` | `dsd_msgs/LocalizationStatus` | `dsd_localization` | 20 Hz | `map` | `QOS_EVENT` | `FULL / PARTIAL_WALL / ODOM_ONLY / LOST` を明示 |
| `/perception/lidar_detections` | `dsd_msgs/DetectedObjectArray` | `dsd_lidar_detector` | 40 Hz | `base_link` | `QOS_EVENT` | ボール／かご候補（色 `UNKNOWN`、フィット RMS 付） |
| `/perception/camera_detections` | `dsd_msgs/DetectedObjectArray` | `dsd_camera_detector` | 15〜30 Hz | `base_link` | `QOS_EVENT` | 赤／青ボール・かご上縁候補（Z/R/θ TF 投影済み） |
| `/perception/targets` | `dsd_msgs/TrackedTargetArray` | `dsd_world_model` | 30〜40 Hz | `odom`（任意で `map`） | `QOS_EVENT` | 統合済みターゲット（ID・種別・色・位置・**速度**・共分散） |
| `/viz/perception_markers` | `visualization_msgs/MarkerArray` | `dsd_world_model` | 10〜30 Hz | `odom` | `QOS_SENSOR(1)` | **可視化専用**。計画ノードからの購読禁止 |

### 段階0の測位監視と計画結果（2026-12-19）

- `/localization/status` は ROS 時刻の独立タイマーで発行する。未初期化、odom が 100 ms 超途絶（途絶中のみ。同じ世代の有効 odom が戻れば解除し、途絶中の移動量は累積に含める）、座標世代変更は LOST。初回は従来どおり最初の odom または起動引数で初期化する。Central boot の変更を座標世代変更として扱い、ARM ごとに変わる control_epoch は計画の世代とする。
- 有効な odom があり地図未受信なら ODOM_ONLY。地図ありでは最終採用 scan の取得時点から（未採用なら地図と odom が揃ってから）経過時間・累積並進・累積絶対旋回・連続矛盾回数を別々に監視する。いずれかが下限以上で degraded（配信は ODOM_ONLY）。並進・旋回・矛盾回数が上限以上で LOST を保持する。経過時間だけでは LOST にしない（静止中はずれが増えず、LOST は手動再初期化を要するため）。矛盾回数は照合採用時だけリセットする。矛盾は `outside_local_fit` と `outside_free_space` を数える。LOST 後の照合は停止し、`/initialpose`（map の PoseWithCovarianceStamped）と次の有効 odom で明示的に再初期化する。
- `dsd_localization` の暫定値は `degraded_s` 0.35 秒（上限なし）、`degraded_m/lost_m` 0.5/1.5 m、`degraded_rad/lost_rad` 0.5/1.5 rad、`degraded_failures/lost_failures` 3/8 回。
- `control_source=mission` では `/mission/plan_goal`（String JSON、QOS_EVENT）の map 目標に限り、`dsd_planner.map_control_enabled`（既定 false、sim true、field 起動は false 固定）、FULL または PARTIAL_WALL、同一スタンプで組にした map pose と odom を要求する。状態・姿勢の期限は TIMEOUT_NS（150 ms 未満）。ODOM_ONLY の猶予は安全側に 0 秒。喪失や期限切れで中止し、復旧で再開しない。odom ルートと hold は地図を使わない。
- `/planner/status` は planner → mission の QOS_EVENT、`dsd_msgs/PlannerStatus`（未ビルド環境は String JSON）。header.stamp は通知時刻、`boot_id, epoch, goal_stamp_ns` は目標の boot_id, epoch, stamp_ns。文字列 state と reason を伴う。ACCEPTED（valid_goal）→ READY（planned）→ RUNNING（central_running）→ SUCCEEDED（settled）。ABORTED は map_disabled、status_stale、localization_untrusted、map_pose_stale、goal_expired、invalid_goal、start_timeout、central_timeout、odom_timeout。CANCELED は stop、superseded、session_changed、permission_lost。
- 終端時刻以降、実測誤差と速度の全条件を連続して満たしたときだけ成功。planner 暫定値は `arrival_m` 0.05 m、`arrival_rad` 0.05 rad、`stationary_mps` 0.03 m/s、`stationary_rad_s` 0.05 rad/s、`stationary_s` 0.25 秒。50 ms 超の測定空白で静止計時をリセット。hold は成功を発行しない。
- mission は現目標の結果だけを処理する。成功時は APPROACH_BALL → arrived → PICKUP（hold、回収完了の done は別途入力）、通常ルートは done → STOP。ABORTED は STOP。STOP 後は新規 ARM と開始操作を要し、旧目標・旧チャンクを破棄する。従来の standalone 試験ルートは結果通知の対象外。

### 段階1の測位EKF（2026-12-19）

- `dsd_localization` の起動パラメータ `filter` は既定 `ekf`。比較用 `fixed_gain` は段階0のゲイン0.5、仮共分散と方向フラグを維持する。実機は影モード継続。以下の数値はシム用暫定値で、実機未校正。
- map 上の [x, y, yaw] と3×3共分散を追跡。平均は map_T_odom と F405 odom の合成で表す。起動・再初期化の標準偏差は `initial_xy_m` 0.008、`initial_yaw_rad` 0.20°相当（入力は rad、initialpose の共分散は使わない）。相対移動の方位ヤコビアンで伝播し、並進1 m、絶対旋回1 rad それぞれに XY 各4 mm²、yaw は順に (0.60°)²、(0.80°)²を加算する。`xy_var_per_m`、`yaw_var_per_m`、`xy_var_per_rad`、`yaw_var_per_rad` は SI 単位。
- scan 先頭時刻で照合・更新し、以後の odom を最新まで再伝播。FULL は3成分、PARTIAL_WALL は壁法線と yaw を観測する。ゲインも観測空間に射影し、相関があっても接線方向の平均と分散を更新で変えない。観測標準偏差は max(`observation_floor_m` 0.003, rms × √(1/inliers + 0.25²))、yaw はそれを `lever_arm_m` 2.0 で割る。マハラノビス距離の二乗が `gate_squared` 16 を超えると `innovation_outlier` として段階0の矛盾回数に加算。大きな初期ずれも棄却し得る。従来の100 mm・3°探索試験は fixed_gain で継続。
- 地図ありでは段階0の条件に加え、XY共分散の最大固有値の平方根が `degraded_sigma_m/lost_sigma_m` 0.010/0.020 m、または yaw 標準偏差が `degraded_sigma_rad/lost_sigma_rad` 0.5°/1°相当以上で劣化／喪失。部分採用後も接線方向の不確かさを保持。経過時間だけ・一時途絶だけでは LOST を保持しない。保持解除には /initialpose が必要。
- /localization/pose の covariance は map の x,y,yaw（行列添字 0,1,5）に交差項込みで格納。/localization/status の constrained_x,y は FULL または PARTIAL_WALL で各軸の標準偏差が `constrained_sigma_m` 0.005 m 以下なら真。過去の観測も含む精度を表す。constrained_yaw は従来どおり両モードで真。

#### 段階1b 地図照合（1cで下記の例外を追加）（2026-12-19）

- 共通 GridMatcher は角材外周1セル占有・内部未知の地図を想定。占有セル中心まで40 mm以内（測距雑音12 mmの約3σ、暫定）の未知セルは占有層の厚さを含む負の距離、自由側は正の距離とする。地図外・遠い未知は従来の0.30 mペナルティ。未知は引き続き機体・レーザーの配置不可。
- 歪み補正後、予測終点が自由セルで、表面までの距離が並進上限0.22 m＋回転上限10°による終点移動量（機体原点からの距離×2 sin 5°）＋1セルを超えれば、手前の遮蔽物として照合と重なり率の分母から除く。球ラベルや距離一律カットは使わない。
- 残りの60%以上かつ24点以上が予測時点で一致（絶対距離が45 mmと1.25セルの大きい方未満）なら一致点のみで最適化し、未満なら残り全点で従来の探索。いずれも採用に必要な点数は最適化前の分母で固定。部分照合、幾何条件、探索範囲、自由空間、EKF・喪失判定は変更なし。再生専用の `replay_stage1 --no-lost` は喪失の各上限を10⁶にして劣化監視と照合を継続する。

#### 段階1c 雑音較正と照合の例外（2026-12-19）

- 数値はシム用暫定。較正と評価を分離。較正は tmp 以下の別走行で100 msごとの odom と truth の方位を unwrap して比較。`amcl-refine/final/{red,blue}-reverse.npz` の方位差の幅を移動距離の平方根で割ると0.56/0.53°/√m。`f405-speed-turn/test{.5,-.5}/deskew.npz` と `long-turn/scans/deskew.npz` で同じ幅を絶対旋回量の平方根で割ると0.62/0.66/0.76°/√rad。上方に丸めた保守的な近似で、分散の不偏推定ではなく並進・旋回の寄与は未分離。方位差増分を符号付き旋回増分に原点回帰すると左右で二乗和の減少は約6.6%、long-turn では0.01%未満。一定スケールの第4状態は見送り、3状態で走行量に比例した分散を加算。
- reverse の真値姿勢で照合（各66走査、採用65/66）。残差RMS中央値は約9.6 mm、位置補正量中央値2.57/2.35 mm、95%点4.70/4.77 mm、絶対方位補正95%点0.084/0.085°。残差の約1/4を共通誤差とみなし、下限3 mm、方位換算2 m（下限0.086°）を暫定採用。地図・走査の相関は直接同定していない。
- 予測一致点が必要数以上で一部の点を除く場合、除外前の全点で解き、採用可能かつ全点が一致範囲に入ればその解を優先。それ以外は1bの一致点に限定。必要数・ゲート・劣化／喪失条件は維持。端壁の拘束を回復するため最大2回の照合を要する。遮蔽と初期ずれの併発は未検証。
- `replay_stage1 --trace-dir DIR` は100 Hzの推定後誤差・標準偏差（x,y,yaw、m/rad）、3自由度NEES、ゲート棄却時の観測空間の innovation、S、NIS をJSONLに記録。固定ゲインのNEESは未定義。時系列は相関するため平均3・95%点7.81は目安。赤青 nominal の初回照合以降の各XY軸σ最大2.83 mm未満、方位σ最大0.32/0.38°。無観測の純旋回では初期σから約0.33/1.50 radで方位の劣化／喪失に達する。

### 6.4 制御指令（層 1・3 → `dsd_central_bridge`）

| トピック名 | メッセージ型 | 発行者 | 周期 | `frame_id` | QoS | 備考 |
|---|---|---|---|---|---|---|
| `/cmd/mode_req` | `dsd_msgs/ModeRequest` | `dsd_teleop`, `dsd_mission` | イベント | — | `QOS_EVENT` | エッジ要求のみ、`source_id` 明記。`STOP` 最優先 |
| `/cmd/teleop_input` | `dsd_msgs/TeleopInput` | `dsd_teleop` | 50 Hz | `base_link` | `QOS_CMD_STREAM` | DualSense 生状態＋心拍。150 ms 途絶で中央停止 |
| `/cmd/trajectory_chunk` | `dsd_msgs/TrajectoryChunk` | `dsd_planner` | 20〜50 Hz | `odom` | `QOS_CMD_STREAM` | 中央時刻 `t0_us` 付き 1〜3 区間多項式 |
| `/cmd/upper_goal` | `dsd_msgs/UpperGoal` | `dsd_teleop`, `dsd_planner` | 20 Hz / イベント | `base_link` | `QOS_CMD_STREAM` | SI 単位 Z/R/θ 目標・速度上限・グリッパー・ホーミング |

---

## 7. `dsd_msgs` 最小メッセージ定義（`MultiArray` / `ByteMultiArray` 卒業仕様）

標準メッセージで表現できるものは標準型を維持し、**配列や生バイト列による暗黙規約を排除するため最小 9 型**だけを `ros2_ws/src/dsd_msgs/msg/` に定義する。

### 7.1 制御・状態系

```text
# CentralState.msg
std_msgs/Header header
uint64 central_time_us
uint64 central_boot_id
uint64 control_epoch
uint8  op_state          # 0=IDLE, 1=ARMING, 2=ARMED, 3=RUN_TELEOP/TRAJ, 4=STOPPING, 5=FAULT
uint8  fault_reason
bool   motor_enabled
uint16 degraded_flags    # bitmask: ODOM異常・縮退融合・通信劣化
uint32 applied_chunk_seq
```

```text
# DriveState.msg
std_msgs/Header header
uint64 central_time_us
float32[3] steer_rad
float32[3] wheel_rad_s
float32[3] motor_current_a
uint8[3]   unit_state
uint8[3]   fault_code
uint8[3]   can_tec
uint8[3]   can_rec
```

```text
# UpperState.msg
std_msgs/Header header
uint64 central_time_us
float32 z_m              # 下限基準 0..0.3595 m (+上)
float32 r_m              # 収納基準 0..0.370 m (+伸展)
float32 theta_rad        # CAD 負側連続角 (rad)
uint8   limit_flags      # bit0..5: Z_min, Z_max, R_min, R_max, TH_min, TH_max
uint8   gripper_state    # 0=UNKNOWN, 1=CLOSED, 2=OPEN
bool    homed
bool    guard_active     # Z-R 干渉ガード作動中
```

```text
# PowerState.msg
std_msgs/Header header
uint64 central_time_us
float32 battery_v
float32 battery_a
float32 aux_v
float32 aux_a
uint32  usb_drops
uint32  can_drops
```

```text
# ModeRequest.msg
std_msgs/Header header
uint8  ACTION_ARM=1
uint8  ACTION_RUN_TELEOP=2
uint8  ACTION_RUN_TRAJ=3
uint8  ACTION_STOP=4
uint8  ACTION_CLEAR_FAULT=5
uint8  action
uint32 req_id
string source_id         # "teleop" | "mission" | "safety"
```

```text
# TeleopInput.msg
std_msgs/Header header
uint32  sample_seq
uint16  input_age_ms
bool    connected
bool    neutral
bool    r1_deadman
bool    l1_upper_shift
bool    options_pressed
bool    circle_stop
float32 vx_mps
float32 vy_mps
float32 omega_rad_s
```

```text
# TrajectorySegment.msg
uint32  duration_us
float32 x
float32 vx
float32 ax
float32 jx
float32 y
float32 vy
float32 ay
float32 jy
float32 yaw
float32 omega
float32 alpha

# TrajectoryChunk.msg
std_msgs/Header header   # frame_id="odom"
uint32  seq
uint64  control_epoch
uint64  t0_us            # 中央単調時計基準
TrajectorySegment[] segments   # 1..3 区間（50..150 ms 先までカバー）
```

```text
# UpperGoal.msg
std_msgs/Header header
uint8   GRIP_HOLD=0
uint8   GRIP_CLOSE=1
uint8   GRIP_OPEN=2
float32 z_m
float32 r_m
float32 theta_rad
float32 max_z_mps        # 0 = ファーム既定上限
float32 max_r_mps        # 0 = ファーム既定上限
uint8   grip_cmd
bool    home_request
string  source_id
```

### 7.2 定位・知覚系

```text
# LocalizationStatus.msg
std_msgs/Header header
uint8   MODE_ODOM_ONLY=0
uint8   MODE_PARTIAL_WALL=1   # 平行壁2DOF（法線＋yawのみ補正）
uint8   MODE_FULL=2
uint8   MODE_LOST=3
uint8   mode
bool    constrained_x
bool    constrained_y
bool    constrained_yaw
float32 residual_m
uint16  matched_points
bool    tf_published          # false = 影モード
```

```text
# DetectedObject.msg
uint8   KIND_UNKNOWN=0
uint8   KIND_BALL=1
uint8   KIND_BASKET=2
uint8   COLOR_UNKNOWN=0
uint8   COLOR_RED=1
uint8   COLOR_BLUE=2
uint8   SOURCE_LIDAR=1
uint8   SOURCE_CAMERA=2
uint8   SOURCE_FUSED=3
uint8   kind
uint8   color
uint8   source
geometry_msgs/Point position       # header.frame_id 基準 (m)
float32 radius_m                   # 推定または既知半径
float32 fit_rms_m                  # 円・弧フィット残差
float32 confidence                 # 0.0..1.0
uint16  support_count              # LiDAR点数 or カメラ輪郭点数
float32[4] xy_covariance           # 2x2 row-major (m^2)

# DetectedObjectArray.msg
std_msgs/Header header             # 撮影／走査時刻＋frame_id="base_link"
DetectedObject[] objects
```

```text
# TrackedTarget.msg
uint32  track_id
uint8   kind                       # DetectedObject.KIND_*
uint8   color                      # DetectedObject.COLOR_*
uint8   source_mask                # bit0: LiDAR確認済, bit1: Camera確認済
geometry_msgs/Point   position     # odom (または map) 基準 (m)
geometry_msgs/Vector3 velocity     # 転がる球用の推定速度 (m/s)
float32[4] xy_covariance           # 位置共分散 (m^2)
float32 confidence                 # 0.0..1.0
builtin_interfaces/Time last_seen
bool    stationary                 # |v| < 閾値

# TrackedTargetArray.msg
std_msgs/Header header             # frame_id="odom" (or "map")
TrackedTarget[] targets
```

> **開発 PC（`colcon` なし環境）との両立方針**  
> 検出・定位・軌道生成のコアアルゴリズムは引き続き `tools/` 配下の純 Python / C++ ライブラリに置き、単体テストは ROS メッセージ非依存で実行する。`dsd_msgs` は `ros2_ws/` 配下の薄い IDL パッケージとし、mini PC および ROS 2 結合テスト環境で `colcon build` して使用する。

---

## 8. カメラノード・LiDAR ノードの詳細運用契約

### 8.1 カメラノード（`dsd_camera` / Waveshare OV4689）

- **解像度・FPS 動作モード（パラメータ切替）**：
  - `mode:=track`（走行・競技既定）：`1344×760`（divisor = 2）@ 30 fps（転送負荷を 1/4 に抑えつつ φ65 mm 球・かご上縁に十分な分解能を確保）
  - `mode:=calib`（静止キャリブ・精密検証）：`2688×1520`（divisor = 1）@ 15 fps
- **露出・ホワイトバランス固定**：  
  競技会場照明で赤／青ボールの色相が変動するのを防ぐため、`auto_exposure:=false`・`exposure_us`・`auto_wb:=false`・`wb_temp_k` をパラメータ化し、起動 YAML で固定可能にする。
- **`CameraInfo` 自動生成**：  
  [config/camera_calibration.json](../../config/camera_calibration.json)（12/16 Z スイープ校正値）から `K`, `D`, `P` を計算し、`divisor` に合わせて自動スケーリングして配信する。
- **圧縮画像と帯域保護**：  
  生画像 `/camera/image_raw` は同一ホスト内（`dsd_camera_detector`）の購読専用とし、Foxglove Studio やネットワーク監視・デバッグ録画には必ず `/camera/image_raw/compressed`（JPEG 品質 75〜85、任意間引き）を使う。

### 8.2 LiDAR ノード（`urg_node2_nl` + `dsd_lidar_detector`）

- **ドライバ設定（`urg_node2_nl`）**：
  - `frame_id:=lidar_link`、ネイティブ反転角度のまま `/scan` を配信。
  - シリアルデバイスは `/dev/serial/by-id/...` または udev 固定名 `/dev/dsd-lidar` を使用。
- **前処理・自己遮蔽の責務分離**：
  - 機体自身への反射除去（`MIN_RANGE = 0.35 m` や支柱角度マスク）および既知地図 `/map` による背景除去は **`dsd_lidar_detector`** 側で行う。`/scan` 自体から壁を消さない（`dsd_localization` が壁を使うため）。
- **かご（メッシュ）とボールのメタデータ保持**：
  - かごはメッシュ点群による半径ばらつき（約 28 mm 変動）があるため、推定半径・フィット RMS・支持点数（`support_count`）を `DetectedObject` に必ず残し、`dsd_world_model` 側でカメラ上縁検出と重み付き統合できるようにする。

---

## 9. 指令調停・`rosbag2` 録画プロファイル・リプレイ規約

### 9.1 指令調停ルール

- **非常停止・通常停止（`STOP`）**：`dsd_teleop`（○ボタン／切断）および監視安全系からの `STOP` は、現在の自律モードに関わらず常時最優先で `dsd_central_bridge` へ通す。
- **運動権限の最終判定**：中央 G474 の状態機械（`RUN_TELEOP` vs `RUN_TRAJ`）が最終権限を持つ。ROS 側でも `dsd_teleop`（`manual:=true`）と `dsd_mission`（自律走行）が同時に `RUN_*` を送らないよう、起動モードと `source_id` で排他する。
- **再接続時の自動再開禁止**：ノード再起動や USB／コントローラー再接続で古い目標・古いチャンクを再送しない（`control_epoch` 一致必須）。

### 9.2 `rosbag2` 録画プロファイル（`-a` 禁止）

2688×1520 非圧縮画像は約 12 MB/frame（30 fps で約 360 MB/s）に達し、`ros2 bag record -a` は mini PC の I/O・DDS を破綻させる。したがって `-a` の常時使用を禁止し、以下の 3 プロファイルから選ぶ。

| プロファイル (`bag_profile`) | 対象トピック | 用途・目安帯域 |
|---|---|---|
| `control`（**既定・競技本番**） | `/odom`, `/tf`, `/tf_static`, `/scan`, `/imu/data_raw`, `/joint_states`, `/central/state`, `/state/*`, `/localization/*`, `/planner/status`, `/perception/*`, `/diagnostics`, `/cmd/mode_req`, `/cmd/upper_goal`（**カメラ画像は完全除外**） | 常時記録・走行解析（目安 < 5 MB/s） |
| `vision`（認識デバッグ） | `control` 一式 ＋ `/camera/image_raw/compressed`（10〜15 fps）＋ `/camera/camera_info` | 球・かご検出のオフライン再生検証 |
| `calib`（静止キャリブ専用） | `/camera/image_raw`, `/camera/camera_info`, `/joint_states`, `/tf`, `/tf_static` | 短時間静止での内部・外部パラメータ校正のみ |

### 9.3 リプレイ安全規約

- 再生時は実機ハードウェアを切り離し、別 `ROS_DOMAIN_ID`（例：`98`）と `--clock` を使用する。
- **`/cmd/*` トピックは再生対象から必ず除外**し、`dsd_central_bridge` が起動していないことを確認してから再生する。

---

## 10. 段階移行ロードマップ（現行 WP5 からの更新順）

既存の [ros2_ws/src/dsd_ros2/](../../ros2_ws/src/dsd_ros2) の全テストを壊さず、以下の順で段階移行する。

| Phase | 対象 | 完了条件 |
|---|---|---|
| **A（本契約＋定数）** | 本契約書確定＋[config/camera_calibration.json](../../config/camera_calibration.json)（OV4689 校正値・親リンク `r_link_3`・露出遅延枠）新設（STM32 `CONSTANTS_HASH` 維持） | 定数検証テスト通過、設計レビュー承認 |
| **B（`dsd_msgs`＋TF正規化）** | `ros2_ws/src/dsd_msgs/` 新設、`dsd_central_bridge`／`dsd_localization`／`dsd_teleop`／`dsd_planner` を構造化メッセージ＋SI 統一へ移行、LiDAR 反転を TF 一本化、`robot_state_publisher` 導入 | 既存 SIL 結合テスト全通過、Foxglove で `base_link → arm_r → camera_optical_frame` と `/scan` 一致確認 |
| **C（カメラノード＋録画）** | `dsd_camera` ノード実装（OV4689 V4L2 + `CameraInfo` + 圧縮 + 露出固定）、`robot.launch.py` の `bag_profile` 化 | 実機 mini PC で 30 fps 安定配信・`vision` bag 記録確認 |
| **D（知覚 3 層化）** | `dsd_lidar_detector` / `dsd_camera_detector` / `dsd_world_model` 実装（既存 `lidar_objects.py`・`ak_camera.py`・`circle_detector.py` をラップ） | 収録済み実機／Sim bag のオフライン再生で球・かごトラック出力確認 |
| **E（ミッション＋監視）** | `dsd_mission` 分離、Pixel 5a 監視 Read-only API を本契約トピックへ接続 | シム競技シーケンス＋監視画面の結合確認 |
