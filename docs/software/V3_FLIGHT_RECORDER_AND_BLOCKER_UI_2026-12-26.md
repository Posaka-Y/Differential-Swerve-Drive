# V3 フライトレコーダーと「なぜ動かないか」の表示

2026-12-26。比較元 `c6c686e4`。対象は [Robot Health Monitor](../../tools/health_monitor/README.md) と既存の走行記録。実機の運転許可、停止判定、押下の受理、ログ収録プロファイルは変更していない。モニターから再始動・異常解除・再送はできない。判定の扱いは[試験方針](../testing/TEST_POLICY.md)に従う。

## 現場での使い方

リポジトリのルートで次のうち一つを実行し、ブラウザーで `http://127.0.0.1:8766/` を開く。機体 LAN から見るときは従来通り `--host` に mini PC の LAN アドレスを指定する。同一サーバーを見る全端末が監視元と再生位置を共有するため、信頼できる LAN で使用する。

```sh
python3 tools/health_monitor/app.py --headless --demo
python3 tools/health_monitor/app.py --headless --v3-api
python3 tools/health_monitor/app.py --headless --log "$BAG" --replay
python3 tools/health_monitor/app.py --headless --log "$TRIAL/samples.jsonl" --replay
```

- 上端の「要求 ｜ いまの段階 ｜ 進めない理由 ｜ 再開の条件」に優先度の高い一件が出る。右の一覧で各局・他系統・保持状態と証拠を読む。たとえば「回収 ｜ 走行 / RUN_ROUTE ｜ カメラの色が未受信 ｜ カメラノード起動と自色設定を確認」。表示が空でも運転許可や物理静止の証明にはならない。
- 「ログを選択」には `.local/` 内の最近の MCAP と JSONL を表示する。「再生」で索引作成後に先頭から進む。JSONL の「追従」は更新中のファイル用。CLI の `$BAG` は単一の MCAP ファイルを指す。過去ログの再生中は現在のロボットの状態を表示しない。
- スライダーを動かすとその時刻で停止する。青は状態遷移、赤は異常の出現。「前の異常」「次の異常」「次の遷移」または一覧から選び、「異常で停止」を選ぶと次の異常で自動停止する。再生速度は画面で 0.25〜4 倍。終端で停止し、再生ボタンで先頭に戻る。ライブ中の一時停止は画面だけを止める。
- 3D 画面ではドラッグまたは矢印キーで回転、ホイールまたは＋−で拡縮する。「機体追従」と「全景」を切り替え、「走査」「比較」で重ね描きを選ぶ。デモには合成した腕・走査点・測定輪比較があり、「異常テスト」で U2 の異常を確認できる。
- 標準の V3 API は USB を開かない。個別 USB 点検、既存の 2D Field Map、Pixel v1、HTTPS と HTTP の同時配信、電源・CAN・駆動・イベントの表示も従来通り利用できる。

### Options の調べ方

通常の HTTP v1 は物理ボタンや `/scan` を配信せず、標準 control bag にも物理キーの履歴はない。下記は **同じ機体の mini PC 上** で、Jazzy とワークスペースを読み込んで使う任意の観測オプション。監視元が V3 API の間だけ有効。ネットワーク越しの別のロボットや、開発 PC の別のパッドを重ねないこと。

```sh
python3 tools/health_monitor/app.py --headless --v3-api --observe-ros --observe-pad --input-profile multi
```

- `--observe-ros` は既存の ROS_DOMAIN_ID でセンサー用 QoS の購読を追加する。入力標本、ARM 等のモード要求、極性 SET/ACK、試験・競技状態、カメラ検出、測定輪、LiDAR を監視する。欠落し得る観測経路なので、ARM の送出と中央の STARTING は別に確認する。
- `--observe-pad` は python-evdev と既存の Sony DualSense 検出を使い、独立のイベントキューで押下・解放、スティック、R1、L1、○、その他のキーと十字キーを観測する。grab はしない。標本間で押して離した記録だけがある場合は「取りこぼし候補」。実際の操作側が取りこぼしたかは ARM・epoch と照合する。入力記録自体がなければ未観測と表示する。短押しがログに残らない場合は復元できない。
- `--input-profile multi` は起動直後から「自動往復・物理 R1 不要」と表示するヒント。手動は `manual`、既定は `auto`。操作モードの切替効果はない。試験の `scenario=multi` または `preset` があれば自動判別する。ROS の走行許可ビット R1 は自動生成され得る。物理 R1 とは別欄に表示する。
- 新規押下は接続後の中立・解放を観測してから数える。接続時から押下中、非中立、他ボタン併用、○優先、切断、連番の重複・逆行、手動 R1 再保持時の中立未確認を区別する。モニターは過去の押下を再生して機体に渡さない。オプションの依存がなければイベント欄に監視停止を記録する。

## 判定の根拠と制約

