# 足回りの開ループ同定（2026-12-25）

ホスト側のみ。mini PC は統合後の正本コミットに同期し、既存の ROS 2 ビルド手順に従う。実行に関わる変更は `tools/sysid_runner.py`、`tools/linux/sysid_runner.sh`、`tools/ob_demo.py`、`tools/rotation_trial.py`。テストは `tools/test_sysid_runner.py`。ROS 2 Jazzy の既存 overlay、evdev、既存の fullrate 復号ツールとリリース成果物を使う。

この作業ツリーの CURRENT は yaw6r6tx。対象は中央 yaw6r6fifo **7f64ec67**、駆動 R6 **df06af88** 3基、測位 **e081dc9c** に固定。既存の点検で各リリースの実体と実機を照合する。台帳の変更・自動書込み・Fault解除はしない。

## 実行

```sh
tools/linux/sysid_runner.sh bench-layer1 --dry-plan
tools/linux/sysid_runner.sh ground-steer-layer2 --dry-plan
tools/linux/sysid_runner.sh ground-spin-layer3 --dry-plan
tools/linux/sysid_runner.sh ground-linear-layer4 --dry-plan
```

`--dry-plan` は機器接続なし。実行時は上半身の電源を隔離し、他の指令元を止める。現地で停止手段、台上では固定と全輪の空転範囲、床上では周囲と移動余地を確認する。床上は別の試験として扱い、厳密な静止が必要な場合には使用しない。承認されたプリセットを1つだけを実行する。

```sh
tools/linux/sysid_runner.sh bench-layer1
```

床上では上記の ground 系から1つを選び、旋回範囲や往復経路全体を確認してから `--dry-plan` を外す。各段階の無励磁点検（bench または ground、no-upper）に FAIL があれば終了。表示に従い全操作を離した後、**Options を1回押して離す**。Ready 表示後に中立で R1 を保持。途中で R1 解放・○・非中立・入力途絶・異常を検出したらゼロと STOP を要求して OFF を確認する。再開なし。OFF 未確認時は現地で動力遮断。コントローラは同一 DualSense のゲームパッドと motion 入力（MSC_TIMESTAMP）の双方に読み取り権限が必要。動きのないボタン状態だけでは通信継続を判定できないため。

## 波形の意味

- 速度指令は約50 Hz。中央の `RUN_TELEOP` は軌道位置補正を通らず、5 ms 周期で並進加速度を 4 m/s² に制限する。モーター制御は閉ループのまま。1 kHz は駆動側の採取周期。
- 台上 41.2 秒。車体基準の方向を 0、+90、−90、0、+45、−45、0° とし、各2秒。その後 ±30、±60、±120、±240 rpm を各1.5秒とゼロ0.8秒、最後に各2秒の正逆ランプとゼロ0.8秒。換算半径32.5 mm、240 rpm は約0.817 m/s。
- 第2層（床上）30 秒。0、+5、−5、+15、−15、+45、−45、+90、−90、0°。速度が 0.001 m/s 以下では中央が前の舵角を保持するため、各方向に 0.0011 m/s を2秒、ゼロを1秒。指令の道のりは合計約22 mm。実移動の上限ではない。意図しない動作があれば直ちに停止する。
- 第3層 `ground-spin-layer3` はジャイロ倍率校正、外部動画との方位ピーク照合、ヨー慣性同定用。並進ゼロで初期静止1秒、正転、中間静止2秒、逆転、終了静止1.5秒の計18.066秒。各旋回は0.5秒で ±1 rad/s まで上げ、5.783秒保持し、0.5秒でゼロに戻す。指令積算は正転 +6.283 rad、逆転 −6.283 rad（各約360°）。
- 第4層 `ground-linear-layer4` は総質量、重心オフセット、タイヤ横剛性、有効輪半径の同定用。地図補正を使わず、角速度ゼロで車体X、Yの順に往復する。各軸で +0.0011 m/s の整列1.5秒、往路、復路の順。各片道は0.6秒で ±0.5 m/s まで上げ、1.4秒保持し、0.6秒でゼロに戻し、1.5秒静止する。計19.4秒、片道1 m × 4 と整列分3.3 mmで合計4.0033 m。
- 第3・4層の `--dry-plan` と plan.json は波形時間 `duration_s`、正負別の角度 `positive_yaw_rad`・`negative_yaw_rad`、整列を含む道のり `distance_m` を示す。いずれも連続波形の計画値。実際の旋回角、移動範囲や帰着位置は保証されない。
- 並進時の各角度は速度ベクトルの方向。中央は低輪速で180°反転と輪速符号の切替を選べる。特に +90→−90° は実舵が動かないことがある。半径方向の治具座標と車体座標も異なる。同定には送信波形と fullrate の各輪目標・実測を対応付ける。

## 記録

既定は `/home/tirobot/Desktop/Differential-Swerve-Drive/.local/firmware/tests/sysid-<preset>-<id>/`。先頭は `--robot-root` で変更可。plan.json の配列位置が commands.jsonl の segment。host_ns は単調時計、central_us は送信時の中央推定時刻。samples.jsonl、preflight.json、fullrate.usb / fullrate.index、fullrate_capture.json、result.json を同じ場所に記録。点検中止時には運転記録は作られない。

result の completed は波形と停止確認、recording_ok は記録の検査結果。TEC/REC は中央側・C620側の観測最大、bus/errors はビット和（OR）。tx97_failures は reason 非ゼロのイベント数、tx97_max_us は観測最大。USB は中央カウンタ始終、ホストの破棄バッチと復号欠落を別に確認する。未取得は null または項目なし。駆動の continuous は終端と各msの連続性を含む。詳細復号は `python3 -m tools.fullrate.decode <記録ディレクトリ>`。
