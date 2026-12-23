# 中央B40候補と青4トレンチ（2026-12-23）

[候補のmanifest](../../../firmware/releases/central-v3-can-relay-20261223-b40/manifest.json)・[復旧版R15](../../../firmware/releases/central-v3-can-relay-20261222-r15/manifest.json)・[平面SIL全12走](paired.csv)。実機はR15のまま。B40は無励磁での版照合に進める候補。**2.0 m/sの停止解消は未確認**。地図補正中に先読みが働く頻度と駆動応答が不確かで、床上2.0への直行は勧めない。

## 実機との照合

R15の213856（boot 146 / epoch 1）と233056（145 / 13）を `uv run tools/review_log.py 213856 --baseline 233056` で確認。追加で `tools.fullrate.brake_replay.read_chunks` とUSBのRUN中STATE_FASTを適用番号で結合。先頭チャンク開始から11〜12.5秒、各時刻の区分三次式の速度方向に（測位−適用参照）を射影。213856は中断まで106標本で−39.79〜+58.91 mm、233056は150標本で−34.37〜+54.55 mm。ホストが監視する最新補正枠の距離とは異なる。

実測同定モデルのR15相当は−36.31〜+35.00 mm。反転は再現したが、正側がそれぞれ23.91 / 19.55 mm不足し、60 mm停止を再現できなかった。2.0・内側1.00でB40の正側はR15比3.21 mm減だが、時刻補正あり・先読みなしのB0と同値。

中央は現在と40 ms先の目標方位が完全一致する定方位移動時だけ先読みする。20 msごとに送る60 msチャンクの先頭方位を、適用番号とその2個先で比較すると一致は0/105、0/150（末尾欠測を除外）。1個先では21/106、30/150。実機で各tickにどこまで受信済みかは不明。地図補正で先読みが効かない可能性が高い。

## 比較条件と結果

[12/23平面モデル](../trench-ramp-20261223/README.md)と[同定済み駆動応答](../drive-response-20261222/README.md)。青FieldBrakeFour・内寄せ帰着、公称木枠、seed 20261223、200 Hz、オドム100 Hz・尺度+0.6%、仮想LiDAR補正あり。2.0は加減速0.95/0.65、1.5は標準1.05/0.78。R15は測定値保持、B0/B40は経過0/5 msを等速度投影。B40は40 ms先行送信の最新枠を使用。感度試験b40_lagは最新が未着で1つ前の枠を使用。南下窓の先読みは各0/301、60/301回。後者でも2.0・内側1.00の正側は+30.28 mm。通信や200 Hzのジッタ、チャンクキューそのものは模擬していない。

各欄はmm。南下は同じ固定時間窓の適用参照差（速度により通過位相が異なる）。以降は模型真値と計画の差で、5停止開始時最大、各保持0.5〜1秒最大、中心X≤5.038 mでのY差絶対最大、計画最終標本の帰着距離。CSVのguardは最新補正枠、peakは真値、gapは半径400 mmでの最小隙間。

| 上限 / 内側 | 版 | 南下 | 停止 | 保持 | 直交 | 帰着 |
|---|---|---:|---:|---:|---:|---:|
|2.0 / 1.00|R15|−36.31〜+35.00|22.52|8.20|5.57|2.91|
| |B40|−32.94〜+31.79|22.84|8.17|5.59|2.92|
|2.0 / 1.20|R15|−36.00〜+34.36|23.20|7.87|5.61|3.31|
| |B40|−32.42〜+31.17|22.84|7.81|5.50|3.29|
|1.5 / 0.80|R15|−41.13〜+22.15|25.64|8.22|5.14|3.24|
| |B40|−37.53〜+20.61|25.77|8.19|5.26|3.26|

12/12完走、60 mm・5°以内。B40の悪化は最大で停止+0.32、直交+0.12、帰着+0.02 mm。保持は3条件とも微減。平面ベンチは共通の補正・配分を使い、静止ラッチと終端テーパーは含まない。保持ロジックはCTest、実制御コアとROSプランナーの結合は別のステップSILで確認。実機の停止距離、通信異常や接触、Isaac比較、全段ゲートの合格を示さない。

## 版と再現

R15 manifestの基点bd2b44b0に保持ヒステリシスを加えた603e67fdから再ビルドし、保存BINと全バイト一致。132c1d1cでは5e3756a9の周期補正（遅れ250 µs以内は予定時刻基準）と健全時の現在位置投影（測定輪経過10.5 ms以内、制御とSTATE_FAST）が加わる。80b9ffacの先読み以外にも差がある。B0は1f2c246b、B40は既報と同じd8e81b2b。駆動c4144fb8、測位e081dc9c。FF・保持・監視閾値は維持。

正本のビルドスクリプト記載の依存をDEPSに用意。ARM GCC 13.2.1。CTest 30/30、Unicorn boot 129・130・257とrotation合格、ROS 2対象29/29（周回・中断・帰還・プロファイルを含む）、平面関連pytest 9/9。

```bash
DSD_TRAJECTORY_PREVIEW_MS=40 bash firmware/canonical/build_central_usb.sh "$DEPS" --can-relay
python3 firmware/scripts/test_central_boot_arm.py --candidate
python3 firmware/scripts/test_rotation_arm.py --candidate
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j6
ctest --test-dir central_firmware/build/host
PYTHONPATH=.:ros2_ws/src/dsd_ros2 OPENBLAS_NUM_THREADS=1 python3 simulation/isaac_sim/trench_ramp_planar.py --preview
```

## mini PCでのUSB自動DFU（未実施）

同期済みリポジトリ直下のBashで、対象中央G474REと現行タグを照合し、動力隔離・motor_en=0・bridge/runner/監視停止を確認。dfu-utilとpyserialが必要。次の共通設定後、配備または復旧の一方だけを実行する。

```bash
flash_central_release() (
  set -eu
  dir=firmware/releases/central-v3-can-relay-"$1"
  (cd "$dir" && sha256sum -c SHA256SUMS)
  work=$(mktemp -d "$HOME/central-$1-XXXXXXXX")/dfu
  DSD_EXPECT_SHA256="$2" bash firmware/canonical/flash_central_dfu.sh /dev/dsd-central \
    "$dir/artifacts/central_v3_g474.bin" "$work" --yes
  sha256sum -c "$work/before.sha256"
  python3 -m tools.dsd preflight --stage unpowered --no-upper --port /dev/dsd-central --expected-build "$3"
)
```

B40配備

```bash
flash_central_release 20261223-b40 e98ff4a3ae3768370a0ceb981e2d87fc9603fb59ccffbef27fa3c68709051d5d 0xd8e81b2b
```

R15復旧（CDCが戻っている場合）

```bash
flash_central_release 20261222-r15 cf48402a9306501182147b8d79399991ab59720f6547f3acce7aece390312f7c 0xeee8800c
```

[DFUスクリプト](../../../firmware/canonical/flash_central_dfu.sh)は同一USB経路で1200 bps自動移行、全512 KiBをbefore.binへ退避し、書込み後に全域をafter.binへ読み戻す。画像・消去ページ残部・以降の不変領域を照合。boot台帳・校正は保持。失敗時は再始動せず、DFUに留まった場合は同スクリプトの --recover と対象経路を確認。退避一式はGit外で保管。CDC復帰後のHELLO、タグ、設定cc9ba9fa、新bootと無励磁状態を確認して個体履歴を記録する。床上は別判断。
