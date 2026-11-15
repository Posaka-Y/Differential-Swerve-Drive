# 駆動基板 原点ジグ固定中の初版

更新2026-11-04 / FW0.1.0-dev.1 / purpose bench（commissioning）/ drive unit1（DIP設定）。
通信速度と状態wireは本番v2へ合わせる。運転許可・軌道追従・電流出力はまだ実装しない。
原点ジグで固定しモーター用電源OFF、制御電源のみで原点保存と通信を確認する版。

## 境界

- 中央FDCAN1: 標準11bit ISO CAN FD、nominal1Mbps/data2Mbps/BRS。8byte分割への代替は採用しない。
- C620 FDCAN2: Classic1Mbpsの受信/ACKのみ。アプリに電流指令/enable handlerなし。
- `DRIVE_JIG_MONITOR`ビルドではdriverのfdcan_sendもC620宛を拒否する。CAN ACKをアプリ出力許可と混同しない。
- 古いSET_ENABLE、軌道/COMMIT、設定コマンドで動作を開始しない。
- 本番PREPARE/READY/permissionと中央の全輪開始手順は未実装。central_boot/epoch=0、OUTPUT_PERMITTED=0。
- boot journalと校正ページはリンク領域から除外し、通常の書込みで保持。C620生IDを中央へ中継しない。

## 読取り

- AMT222A-V、SPI3、12bit/4096count。40sample（約200ms）の有効値が2count以内に収まったときだけjig安定とする。
- IDはPC6/7/8 pullup、ON=0を反転して1〜3。invalid IDに固定IDfallbackをしない。
- 正本[DATA_MODEL_V2.md](DATA_MODEL_V2.md)のDRIVE_STATE_V2を0x2B0+id、64byte、200Hzで配信。
- DRIVE_DIAG_V2は0x2D0+id、64byte、20Hz。全て明示LE codec、sample sequenceは新しいsnapshotごとに更新。
- 校正角は(raw-zero)から連続unwrap。速度・wheel rpm等は未算出ならINT32_MIN/validity0。
- C620 ID1/2の実rotor rpm/current/temperatureは受信したfresh値のみ表示。無給電の無応答を偽の0rpmにしない。
- 電池電圧未計測、制御電流指令は常に0、PI積分/制御周期は未実装としてinvalid。
- ESTOP ID0x010はClassic/FDの合法data frameで表示ラッチ。モーターへの出力経路は元からない。

## 非周期commissioning要求（本番handshakeとは別）

全て標準ID、FD/BRS、8byte、LE。対象bootと一致する要求だけを受ける。保存前に状態/生値を読む。

| ID | 内容 |
|---|---|
| 0x6A0+id | 購読: `J G 1 01` + host sequence u32。最後の要求から500msだけ配信 |
| 0x6B0+id | ARM_SAVE: node_boot_id u64。安定rawを固定し、500msだけCOMMIT待ち |
| 0x6C0+id | COMMIT_SAVE: 同じnode_boot_id u64。安定条件/候補±1countを再確認して1回保存 |
| 0x6D0+id | INFO: build_tag u32、current_raw u16、id u8、flags u8（bit0安定/1校正済み） |
| 0x6E0+id | BOOT: node_boot_id u64 |
| 0x6F0+id | RESULT: saved_zero u16、current_raw u16、flags u8、result u8、calibration sequence u16 |

INFO/BOOTは100msごとに交互（各5Hz）。RESULT flags: bit0校正済み、1CRCerror、2page full、3armed、4保存試行消費済み。
result0=成功/ARM成立、1前提不成立/重複/別boot、2ARM失効/候補変化、3Flash保存失敗。
保存試行はFlash処理の前に消費し1起動1回。重複COMMIT/旧boot/ARM期限切れで追記しない。購読失効/送信errorでARMを破棄。
erase/clear endpointは設けない。Flash満杯/CRC異常では保存拒否、既存記録を保持。

このジグ専用イメージはC620 TX経路を持たず、機械ジグ固定・モーター電源OFFで使う。
従来の運転可能イメージのCALIB_SAVE_ZEROはfresh C620 feedback等を要求する仕様を維持し、本要求で迂回しない。
ジグ専用ではC620無給電を許す。feedbackが届いている場合は両motor出力軸1rpm相当（rotor19rpm）超を保存拒否する。
ジグが外れた機体で本要求を運転中の校正に使わない。通常の校正wireは本番handshake/設定RPCと統合する段階で設計する。

