# SWERVE TRACE — V3 の走行再生と停止理由の確認

2026-12-26。比較元 `c6c686e4`。対象は [Robot Health Monitor](../../tools/health_monitor/README.md) と既存の走行記録。実機の運転許可、停止判定、押下の受理、ログ収録プロファイルは変更していない。モニターから再始動・異常解除・再送はできない。判定の扱いは[試験方針](../testing/TEST_POLICY.md)に従う。

## 現場での使い方

リポジトリのルートで次のうち一つを実行し、ブラウザーで `http://127.0.0.1:8766/` を開く。機体 LAN から見るときは従来通り `--host` に mini PC の LAN アドレスを指定する。同一サーバーを見る全端末が監視元と再生位置を共有するため、信頼できる LAN で使用する。

```sh
python3 tools/health_monitor/app.py --headless --demo
python3 tools/health_monitor/app.py --headless --v3-api
python3 tools/health_monitor/app.py --headless --log "$BAG" --replay
python3 tools/health_monitor/app.py --headless --log "$TRIAL/samples.jsonl" --replay
```

- 上端の運転状態を押すと「計測」「診断」「入力」が開く。「診断」で要求・現在・停止理由・再開条件と各局の根拠を、「入力」で Options の観測履歴を読む。ライブ時、待機中、異常時は優先度の高い理由と再開条件を上端にも表示する。阻害理由が出ていなくても運転許可や物理静止を意味しない。
- 上部のフォルダーを開き、試験名・日付・ID で `.local/` 内の MCAP と JSONL を検索する。新しい順に最大 100 件。「先頭から再生」で索引を作成して再生する。「追従」は更新中の JSONL 用。過去のリプレイと現在の観測を混同しないよう、右上に監視元を表示する。
- 3D 画面ではドラッグまたは矢印キーで回転し、ホイール・ピンチ・＋−で拡縮する。「機体追従」「俯瞰」「全景」を選ぶ。地図を押すと全景になり、小窓には地図と同じ向きで3輪の舵角が出る。小窓の矢印は機体正面、白線は転がり方向の軸で、正転と逆転は輪速の符号で読む。舵角が失効した局は「?」。小窓を押すと機体追従に戻る。「表示」に視点のリセット、CAD／簡易、LiDAR、軌跡、比較、上半身の参考姿勢がある。U1〜U3 のボタンは CAD 上で各局の位置と電流指令を示す。もう一度押すと解除する。
- 「CAD」と「簡易」は同じ記録時刻を使う。WebGL 2 が使えない端末、GLB の読込失敗、描画コンテキストの消失時は簡易表示に戻る。CAD の読込中も再生と診断を使える。
- 波形を押すかドラッグするとその時刻で止まる。再生の隣のボタンか、波形上の左右キーで 100 ms ずつ前後に移動する。波形上端の短い縦線は状態遷移、赤いひし形は異常の出現。旗の「遷移・異常」を開く。「前の異常」「次の異常」「次の遷移」または一覧から選ぶ。マーカーが重なる場合は一覧で各時刻に移動できる。「異常で停止」を選ぶと次の異常で自動停止する。再生は 0.1〜8 倍。終端で停止し、再生ボタンで先頭に戻る。
- 「表示」→「接続設定」に V3 API・USB・USB解放・デモを集約した。ライブ中の一時停止は画面だけを止める。電源・CAN・駆動・イベント・従来の 2D Field Map は下にスクロールして確認する。標準の V3 API は USB を開かない。デモでは合成した腕・走査点・測定輪の比較と異常テストを確認できる。
- ローカルと VPN の 2 アドレスだけに同一の画面を出すには、上のコマンドに `--host 127.0.0.1 --also-host "$VPN_IPV4" --port 8776` を付ける。追加アドレスは主アドレスと同じプロトコルで、既存の HTTPS 併用オプション `--http-port` とは排他。アクセス可能な全端末でログ選択と再生位置を共有する。

### 共有再生での波形

