# 中央V2 USB経由のClassic CAN更新

2026-12-13、動力24 Vを物理切断した整備試験。走行ランナーと他のシリアル利用を止める。センサーCANはJ401、Classic 1 Mbps。中央USBは1台に限定。ローダー導入済みならUSB配信だけを使う。共通イメージ・UID照合・CRCは信頼した整備バス向けで、署名認証や耐ロールバックは含まない。

## ODOM F405RG

旧版は台帳dev8より新しい12/2配備のdev9（6cdf7b4e、03a71f0）。その自動再送と購読期限処理を継承。dev10はconfig5、アプリ5da344d6。更新・再起動で姿勢・カウント・バイアス推定などのRAM状態は初期化される。測定は再初期化後の新しい起動世代で開始する。実機は導入済み。

```bash
ROBOT="$HOME/Desktop/Differential-Swerve-Drive"
PY="$ROBOT/.venv/bin/python"
REL=firmware/releases/odom-can-dev10
(cd "$REL" && sha256sum -c SHA256SUMS)
# まず読み取りのみ。起動世代、タグ、設定5、IMU、自己診断を確認。
"$PY" tools/linux/odom_can_update.py "$REL" --robot-root "$ROBOT" --motor-power-off
# 初回導入記録のUID。メモリ順の24桁。
read -r -p 'ODOM UID: ' ODOM_UID
"$PY" tools/linux/odom_can_update.py "$REL" --robot-root "$ROBOT" --motor-power-off --install-uid "$ODOM_UID"
```

初回だけは `tools/linux/odom_can_swd.py` を同じ引数で使う。UID指定なしでSWD全域退避、`--install-uid` で同一UIDと既知dev9・空き領域を照合後にsector 0だけ導入する。直後はローダー待機なので上のUSB配信を実行する。バックアップとログはROBOTの `.local/firmware/deployments/` にある。旧版復旧時は同じSWDツールに `--restore-from 導入時ディレクトリ --restore-uid 退避UID` を指定。先頭16 KiBだけ復元してhaltのまま終了する。復旧は実機未試験。

| 領域 | 開始 | 用途 |
|---|---|---|
| sector 0 | 0x08000000 | 16 KiBローダー |
| sector 3 | 0x0800C000 | サイズ、CRC32、有効印DSDODM01 |
| sector 4 | 0x08010000 | 最大64 KiBのODOM専用アプリ |
| sector 11 | 0x080E0000 | 起動履歴。アプリ起動時16 Bずつ追記、更新では消去しない |

全イメージをRAMで照合してから有効印を消し、アプリ消去・書込み・読戻し・有効印確定の順。中断時に自動で旧版には戻らない。ローダー待機中は同一個体へのUSB配信を先頭からやり直す。通常起動の待受は1.2秒。Flash構成は[ST RM0090](https://www.st.com/resource/en/reference_manual/dm00031020-stm32f405-407xx-and-stm32f415-417xx-reference-manual-stmicroelectronics.pdf)参照。

## 中央と通信

中央は12/11のIMU・I²C修正版をバイト一致で再構成した上で、[ビルド手順](../central_odom_relay/build.sh)の差分を適用。アプリの初回更新だけUSB DFU、先頭32 KiBを書換えて512 KiB全域を照合。動力OFF・idleから `odom-update` で入り、`ou-keep` の期限は1200 ms。整備中に走行・電源コマンドは受けない。異常や切断後は明示的にやり直す。

J401の0x6B4にUPD1、0x6D4にUPA1。各32 BにCRC32下位24 bitをリトルエンディアンで付加、先頭0xE0〜E4と7 Bずつの5フレームで送る。中央USBは `ou ` と35 Bの小文字hex。既存のOD2購読と分離。セッション、UID、転送オフセット、イメージ照合は駆動と共通。起動判定は0x6C4の版・IMU・自己診断に加え、0x304と0x314の世代一致。ファームは `-DODOM_CAN_MAINTENANCE=ON` で `odom_boot_f405.elf` と `odom_can_f405.elf` をビルドする。
