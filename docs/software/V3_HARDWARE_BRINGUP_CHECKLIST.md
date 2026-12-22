# V3 実機立ち上げチェックリスト

**試験・判定変更前に必読**　[試験を進めるための判断方針](../testing/TEST_POLICY.md)。

未実施の現地手順。各段階で試験ID・機体構成・版・ログ・合否を残す。異常時は[停止手順](../communication/OPERATION_AND_SIM_CONTRACT.md)に従い、動力遮断を現物で確認する。原因未解決での再投入、中断経路の再開、復旧時の自動始動は禁止。  
実機・ハードウェア・現地校正が必要な未解決課題のバックログ（優先度・反映先付き）は [V3 ハードウェア・実機・現地作業課題一覧](V3_HARDWARE_AND_FIELD_ISSUES.md) を参照。

## 1. 無励磁で機構・電装を確認

- [ ] 外部24 V遮断、残留電圧、非常停止、上半身の落下防止を確認。J4横輪の引っ掛かり・接地・配線を点検し、ロジック給電のみで正逆の生カウントと側壁変位を照合。validityだけで判定しない。
- [ ] U3の中央側CAN3とC620側CAN2を別々に点検。コネクタ・終端・断続を確認し、後段で各バスのエラーと通信欠落を記録する。
- [ ] [上半身の25.275 A遮断記録](MINIPC_FIRMWARE_HANDOFF.md)を確認。逆接修正箇所、原因負荷と切り離し状態を照合し、原因不明のまま全体に動力を入れない。故障申告のθと不点灯のJ801 LEDは切り離したまま。J801の電源・極性・信号を端子で点検。J504（PC3）は解放Low／押下Highを反復し、High張り付きなら中止。

## 2. mini PC配備・4種の書込み・ゼロトルク試験

- [ ] 同一checkoutのルートから実行。新しい端末でもJazzy、PYTHONPATH、overlayを設定する。

```bash
source /opt/ros/jazzy/setup.bash
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
(cd ros2_ws && rosdep install --from-paths src --ignore-src -y &&
 colcon build --packages-select dsd_msgs dsd_ros2)
source ros2_ws/install/setup.bash
python3 -m tools.constants.check_urdf_tf_contract
```

中央USBとROS環境だけを切り分けるときは `python3 -m tools.linux.v3_preflight --mode central` を使う。定数・中央ポート・ROS 2・dsd_msgsが対象。全機器の配備確認には従来の `--mode hardware` を使う。いずれも実機の状態照合や運転許可を兼ねない。

- [ ] 正本URDFの原点・軸はIsaac Simと一致（差 `2e-15`、`python3 -m tools.constants.urdf_upper_alignment` で検証済み、θの90°補正不要）。不一致はFusion公称 `<limit>` とCAD接点由来の運転範囲の差のみ。実機確認が残るのはRオフセット実測とZスイープ床高差（`-7.14 mm`）の現地照合。原本URDFは変更しない。
- [ ] [udevテンプレート](../../deploy/udev/99-dsd-v3.rules)をGit外のホームへコピー。LiDAR・カメラは型番で一意（12/19決定）。中央は正本V3書込み後にUID由来の `ID_SERIAL_SHORT` を実測して `<CENTRAL_SERIAL>` を置換。下記の後、無励磁でUSBを抜き差しし、3リンクの実体・利用権限・再起動後の対応を確認する。

```bash
udevadm verify "$HOME/99-dsd-v3.rules" &&
 sudo install -m 0644 "$HOME/99-dsd-v3.rules" /etc/udev/rules.d/ &&
 sudo udevadm control --reload-rules
ls -l /dev/dsd-{central,lidar,camera}
```

- [ ] [正本4種](../../firmware/canonical/README.md)を `bash firmware/canonical/build_all_arm.sh` でビルド。[CURRENT.json](../../firmware/releases/CURRENT.json)・個体別履歴・実機読出しを照合。不一致なら中断。[版管理手順](FIRMWARE_RELEASE_MANAGEMENT.md)で原点・FlashをGit外へ退避し、対象MCU・領域・SHA-256確認後、動力OFFで中央G474、駆動G474（ID 1〜3）、測位F405、上半身F405に個別書込み。読戻し・起動識別・設定を再照合し、台帳と個体履歴に記録。旧デモのBINは使わない。
- [ ] 動力を物理的に隔離し、指令元なしで `ros2 run dsd_ros2 dsd_central_bridge --ros-args -p transport:=serial -p port:=/dev/dsd-central` のみ起動。USB所有者は1つ。旧ランナーを併用しない。[host-bin/3](../communication/CENTRAL_HOST_BOUNDARY_V3.md) HELLOのrole 1、定数hash一致、boot ID非零、epochと `/diagnostics` を確認。TIME_SYNCは起動時＋1 Hz、4時刻ログで同期残差≤1 ms。CAN1 Compact v2bは実測占有率≤15%を確認し、欠落・エラーを記録。
- [ ] ゼロトルクを維持できる試験系でコイル出力と電流を監視。中立＋新規ARM→通常停止→IDLE・コイルOFF→同一起動で新規ARMのみ再投入。保持・停止中の要求・切断復帰で再投入なし、入力途絶150 msで停止、駆動通信喪失で全輪許可撤回と遮断を確認。終了時OFF、単独bridgeを終了。

