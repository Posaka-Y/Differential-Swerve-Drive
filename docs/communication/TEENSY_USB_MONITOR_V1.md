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

## 2026-11-06 I2C応答診断（dev.5）

Matek I2C-INA-BM接続確認用に`i2c_probe`（v/type/requestのみ）を追加。
I2C0 SDA18/SCL19、100kHzで0x45/0x44/0x41へaddress-only transactionを行い、
`results`へdecimal address、Wireのstatus、ackを返す。センサーのレジスター設定は変更しない。
ACKはそのaddressに機器が応答した証拠で、型番識別や電圧/電流精度の確認ではない。
GPIO2/8 LOW固定、本番運転は引き続き禁止。実機結果はfirmware/PROGRESS.mdを参照。

ホストでは`tools/usb/teensy_monitor.py --port <port> --output <local-log.jsonl> --seconds 2 --i2c-probe`で一度だけ実行し、summaryの`i2c_probe`へ結果を保存する。

## 2026-11-06 電源読取りとLED応答診断（dev.6）

- `power_read`（v/type/requestのみ）: 0x45のTI manufacturer 0x3E/device 0x3FでINA228/INA238を識別し、CONFIG 0x00/ADC_CONFIG 0x01/VSHUNT 0x04/VBUS 0x05を読む。register pointer以外の書込みはせず、設定/校正は変更しない。
- ホスト`--power-read`は生値と換算値をsummaryへ保存。INA228は24bit上位20bit（shunt signed）、VBUS 195.3125µV/LSB、VSHUNT 312.5/78.125nV/LSB。INA238は16bit、VBUS 3.125mV/LSB、VSHUNT 5/1.25µV/LSB。CONFIG.ADCRANGEで選択し、I=VSHUNT/公称200µΩで計算する。既知device・読取り成功・bus/shunt両方の連続変換modeのみvalid。実機校正/測定精度確認済みとは扱わない。別時点registerの読取りで同期snapshotではない。
- **同一addressのMatekを2台接続したまま測定しない。** 2026-11-06はユーザーが2台目I2Cを外して単体化。2台目のaddress変更はTODOを維持。
- `led_probe`（v/type/requestのみ）/ホスト`--led-probe`: 設定されたsensor Classic CANへ0x626 OPENを1回送る。0x696 CHALLENGEのnonce一致を500ms以内に確認しseenを返す。BIND/STATE/EVENTは送らず、表示変更/運転許可なし。電源投入ごとの診断nonceで、本番認証/sessionではない。
- 実機LEDはユーザー訂正で**CAN2**。CAN3にLEDをつないだ前提は撤回。現Classic1M設定でnode6応答を確認。CHALLENGEだけではFW build/表示/長時間の動作合格ではない。

