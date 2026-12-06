# Teensy USB/CAN出力禁止モニター

更新: 2026-11-05。`central-usb-monitor-0.1.0-dev.4`。本番運転前のUSB/CAN統合確認用。駆動側のDAR再送設定を修正した0.3.0-dev.3と組み合わせ、3枚同時＋ODOM約1分で欠落0を確認。[原因と修正](CAN3_RETRANSMISSION_FIX_2026-11-05.md)。走行・本番運転許可は未実装。
USBは`host-usb/1-monitor`で、[操作通信の実装案](MINIPC_USB_CONTROL_V1.md)の本番sessionとは区別する。

## 構成と出力

- Teensy 4.1中央基板。MOTOR_PWR_EN GPIO2、赤status GPIO8を起動/毎loopでLOW固定。HIGHにする経路なし。
- 駆動: CAN3 FD nominal1Mbps/data2Mbps/BRS、現駆動bench0.3.0-dev.1のSTATE64byteを受信。
- ODOM: Classic1Mbps。通常設定はCAN1。**今回の実機はユーザー指定でCAN2**、PlatformIO `central_usb_monitor_can2`を使用。
- CAN送信は駆動0x6A1〜3のJG1購読、ODOM0x6B4のOD2購読だけ。START/UPDATE/電流/運転許可は送らない。
- 購読はUSB CDC接続中のみ。JG1は既存bench上ではlink leaseも更新するが、出力許可ではない。運転sessionとは別の旧bench制約。
- ノードの既存JG1連番より大きい値が必要なため、中央だけ再起動すると再購読が遅れることがある。新しい本番handshakeで置換するまでの制約として記録する。

## USBフレーム

115200で開くUSB CDC。JSON1オブジェクト＋LF、入力最大768byte（LF除外）。全行の受信期限100ms。
過大行/NUL/期限切れは次のLFまで破棄して再同期。部分readを保持し、連結されたJSONや末尾の非空白を拒否。
版`v=1`、`request`は非ゼロ16桁小文字hex。未知type/field、型/範囲違いは固定codeでerror返信。

| type | 内容 |
|---|---|
| `hello` | protocol/firmware/build/capability/selftest/sensor_canを返信。motion_capable=false |
| `monitor_reset` | 観測streamの失効ラッチ/組立を明示初期化。任意subscription_afterで既知のJG1連番より後へ再開（現在値未満/上限付近を拒否）。ノードreset/校正変更/運転許可ではない |
| `probe_open` | source_bootを指定し、診断用probe_tokenを受領 |
| `input_probe` | source_boot/probe_token/seq/age_ms、connected/r1/options/circle/neutral、vx_mps/vy_mps/omega_rad_sを検査して応答。入力の観測だけ |
| `stop` | 診断probeを閉じ、出力禁止の継続を返信 |
| `input/start/config/mode` | OUTPUT_DISABLEDで拒否 |

例: `{"v":1,"type":"hello","request":"0000000000000001"}`

probeのsource/seq/tokenは非ゼロ16桁hex。連番は単調増加。重複/旧tokenを拒否、入力ageが150ms以上/connected=falseは失効。
失効後はprobe_openで新tokenを要求。tokenは診断用途の起動内カウンターで、再起動一意の本番認証/sessionとして使用しない。
入力速度の診断範囲は各並進±1.5m/s・旋回±4rad/s。neutral=trueまたはR1=falseなのに速度非ゼロなら拒否。
Options/○の値を観測してもこの版は運転状態を遷移させない。

## 状態とログ

- `drive_state`各輪50Hz: boot/sequence、fresh/age、参照元sample flags/validity/errors、実測steer rad/rad/s、wheel rad/s、motor rotor rpm。
- `odom_state`50Hz: CRC付き分割poseを再構成し、m/rad/m/s/rad/sへ換算。センサー軸IMUとwheel odomの融合は行わない。
- 開発版dev.5の `odom_state` は採用済みF405ヘッダの `capture_us`（小文字16桁hex、F405時計のµs）、`frame_epoch`、`config_revision` を含む。未取得時はnull、期限切れは最後の観測のメタデータを保持する。ホスト受信時刻も記録し、同じboot・世代・連番の重複表示は初回のみを採用する。
- `central_state`10Hz: power pin、自己test、CANエラーカウンター/受信異常、USB drop/errors、各sensor kindのfresh/連番/組立エラー、probe観測値。
- pose/IMU/health/raw/qualityの各fragmentを受信・CRC/連番検査。初版のUSB観測値はpose中心、他kindは受信品質の表示。200Hz IDENT/電流全履歴のUSB転送は未実装。
- 未取得/期限切れ/invalidはnull。motor未接続のinvalidを0rpmへ置換しない。sample flags等は最後のsample情報として表示。
- freshnessは一度失効したら同一bootで自動復帰させず、monitor_resetで診断用の観測を再初期化する。運転の可否判定には使用しない。
- CAN受信は割込みで有限ringへ格納、foregroundで復号。USB送信も空き不足ならdrop計数し、制御出力を有効にしない。

## ホストツール

`pyserial`を導入したPC/mini PCから:

```text
python tools/usb/teensy_monitor.py --port /dev/ttyACM0 --output monitor.jsonl --seconds 30
```

Windows実機はCOM10。`--self-test`は不正値/分割/再送/期限/診断入力を試験し、`--require-nodes`で駆動3枚とODOMのfresh受信を要求する。
開始/入力の拒否確認用fixtureも送るが、受理されるのはinput_probeだけ。ログには送信hex、受信JSON、host時計を保存。
Windows CDCの最初のOUT競合に備え、ホストは接続直後に初期状態を読み、HELLOで応答を確認してから操作する。

実機結果は`firmware/PROGRESS.md`最新節、版付きHEX/ELF/source/config/hashは`output/firmware/releases/`を参照。
