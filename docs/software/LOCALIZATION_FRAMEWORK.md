# 試験コース用 自己位置推定フレームワーク（ROS 2ノード、Codex引継ぎ用設計）

2026-11-22 Claude作成、同日ROS 2ノード化を前倒しして改訂。状態: **ROS 2シャドー用の初版を実装・ビルド済み。合成試験まで検証、駆動への接続と実コースの精度検証は保留。**
6 m直動試験コースの完成を受け、試験ごとに個別に書いていた位置の扱い（始動線基準のODOM、壁距離差、
`local_pose.py` の原点復帰）を一つの推定器へ集約する。最初からROS 2ノードとして動かし、
実機・rosbag再生・Isaac Simを同じトピック契約で接続する。

関連: [ROS 2 自己位置推定とXY表示](ROS2_LOCALIZATION_AND_TRAJECTORY.md)（TF・時刻・表示の上位設計）、
[運転・Sim-to-Real契約](../communication/OPERATION_AND_SIM_CONTRACT.md#6-sim-to-realで共通にする境界)、
[データ仕様v2 ODOM_STATE](../communication/DATA_MODEL_V2.md)、[ODOM推定初版](../communication/ODOMETRY_STATE_V1.md)、
[Hokuyo設定](HOKUYO_LIDAR_SETUP.md)、[自動直進試験](../testing/AUTO_STRAIGHT_LOOP.md)、
[6 m直動評価](../testing/ODOMETRY_IMU_EVALUATION_PLAN.md#6-m直動治具での並進評価)。

## 1. 目的・範囲・採用方針

| やること | やらないこと |
|---|---|
| 試験コース座標での車体姿勢 (x, y, yaw)、共分散、状態をROS 2で配信する | 運転許可・停止判定（推定器はガードではない） |
| ODOM世代が変わってもコースの物理位置に戻れるようにする（測量済みコース） | 汎用SLAM・任意環境の地図作成 |
| 実機・rosbag再生・Isaac Simを同じノード、同じトピックで動かす | F405ファーム・中央ファームの変更 |
| 試験ツール（自動直進、原点復帰、区間解析、XY表示）へ共通の推定値を供給する | 検証前に既存試験ツールの挙動を置き換えること |

**採用方針（2026-11-22、ユーザーから「将来性を考慮して選んで」と委任されて決定）:**
- 推定計算はROS非依存の純Python core（numpy のみ）にし、その外側をrclpyノードで包む。Isaac SimとはROS 2 Bridgeのトピック経由でつなぐので、ノードの言語は接続性に影響しない。
- 純Python coreにした理由は四つある。ROSなしで単体テスト・合成試験・ログ再生ができる。Isaac Simの標準スクリプト（Python）から直接importできる。既存の `lidar_walls.py`・ODOM decoderを再利用できる。負荷は100 Hz ODOMと40 Hzスキャンで軽い。
- 将来、中央MCUへの移植や処理時間の問題が出た場合に備え、テストベクトルは言語に依存しないJSONで持つ。C++へ移植しても同じベクトルで合否を判定できる。
- ROS 2はmini PCの既存環境（pixi＋robostack Jazzy、`.local/ros2`）を使う。

## 2. 座標系

REP 105に合わせ `course → odom → base_link → laser`。既存文書の `map` に当たるものを、この試験では `course` と呼ぶ。

| frame | 定義 | TFの配信者（1つだけ） |
|---|---|---|
| course | コース定義ファイルで固定。+X＝コース進行方向（始点印→終点側）、+Y左、yaw CCW正、原点＝始点印 | 推定ノードが `course→odom` を配信 |
| odom | 実機はF405 ODOM_STATEの座標（boot/frame_epoch/config_revisionの世代ごとに別物）。Isaac Simでは同等の擬似ODOM | 実機はODOMブリッジ、シミュレーションではIsaac Simが `odom→base_link` を配信 |
| base_link | 機体中心、+X前、+Y左 | — |
| laser | Hokuyo `laser` frame | 機体設定から `static_transform_publisher` で配信（取付x/yは未実測、yaw 0°のみユーザー確認済み） |

推定の状態はcourse frameでのbase_link姿勢とする。odomは予測入力としてだけ使う。

## 3. ノード構成

```
  [実機]                                                           [Isaac Sim / 別PC]
  canable_rc.py ──UDP(上限付き・非blocking)──▶ swerve_odom_bridge      Isaac ROS 2 Bridge
   (中央USB専有、ROS非依存)                     │ /odom/wheel_state     │ /odom/wheel (nav_msgs/Odometry)
                                                │ /odom/wheel           │ /scan, /tf, /clock
  urg_node2 ── /scan ─────────────┐             │ TF odom→base_link     │ /ground_truth/pose（評価専用）
                                  ▼             ▼                       ▼
                       swerve_course_localizer（rclpy、内部は純Python core）
                          入力: /scan, /odom/wheel_state または /odom/wheel, /tf_static
                          出力: TF course→odom, /localization/pose, /localization/status,
                                /localization/markers, サービス ~/set_origin, ~/mark
                                  │
                                  ├─▶ UDP（上限付き）──▶ canable_rc.py の自動試験（ROS非依存のまま推定値を受ける）
                                  └─▶ RViz / XYビューア / rosbag
```

- 以下のランナー＋UDPの経路は、ROS 2ベースの制御（§15）へ移行するまでのつなぎ。
- **つなぎの期間はランナーをROSに依存させない。** 駆動ループを持つ `canable_rc.py` は、デコード済みODOMレコードをローカルUDPへ送るだけにする（上限付き・非blocking、送信失敗は破棄して計数）。ROS側の処理待ちを駆動ループへ返さない（ROS2文書の方針）。
- 推定値はランナーへ、`/localization/pose`・`status` と同じ内容をローカルUDPで返す。ランナーは受信時刻からの経過時間を見て、0.2 sを超えたら使えない値として扱う。
- **安全ガードは推定ノードから独立させる。** `lidar_wall_capture.py --guard-udp` による前方空きの監視は別プロセスのまま残し、推定ノードが落ちても監視は止まらない。推定ノードの壁抽出はこのガードとは別に、ノード内で行う。
- coreは `step(now, odom_samples, scans, events) -> Estimate` だけを公開する。sleep・OS時計・I/Oを持たない（契約§6）。ノードはROS時刻（Isaacと再生では `use_sim_time`）を `now` として渡す。

## 4. パッケージとファイル配置

| パス | 内容 |
|---|---|
| `ros2/src/swerve_interfaces/`（ament_cmake） | `msg/WheelOdometryState.msg`、`msg/LocalizationStatus.msg`、`srv/SetOrigin.srv`、`srv/Mark.srv` |
| `ros2/src/swerve_localization/`（ament_python） | `swerve_localization/core/`（ROS非依存のcore: `course.py`・`config.py`・`ekf.py`・`walls.py`・`sim.py`）、`nodes/course_localizer.py`、`nodes/odom_bridge.py`、`launch/`、`config/*.example.yaml`、`test/` |
| `ros2/src/swerve_localization/test/vectors/*.json` | 言語に依存しないテストベクトル |
| `.local/courses/<name>.json` | 測量したコース（現場の情報なのでGit外） |
| `.local/ros2/ws` | 既存のビルド場所。`colcon build --base-paths src ../../../ros2/src` で、リポジトリのパッケージも併せてビルドする |

`lidar_walls.py` はcoreの `walls.py` へ移すか、両方から同じ実装を参照する（コピーで二重管理しない）。
`tools/linux/` の既存スクリプトは移行が終わるまで現状のまま残す。
coreのテストはROSなしの `python -m pytest` で動くようにし、`scripts/check.sh` に追加する。ROSを使うテストはpixi環境で別に実行する。

## 5. メッセージ・トピック・サービス

### `swerve_interfaces/msg/WheelOdometryState`
```
nav_msgs/Odometry odometry      # header.stamp = 取得時刻をホスト時刻へ対応づけた値、frame odom / child base_link、SI単位
uint32 boot
uint32 frame_epoch
uint32 config_revision
uint32 sequence
uint64 capture_us               # F405の取得時刻（元値）
builtin_interfaces/Time received   # ホストの受信時刻
uint32 validity
uint32 estimator_flags
```
ODOMブリッジは同じ内容を、互換用の素の `nav_msgs/Odometry` として `/odom/wheel` にも出す。

| 名前 | 型 | QoS／備考 |
|---|---|---|
| `/scan` | sensor_msgs/LaserScan | Sensor Data QoS |
| `/odom/wheel_state` | WheelOdometryState | reliable、depth 50。実機の既定入力 |
| `/odom/wheel` | nav_msgs/Odometry | パラメータ `odom_input:=odometry` で入力に選ぶ（Isaac Simと外部互換用）。この場合は世代を固定として扱い、ログに `odom_meta=absent` を残す |
| `/localization/pose` | geometry_msgs/PoseWithCovarianceStamped | frame course |
| `/localization/status` | LocalizationStatus | status、segment_id、世代、最後の壁更新からの経過時間、使った壁と棄却数、innovation、course/設定のhash |
| `/localization/markers` | visualization_msgs/MarkerArray | コースの壁、観測した壁、予測した壁（RViz用） |
| `~/set_origin` | SetOrigin（mode: session/surveyed、x_declared） | 静止していない、または壁を追跡していない場合は拒否理由を返す |
| `~/mark` | Mark（id） | 評価用の真値イベントの記録だけ。推定には使わない |

実機で `/odom/wheel_state` の代わりに `/odom/wheel` を使うことはパラメータで禁止する（`require_odom_meta: true`）。世代の不一致を見逃さないため。

## 6. 入力の扱い

- ODOMは連続する2サンプルの**増分**だけを予測に使う。世代の変化、XY/yawのinvalid、sequenceの欠落、50 msを超える間隔があれば、その増分を捨て、`segment_id` を進めて状態を `LOST` にする。
- 時刻: `header.stamp` は当面、受信時刻から設定値の固定遅延を引いた値とする。`capture_us` とホスト時刻の対応づけは評価が済むまで診断用にとどめる（ROS2文書の方針）。
- スキャンは `LaserScan` の stamp を基準にし、`base_link→laser` はTFから引く。

## 7. コース定義（course-v1）

```json
{
  "schema": "course-v1",
  "name": "straight-6m",
  "anchor": "surveyed",
  "walls": [
    {"id": "right", "p0": [-0.3, -1.65], "p1": [6.3, -1.65], "observes": ["yaw", "y"]},
    {"id": "front", "p0": [6.40, -1.0], "p1": [6.40, 1.0], "observes": ["x", "yaw"]}
  ],
  "marks": [{"id": "start", "x": 0.0, "y": 0.0}, {"id": "m6", "x": 5.998, "y": 0.0}],
  "measured": {"date": "YYYY-MM-DD", "method": "巻尺・印間実測", "uncertainty_m": 0.003}
}
```

- 壁は端点つきの線分で表す。対応付けのとき、予測位置から見えるはずの壁かを判定する。
- `anchor: "session"`: 測量なしの簡易モード。`set_origin` を実行した時点の右壁を+X方向、その時点の位置を原点とする（現行の `local_pose.py` 相当）。
- `anchor: "surveyed"`: 測量した壁を使う。ODOMの世代が変わっても、`set_origin` で壁から位置と向きを取り直せる。

### 前方の壁で進行方向を観測する
- 側壁だけでは進行方向のxを観測できない（平らな壁には沿う方向の特徴がない）。xは**前方の壁**で観測する。
- 自動直進の復路は向きを変えずに後退するため、前方の壁は往路・復路ともLiDARの前方視野に入る。往復の両方でxを補正できる。LiDARの後方±45°の死角は、その場で旋回したときだけ問題になる。
- 前方の壁に必要な条件:
  - LiDARの高さで平面になっていること。
  - 抽出の最小長0.4 m以上、点が40点以上あること。
  - 進路に対しておおむね垂直であること。
  - 人や物に遮られないこと。
- 既存の監視では、前方約5.97 mまで空きがあった。この先にある物が上の条件を満たすかを現地で確認する。満たさない場合は、板を置くかをユーザーが判断する。
- `lidar_walls.MAX_RANGE_M=6.0` では前方の壁を観測するには短い。壁ごとに観測距離の上限を設定できるようにする（UTM-30LXの仕様範囲内で）。距離が遠いほど点の間隔が広がるので、点数の下限も距離に応じて変える。
- 前方の壁が見えない区間では、xを `DEAD_RECKONING` として報告する。

## 8. 推定則（EKF、状態 [x, y, yaw]、course frame）

### 予測
- ODOMの増分を、前のサンプルのodom yawで機体座標へ回して合成する。
- プロセス雑音は移動量に比例させる: `σx=k_long·|ds|`, `σy=k_lat·|ds|`, `σyaw=k_yaw_s·|ds|+k_yaw_r·|dyaw|`。
- 初期値は暫定（`k_long=k_lat=0.005`, `k_yaw_s=0.2°/m`, `k_yaw_r=1%`）。6 m直動と回頭の試験結果で置き換える。
- F405のyawはジャイロ融合済み。ジャイロを独立した観測として二重に使わない。

### 更新（既知の壁を線として観測）
- 記号: course壁 `n_c·p=d_c`（法線角φ_c）、取付 `(l_x,l_y,l_ψ)`、laser原点 `o=(x,y)+R(yaw)(l_x,l_y)`。
- 予測する観測値:
  - 法線角: `φ_l=φ_c−yaw−l_ψ`
  - 距離: `d_l=d_c−n_c·o`
- ヤコビアンは解析的に求める。壁の `observes` に含まれない成分は使わない。
- 観測雑音:
  - 距離: `σd=max(σd_floor, rms/√n)`
  - 角度: `σφ=max(σφ_floor, c·rms/(length·√n))`
  - floorは暫定2 mm／0.05°。静止時の実測値0.57 mm／0.057°に余裕を持たせた値。

### 遅延補償・対応付け
- 遅延: 現在の推定に、スキャン時刻から現在までのodom増分の逆を合成して、スキャン時刻の姿勢を求める。その姿勢で予測観測を作る。odomの履歴は1 s分のリングバッファに持ち、それより古いスキャンは捨てる。2 m/sでは25 msの遅れが約50 mmになるので、高速試験の前に必須。
- 対応付け: 予測位置から見える壁だけを候補にし、χ²（2自由度、99%）でゲートする。棄却はstatusに載せる。棄却が `max_rejects`（例40スキャン、約1 s）続いたら `DEGRADED` にする。
- 初期化 `set_origin`: 静止していること、ODOMが有効なこと、対象の壁を `min_scans` 回連続で追跡していることを条件にする。
  - surveyed: 側壁からy・yaw、前方の壁からxを求める。前方の壁が無ければ「始点印に置いた」という宣言でxを決める。
  - session: 右壁の法線でyaw=0、位置を0とする。
  - 初期化前は `UNINIT` とし、推定値は出さない。

## 9. 状態

| status | 条件 | 利用側の扱い（提案） |
|---|---|---|
| UNINIT | `set_origin` の前 | 推定値を使わない |
| OK | 直近0.5 s以内に壁で更新され、σy・σyawが閾値内 | 原点復帰・横補償に使ってよい |
| DEAD_RECKONING | ODOMは正常だが、壁による更新が途切れている、またはxを観測していない | 表示・評価には使える。位置決めに使う動作は止める |
| DEGRADED | 棄却が続いている、または共分散が閾値を超えた | 自動動作を止める |
| LOST | 世代の変化、ODOMのinvalid・欠落 | 止める。再開は静止中の `set_origin` だけで、自動では再初期化しない |

- 推定器は運転許可・停止を直接行わない。
- 推定値に依存する動作は、推定値が届かない・状態が悪化したときに利用側でSTOPする。補正0のまま走り続けない（「古い指令や復旧で勝手に再始動しない」方針）。

## 10. Isaac Sim接続

- **接続方法:** Isaac SimのROS 2 Bridge（Jazzy対応版）から、`/scan`（2D LiDARをUTM-30LX相当の0.25°分解能・視野270°・40 Hzに設定）、`/odom/wheel`、`/tf`（odom→base_link）、`/clock` を出す。推定ノードは `use_sim_time:=true`、`odom_input:=odometry` で起動する。シミュレーターを一時停止すると時計も止まる（契約§7）。
- **真値の分離:** Isaacのodometryは真値に近い。そのため `swerve_localization/nodes/odom_noise.py`（スケール誤差、yawドリフト、量子化、欠落、世代変化を注入）を経由して推定ノードへ渡す。真値は `/ground_truth/pose` へ分け、評価ノードだけが購読する（契約§6「表示用の真値と制御へ渡すセンサー値を分離」）。
- **コース:** 同じcourse-v1ファイルから、Isaac用の壁形状（USD）を生成するスクリプトを用意する。実機とシミュレーションで同じコース定義を使う。
- **ネットワークの分離:** Isaac SimはGPUを持つ別PCで動かす想定。シミュレーションでは**実機と別の `ROS_DOMAIN_ID`** を使う。mini PCは今 `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` なので、実機の試験中にシミュレーションのトピックが混ざることはない。シミュレーション用の起動スクリプトだけで範囲を広げる。ランナーはROSを購読しないため、シミュレーションの値が駆動指令に入る経路はない。
- **評価:** `/localization/pose` と `/ground_truth/pose` の差を、実機の評価と同じ指標で出す。

## 11. ログ・再生

- `ros2 bag record /scan /odom/wheel_state /odom/wheel /tf /tf_static /localization/*` を記録の標準とする。
- 再生は `ros2 bag play --clock` と `use_sim_time:=true` で、ライブと同じノードを動かす。浮動小数点の結果は許容差で比べ、状態遷移は完全に一致することを求める。
- 既存のJSONLログ（ランナーの `odom_rec` 行とLiDAR JSONLの `ranges_mm`）は、`tools/linux/odom_rosbag.py` を拡張してbagへ変換する。`/scan` を復元し、`WheelOdometryState` を世代つきで出す。
- 推定ノードは起動時に、course・機体設定・推定設定のhash、git commit、anchorを `/localization/status` とログへ出す。

## 12. 既存コードとの関係

| 既存 | 扱い |
|---|---|
| `tools/linux/local_pose.py` と `AutoReturn` | `anchor: "session"` の特殊ケースとして再現する。2026-11-22の実機ログ（原点復帰を含む）をbagに変換して比べてから切り替える。切り替えるまでは変更しない |
| `tools/linux/lidar_walls.py` | 線抽出をcoreで再利用する（二重管理しない） |
| `tools/linux/lidar_wall_capture.py` の guard UDP | 安全監視としてそのまま残す。推定ノードとは独立させる |
| `tools/linux/odom_feedback.py`／`canable_rc.py` | `on_record` からUDPへ送る処理を1つ追加するだけにする。yaw制御の経路は変えない |
| `ROS2_LOCALIZATION_AND_TRAJECTORY.md` | TFの担当表の `map→odom` を、この試験では推定ノードの `course→odom` に読み替える。ODOMブリッジは同文書の `/odom/wheel`（予定）を実装する |

## 13. Codex向け実装タスク（順番どおり、各段で止められる）

**M0〜M3は実機を動かさない。試験中の実行プロセス・USB・LiDARドライバには触れないこと。** `canable_rc.py` を変更する段（M4）は、試験をしていない時間にユーザーの了承を得てから入れる。

| 段 | 内容 | 受入条件 |
|---|---|---|
| M0 | `swerve_interfaces` と `swerve_localization` の雛形を作り、pixi環境でcolconビルドする。core の `course.py`・`config.py` と例ファイルを用意する | ビルドが通る。不正なコース（端点が同じ、未知のobserves、非有限値）を拒否する単体テスト |
| M1 | core の `ekf.py`・`walls.py`・`sim.py`（ROSなし）と、テストベクトルのJSON | 下の合成テストがすべて通る |
| M2 | `course_localizer` ノード（`odom_input:=odometry` で動くこと）、RVizのマーカー、launch。合成simの値をbagとして出すツール | 合成bagを再生して、M1と同じ結果が出る |
| M3 | 既存JSONLログ→bag変換、ODOMブリッジノード（bagから `WheelOdometryState`）。2026-11-22の右壁直進と原点復帰のログを再生する | `local_pose.py` の推定（前方267 mm・左6.5 mm・方位+3.1°など）との差を報告する。差の大小は合否にせず比較材料とする |
| M4 | ライブのシャドーモード。ランナーからUDPでODOMをブリッジへ送り、推定値はログに残すだけにする（挙動は変えない） | 既存のPythonテストがすべてPASS。ライブと、同じ記録のbag再生とが許容差内で一致する |
| M5 | 利用側を切り替える。`AutoReturn` は `status==OK` を必須にして新しい推定を使う。その後、横補償や往復の始点管理も移す | 6 m直動で、現地監視のもと原点復帰を確認する（ユーザー立会い） |
| M6 | Isaac Simとの接続（ノイズ注入、真値の分離、コースのUSD生成、ドメインの分離） | 同じcourseファイルでの実機とsimの評価指標を並べて出せる |

M1の合成テスト（ROSなしのpytest、`scripts/check.sh` へ追加）:
1. 誤差のないODOMと壁で真値に一致する（x・y < 1 mm、yaw < 0.01°）。
2. ODOMスケール+0.8%、yawドリフト0.5°/minで、側壁だけで6 m往復する: |y| < 5 mm、|yaw| < 0.1°。xは誤差が残り、statusが `DEAD_RECKONING` になる（xを観測できないことを正しく報告する）。
3. 前方の壁ありで、後退で戻る往復をする: 往路・復路ともx誤差 < 5 mm。
4. 前方の壁を人が一時的に遮る: 棄却され、`DEAD_RECKONING` を経て復帰する。
5. 壁の手前に点の塊が混ざっても棄却し、推定が乱れない。
6. ODOMの世代が変わると `LOST` になり、`segment_id` が増え、自動では再初期化しない。
7. スキャン遅延50 ms・2 m/sで、遅延補償ありの横誤差が補償なしより小さい。
8. 静止していない、または壁を追跡していない状態の `set_origin` を拒否する。
9. 同じ入力列で2回実行すると、出力が完全に一致する（決定性）。

数値の閾値はすべて暫定。6 m直動の実測（ODOMスケール、壁のrms、LiDAR取付）で更新する。

## 14. 校正・計測が必要な値（未確認）

| 値 | 現状 | 取り方 |
|---|---|---|
| LiDAR取付 x, y | 未実測（yaw 0°だけユーザー確認済み） | 機体中心から実測し、旋回中の壁距離の変化で検証する |
| ODOM距離スケール | 設計値 | 6 m直動で印の間隔を実測する（`odom_leg_analysis.py`） |
| ODOM yaw誤差 | 未評価 | 回頭ピボット試験、または右壁に対する往復 |
| 壁の真直度・位置、前方の壁の平面性 | 未測量 | 巻尺で端点を2点以上測る。測量の不確かさを `measured` に記録する |
| スキャン遅延 | 未評価 | 停止から発進したときの壁距離の変化とODOMの時刻差 |

## 15. ROS 2ベースの制御へ移行する（2026-11-22ユーザー指定）

以降、mini PC側の制御はROS 2ベースで実装する。自己位置推定はその最初の部品とする。

**役割の境界（変えないもの）**
- 中央MCUが運転許可・電源許可・停止・freshness・再接続の判断を持つ（運転契約）。駆動ユニットの制御則もMCU側のまま。
- ROS 2が担うのは上位の部分: 操作入力、自動試験の手順、軌道・速度の計画、自己位置推定、記録、表示、シミュレーションとの接続。
- ROS 2のグラフが止まった・遅れた場合は、中央が入力の失効（`INPUT_LOST`）として止める。本体の非常停止はROSと関係なく働く。ROSの復旧や古い指令で再始動しない。

**構成の到達点**
- `swerve_central_bridge` ノードを作る。中央V2のUSBを専有する唯一のプロセスで、現行 `canable_rc.py` の役割を引き継ぐ。
  - 既存のC++ core（`central_firmware/src/control/` の `canable_rc_bridge`・`yaw_feedback` 等）をそのまま呼ぶ。ROS用に制御則を書き直さない。
  - ODOM（`/odom/wheel_state`）と駆動の状態を配信する。
  - 指令の購読では、stamp・sequence・セッションIDと経過時間を検査する。期限切れや古いセッションの指令は捨てて中立にする。
- USB送信の周期は、ROSのコールバック処理待ちに左右されない専用スレッドで保つ。購読した最新値だけを使い、キューに溜めない。
- DualSense入力・自動試験の手順・原点復帰は、それぞれノードにする。Optionsで励磁を始める、○で止める、といった操作の意味は変えない。
- Isaac Simでは `swerve_central_bridge` だけをシミュレーション用のブリッジに差し替え、他のノードは同じものを使う。

**移行の進め方**
- 既存の `canable_rc.py` は、置き換えるモードの検証が終わるまで残す（試験中の手順を壊さない）。
- 推定はM4まで、ランナーとのUDP経路で動かす。`swerve_central_bridge` ができたら `/localization/*` を直接購読し、UDPは廃止する。
- モードは1つずつ移す。それぞれ無励磁の確認、低速の接地試験、現地監視を経てから切り替える。
- ブリッジの詳細設計（トピック・周期・遅延の予算）は別の文書にする。

## 16. 未決事項（ユーザー判断）

- 前方約6 mにある物が前方の壁の条件（§7）を満たすか、現地での確認。満たさない場合に板を置くか。
- M5で原点復帰・横補償を新しい推定へ切り替える時期。
- Isaac Simを動かすPCとネットワーク構成。

## 17. 初版の実装と比較方針

2026-11-22にCodex、Claude Code、Astra 6でレビューした。測量した線分の距離と法線を
直接観測する2D EKFを、直動試験の第一候補とする。並行壁は沿壁方向の制約を増やさず、
斜め壁1枚もXYを独立には拘束しない。初版は対応した壁法線のランクから観測軸を求め、
前後位置が拘束されなければ `DEAD_RECKONING` を返す。

- [robot_localization](https://github.com/cra-ros-pkg/robot_localization/blob/rolling-devel/doc/configuring_robot_localization.rst) は標準ROS姿勢・速度・IMUの融合に使う候補。LaserScanと壁の対応付けは別に必要。F405がすでに融合した情報を別センサーとして重ねると、確信度を過大評価する。
- [Nav2 Jazzy AMCL](https://docs.nav2.org/jazzy/configuration_and_development/configuration_guide/others/configuring_amcl/) は占有地図がある環境での比較候補。広い環境での再初期化も含め、同じセンサー入力と独立の真値で比較する。比較指標は方向別RMSE・p95、欠測時の誤った正常判定率、復帰時間、推定遅延。現mini PCのJazzy環境にはAMCLとrobot_localizationは未導入。
- ROSの入力と出力を固定し、推定器を交換できる構成にした。上下流のTFの所有者を共有する場合は片方の配信を無効化し、比較用の別ドメインで評価する。

### 実装済みの入口

```bash
.local/ros2/run colcon --log-base .local/ros2/course/log build \
  --base-paths ros2/src --build-base .local/ros2/course/build \
  --install-base .local/ros2/course/install

ROS_DOMAIN_ID=79 .local/ros2/run bash -c '
  source .local/ros2/course/install/local_setup.bash
  python ros2/src/swerve_localization/test/ros_smoke.py --metadata
'
```

`course_shadow.launch.py` は `course_file` と `laser_extrinsics:=[x_m,y_m,yaw_rad]` を受け取る。
`laser_extrinsics_from_tf:=true` を選ぶ場合は、最初の有効なスキャン時刻で取得した
`base_link → laser` の固定TFから平面のx、y、yawを使う。TFが届くまでは
`UNINIT` を配信する。取付設定を変更したときはノードを再起動する。

初期化では静止と直近3スキャンを確認する。機体中心の初期姿勢が既知なら
`~/set_origin` を、地図上のLiDAR姿勢が既知なら `~/set_laser_origin` を使う。
後者は取付TFの逆変換で機体中心の初期姿勢を求め、同じ初期化検査を行う。
両サービスの引数 `x,y,yaw` はコース座標でm・rad。合成試験用の定義は
`ros2/src/swerve_localization/config/course.example.json` にある。

初版は `CourseFilter` の予測・観測・状態を分けたAPIを使う。ROSノード側で
120 msの並べ替え待ちを置き、ODOMをスキャン時刻まで補間してから更新する。
スキャン内の動きが15 mmまたは0.8°を超える場合は、その観測を棄却する。
測距時刻の校正とビーム単位の歪み補正は高速試験の前に必要。
設定例は測量値の代用にせず、外部の実測基準と照合して共分散を校正する。

### Nav2 AMCLの比較起動

既存のPGM/YAML地図に対する点群照合候補として、Nav2のMap ServerとAMCLを
`amcl_shadow.launch.py` で起動できる。全方向移動モデルを選び、地図フレームを
`course` に合わせる。出力は `/localization/amcl_pose`。 `course → odom` の配信は
無効にしている。[Nav2 AMCLの仕様](https://docs.nav2.org/jazzy/configuration_and_development/configuration_guide/others/configuring_amcl/)

実機用ROS環境から独立したJazzy環境に `nav2_amcl`、`nav2_map_server`、
`nav2_lifecycle_manager` を入れ、比較用DDSドメインで実行する。起動時は
`map_file:=<地図YAMLのパス>` を指定する。同じドメインで `/scan`、
`odom → base_link`、`base_link → laser` を供給し、`/initialpose` へ
`course` 上の機体中心姿勢と初期共分散を送る。F405の世代が変わったら、
新しいODOMと整合する初期姿勢で比較をやり直す。

ライブ比較では `canable_rc.py --central-v2 --odom-monitor-udp 47812` で
F405のposeをループバックへ複製し、`swerve_odom_bridge` から比較用ROSドメインへ
渡せる。UDPは非ブロッキング。AMCLの移動時の更新頻度は
`update_min_d` と `update_min_a` で調整する。診断の受信時刻を使った遅れと、
センサーの物理取得時刻を校正した遅れは区別する。

2026-11-23は、1視点から作った既存地図と別の静止スキャンを使用。
CAD取付候補による保存始点に対し、初期値を位置約144 mm・yaw 3°ずらして
静止再生した。20 pose更新を受け取り、最後の姿勢と保存始点との差は
約37 mm・0.57°。既知の単一始点での受入確認で、実走行時の精度と
広域再局在は未検証。

#### 2026-11-24 静止再生での初期ずれと地図解像度

地図生成とは別に床マークで保存した静止スキャン32枚を、25 mm・10 mmの
F405登録地図（同じ領域、同じ入力スキャンから生成）へ再生した。試行ごとに
JazzyのNav2 AMCL 1.3.14を独立したループバックDDSドメインで起動し、
固定ODOMと暫定LiDAR取付TFを与えた。初期分布の標準偏差はx・y各120 mm、
yaw 6°。10 Hzでスキャンを順に繰り返し、毎回 `request_nomotion_update` を
呼んだ。各試行は約10秒、受信した姿勢は99〜100件。実機への接続は行っていない。

収束は、保存した暫定始点に対して平面距離25 mm以下かつ方位差0.5°以下に入り、
再生終了まで最大10秒の観測内で1秒以上その範囲に留まった時点とした。
時間の起点は初期姿勢の送信。括弧内は、地図ごとに初期ずれゼロの3試行の
後半5秒を束ねた中央値を基準にした場合。

| 初期ずれ（コース座標） | 10 mmの収束回数・時間 | 25 mmの収束回数・時間 |
|---|---|---|
| 0（各3試行） | 2/3、両方6.1秒（3/3、1.2〜6.7秒） | 0/3（3/3、1.8秒） |
| x ±0.30 m（各符号1試行） | 0/2（0/2） | 0/2（0/2） |
| y ±0.30 m（各符号1試行） | 0/2（0/2） | 0/2（0/2） |
| yaw ±10°（各符号1試行） | 1/2、−10°で4.1秒（同試行2.6秒） | 0/2（0/2） |
| x・y ±0.30 mかつyaw ±10°（8通り） | 0/8（0/8） | 0/8（0/8） |

静止中のばらつきは、試行ごとに後半5秒の中央値からの平面距離と方位差の
絶対値を求めたp95。表に各条件内の最小〜最大を示す。始点との差は、
同じ後半5秒の中央値と暫定始点の平面距離。

| 初期ずれ | 10 mm 平面p95／方位p95 | 25 mm 平面p95／方位p95 | 始点との差（10 mm／25 mm） |
|---|---|---|---|
| 0 | 4.7〜15.9 mm／0.10〜0.17° | 7.9 mm／0.15° | 21〜22 mm／60 mm |
| 1軸のみ | 3.5〜15.3 mm／0.05〜0.15° | 0〜30.5 mm／0〜0.32° | 13〜81 mm／28〜98 mm |
| 3軸同時 | 0〜29.7 mm／0〜1.16° | 0〜16.9 mm／0〜0.78° | 83〜190 mm／83〜245 mm |

10 mmでは初期ずれゼロで暫定始点に近い姿勢が得られたが、静止中のばらつきには
両地図で重なりがある。3軸同時では、ばらつきがゼロでも始点から大きく離れたまま
同じ姿勢を出力した試行があった。この結果は単一地点、32枚のスキャンの繰返し、
静止強制更新での観測。停止時の絶対精度の判定には、複数の停止位置で独立の真値と
比較する必要がある。姿勢ログと集計はローカルの
`output/localization/2026-11-24_amcl-static-offset/` に保存した。

`tools/linux/course_rosbag.py` は既存ログを世代付きODOMのMCAPへ変換する。
LiDAR生スキャンを併合する場合は、両ログの時計を照合した結果を
`--odom-host-offset-s` として明示する。新ログはF405の取得時刻、中央側の時刻、
mini PCのODOM受信時刻を区別し、LiDARビューアも同じホスト単調時計の受信時刻を出す。
この場合は `--odom-host-offset-s 0` を指定できる。受信時刻が揃っても、スキャンと
ODOMの物理的な取得遅延は別途評価する。2026-11-22の原点復帰ログ7,013件のODOM変換を確認した。
当該試験の壁距離・法線ログには生スキャンが含まれないため、新推定器での実走比較は別に記録する。

合成では側壁のみで6 m往路の前後誤差が残ること、前壁を加えると往復の誤差が5 mm未満になること、
異物と遠方の別線分を棄却すること、ROS上でODOM世代変更後に `LOST` を保持して
姿勢の配信を止めることを確認した。実機側の推定利用、RVizマーカー、Isaac接続は未実施。

## 18. 今後の進め方と精度目標（2026-11-22指針）

### 精度目標（暫定、ユーザー提示 ±25 mm）
- 対象は、`set_origin` 後の6 mコース内における course frame の base_link 位置。
- 評価は停止時に行う。評価点ごとに、推定値と独立の真値（§18.3）との差をとる。
  - |Δx|・|Δy| ≤ 25 mm を、全評価点の95%以上で満たすこと。最大でも40 mm。
  - |Δyaw| ≤ 0.5°（目安）。この誤差のまま1 m走ると、横に約9 mmずれる。
- 状態が `OK` の評価点で目標を外したもの（**誤ったOK**）は、別に数える。0件を条件にする。`DEAD_RECKONING` の評価点は精度の対象から外し、件数だけ記録する。
- 速度は段階的に上げる。0.3 m/s以下 → 1 m/s → 2 m/s。各段で同じ評価を行う。
- 走行中は真値が無い。走行中の評価は、innovationの統計（NIS）で推定の自己整合を確かめることに限る。

### 18.1 誤差予算（目標の半分程度に収める）

| 要因 | x（前後） | y（横） | 対策 |
|---|---|---|---|
| LiDARの距離の偏り | 公称仕様で±30 mm（0.1〜10 m、要データシート確認）。これだけで目標を超える | 側壁はほぼ一定距離で測るので、偏りはほぼ一定 | xは距離ごとの偏りの表で補正し、残差を8 mm以下にする。yは始点に置いた状態でLiDARから壁位置を決め（LiDAR基準の測量）、偏りを打ち消す |
| 時刻差（スキャンとODOM） | 1 m/sで10 msずれると10 mm。現状の推定は−30〜−95 msで定まっていない | 直進中は小さい | 校正の不確かさを5 ms以下にする。それまでは0.3 m/s以下でだけ評価する |
| 壁の測量・真直度 | 前方の壁: 3 mm | 6 mの右壁のたわみは未測量。10 mmを超えうる | 糸を張るか巻尺で、複数点を測る。必要なら壁を複数の線分で定義する |
| LiDARの取付 | x: 3 mm | y・yaw: 2 mm | 実測したうえで、旋回中の壁距離の変化で確かめる |
| ODOMだけで進む区間 | 距離スケールを0.2%に校正すれば、その区間1 mあたり2 mm | — | ファーム管理§8.3の流れで校正する |
| 真値の読取り | 2 mm | 2 mm | §18.3 |

全部を二乗和で合わせると、xは約11 mm、yは約6 mmになる見込み。**目標の±25 mmを左右するのは、xの距離の偏りと時刻差の2つ。**

### 18.2 段階（各段の出口を満たしてから次へ）

| 段 | 内容 | 出口 |
|---|---|---|
| P0 基盤の修正 | レビュー指摘への対応。(1) テストと再生は別の `ROS_DOMAIN_ID` を強制し、監視側は `/scan` の配信元を確かめる。(2) 同じ世代なら短い欠けを許容する。(3) 動きが速くて使わなかったスキャンは別に数える。(4) 壁ごとにビームの測定時刻を使う。対応付けの処理はcoreへ移し、雑音・混入物・`set_origin` の拒否を単体テストにする | `check.sh` が全PASS。合成テストに雑音を入れても目標の半分以内 |
| P1 静止しての校正 | 駆動は不要で、試験の合間に行える。LiDAR取付の実測。0.5〜6 mの各印で前方の壁の距離と巻尺の値を比べ、距離の偏りの表を作る。右壁の真直度を測る。測量結果は `.local/courses/` に置く | 偏りの補正後の残差が0.5〜6 mのすべてで8 mm以下 |
| P2 時刻の校正 | 前方の壁が遮られない状態で、発進・停止を含む往復を速度を変えて行い、スキャンとODOMの時刻差を推定する | 3回の再現で、時刻差のばらつきが5 ms以下 |
| P3 シャドーでの停止点評価 | 既存の試験中に推定器をシャドーで動かす（駆動には関与しない）。0.3 m/s以下で、1 mごとの印で止まって真値と比べる | 目標を満たし、誤ったOKが0件 |
| P4 速度の拡大 | 1 m/s、2 m/sで同じ評価を行う。必要ならビーム単位の歪み補正を入れる | 各速度で目標を満たし、NISが整合している |
| P5 利用 | 原点復帰、始点への自動の位置合わせ、指定した位置での停止に使う。試験の段取りを短くするという本来の目的 | 原点復帰が真値で25 mm以内（ユーザー立会い） |
| P6 拡張 | Isaac Simとの接続、AMCLとの比較（§17の指標）、一般の環境 | — |

### 18.3 真値の取り方
- 床の進路に沿って巻尺を固定し、0〜6 mに1 mごとの印を付ける。機体には、機体中心からの距離が分かっている指示針を2本付ける。前後2点の読みからx・y・yawが求まる。
- 停止したら、印と針の差を定規で読む（約1〜2 mm）。読んだ値は `~/mark` に `dx`・`dy` を付けて記録する（`Mark.srv` を拡張する）。推定値との差は、表で自動的に出す。
- 6 m直動治具を使える場合は、治具の印をxの真値に使う。
- 評価用のデータは、**校正に使うものと検証に使うものを分ける**。推定のパラメータ（雑音、ゲート、偏りの表）を変えたら、同じ検証データで評価し直す（ファーム管理§8の判定と同じ考え方）。

### 18.4 方式についての判断
- 試験コースでは、現行の自前のEKF（測量した線分の観測）を使い続ける。
- robot_localizationとAMCLは、P6で同じ入力・同じ真値を使って比べる候補にとどめる（§17）。
- 目標の±25 mmは、P3の結果が出た時点で見直す。

### 18.5 床線と床印を記録した過去走行の再生

2026-11-23の4走行を、試験計画・走行イベント・現地報告と照合した。
3 mは床線の始点を採寸してから行った再試行、1 mは低速採寸に続く床印照合の往復を使用した。
2 mは地図作成から外した1往復と、続く別走行の2往復を使用した。
4走行とも励磁前から最終の静止位置までを比較する。

床線の167 mmは車体中央と右側の床線の概測差（425→258 mm）。
2 m×1往復の約45 mmは床印の目視で、帰着時に機体の向きも変わった。
2 m×2往復の約20 mmは同じ印に対する累積の概測差（約65−45 mm）で、二つの帰着位置が
印の同じ側にあるとした値。1 mの帰着も床印の目視。こうした床上の観測からは
前後変位やyawを求められず、床印と機体中心が離れている場合は回頭による差も含む。
床線、機体の初期進行軸、右壁の間の角度差は、この記録だけでは分離できない。
[1 m・3 mの試験記録](../../PROGRESS.md#2026-11-23-codex-右壁距離プロファイルでの自走横補正) ·
[2 mの試験記録](../../PROGRESS.md#2026-11-23-codex-実走ログでのamclとf405比較)

[軌跡評価CLI](../../tools/linux/trajectory_evaluate.py)の `stationary_displacement` を比較した。
各系列の励磁要求直前のサンプルを始点とし、F405とLiDARの終点は最終停止区間の末尾0.5秒の中央値、
AMCLの終点は同区間の最後の更新。AMCLには当日の2視点地図による再生姿勢を使った。
LiDAR横変位は、暫定取付XY（−0.000080 m、−0.267845 m）で補正した右壁距離と初期壁法線を
使い、壁の傾きによって前後移動が壁距離に寄与する分をF405の前後変位で差し引いた値。
F405とAMCLの各横軸はそれぞれの初期yawに基づく。表の数値は左が正、右が負で、単位はmm。

| 走行と比較点 | 床線・床印 | F405 | 右壁LiDAR（投影） | AMCL（2視点地図） |
|---|---:|---:|---:|---:|
| 10 rpm・3 mの再試行、往路終点 | −167 | −6.2 | −153.0 | — |
| 10 rpm・片道1 m×1往復、帰着 | 約+10〜+15 | +10.2 | +11.9 | — |
| 20 rpm・片道2 m×1往復、帰着 | 約+45 | −13.2 | +33.0 | +35.9 |
| 20 rpm・片道2 m×2往復、最終帰着 | 約+20 | −9.6 | +22.7 | +28.8 |

3 mの当日記録では、補正前の右壁距離が174.5 mm縮まり、床線での概測との差は7.5 mmだった。
評価CLIの投影値と床線との差は約14 mm。この差には右壁と床線の向き・形状の差や、前後変位・取付の
誤差が含まれうる。2 m×1往復の当日AMCLは左45.1 mmで、励磁要求と終了イベントに最も近い両サンプル
（各イベントの0.30秒後、0.23秒後）の地図Y差を使った。表では励磁前と終了前のサンプルを選び、
初期yawに合わせた横方向へ投影した。

4走行では、右壁LiDARの横変位の符号が床の概測と一致した。F405とAMCLは初期姿勢の取り方の影響を受け、
右壁LiDARは前後変位の投影にF405も使う。この比較は停止時の横方向に限り、走行中の軌跡と
§18の位置・方位の精度目標は未判定。再生結果は
`output/localization/2026-11-24_historical-trajectory-evaluation/` に保存した。
