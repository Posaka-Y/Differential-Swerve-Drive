# V3 初動チェックシート　2026-12-20 ／ 更新・再識別済み、運転保留

試験ID＿＿＿＿　日時＿＿＿＿　操作者＿＿＿＿　停止担当＿＿＿＿　記録先＿＿＿＿

[立上げ点検 §1](../software/V3_HARDWARE_BRINGUP_CHECKLIST.md)を先に実施。上半身の動力隔離と落下防止、支持、非常停止、電流監視を確認。周囲を立入禁止にする。
**各段は全項目合格でのみ次へ。** 欠測・不一致・異常は中止してログを保存。再接続で再開しない。通常停止は○、危険時は直ちに本体非常停止。静止・コイル解放・出力0と24 V物理切断を確認するまで近づかない。

## □ a　配備版で24 Vの抜き差しを受動記録
- ユーザーが電源操作と隔離状態を確認。動力OFFのまま[記録専用の起動](../software/V3_CAN_UPDATE.md#r10-offline)。開始時は切断済み。文字で「接続」「切断」と実際の操作を記録し、前後各1秒以上を残す。
- 合格は全区間で運転世代・motor_en・測位送信破棄増分・中央CAN1/3受信消失増分が全て0、boot不変。増分1以上、比較不能、ロジック電源異常なら切断して調査。qで記録終了後、ブリッジとAPIを止める。

## ☑ b　駆動3台 → 中央の更新と照合
- 実施済み。再書込み不要。24 V切断、ユーザー承認後に[移行手順](../software/V3_CAN_UPDATE.md#migration)。r7経由でID 1→2→3を各1台ずつ、次に中央r10。測位ID 4は変更しない。
- 各駆動のCRC、中央の全域読戻し、更新4台の新boot・再識別が一致。最後に中央 `33bb37fb`、駆動3台 `ce277259`、測位 `2106c41a`。不一致1件でも次へ送らず、中断時は同手順の復帰節へ。

## □ c　無励磁点検
- ユーザーが24 V切断とパッド中立を確認。`bash tools/linux/ob_demo.sh check --verify-turn-handoff --seconds 180`
- 180秒完走・切替確認完了・FAIL 0・OFF・照合0xf・aの増分0・同期残差中央値≤1 ms。[診断](../software/DSD_READINESS.md)のSKIP（CAN1占有率・全CAN欠落・独立IMU有効性など）は別測定で確認するまで保留。異常時は終了し切断を維持。
- **ここで一旦停止。** 配備版での正式点検はDualSense未接続で未実施。aの記録も確認し、全条件を満たすまでd以降は禁止。通常のOB手動は隔離試験に使わない。

## □ d　浮上で給電確認後、旋回1回
- ユーザーが3輪浮上と離隔を確認し、給電と旋回を個別に承認。[旋回手順](V3_ROTATION_TRIAL.md)の `turn-power` → `turn-lift`。各段で中立Options 1回。旋回はReady後に中立でR1を保持し右スティックを左へ。給電時は6モーター返信・輪速絶対値≤3 rpm・出力許可0を確認。
- 同一起動で全輪の舵偏差<2°・輪速絶対値<3 rpmが150 ms続いてから800 msの回転区間。実方向を3輪記録し終了・OFF。輪速絶対値≥40 rpm、変位≥50 mm、方位変化絶対値≥0.05 rad、異音ならR1を離して停止。

## □ e　浮上で手動前後反転1回
1. d合格・実極性と低速上限の承認後、3輪浮上・上半身隔離を確認。 `bash tools/linux/ob_demo.sh base-lift --base-authorized`
2. 案内後、中立でOptions 1回。Ready後に中立でR1を保持し、左スティックで前進→後退→中立（上限0.20 m/s）。OFFまで保持。異常時は○かR1解放。
3. 3輪とも前後反転、故障・保護発動なし、終了時OFFでPASS。目視と合わない場合やPASS以外は接地しない。

## □ f　接地で1 m往復1サイクル
1. e合格・[全経路と停止余裕](ODOMETRY_CLOSED_TRIALS.md)の承認後、上半身隔離・外枠＋X向き・同一ROSドメインの `/scan` を確認。 `bash tools/linux/ob_demo.sh base-ground --base-authorized`
2. 案内後、中立でOptions 1回。Ready後に中立でR1を保持。前進1 m→後退1 m（始点・折返し・帰着で各3秒静止）。OFFまで近づかない。異常時は○かR1解放。
3. 完走・OFFを確認。ODOMとLiDAR、目標とLiDARの差は別々に読む。30 mm・2°は参考。停止点の照合不足は欠測で続行。目標差が150 mmまたは10°を超えたら中止（ODOMは走行中も監視、LiDARは停止点）。走査・ODOM途絶や既存保護（実速0.30 m/s超など）でも中止。

## 記録と判定の範囲

- 各段は個別承認。通常点検と同じJ301読取りを無励磁時のみ行い、上半身ノードは起動しない。1起動1試験で、表示された記録先のフォルダー名が試験ID。`samples.jsonl` は操作・段階・監視、`central.jsonl` は中央時刻付きSTATE_FAST、DRIVE_STATE、IMU_ODOM_RAW、`result.json` は合否と停止確認。中止・通信復旧後は再開しない。実測電流・実極性・機体外周の確認は現地で行う。
- eはUSBの舵角・輪速を50 Hz（20 ms）で記録。各輪の前後成分が前進、後退の順に各3 rpmを超えたことを確認し、最大舵角速度と後退検出時の実輪速を残す。5 ms指令差（2.7°・10 rpm）は未測定（SILとARM模擬で確認済み）。
- eで既設の受信専用CAN3 FD（LISTEN-ONLY、BRS）を使う場合だけ `--can3 can0` を追加。`can3.jsonl` に[状態・指令・COMMIT](../communication/DATA_MODEL_V2.md)を記録。反転時≤30 rpm、舵指令差≤2.7°/5 ms、待機後の復帰差≤10 rpm/5 msを判定。待機未観測・旋回混入はHOLD。
- fの[木枠直線照合](../../tools/localization/outer_frame_map.py)は[外枠地図](../../output/sim-review/outer-frame-20261213/map.json)の寸法を使う。前壁と左右の壁を両停止点で観測できる配置が必要。地図の旧始点Aから前進1 mを前提にしない。`lidar_link` のLaserScan（270°・1081点、同じ時計、OB既定ドメイン94）を `lidar.jsonl` に連続記録し、静止時の直近0.6秒・最大16走査のうち5走査以上、全軸観測を要求する。開始前の照合は必須。始点が欠測なら開始前の照合位置を基準にする。LiDARによる速度・姿勢補正なし。
- 往復は最高0.25 m/s、加減速各0.5秒・定速3.5秒の時間指定。位置・方位の追従ゲインは全段で0。f合格後に位置2.0・方位2.5からの評価を別途提案。輪の摩擦先回しのA/Bも別試験。

[ARMビルド](../software/V3_CAN_UPDATE.md)後の機器なし再検証は `python3 firmware/scripts/test_low_speed_arm.py`、ROS 2 Jazzyでの無励磁切替は `PYTHONPATH="$PWD:$PWD/ros2_ws/src/dsd_ros2:$PYTHONPATH" python3 firmware/scripts/test_low_speed_handoff_ros.py`。Unicorn 2を使用。模擬試験は運転許可に使わない。