## 3. 静止・低速校正

- [ ] 静止バイアス取得後、外部基準で左右180°往復。積分角と実角から倍率・方向差・帰着ドリフトを分ける。
- [ ] urg_node2_nlのYAMLを `/dev/dsd-lidar`、`lidar_link` に設定。生の `/scan` は反転せずTFだけroll=π。既知距離の壁で静止時の取付ずれと距離倍率を分離。低速正逆で外部実測・LiDAR・ODOMを同時比較し、約2%の偏りが距離依存か、方向・滑り・時刻差かを切り分ける。車輪径へ一括補正しない。
- [ ] 現行の `robot.launch.py` は `robot_state_publisher` を起動しない。動的TFの配信元を確認し、`ros2 run tf2_ros tf2_echo base_link r_link_3` で関節に追従することを確認。bridgeの静的TFと重複させない。
- [ ] OV4689は既知標的と複数の安全なR位置で `base_link → … → r_link_3 → camera_link → camera_optical_frame` の実TFとRオフセットを検証。TF欠落・二重配信なら保留。[校正設定](../../config/camera_calibration.json)の露出2000 µs・WB 4500 K固定を読戻し、同期発光等で撮像から受信までを測定。`exposure_delay_ms=20` は仮値。露光時刻で再投影を確認。
- [ ] 旋回域を確保し、V3で極性プローブと補正適用を確認してから低速走行。旧系の `~/.cache/dsd-drive-polarity.json` は参照用。boot ID・位置合わせ符号変更時は再測定。未判定や旧キャッシュ流用で進めない。

## 4. 低速閉ループ・帰着まで1サイクル

- [ ] [全経路](../testing/ODOMETRY_CLOSED_TRIALS.md)と停止余裕を事前確認。`bag_profile:=control` で現地の中立Options 1回から始点静止→低速往路→中間静止→復路→帰着静止を同一IDで連続収録。異常時は中止し、新規試験へ分ける。
- [ ] 中央ODOM＋IMU＋駆動3輪FKの残差・欠落判定を影モードで保存。12/18 J4再生で検知100%・正常誤検知0%を確認するまで制御へ反映しない。`dsd_localization` は `publish_tf:=false`、既知の `/map` を与え、姿勢・状態を比較。地図なしのODOM追従は独立評価に使わない。
- [ ] 同経路・同速度・同積載でV3の目標、同期した実測、旧版ログとSILを重ね、追従RMS・最大偏差・帰着XY/yaw・停止距離を比較。時刻差、測位差、駆動追従差を分けて記録。

## 5. 上半身負荷・知覚3層・OBリハーサル

- [ ] 空荷でJ601閉500／開1600 µsと原点順 `Z_max → R_min → Z_min` を確認。Z下端のR干渉に注意し、先に上端へ退避してから収納。かご負荷を段階的に加え、離隔・たわみ・電流・ガードを記録。
- [ ] [ROS 2手順](../../ros2_ws/README.md)に従いurg overlayとMCAPを準備。実機launchはteleopも起動する。中立・未ARMで下記を開始し、既知の球・かごで30 fps、圧縮画像・CameraInfo、LiDAR検出、カメラ検出、world_model統合トラックを `ros2 bag info` と時刻別の内容で確認。再生は実機切断・別domain・指令除外。

```bash
ros2 launch dsd_ros2 robot.launch.py sim:=false port:=/dev/dsd-central \
  use_urg:=true use_camera:=true camera_device:=/dev/dsd-camera \
  camera_mode:=track bag_profile:=vision
```

- [ ] [OBデモ引継ぎ](OB_DEMO_HANDOFF.md)の操作を配備版と無出力で照合。R1走行→解放・実測静止→L1で左上下Z／右上下R／□開閉→解放・中立復帰。両系統の排他、同時押し、長押し、切断復帰、○通常停止、本体非常停止を確認後に低速リハーサル。θ・吸引・LED・自動走行は対象外。