- [描画](../../tools/health_monitor/traces.js)は、表の「舵角」「輪速」「電流指令」と連動する。3局の縦軸は同じ範囲。波形は記録全体、丸印と表は現在の時刻の標本を使う。カーソルを合わせると、その時刻以前の直近の代表値を表示する。未観測や失効を 0 として描かない。
- [記録の索引作成](../../tools/health_monitor/replay.py)時に最短 20 ms の区間ごとに末尾の状態を残す。1ファイルあたり最大 8,192 点。概観用の間引きなので区間内の極値を保証しない。シーク、状態遷移・異常の判定、姿勢計算には従来の記録を使う。
- 共有版の時計はファイル先頭を 0 秒とする。走行区間だけを切り出した単体の配布用 HTML と時刻の原点が異なる。再生の一時停止・シーク・速度・異常停止設定は各端末で共有。波形の項目、視点、表示レイヤーは各端末で独立している。単体 HTML は本サーバーの操作権を持たない。

### CAD の更新

通常の起動に Node.js、npm、外部 CDN は不要。[GLB](../../tools/health_monitor/static/robot.glb) と [Three.js・Meshopt デコーダー](../../tools/health_monitor/static/three-loader.min.mjs) を同梱している。[ライセンス](../../tools/health_monitor/static/LICENSES.txt)。モデルを差し替える場合だけ、Git LFS の車体メッシュ、Node.js、npm、uv を開発 PC に用意し、次を実行してサーバーを再起動する。

```sh
(cd tools/health_monitor/model_build && npm ci --ignore-scripts && npm run build)
python3 -m unittest discover -s tools/health_monitor
```

[変換スクリプト](../../tools/health_monitor/model_build/build_model.py) は [URDF](../../exports/urdf/URDF_description/urdf/URDF.urdf) の visual が参照する Fusion DAE 29 個だけを読む。リンクの階層、原点、軸、visual の姿勢と色を保ち、材質ごとに面を削減する。陰影の焼き込みは同じ剛体の内側に限る。表示用の形状は衝突判定・クリアランス計測には使わない。変換元 447,506,713 バイト、5,847,568 三角形から、2,944,252 バイト、描画時 262,628 三角形にした。開発 PC の HTTP gzip 転送で GLB 本体は 1,848,904 バイト。端末ごとの速度は転送と描画の両方に依存する。

### Options の調べ方

通常の HTTP v1 は物理ボタンや `/scan` を配信せず、標準 control bag にも物理キーの履歴はない。下記は **同じ機体の mini PC 上** で、Jazzy とワークスペースを読み込んで使う任意の観測オプション。監視元が V3 API の間だけ有効。ネットワーク越しの別のロボットや、開発 PC の別のパッドを重ねないこと。

```sh
python3 tools/health_monitor/app.py --headless --v3-api --observe-ros --observe-pad --input-profile multi
```

- `--observe-ros` は既存の ROS_DOMAIN_ID でセンサー用 QoS の購読を追加する。入力標本、ARM 等のモード要求、極性 SET/ACK、試験・競技状態、カメラ検出、測定輪、LiDAR を監視する。欠落し得る観測経路なので、ARM の送出と中央の STARTING は別に確認する。
- `--observe-pad` は python-evdev と既存の Sony DualSense 検出を使い、独立のイベントキューで押下・解放、スティック、R1、L1、○、その他のキーと十字キーを観測する。grab はしない。標本間で押して離した記録だけがある場合は「取りこぼし候補」。実際の操作側が取りこぼしたかは ARM・epoch と照合する。入力記録自体がなければ未観測と表示する。短押しがログに残らない場合は復元できない。
- `--input-profile multi` は起動直後から「自動往復・物理 R1 不要」と表示するヒント。手動は `manual`、既定は `auto`。操作モードの切替効果はない。試験の `scenario=multi` または `preset` があれば自動判別する。ROS の走行許可ビット R1 は自動生成され得る。物理 R1 とは別欄に表示する。
- 新規押下は接続後の中立・解放を観測してから数える。接続時から押下中、非中立、他ボタン併用、○優先、切断、連番の重複・逆行、手動 R1 再保持時の中立未確認を区別する。モニターは過去の押下を再生して機体に渡さない。オプションの依存がなければイベント欄に監視停止を記録する。
- Linux の `active_keys()` は未読のキーイベントを消すことがある。観測側は先に最大 8 回、計 512 イベントまで読み、次にキーと軸を照合する。`SYN_DROPPED` をまたぐ押下と解放は組み合わせない。デバイス探索の一時的な失敗は再試行する。
- 物理入力の監視が切断または 150 ms 以上失効し、ROS の指令標本がある場合はそちらで判定する。物理 R1 は未観測に戻す。指令標本自体も失効すればその旨を表示する。READY で入力や許可 R1 が未観測なら始動可否を断定しない。不正な ROS 標本はトピックごとに警告し、後続の購読を続ける。ブラウザーとモニターの通信が切れた場合は直前の状態・理由・計測値を画面から外す。

