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

## 2026-11-06 Teensy経由の原点設定（dev.18）

状態: 実装・中央/駆動ビルド・host試験済み。今回の追加機能の実機書込み/原点保存は未実施。
通常のUSBモニターと`central_safety_bench_can2`の両方へ追加。後者には従来の有限コイルbenchがあるが、
原点操作時はGPIO2/8 LOW・coil inactiveを必須とし、その中央起動中はコイルARMも禁止する。
既存の冒頭「LOW固定/購読のみ」は初版の範囲であり、dev.18では以下の限定校正RPCを追加する。

USBは同じv/type/request・未知field/型拒否を維持。

| type | 追加field/動作 |
|---|---|
| `calibration_status` | `unit_id`=1..3。central_boot/node_boot（16桁hex）、ready/raw/info_flags、phase、結果・保存値・sequenceを返す。保存要求なし |
| `calibration_arm` | unit_id/central_boot/node_boot、jig_fixed=true、motor_power_off=true必須。中央/駆動のfresh情報と保存対応bitを検査し0x6B0+idを1回送信 |
| `calibration_commit` | ARMのfieldにarm_request（ARM時のrequest）を追加。対応ARM結果受領後、ARM開始から400ms未満だけ0x6C0+idを1回送信 |

phase: 0 idle / 1 ARM応答待ち / 2 armed / 3保存応答待ち / 4成功 / 5取消・失敗・結果不明。
USB ACKはCAN送信受付でありFlash保存成功ではない。phase4とRESULTのcode0・校正済み・試行消費済み・CRC正常を確認する。
結果の0x6F0+idは汎用raw CAN送信APIを設けず受信し、中央が待つ対象だけを処理する。

- 中央EEPROMの0..31byteを校正用boot世代に予約（16byte counter/inverse×2slot）。各中央起動で最新有効counter+1を反対slotへ書込み、読戻し一致後だけ校正capabilityを有効化。両slot消去済みなら初期化、不整合だけなら校正を禁止し、自動消去しない。電源断中の不完全記録は有効counterへ巻き戻して公開せず、次回起動で更新を完了してから公開する。1起動1書込みで、要求ごとには書かない。
- USB書込み要求は現在のcentral_boot一致と単調増加requestを要求し、別中央起動の古い要求を拒否。arm_requestとunit/node bootを照合する。中央は対象の同一node bootへのARM試行を1回に制限し、応答不明時も再送しない。
- 対象のINFO/BOOTは300ms未満、STATEは50ms未満で対象boot一致/出力禁止、INFO bit2（保存対応）とbit0（前提成立）が必要。駆動側でも独立に前提を再検査する。
- USB切断/stop/monitor_reset/期限切れ/対象boot変化で保留を取消。古い要求を自動再送せず、結果不明時はFlash確認。`monitor_reset`では電源ロック・試行済みbootを解除しない。
- jitterやUSB応答欠落で結果不明となる場合がある。host試験は状態機械/再送拒否の確認であり、実機期限・Flash保持の合格ではない。

操作前にモーター用24V OFF、制御電源ON、対象ID/ジグ固定を確認する。CLIは既定が確認のみ:

```sh
.venv/bin/python tools/usb/teensy_calibrate.py --port <TeensyのCDC> --unit 3 \
  --output .local/firmware/tests/<作業ID>/inspect.jsonl
.venv/bin/python tools/usb/teensy_calibrate.py --port <TeensyのCDC> --unit 3 \
  --save-zero --jig-fixed --motor-power-off \
  --output .local/firmware/tests/<作業ID>/save.jsonl
```

出力ファイルは上書きしない。生ログ/原点/個体履歴は.local/、候補成果物はoutput/へ置く。
保存後はSWDでCRC/値を読み戻し、駆動だけ再起動してジグ0付近・CRC/sequence保持を確認する。
再起動後はCLIの確認modeで再購読できる。中央の既存購読counterは維持し、中央だけ再起動した場合は
既存の`monitor_reset.subscription_after`でノードの前回値より後へ進める必要がある。
## CAN3単独診断（2026-11-06）

状態: 診断専用 `central_can3_debug` を実装・ビルド・Teensyへ書込み済み。
本節は通常monitor/コイルbenchと別アプリ。USBはJSON要求でなく単文字要求を使う。
CAN3以外のCAN/LED/I2Cと、通常monitor/校正機能は起動しない。

- 実装: `central_firmware/bringup/can3_debug_main.cpp`。
- `l`: 内部FD+BRSループバック。0x6E4へDBGペイロード。内部試験時だけTDC無効。
- `e`: 外部FD+BRSでID1診断購読0x6A1/JG1。`c`/`f`: 0x6E4/DBGをClassic/FD-no-BRS送信。
- 各試験は明示USB要求から最大10秒、USB切断でも停止。`s`はソフト要求だけでなくHALT/Freezeでハード再送も停止。
- GPIO2/8はLOW固定。回転/設定/原点保存/電源許可要求は送らない。TX=GPIO31/RX=GPIO30、nominal1Mbps/data2Mbps。
- USBへ送受信数、MCR/CTRL1/CBT/FDCBT/FDCTRL/ECR/ESR1、共通clock、端子mux/daisyを出力。