## 保存

- boot journal: 0x0807F000の2KiBに16byte record追記。最大128records、自動eraseなし。
- zero: 0x0807F800の2KiB、既存AMT2/version1/24byte CRC＋ZERO commit形式を使用。
- DBANK=1/Flash512KiBを確認。Flash data cacheはjig imageで無効化し、書込み直後のreadbackと校正scanをfreshにする。
- 全Flash524288byte退避後に書込み。校正後はresetし保存済みCRC/sequenceと0付近表示を確認。
- 実行selftestはv2 byte配置/invalid値、CRC、分割helper、jig window（定値/揺れ/失効/4095跨ぎ/不正sample）。

## CANable

旧canable2 gs_usb feature0xF3はFD非対応。公式normaldotcom/canable2-fw b158aa7へ更新しCDC/slcanへ変更。
WindowsはCDCのCOMポート（番号は環境依存）を使う。A0再送なし、S8 nominal1M、Y2 data2M。bus側が閉じた状態で設定する。
旧Flash128KiB退避、書込25296byte全readback一致。G474の出力禁止FD診断相手へ8/12/16/20/24/32/48/64byte各10回、80/80 FD/BRS/内容一致。
この結果は本番軌道制御や最大bus loadの合格ではない。PC USB protocolの違いはCAN wireの本番一致と分ける。

## 残件

本番boot/epoch handshake、軌道補間・C620局所制御との結合、中央側の運転許可、停止統合。
ジグを外してから速度/角度の符号と追従を検証する。現在版の保存/監視完了を実走検証済みと扱わない。

## 2026-11-06 継続校正：制御版＋Teensy経由（実装・ビルド済み、実機未検証）

`drive-closed-0.3.0-dev.4`にも同じARM/COMMIT/RESULTを実装。中央は
`central-usb-monitor-0.1.0-dev.18`からUSB専用要求をCAN3へ中継する。
制御版を使うため、以後の原点設定にcommission専用ファームへの交換を要求しない。
旧dev.3には保存endpointがない。今回ID1/2は更新していない。

- INFO flagsのbit2を「closed版の原点保存対応」に追加。bit0は現時点の保存前提成立、bit1は校正済み。既存commission版はbit2なしのまま。
- 停止中/発行電流0・AMT fresh10ms未満・5ms間隔40sample/195ms以上・幅2count以内、CRC正常/page空き、購読lease150ms未満、対象boot一致を要求。C620がfreshなら両rotor±19rpm以内。C620無給電を許すが、制御電源のみ・モーター用24V OFF・ジグ固定を作業前提とする。24V実測の代替にはしない。
- ARM成立で駆動のSTART/UPDATE/制御設定を起動中ロックし、C620 TX保留を取消・以後のC620指令送信を停止。未給電C620のACK失敗で校正ARMを取消し続けることを避ける。このロックは失効/保存失敗でも自動解除しない。
- ARM窓500ms。重複ARMで延長せず取消。COMMITでは候補±1countを再確認し、Flash操作前に保存試行を消費する。1boot1保存試行、失敗も再試行しない。lease切れ/中央CAN error/STOPでARM取消。回転開始は原点ジグ取外し後の明示的な再起動・別工程。
- boot journal/原点pageの配置・CRC/24byteレコードは従来どおり。原点再保存は空きslotへ追記し、自動消去しない。page満杯/CRC異常は拒否する。

USB要求・CLI・中央の電源ロックは[Teensyモニター仕様](TEENSY_USB_MONITOR_V1.md#2026-11-06-teensy経由の原点設定dev18)を参照。
保存成功応答・Flash読戻し・再起動後原点保持は別々に検証して個体台帳へ残す。

### 2026-11-07 現3バス搭載機での校正用中央
`central_calibration_monitor`はCAN1 ODOM/CAN3駆動を使い、LED送信を無効化した出力禁止env。現LED接続先CAN2への通常表示監視は別工程。候補中央dev.21でID3へのboot-bound保存1回、Flash CRC読戻し、SWD再起動後の原点保持まで確認。個体値/Flashは.local/、結果入口はfirmware/PROGRESS.md。