## 判定の根拠と制約

[検討4・C03/C04/C07/D8](v3-review-20261222/index.html#issues) に対する読み取り専用の実装。中央やホストで分岐理由が配信されない場合に、物理的な原因や解除成功を推定して確定しない。

| 観測 | 逆引きの基準 | 参照した実装 |
|---|---|---|
| 中央 | 非常停止系統の表示は中央理由 6 または実接点の作動に限る。現行の理由 6 は USB fault_N や時計喪失も含む。CAN3 の Bus-Off・送信失敗、駆動指令の不成立、版不一致等は理由 7 の確認対象。中央 FAULT の既知の理由をホストの二次的な中止より優先する | [中央の入力](../../firmware/canonical/central_v3_main.cpp)、[中央アプリ](../../firmware/canonical/central_v3_app.cpp)、[OperationController](../../central_firmware/src/control/operation_controller.cpp) |
| 始動 | 同じ boot の OFF で epoch 増加を観測すると、始動要求受理済みの PREPARING を最大 4 秒表示する。3 局の READY 待ちで再押下は不要。OFF で報告される理由 8（前回の始動期限超過）と 9（前回の停止確認期限超過）は次の Options 待ちより上に出す | [OperationController](../../central_firmware/src/control/operation_controller.cpp)、[CentralRtCore](../../central_firmware/src/control/central_rt_core.cpp) |
| 電源 | 新鮮な電源標本の有効な正電圧の低い方で推定する。21.0 V 以下が 2 秒続くと BATTERY_CRITICAL、21.2 V でも保持し、21.3 V 以上で解除する。中央時計があればその時刻を使う。無効電圧だけの標本や boot 変更で推定をリセット。観測開始前の保持は復元できない。電圧欄の瞬時警告とは時間条件が異なる | [BatteryVoltageThreshold](../../central_firmware/include/monitor/battery_measurement.h)、[中央アプリ](../../firmware/canonical/central_v3_app.cpp) |
| 駆動状態 | HELLO・版・boot・STATE 不一致、AMT と校正、給電後の両モーター応答、READY/RUNNING の V2_OUTPUT を局別に照合。内部異常でも中央は V2_ESTOP を送る。OFF では V2_STOPPED（64）、軌道欠落（128）、駆動異常番号を前回の履歴に分ける。保持は新しい PREPARE 受理で消える。理由 6 以外の FAULT では 64 を中央の遮断に伴う停止保持として記載する | [中央](../../firmware/canonical/central_v3_app.cpp)、[駆動](../../firmware/canonical/drive_v3_app.c)、[ビット](../../firmware/include/protocol/drive_v2.h) |
| 駆動異常 | 1 は始動時の動きと AMT の両候補。2 は C620 応答期限切れ、温度 80 °C 以上、ローター絶対値 10000 rpm 以上。4 は絶対値で舵角偏差 120° 超、輪速指令 1406 rpm 超、ローター 10000 rpm 以上。異常番号だけではどの候補か特定できない | [C620 受信](../../firmware/canonical/drive_v3_main.c)、[駆動保護](../../firmware/canonical/drive_v3_app.c) |
| F405 | 中央の WHEELS 期限は 30 ms 未満。診断の raw_age_ms は最新の**有効な組**からの経過で、CAN の無通信そのものは断定できない。ホスト受信後の age_ms を 30 ms 判定に使わない。VALID・BIAS_OK・有限性・推定器 fatal を別々に見る | [照合](../../firmware/canonical/central_v3_service.cpp)、[測位](../../firmware/canonical/odom_v3_app.c)、[融合](../../central_firmware/src/control/central_fusion.cpp) |
| 異常履歴 | 初回 ODOM_FAULT や起動累計は履歴。破棄増加を同一測位 boot で観測してから 1 秒、65535 飽和、診断失効を区別する。共通診断は 1 秒で odom_link_age_ms を省く。同一中央 boot で一度その欄があり、現在も peer_mask の F405 ビットが立ち、欄だけが消えたときに失効とみなす | [OdomDropWindow](../../firmware/canonical/central_v3_app.h)、[共通診断](../../tools/dsd/telemetry.py) |
| 入力・ホスト | 150 ms で失効。極性試験の進行、SET と同じ boot・epoch・mask の ACK 待ち、400 ms 超未観測、ホスト中止と first_stop を保持。ホストの理由には[既存コード](../../tools/trial_diagnostics/codes.py)を併記 | [Teleop](../../ros2_ws/src/dsd_ros2/dsd_ros2/teleop_node.py)、[Bridge](../../ros2_ws/src/dsd_ros2/dsd_ros2/bridge_policy.py)、[Session](../../ros2_ws/src/dsd_ros2/dsd_ros2/session_node.py)、[極性](../../ros2_ws/src/dsd_ros2/dsd_ros2/polarity_probe.py) |
| 地図・回収 | FULL の表示期限 350 ms と、地図出発時の全方向拘束・pose と status の 150 ms 未満を区別。明示した requires_full または map 目標にだけ阻害理由を出す。他は参考情報。走行時の瞬断を一律に停止扱いしない。回収では自色球の未選択とカメラ検出の色未取得を区別 | [Planner](../../ros2_ws/src/dsd_ros2/dsd_ros2/planner_node.py)、[Mission](../../ros2_ws/src/dsd_ros2/dsd_ros2/mission_node.py)、[Localizer](../../tools/localization/core.py) |
| 上半身 | DM の drive_ok と保持、原点、Z-R 干渉、Z上限・R収納・Z下限・R伸展を区別。原点出しには READY が必要。原点未確立と接点は OFF の Options 待ちより下に出し、走行中は参考情報にする | [DM](../../ros2_ws/src/dsd_ros2/dsd_ros2/upper_dm_node.py)、[limit_flags](../../tools/upper_dm/client.py) |

極性確認では SET と同じ boot・epoch・mask の ACK を観測したかを、停止後も記録する。ACK を観測したのにホストが `POLARITY_ACK timeout` を報告した場合は `PROBE_ACK_NOT_STILL` として、ACK 到着時の READY と全輪の絶対値 3 rpm 以下を照合する。ホストは ACK を 1 回の更新で消費する。記録だけで受信処理の順序や物理原因を断定できない。次の SET、始動・プローブ要求、運転世代の変更で前回の ACK を持ち越さない。

一覧は優先度の昇順で、同順位は規則と局の順。現在の非常停止・通信異常を優先する。中央の配信上の理由だけから、STOP 要求が ○、チャンク枯渇、他の停止のどれに由来するかは特定できない。READY 直後の V2_OUTPUT とモーター応答待ちは表示を続け、STARTING からの遷移後 30 ms 未満は配信時差を考慮して自動停止マーカーの対象から外す。これは記録閲覧だけの処理。

## データと 3D 座標

- [records.py](../../tools/health_monitor/records.py) が ROS 2 CDR1、String JSON、`{t_ns, topic, data}`、`dsd_ros2` v1、旧試験の `state/input/raw_pad/drive/odometry/imu_odom` 配列を統一する。[telemetry.py](../../tools/health_monitor/telemetry.py) が新鮮さと状態、[blocker_diagnosis.py](../../tools/health_monitor/blocker_diagnosis.py) が理由と入力履歴を管理する。単独トピックの着信で他の系統の時刻は更新しない。
- [replay.py](../../tools/health_monitor/replay.py) は既存の [bagpack 読取器](../../tools/bagpack/mcap_reader.py) を使い、対象外の画像・USBトレース等を除く。非圧縮 MCAP と JSONL は Python 標準ライブラリで動く。Zstd または LZ4 圧縮済みの MCAP にはそれぞれ `zstandard` または `lz4` を事前に用意する。実行中に外部配信元へアクセスしない。
- MCAP の log_time または JSONL の記録時刻を先頭からの秒に変換し、2 秒間隔の状態保存と二分探索で巻き戻す。時刻のない行は 20 ms 刻みの参考値とし、画面に補完ありと表示する。停止中は age・入力履歴・回転角も止まる。対象データと索引はメモリーに保持するため長時間記録はファイル単位で開く。走査は表示時に展開する。
- 電源断などで MCAP 末尾が欠けた場合、復号済みの区間があれば `truncated: true` と「末尾欠損」を表示して再生する。途中で切れたチャンクの内部や、末尾以降の状態は不明。復号済みの行がない場合、ヘッダー不正、未対応の圧縮形式はエラーとして扱う。
- [flight.py](../../tools/health_monitor/flight.py) と [flight.js](../../tools/health_monitor/flight.js) が表示用の姿勢を決める。[cad.mjs](../../tools/health_monitor/cad.mjs) はメートル・Z 上向きで、CAD の −Y 前方を走行系 +X に合わせる。接地中心高 33.8 mm は[設計参照値](../control/ROBOT_TRANSFORMS.md)。簡易表示は Canvas の透視投影。
- CAD は操舵軸の取付方位から、CAN ID 順に CAD の 2、1、3 番を対応付ける。車軸と鉛直方向の外積で転がり方向を求め、操舵軸の符号を補正する。CAD の操舵軸半径は約 270 mm。簡易表示と比較線は従来通り[機体定数](../../config/robot_constants.json)の公称半径 250 mm、車輪半径 32.5 mm を使う。制御に使う定数は変えていない。
- [取付設定](../../config/drive_installation.json) 由来の方位 +60°、−60°、180°を各局の舵角に加え、記録または積分した輪の回転角に既知の極性を反映する。歯車は減速比に基づく参考表示。測定輪は J4/J5/J6 の速度があるときのみ 50 ms 以内の連続標本を積分する。**サスペンション上下動は未計測**で平面上の公称姿勢を使用する。電流は原則 M1/M2 指令の絶対値和。
- 連続再生中の地図姿勢・車輪・CAD 上半身は、同じ記録・起動世代・極性で、記録間隔 250 ms 以内かつ移動量 0.5 m 以下の表示標本間を最大 100 ms で補間する。数値は最新の標本。停止とシークは指定時刻の標本をそのまま描く。
- 上半身は [V3 の SI 変換](../../ros2_ws/src/dsd_ros2/dsd_ros2/frames.py) に合わせて qZ = z_m、qR = sum(r_limits) − r_m、qθ = theta_rad。開は −60 mm、閉は 0 mm。DM の θ = 0 は通常域外の代用値で、灰色の参考形状に「θ 未計測」と表示し Z と R は残す。ライブや上半身の記録があるログで状態が欠落・失効した腕は非表示。**上半身標本が全編にない記録**に限り、CAD で「上半身はCAD参考姿勢」を表示する。固定姿勢は θ = −355°、qZ = 0、qR = 125 mm、指の変位 0。チェックを外すと消える。計測値は空欄のままで、診断にも使わない。
- 水色は中央融合 `/odom`、黄は `/sysid/telemetry` の J4/J5/J6 速度だけを積分した比較。ω = (J5−J6)/(y6−y5)、vy = J4−x4ω。初回と 50 ms 超の欠測後は有効な中央姿勢を初期値にする。紫は同じ odom 座標の独立した F405 生姿勢があるときだけ描く。追加記録として `/odom/wheel_only` と `/odom/f405_raw` または JSONL の `wheel_pose` と `raw_pose`（x_m, y_m, yaw_rad）を読める。標準の V3 raw は独立した pose を含まない。`/localization/shadow_pose` は地図推定の別配信なので測定輪扱いしない。
- 新鮮な地図姿勢と FULL があれば木枠上に配置する。再生時だけ、新鮮な PARTIAL の記録座標も参考表示し、未拘束軸を明記する。軌跡の緑は FULL、黄は PARTIAL。ライブの FULL 条件、出発判定には影響しない。比較姿勢は中央との相対変換で重ねる。地図の欠測時は仮原点と明記する。[既存地図](../../ros2_ws/src/dsd_ros2/dsd_ros2/monitor_api_node.py)と同じ 7.000 × 6.924 m、木枠 16 本。走査点は反転取付行列と前方 275 mm のオフセットを適用し最大 360 ビームに間引く。表示時の姿勢による概略の重畳で、走査中の運動は補償しない。

## HTTP と回帰試験

| 操作 | 内容 |
|---|---|
| GET /api/state | 既存情報に diagnosis（banner、blockers、notes、input）、flight（poses、arm、scan、spin 等）、replay を追加 |
| GET /api/model | 取付角・寸法・地図・URDF の有無・表示用の機体定数 |
| GET /api/sources?q= | 試験名、日付、ID などをパスの部分一致で絞る。共有先を指す `.local` 自体のリンクを解決し、その外へ出るリンクを除外する |
| POST /api/source | `{"mode":"log","path":"…","replay":true}`。HTTP からの選択は解決後のパスがリポジトリの .local 配下にある通常ファイルに限る |
| GET /api/replay?trace=1 | 記録 id・markers に drive_trace と trace_step_s を追加。各行は [記録秒, U1, U2, U3]、各局は [舵角 °, 輪速 rpm, 電流指令合計 A]。欠測は null。通常の状態ポーリングと操作応答には含めない |
| GET /api/replay | 再生中は時刻・長さ・速度・markers、索引未作成時や他の入力元では null |
| POST /api/replay | `{"action":"seek","time_s":3.25}`、`{"action":"jump","kind":"anomaly","previous":true}`、kind は state も可。play、pause、speed（speed 0.1〜8）、pause_on_anomaly（enabled 真偽値）。ブラウザーは記録の id も付ける。不正値は 400、対象なしまたは記録の切替後に届いた古い id は 409 |

```sh
python3 -m unittest discover -s tools/health_monitor
python3 -m unittest discover -s tools/trial_diagnostics
# mcap モジュールと既存の DEV9 記録 3 走がある場合
DSD_DIAGNOSTIC_LOGS=.local/firmware/tests python3 -m unittest discover -s tools/trial_diagnostics
node --check tools/health_monitor/traces.js
node --check tools/health_monitor/flight.js
node --check tools/health_monitor/cad.mjs
```

2026-12-26 の開発 PC で、模擬 CDR・JSONL、12/20 の試験形式、12/21 の R13 MCAP（自動極性確認とフィールド）を読み取り専用で照合。ブラウザーは Chromium の 1260 px と 390 px でデモ・異常・シークを確認。既存の任意統合テストは、`b297bcf2` 以降の復号器が DEV9 の非ゼロ起動累計で終了 1 を返すため、各記録の先頭・末尾の同一累計と終了 1、復号エラー 0、3 局の連続性、従来の診断結果を個別に検証する。復号器の合否は変えていない。mini PC 配備、実機の給電・操作、ROS 2 購読と evdev の実機結合は未実施。

### 2026-12-26 レビュー後の再確認

比較元 `d795d280`。開発 PC でモニター 63 件と試験診断 15 件（実記録を使う任意試験を含む）が通過した。ローカルの MCAP 86 件、対象 6,124,623 行で索引作成と終端・中間・先頭への移動を確認。診断を評価した標本では、駆動の保持だけを根拠にした非常停止の表示、既知の中央 FAULT よりホスト中止が先に出る例はなかった。`b2e931` の最後の SET から約 1.4 ms 後に同一世代・マスクの ACK があり、中止理由を ACK 観測済みの区分で表示した。末尾欠損、入力イベントの消失、ROS 標本異常、ブラウザー切断は模擬入力で検証した。実機側の停止動作や物理接点の検証は行っていない。


### 2026-12-26 CAD 表示と再生画面の確認

比較元 `3c77dbca`、実装 `74bed6ff`、HTTP キャッシュ対応 `d16d2978`、名称・ロゴ `d4555869`。モニター 69 件と試験診断 15 件が通過した。開発 PC で同梱の GLB を標準起動から読み、再ビルド後のモデル、ライブラリ、ライセンスの SHA-256 が一致した。GLB の操舵軸・車軸、全関節、腕 15 姿勢の基準点を [オフライン試験](../../tools/health_monitor/test_cad.py) で照合した。

- 実 MCAP 86 本の対象 6,124,623 行を索引化し、中間、終端、0.1 秒、先頭、中間の計 430 回シーク。1 回目と 2 回目の中間で `flight` が一致した。上半身を含む実記録はこの集合にない。上半身の表示更新には模擬入力、途中失効の検証には合成 JSONL を使った。
- Chromium の 1586 × 992 と 390 × 844 で 12/24 トレンチ実走 `5bcfb8` を確認。記録 `b2e931` への切替、100 ms 送り、異常移動・自動一時停止、CAD と簡易表示、各視点、各局選択、WebGL 無効・コンテキスト消失と監視通信断を確認した。回線を切る試験は開発用ブラウザーの状態取得だけを遮断している。
- 開発 PC の RTX 5070 Ti、1440 × 900、等速再生中の短い区間で毎秒約 52〜54 回描画した。HTTP の観測標本取得と描画周期は異なる。端末やネットワークの性能保証はしていない。mini PC、スマホ実機、実機の新しい動作試験は未実施。
