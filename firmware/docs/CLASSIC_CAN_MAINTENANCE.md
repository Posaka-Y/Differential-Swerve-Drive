# 中央V2 USB経由のClassic CAN更新

2026-12-13、動力24 Vを物理切断した整備試験。走行ランナーと他のシリアル利用を止める。センサーCANはJ401、Classic 1 Mbps。中央USBは1台に限定。ローダー導入済みならUSB配信だけを使う。共通イメージ・UID照合・CRCは信頼した整備バス向けで、署名認証や耐ロールバックは含まない。

**現在の配布先**　12/13後半に中央8506565fとLED dev7（cbd9aac1）へ移行した。下記dev5とa2e11ebdは初回導入時の版。日常のLED配信は[共通表示対応キットと手順](CAN_UPDATE_WAVE.md)を使用する。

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

## LED F303K8

12/13に実機で旧dev4（4b199493）からdev5（79f7e366）へ移行した。LEDテープは従来の12区画、profile 2。通常指令と更新を分け、J401の標準ID 0x6B6で要求、0x6D6で応答する。中央は `led-update` 中もLEDの通常接続を維持し、OD2の購読を止める。更新後に0x6A6のタグとprofile、0x686の表示15（電源OFF）、同じセッションで進む受信番号と接続・鮮度を確認する。LEDには永続起動番号がない。外観は別途目視する。

| 先頭 | 用途 |
|---|---|
| 0x08000000 | 先頭4ページ、ローダー8 KiB |
| 0x08002000 | ページ4〜7、LED専用アプリ最大8 KiB |
| 0x08004000 | ページ8〜30、予約。更新しない |
| 0x0800F800 | 最終ページ、サイズ・CRC32・有効印DSDLED01 |

```bash
ROBOT="$HOME/Desktop/Differential-Swerve-Drive"
PY="$ROBOT/.venv/bin/python"
REL=firmware/releases/led-can-tape-dev7
(cd "$REL" && sha256sum -c SHA256SUMS)
"$PY" tools/linux/led_can_update.py "$REL" --robot-root "$ROBOT" --motor-power-off
# 書込み時だけ、初回ローダー導入の個体記録を指定する
"$PY" tools/linux/led_can_update.py "$REL" --robot-root "$ROBOT" --motor-power-off --install-from ../records/led
```

初回のみ `led_can_swd.py` を使い、UID指定なしで全64 KiBを退避する。既知dev4と空き領域を照合し、再度 `--install-uid` で対象を指定すると、先頭8 KiBだけを書き、全域照合後に起動する。続いてUSBからアプリを配信する。復旧時は `--restore-from` で同じ導入記録を検査し、実際に戻す時だけ `--restore-uid` を加える。先頭8 KiBだけを戻しhaltで止まる。ページ構成は[ST RM0316](https://www.st.com/resource/en/reference_manual/dm00043574-stm32f303xbcde-stm32f303x68-stm32f328x8-stm32f358xc-stm32f398xe-advanced-armbased-mcus-stmicroelectronics.pdf)を参照。

## 運用と中断時の復帰

- mini PCでは `$ROBOT/.local/firmware/classic-can-20261213/classic-can-kit` で `sha256sum -c SHA256SUMS` を実行する。個体記録はキット外。LED・ODOMともに `--install-from ../records/led` または `--install-from ../records/odom` を指定すると、個体UIDの転記を省ける。導入記録、対象ローダー、導入後の全域読戻しのSHA-256を照合する。オプションなしでは識別情報だけを読む。
- `BOOT` は照合済みUIDでアプリからローダーへ入る。通常起動の窓は1.2秒。アプリが応答しないときは、USB配信の開始から8秒の再試行中に対象ロジックだけを再起動してローダーを捕捉する。中央側の接続が落ちたら改めて配信する。
- `BEGN` 後、送信が止まっても常駐ローダーは待機し続ける。同じ対象に最初から再配信できる。書込み前ならロジック再起動で元のアプリへ戻る。書込み中断で有効印がない場合はローダー待機となる。手動の全消去を避ける。
- `--restore-from` だけを指定したSWDコマンドは両機種ともオフライン照合だけを行う。復元した旧アプリの運転状態やカウントは巻き戻らない。旧版復元後は移設アプリが残るため、空き領域照合を通らない状態で再導入を強行しない。
- 中央は配信先の変更を受けた場合も整備を終了する。オドメトリ、LED、駆動は1基ずつ切り替えて実行する。電源OFFは実機側でも確認する。モーターを動かす試験はこの手順に含まない。

## 再現ビルド

配備したアプリはARM GCC 13.2.1。状態の正本は各リリースのmanifest。共通ヘッダが更新されるとタグは変わるため、再現時は各リリースのsource_commitを使う。LEDは `-DLED_CAN_MAINTENANCE=ON` で `led_boot_f303.elf` と `led_can_f303.elf` をビルドする。ODOMとLEDのビルドはNinja、CMakeのbuild type指定なし。中央V2は `firmware/central_odom_relay/build.sh` にcmsis-core、cmsis-g4、tinyusbを含むディレクトリを渡す。既存の12/11修正にJ401中継と受信処理の変更を重ねる。検証済みバイナリのSHA-256先頭は a2e11ebd。