実機dev.4: 内部61/61一致/ECR0、外部Classic/FD-no-BRS/FD+BRSはCANable受信0。
内部試験成功は外部端子/トランシーバの正常性を証明しない。初期dev.1はTDC有効のため内部試験不成立、dev.2以降で修正。
TDC無効化の根拠は[NXP FlexCAN LPB注意](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/nxp-designs%40tkb/678/1/S32G_RTD_MCAL_V1-HF04-Draft.pdf)。
レジスタ定義/端子設定はインストール済みTeensy frameworkのFlexCAN_T4ソースを照合。
端子mux中の`digitalRead(30)`は実測RXD電圧の代用にせず、テスターで確認する。
候補成果物 `output/firmware/releases/central-can3-debug-0.1.0-dev.4/`、個体ログは`.local/firmware/tests/2026-11-06_can3-debug/`。

## CAN2単独診断（2026-11-06）

`central_can2_debug`/can2-debug0.1.0-dev.1はCAN2のみClassic1Mbps、GPIO1=TX/GPIO0=RX。
GPIO2/8 LOW固定。USB `l`で内部loopback、`e`で0x6E4/DBG送信（0x6E5同内容echoを照合）、`s`でHALT/Freeze。
起動直後は停止、明示試験は最大5秒/USB切断でも停止し、ハード再送も止める。
CAN1/3・通常monitor/校正/LEDは起動しない。
実機内部20/20一致/ECR0、外部CANable直結は双方向未受信。端子muxとdaisyは読戻し済みだが外部端子/ソケット/トランシーバ正常を保証しない。
成果物 `output/firmware/releases/central-can2-debug-0.1.0-dev.1/`、個体ログ `.local/firmware/tests/2026-11-06_can2-debug/`。

CAN2診断dev.5では、CANコントローラをFreezeしたまま信号を調べる単文字要求を追加。
`g`はGPIO1のHIGH/LOWを2秒周期/最大30秒で切替（テスター用）、`r`はTX HIGH固定でGPIO0のCHANGEエッジを最大5秒計数、`p`は100msごと100usのTX LOWパルスとRXエッジ計数（最大5秒）。
これらはCAN2–CANable直結・他機器切離しで使用する生GPIO診断で、正規CANフレームではない。TCANのTXD dominant timeoutがあるため、gのLOWをCAN線のDC dominant保持とはみなさない。
停止/USB切断/期限ではTXをHIGHへ戻す。通常CAN l/eへ戻すとbus.beginでGPIO muxも戻す。
TXD切替はユーザー実測確認済み、RXエッジは外部/自己パルスとも未検出。GPIO計数はオシロ波形確認の代わりにはしない。
候補 `output/firmware/releases/central-can2-debug-0.1.0-dev.5/`。dev.3のGPIO HIGH初期化順不備はdev.4で修正、dev.3受信試行は除外。

## ODOM単独監視（2026-11-06、dev.20）

`central_odom_monitor`は負荷を減らす切分用。中央CAN1 Classic1MbpsのOD2購読0x6B4だけを送る。
CAN3を起動せず、LED/I2C/校正起動世代EEPROM/coilを無効化。USBはhello/monitor_reset/stopのみ受理し、他はODOM_MONITOR_ONLYで拒否する。
HELLO/状態のodom_only=true・can3_ready=falseを確認する。既存5kindのfragment/CRC codecを共用。
実機build9e3c5c58で拒否5種・自己診断0・motor_en0を確認、中央/ODOMのみの12秒試験は未受信。供給電圧を下げる試験ではなく、駆動側の給電負荷を外す試験。
成果物output/firmware/releases/central-usb-monitor-0.1.0-dev.20、個体ログ.local/firmware/tests/2026-11-06_odom-only/。

## I2C単独診断（2026-11-06）

`central_i2c_debug`/i2c-debug0.1.0-dev.1はWire I2C0 SDA18/SCL19/100kHzだけを起動する独立アプリ。
GPIO2/8 LOW固定、CAN/SPI/ODOM/LED/校正/通常USB monitorなし。
USB単文字pで0x45/0x44/0x41へaddress-only transactionを1回ずつ送りJSONにACK/statusを出す。センサー設定レジスタや原点には書かない。
実機で0x45 ACK3/3、0x44/0x41 NACK。ACKだけでセンサーID/電圧電流値/精度を検証済みとはしない。
候補output/firmware/releases/central-i2c-debug-0.1.0-dev.1、個体ログ.local/firmware/tests/2026-11-06_i2c-debug/。

### 全搭載3バスの限定診断（2026-11-06）
`central_all_bus_check` / `bringup/all_bus_check_main.cpp` は通常monitorと別の出力禁止census。CAN1=ODOM Classic1M、CAN2=LED Classic1M、CAN3=駆動FD1M/2M+BRS。USB `g` で最大15秒、`s`/USB切断/期限で停止。購読はOD2/JG1、LEDは既存LedSafetyLinkの停止表示のみ。GPIO2/8 LOW、校正・運転・EEPROM操作なし。JSONのbus/id/countは生受信件数でデータ完全性判定ではない。初期JG1 counter9000000を使うため継続再試験は同bootのcounter進行を維持する。候補と結果はfirmware/PROGRESS.md。
