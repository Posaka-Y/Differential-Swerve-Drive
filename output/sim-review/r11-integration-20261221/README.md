# 収録・複数往復の正本統合確認　2026-12-21

[統合手順](../../../docs/software/GIT_WORKFLOW.md#feature-integration)・[記録形式と利用方法](../../../docs/testing/V3_FULLRATE_CANONICAL.md)

候補のARMソース `1d6c43e`、中央R11 `e70bf3c6`、駆動R5 `c4144fb8`、測位据置。従来のR10/R4は実機配備版。今回は実機へのUSB/CAN送信、書込み、給電、走行は行っていない。

| 経路 | 入力 | 実測した出力 |
|---|---|---|
| 5枚ARM＋USB再生 | 台上模擬、FR01、ID1のローターに単発256 rpmを注入 | 3局各3,515点と終端。中央703指令、局ごとの703ブロックすべて適用番号一致。生RPM保持、保留通知1件、診断177/176/176件、FIFO破棄0。 |
| 発進窓 | 同一模擬、0x18 | 3局計2,715点。0x94集約と0x96確認。保留通知1件。 |
| ファイル互換 | 上記2種を別々に /trial/usb MCAPへ変換し生ログを退避 | 新旧の経路で指令・照合・診断集計が一致。切断入力、短いレコード、連番周回と逆転、FIFO満杯も個別に検証。 |
| ROS 2実時間SIL | 模擬DualSense、Options 1回、R1押下なし、hold、0.3 m、30 rpm、静止5秒 | 1回の運転で5往復、静止窓11回、89.82秒、最後の推定位置差0.87 mm、終了後Off。 |
| 全条件 | 中央状態・測位・輪速を理想追従で入力したTrialRunnerテスト | allは16往復、33静止窓、RUN_TRAJ 1回、STOP 1回。実時間実機の成績ではない。保持の取り直し、停止入力、再押下、パッド切断、状態失効も検証。 |
| ARM異常注入 | 測位送信破棄、SPI新着停止、非常停止、入力途絶 | コイル指令OFFまで21/26/1/181 ms。SPI50位相も35 ms以内。実接触器の開放時間は不明。 |
| 仮想無励磁引継ぎ | 初回は監視失効。別ROSドメインで8秒再実行 | 20 PASS、2 SKIP（CAN1占有率・独立IMU有効ビット）。実機再点検はしていない。 |

試験環境はARM GCC 13.2.1、Unicorn 2、ROS 2 Jazzy。旧専用版比較に限り DSD_TRIAL_SOURCE にdev1-20261220の固定ソースを指定。正本の生成には不要。

```bash
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j6
ctest --test-dir central_firmware/build/host --output-on-failure
bash firmware/canonical/build_central_usb.sh "$DEPS" --can-relay
python3 firmware/scripts/package_v3_can.py
python3 firmware/scripts/test_central_boot_arm.py
python3 firmware/scripts/test_fullrate_arm.py
python3 firmware/scripts/test_rotation_arm.py
python3 firmware/scripts/test_imu_phase_arm.py --jobs 5
python3 firmware/scripts/test_rotation_handoff_ros.py --seconds 8
python3 -m pytest -q tools/firmware_v3/test_update.py tools/test_rotation_trial.py tools/fullrate/test_*.py tools/test_usb_margin.py tools/dsd/test_*.py ros2_ws/src/dsd_ros2/test
```