[検討4・C03/C04/C07/D8](v3-review-20261222/index.html#issues) に対する読み取り専用の実装。中央やホストで分岐理由が配信されない場合に、物理的な原因や解除成功を推定して確定しない。

| 観測 | 逆引きの基準 | 参照した実装 |
|---|---|---|
| 中央 | 非常停止、停止保持、Bus-Off、FAULT、時刻・設定・接続、停止要求、始動／停止期限、給電状態を区別。OFF に残る過去の切替理由は履歴に表示 | [OperationController](../../central_firmware/src/control/operation_controller.cpp)、[CentralRtCore](../../central_firmware/src/control/central_rt_core.cpp) |
| 駆動 | HELLO・版・boot・STATE 不一致、AMT と校正、給電後の両モーター応答、READY/RUNNING の V2_OUTPUT、軌道欠落・異常番号を局別に表示。番号 1 は始動時の動きと AMT の両候補。OFF 時に C620 応答を要求しない | [中央](../../firmware/canonical/central_v3_app.cpp)、[駆動](../../firmware/canonical/drive_v3_app.c)、[ビット](../../firmware/include/protocol/drive_v2.h) |
| F405 | 中央の WHEELS 期限は 30 ms 未満。診断の raw_age_ms は最新の**有効な組**からの経過で、CAN の無通信そのものは断定できない。ホスト受信後の age_ms を 30 ms 判定に使わない。VALID・BIAS_OK・有限性・推定器 fatal を別々に見る | [照合](../../firmware/canonical/central_v3_service.cpp)、[測位](../../firmware/canonical/odom_v3_app.c)、[融合](../../central_firmware/src/control/central_fusion.cpp) |
| 異常履歴 | 初回 ODOM_FAULT や起動累計は履歴。同一測位 boot の破棄増加を観測した時点から 1 秒、診断失効、65535 飽和を別表示。中央内部の検出時刻とは差がある | [OdomDropWindow](../../firmware/canonical/central_v3_app.h)、[共通診断](../../tools/dsd/telemetry.py) |
| 入力・ホスト | 150 ms で失効。極性試験の進行、SET と同じ boot・epoch・mask の ACK 待ち、400 ms 超未観測、ホスト中止と first_stop を保持。ホストの理由には[既存コード](../../tools/trial_diagnostics/codes.py)を併記 | [Teleop](../../ros2_ws/src/dsd_ros2/dsd_ros2/teleop_node.py)、[Bridge](../../ros2_ws/src/dsd_ros2/dsd_ros2/bridge_policy.py)、[Session](../../ros2_ws/src/dsd_ros2/dsd_ros2/session_node.py)、[極性](../../ros2_ws/src/dsd_ros2/dsd_ros2/polarity_probe.py) |
| 地図・回収 | FULL の表示期限 350 ms と、地図出発時の全方向拘束・pose と status の 150 ms 未満を区別。明示した requires_full または map 目標にだけ阻害理由を出す。他は参考情報。走行時の瞬断を一律に停止扱いしない。回収では自色球の未選択とカメラ検出の色未取得を区別 | [Planner](../../ros2_ws/src/dsd_ros2/dsd_ros2/planner_node.py)、[Mission](../../ros2_ws/src/dsd_ros2/dsd_ros2/mission_node.py)、[Localizer](../../tools/localization/core.py) |
| 上半身 | DM の drive_ok と保持、原点、Z-R 干渉、Z上限・R収納・Z下限・R伸展を区別。接点は該当方向の情報。原点出し中の正常な接触も含む | [DM](../../ros2_ws/src/dsd_ros2/dsd_ros2/upper_dm_node.py)、[limit_flags](../../tools/upper_dm/client.py) |

一覧は優先度の昇順で、同順位は規則と局の順。現在の非常停止・通信異常を優先する。中央の配信上の理由だけから、STOP 要求が ○、チャンク枯渇、他の停止のどれに由来するかは特定できない。READY 直後の V2_OUTPUT とモーター応答待ちは表示を続け、STARTING からの遷移後 30 ms 未満は配信時差を考慮して自動停止マーカーの対象から外す。これは記録閲覧だけの処理。

## データと 3D 座標

- [records.py](../../tools/health_monitor/records.py) が ROS 2 CDR1、String JSON、`{t_ns, topic, data}`、`dsd_ros2` v1、旧試験の `state/input/raw_pad/drive/odometry/imu_odom` 配列を統一する。[telemetry.py](../../tools/health_monitor/telemetry.py) が新鮮さと状態、[blocker_diagnosis.py](../../tools/health_monitor/blocker_diagnosis.py) が理由と入力履歴を管理する。単独トピックの着信で他の系統の時刻は更新しない。
- [replay.py](../../tools/health_monitor/replay.py) は既存の [bagpack 読取器](../../tools/bagpack/mcap_reader.py) を使い、対象外の画像・USBトレース等を除く。非圧縮 MCAP と JSONL は Python 標準ライブラリで動く。Zstd または LZ4 圧縮済みの MCAP にはそれぞれ `zstandard` または `lz4` を事前に用意する。実行中に外部配信元へアクセスしない。
- MCAP の log_time または JSONL の記録時刻を先頭からの秒に変換し、2 秒間隔の状態保存と二分探索で巻き戻す。時刻のない行は 20 ms 刻みの参考値とし、画面に補完ありと表示する。停止中は age・入力履歴・回転角も止まる。対象データと索引はメモリーに保持するため長時間記録はファイル単位で開く。走査は表示時に展開する。
- [flight.py](../../tools/health_monitor/flight.py) と [flight.js](../../tools/health_monitor/flight.js) は Canvas の透視投影でリンクを簡略描画する。機構の基準点は [URDF](../../exports/urdf/URDF_description/urdf/URDF.urdf) の固定変換・回転軸・直動軸を合成し、CAD の −Y 前方を走行系 +X に変換。外装メッシュ、板厚、カップ形状等は模式図。接地中心高 33.8 mm は[設計参照値](../control/ROBOT_TRANSFORMS.md)。**サスペンションの上下動は未計測**。
- [機体定数](../../config/robot_constants.json)の車輪半径 32.5 mm、モジュール半径 250 mm を使う。実装上の局配置は [取付設定](../../config/drive_installation.json) から生成した CAN ID 順 +60°、−60°、180°。中央の [to_body](../../central_firmware/include/control/drive_installation.h) と同じくローカル舵角に方位を足す。回転は wheel_link の記録または輪速積分を用い、判明した mask の符号を反映。電流は原則 M1/M2 指令の絶対値和。返信実測やローター角を意味しない。
- 上半身は [現行 V3 の SI 変換](../../ros2_ws/src/dsd_ros2/dsd_ros2/frames.py) に合わせて qZ = z_m、qR = sum(r_limits) − r_m、qθ = theta_rad。開は −60 mm、閉は 0 mm。DM の θ = 0 はノードの代用値で実測とは限らない。状態が欠測・失効した腕は非表示。
- 水色は中央融合 `/odom`、黄は `/sysid/telemetry` の J4/J5/J6 速度だけを積分した比較。ω = (J5−J6)/(y6−y5)、vy = J4−x4ω。初回と 50 ms 超の欠測後は有効な中央姿勢を初期値にする。紫は同じ odom 座標の独立した F405 生姿勢があるときだけ描く。追加記録として `/odom/wheel_only` と `/odom/f405_raw` または JSONL の `wheel_pose` と `raw_pose`（x_m, y_m, yaw_rad）を読める。標準の V3 raw は独立した pose を含まない。`/localization/shadow_pose` は地図推定の別配信なので測定輪扱いしない。
- FULL かつ地図姿勢があれば木枠上に配置し、比較姿勢は中央との相対変換で地図に重ねる。欠測時は仮原点と明記する。[既存地図](../../ros2_ws/src/dsd_ros2/dsd_ros2/monitor_api_node.py)と同じ 7.000 × 6.924 m、木枠 16 本。走査点は反転取付行列と前方 275 mm のオフセットを適用し最大 360 ビームに間引く。表示時の姿勢による概略の重畳で、走査中の運動は補償しない。

## HTTP と回帰試験

| 操作 | 内容 |
|---|---|
| GET /api/state | 既存情報に diagnosis（banner、blockers、notes、input）、flight（poses、arm、scan、spin 等）、replay を追加 |
| GET /api/model | 取付角・寸法・地図・URDF の有無 |
| POST /api/source | `{"mode":"log","path":"…","replay":true}`。HTTP からの選択は解決後のパスがリポジトリの .local 配下にある通常ファイルに限る |
| GET /api/replay | 再生中は時刻・長さ・速度・markers、索引未作成時や他の入力元では null |
| POST /api/replay | `{"action":"seek","time_s":3.25}`、`{"action":"jump","kind":"anomaly","previous":true}`、kind は state も可。play、pause、speed（speed 0.1〜8）、pause_on_anomaly（enabled 真偽値）。不正値は 400、対象なしは 409 |

```sh
python3 -m unittest discover -s tools/health_monitor
python3 -m unittest discover -s tools/trial_diagnostics
# mcap モジュールと既存の DEV9 記録 3 走がある場合
DSD_DIAGNOSTIC_LOGS=.local/firmware/tests python3 -m unittest discover -s tools/trial_diagnostics
node --check tools/health_monitor/flight.js
```

2026-12-26 の開発 PC で、模擬 CDR・JSONL、12/20 の試験形式、12/21 の R13 MCAP（自動極性確認とフィールド）を読み取り専用で照合。ブラウザーは Chromium の 1260 px と 390 px でデモ・異常・シークを確認。既存の任意統合テストは、`b297bcf2` 以降の復号器が DEV9 の非ゼロ起動累計で終了 1 を返すため、各記録の先頭・末尾の同一累計と終了 1、復号エラー 0、3 局の連続性、従来の診断結果を個別に検証する。復号器の合否は変えていない。mini PC 配備、実機の給電・操作、ROS 2 購読と evdev の実機結合は未実施。