換算根拠: [TI INA228 datasheet](https://www.ti.com/lit/ds/symlink/ina228.pdf)、[TI INA238 datasheet](https://www.ti.com/lit/ds/symlink/ina238.pdf)。シャント公称値は[Matek I2C-INA-BM](https://www.mateksys.com/?portfolio=i2c-ina-bm)。

## 2026-11-06 LED非常停止表示試験（dev.7）

`led_estop_display`（v/type/requestのみ、ホスト`--led-estop-display`）を明示要求時だけ実行する。
LEDのOPEN→CHALLENGE一致→BIND→STATE(sequence1/ESTOPのみ/battery unknown)をClassic CANへ送る。
STATUSの版/session/sequence/active12/ESTOP latchを確認してconfirmedを返す（要求から1s期限）。
自動再送/解除要求/EVENTはなし。LEDは通信途絶後も非常停止表示を保持する。
モーター出力はGPIO2/8 LOW固定を維持し、LED表示の通信試験を物理非常停止回路の検証としない。
2026-11-06 CAN2/node6でconfirmed=trueを確認。赤2連点滅（ON100/OFF100/ON100/OFF700ms）の目視はユーザー確認待ち。

## 2026-11-06 物理非常停止とLED自動連携・コイル試験（dev.8/9）

LEDは`LedSafetyLink`の単一送信元へ移行。旧`led_probe`/`led_estop_display`はAUTOMATIC_LED_OWNERで拒否する。
Teensy pin3 `ESTOP_LOOP_OK_N`はLOW=NCループ成立、HIGH=開放。開放を検出すると割込みでGPIO2/8をLOWへ落とし、foregroundでもコイル試験を停止、LEDへESTOPのSTATEを20Hzで送る。
接点復帰のみではLEDのESTOP latchもコイル許可も復帰させない。起動時もLEDはlatch状態、明示コイル開始の受理時だけLED latchを解除する。USB切断後もLED通信は中央で継続。LED通信断/再接続でESTOP latchを失わない。

`central_safety_bench_can2`だけはMONITOR_COIL_BENCH=1で、purpose=coil_only_bench。
GPIO2は固定LOWではなく、既存CoilBenchによる明示要求の**1起動1回・最大10秒**の励磁許可。回転指令/本番INPUT/STARTは引き続き拒否。
USB `coil_heartbeat`/`coil_arm`/`coil_stop`はv/type/requestのみ。requestはこのboot内で単調増加、再送を拒否。正常ループ100ms/USB接続/heartbeat age<150ms/selftest0/電源fault入力正常を開始条件とする。拒否armも消費し予約しない。
非常停止/heartbeat150ms/USB切断/電源fault/stop/10秒期限でOFF、一度OFFになれば復旧だけで再励磁しない。
`output_permitted=false`とmotion_capable=falseは駆動回転の禁止を示す。**このpurposeではmotor_en=1があり得る**。
通常MonitorClientはHIGHを拒否し、明示試験`tools/usb/teensy_coil_test.py`だけ許容する。

pin9はPWR_USB_FAULT_N(U102)、pin32はPWR_5V_FAULT_N(U101)。dev.9では停止時の`coil_fault_bits`（bit0=USB、bit1=外部5V、bit2=selftest）と`coil_fault_at_ms`を保存する。
2026-11-06はユーザー確認でロジックUSB給電のみ。2回の励磁試験で非常停止入力の開放より先に電源faultで停止。dev.9ではpin9 LOWを11537ms、pin3 HIGHを13804msの周期状態で観測。FAULT入力LOWは電源断の実測証拠ではない。先行する監視入力の原因は未解決、励磁中非常停止遮断試験は合格扱いにしない。
正常ループからの非常停止押下によるLED active12と、解除後の再励磁なしは確認済み（dev.8）。ユーザーが表示/動作を確認した旨を報告。
次はUSB/5Vレールとpin9の過渡確認、励磁中の非常停止遮断再試験。その後に足回りを試す。本番運転許可/session/駆動3台統合をこのcoil benchで代替しない。

FAULT意味の根拠: [TI TPS25947 datasheet Table7-3](https://www.ti.com/lit/ds/symlink/tps25947.pdf)。pin9 LOWだけでは過電流/逆流防止/発熱/監視線ノイズを区別できない。

## 2026-11-06 USB監視短パルスの記録・中央OFF時の赤表示（dev.10〜12）

- dev.10でpin9のLOWパルス幅を割込みで記録し、14µsの完了パルスを観測。dev.11/12で最大31µs/28µsを観測。信号変化の物理原因（eFuse応答/ノイズ等）は未確定。
- dev.11以降、USB eFuseの監視入力pin9だけは**LOWが連続1ms以上**をソフト停止条件とする。完了した1ms以上のパルスも最大幅を保持して停止し、USB heartbeat150msと区別する。短パルスもedges/width/max_widthへ保存。1msは診断bench用の暫定qualification値で、本番電源過渡の合格基準ではない。eFuse自身の保護動作を無効化するものではない。
- pin3非常停止は割込み即OFFを維持。pin32外部5V faultもqualificationなし。host試験で999/1000µs、短パルス、終了済み長パルス、時計wrapを確認。
- dev.11/12でコンタクタ許可を100ms状態100sample（約10秒）維持し、理由3（最大時間）でOFF。持続USB faultなし。励磁中の物理非常停止押下での遮断再試験は依然別工程。
- **dev.12ユーザー指定:** Teensyによるコイル許可ON→OFF（host停止/最大時間/通信断/電源異常を含む）でも、物理非常停止と同じ赤2連点滅をlatchする。明示開始受理まで保持。host試験と10秒時間切れ→LED active12で確認。赤表示は停止表示を兼ね、物理非常停止ボタンが押されたときだけの識別ではない。
- 駆動の診断購読は過去JG1連番より後へ進める必要がある。dev.12では`monitor_reset(subscription_after=50000)`で再購読し、駆動ID1のC620 ID1/2両feedback取得（停止0rpm）。以後の再起動ではこのhigh-water markを考慮する。snapshotだけから現在電源OFF時のnullをID不良としない。

## 2026-11-06 CAN3受信IDの診断記録（dev.13）

標準IDを広く受けるMB0を追加。can3_censusを1秒周期/8IDごとのページ（offset）で配信し、最大16個のIDについてid/count/len/fd/brs/first8_hexを記録する。17個目以降はoverflow計数。従来対象外のFDはunknown_fdで計数し、正常なIDENT等をbad_fdとしない。拡張IDや線上の不正frameをすべて観測する機器ではない。診断目的で受信範囲だけ変更し、駆動の送信whitelist/コイル条件は変更しない。

## 2026-11-06 C620 ID設定用の給電時間延長（dev.14）

ユーザー指定（10秒ではSET操作に短い、タイヤ浮上済み）で専用central_safety_bench_can2の最大励磁を300000ms（5分）へ延長。heartbeat150ms/非常停止即OFF/電源fault/明示停止/1boot1試行を維持、駆動回転許可なし。CoilBenchの旧呼出しは既定10000msのまま。
ホストteensy_coil_test.pyに--seconds1..300、--subscription-afterを追加。SIGINTでもfinallyでcoil_stopを送り、ログを保存する。停止後は試行消費済みなので、次の明示試行には中央再起動が必要。SET設定は保存待ち後に電源OFF/再投入し、feedbackを確認する。

## 最終保存版 dev.15（2026-11-06）

ユーザー指定により、非常停止入力pin3を含むGPIO6789 IRQをNVIC priority0へ設定。実機のestop_irq_priority=0を読戻し確認。ISRはGPIO2/8をLOWにし、表示/CAN/USB処理を待たない。LEDへの停止表示配信は別のforeground処理であり、通信異常やLED側clock停止でも表示を保証するものではない。
本版は書込み済みだが、LED CAN/clockの異常と発熱、後のID3への接触/スパークがあり、運転可能な完成版として扱わない。再開前の現物状態はfirmware/PROGRESS.mdの最優先節を確認する。
