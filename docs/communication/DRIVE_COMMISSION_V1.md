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
