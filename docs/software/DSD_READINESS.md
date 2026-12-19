# V3 無励磁点検 CLI

リポジトリ直下で実行。動力を物理的に隔離し、指令元を停止してから[立ち上げ手順](V3_HARDWARE_BRINGUP_CHECKLIST.md)と併用する。権限は read-only のみ。ARM・走行・停止・故障解除は送信しない。将来の操作権限は現地Options必須として別途設計する。

中央r5以降と測位r3では監視APIのCentral診断に `odom_tx_alst`、`odom_tx_errors`、`odom_tx_retries`、`odom_tx_drops`、`can1_rx_loss_events` が加わる。[送受信診断](../communication/CENTRAL_HOST_BOUNDARY_V3.md)は測位4種と中央の受信FIFOを対象とする。全系統の `CAN drops` がSKIPのときに代用しない。

中央r7以降は `drive link` で `can3_rx_loss_events`、各輪の `driveN_mismatch` と診断の鮮度を確認する。U2が照合から外れた場合、`drive2_hello_age_us`（1秒未満）と `drive2_state_age_us`（30 ms未満）を分けて読む。`driveN_sequence_gaps` は各輪の状態連番の抜けであり、発生箇所の特定には別の情報が必要。

実機で下位局の版照合を受信した場合、駆動・測位の診断自体が欠けてもFAILになる。診断の経過には監視APIの標本経過を加え、駆動は250 ms未満、測位は1秒未満を要求する。測位の最終破棄と中央CAN1/CAN3の受信消失は累計を表示し、点検開始時からの増分1以上、起動番号変更、減少、65535飽和、診断途絶でFAIL。単発API応答など、異なる診断時刻の2標本がない場合は累計0でもSKIP。初回破棄理由は参考情報。

```bash
python3 -m tools.dsd status
python3 -m tools.dsd preflight --json
python3 -m tools.dsd status --api-port 8780 --json
# ブリッジを停止し、中央の永続パスを確認済みの場合のみ
python3 -m tools.dsd preflight --port /dev/dsd-central
```

- 最初に localhost の monitor API へ GET /api/v1/state。接続拒否かつ明示的な `--port` 指定時だけ、既存の pyserial を使い排他で約7.25秒接続する。タイムアウト・HTTP異常・古い値では切り替えない。直接接続は中央の接続セッションを確立する HELLO と TIME_SYNC 8回のみ。別の所有者と併用しない。API利用時の USB 検査は指定パスが tty に解決するかだけを調べ、開かない。
- `--expected-build` で中央の期待ID（整数、0x可）を指定できる。FW ID 0 は未設定。旧LED版中央とSILは0を返す。配備済みの中継r10はタグ `0x33bb37fb` を返す。中央の定数は生成済み CONSTANTS_HASH と比較。中継r2以降ではPEER_DIAGで駆動3台と測位のboot・tag・照合マスクを取得し、診断経過を含め250 msで失効する。OB用は別系統J301の新しい応答で上半身のタグ・UID・静止・実接点を照合する。集約フレームの更新だけで個別応答を保証できない。
- `--json` は schema=`dsd-readiness/1`、source=monitor/direct、status は nodes 配列、preflight は checks 配列（check/result/detail）。表の - またはJSONの省略・null は不明。取得エラーは error。終了0は表示成功またはFAILなし（SKIPを含む）、1は取得異常または点検FAIL、2は引数エラー。**0でも運転許可を意味しない。**
- age_ms はAPI標本の経過（直接接続は受信後）、測位はRAW時刻と診断経過からの推定。bridge は中央診断の経過。中央 state は Off/Starting/Ready/Running/Stopping/Fault の0〜5。無励磁点検は0を要求。flags は中央の縮退、駆動の故障、測位のquality、上半身のguard、bridgeのデコード欠落。駆動stateはV2フラグ、motorはOUTPUT。実機の舵角は有限値とAMT・CALを確認。TEC/RECの0は未実装と区別できず不明扱い。上半身limitsはZ最大/R最小/Z最小/R最大の順にbit 0〜3。
- [host-bin/3](../communication/CENTRAL_HOST_BOUNDARY_V3.md) の同期残差は最新交換の中央中点と更新前推定の絶対差（µs）。USB読取り直後に受信時刻を取得し、`sync_rtt_us` に往復時間も記録する。OBの出力禁止中は同期要求後の最大5 msを応答読取りに使い、各読取りの時刻を確保してから順番どおりに配信する。遅れた返信も通常の読取りで評価し、操作中にこの待ちを追加しない。初回で推定を初期化し、直近最大10交換からRTTの短い順に最大5件を採用する。5件未満・2秒以上更新なし・絶対残差中央値 `sync_us` が1000 µs超ならFAIL。直近値は `sync_last_us`、採用分の最大RTTは `sync_rtt_max_us`、選別前の全窓の最大残差と1000 µs超の件数も記録。中央・駆動・上半身100 ms、診断とRAW 250 ms未満を要求。RAW直近最大10標本で有限値と周期（正かつ20 ms以下）を検査。実機の車輪qualityはVALID・BIAS_OK必須、DEGRADED不可。IMU個別validity・CAN1実占有率は未配信。SILのqualityとCAN欠落はダミー。実機のCAN欠落はPOWER_DIAG未受信ならSKIP。実測と個体版照合は別途必要。

[ホストビルド](../../ros2_ws/README.md)後の試験は次の通り。ROS 2なしでは監視API結合のみスキップ。結合試験はpipe、DDS domain はROS_DOMAIN_ID（未指定時93）、動的HTTPポートを使用する。

```bash
python3 -m unittest tools.dsd.test_readiness -v
PYTHONPATH=.:ros2_ws/src/dsd_ros2 bash simulation/isaac_sim/run_ros2.sh --python -m unittest tools.dsd.test_readiness -v
```
