# OB会　中央V3経由の駆動・測位CAN更新

2026-12-19。**中央V3中継r7・測位config8 r3を配備済み。** r6・r7への更新対象は中央のみ。通常通信の版照合（0xf）を確認。実走未実施。[実測結果](../../firmware/PROGRESS.md)

| 対象 | 実機の起動番号 | 配備版 | BIN長 | BIN SHA-256先頭 |
|---|---|---|---:|---|
| 中央G474 | 16 | [中継r7](../../firmware/releases/central-v3-can-relay-20261219-r7/manifest.json) `d5086c95` | 45,076 B | `4d89f8b18429` |
| 駆動G474 ID 1〜3 | 198、106、119 | [V3共通アプリ](../../firmware/releases/drive-v3-can-20261219/manifest.json) `3742ebea` | 12,168 B | `028e312f64a5` |
| 測位F405 ID 4 | 132 | [V3 config8 r3](../../firmware/releases/odom-v3-can-100hz-20261219-r3/manifest.json) `2106c41a` | 15,072 B | `a296b69fd494` |

`embedded_build_tag` はタグ欄をゼロにして求めたSHA-256の先頭8桁。書込みファイルの完全なハッシュは各manifestの `artifacts` と `SHA256SUMS` にある。実機版は[台帳](../../firmware/releases/CURRENT.json)とGit外の個体別記録を併用する。

<a id="r8-offline"></a>
<a id="r9-offline"></a>
## 未配備の中央r9と配備版での調査

[中央r9](../../firmware/releases/central-v3-can-relay-20261219-r9/manifest.json) `83d0083c`、46,164 B、BIN SHA-256先頭 `cbf54f5026fb`。ソース `2253760`、ARM GCC 13.2.1で再生成一致。駆動 `3742ebea` と測位r3 `2106c41a` を要求する。中央r8は過去の送信破棄で運転を禁止し、測位r4は連続失敗の模擬で破棄106件を防げなかった。**両版は書込み対象外**。既存BINは比較用に保存。測位の新規リリースなし。

- 次は中央r7・測位r3のまま、ブリッジと監視APIだけを起動したまま `python3 -m tools.dsd.record_power .local/firmware/tests/power.jsonl --api-port 8780` を別端末で実行する。起動は `ros2 run dsd_ros2 dsd_central_bridge --ros-args -p transport:=serial -p port:=/dev/dsd-central` と `ros2 run dsd_ros2 dsd_monitor_api`。`ob_demo.sh check` の監視APIは使わない。最初のFAILで終了し、異常の瞬間に記録が切れる。出力は毎回新しいファイルを指定。記録側はGETのみ。Enterで「切断」「接続」を交互に記録し、文字入力で任意の印、qで終了する。
- 測位診断は約250 ms周期。各増分をAPIで観測した時刻で、最寄りの印の前後各1秒と印なしに分ける。比較不能は `?`。中央時刻・各boot・LED鮮度・初回異常を照合し、CAN波形・ロジック電源の実測と突き合わせる。24 V操作との因果は未確定。
- 中央候補の配備と再起動は未実施。配備後の照合用 `check --candidate-r9 --verify-turn-handoff` は無励磁点検専用。通常の点検・運転対象と台帳は上表のまま。[判定と原点変更](../communication/CENTRAL_HOST_BOUNDARY_V3.md)

## mini PCの再開後に行うファイル確認

次はファイルだけを読む。ポートもCANも開かない。

```bash
cd "$HOME/Desktop/dsd-sync-20261216"
ROBOT="$HOME/Desktop/Differential-Swerve-Drive"
python3 -m tools.firmware_v3 verify --robot-root "$ROBOT"
```

中央r4・r7、下位配備版2種、復旧用5種、初回導入記録4台分はmini PCで照合済み。個体記録はGit外で保持する。中央r9と保存版を含む12版の照合は開発PCで実施。mini PCは停止中で、候補の同期と個体別照合は未実施。

## 配備済みの中央r7・測位r3に対する手順

1. モーター用24 Vの物理切断、コイル解放、停止回路、基板ロジックへの給電と対象個体を現地で確認する。走行・上半身ランナー、ROS 2ブリッジなど他のUSB所有者を止める。電池状態は別計測する。中央V3の電圧監視は未実装。
2. 中央は既に中継r7のため再書込みは不要。再配備時のみ [USB DFU](../../firmware/canonical/flash_central_dfu.sh) で、manifestのBIN全体のハッシュ `4d89f8b1…` と照合する。旧中継版 `11940922` は測位dev14の欠落により使用を終了した。
3. 操作ノードを起動する前に、上記の `verify` を再実行する。中継は起動後の運転世代0、動力OFF、停止回路とクロック正常、コイル指令と端子がともにLow、運転入力を一度も受けていないときだけ開く。STOPも運転入力に含む。中央の版と定数はツールがHELLOで照合する。旧中央はここで拒否する。
4. `python3 -m tools.firmware_v3 identify` で駆動ID 1、2、3、測位ID 4を**1台ずつ**照合する。共通引数は `--robot-root "$ROBOT" --unit 番号 --motor-power-off --expected 現在のタグ`。駆動は同一起動世代のHELLO・連番の進行・AMT・校正・出力とモーター返信なし、測位はIDENT、起動世代、配信とIMUを確認する。識別だけではアプリをリセットしない。
5. 対象が一致したものだけを `install` で更新する。上記の個別引数に `--confirm-sha256` と対象アプリの完全なSHA-256を加える。駆動は同じBINを使い、個体記録は各IDに対応させる。実機側は宛先とUID、ホストはローダーの応答とUIDを照合してから転送する。駆動は起動・C620受信後500 ms以内のBOOTを拒否する。ホストは旧版照合後も550 ms以上静穏を監視する。
6. `flash_verified` のCRCと `application_hello` のタグ・新しい起動番号・実データを両方確認する。測位V3は起動直後のバイアス確定を待ち、XY・YAW・IMU・WHEELSの有効な組を2回以上確認する。ログは `$ROBOT/.local/firmware/deployments/v3-can-*/events.jsonl`。結果と配備台帳は実測後に更新する。
7. 全4台を新タグで再照合した後、配信ツールを閉じ、単一ブリッジと監視APIに切り替える。`python3 -m tools.dsd preflight --expected-build 0xd5086c95` で動力OFF・同期・版・測位・舵角を確認する。V3移行後は `peer_mask=0xf` を確認済み。上半身は別系統で確認する。**この手順ではARMしない。** [OB会の残作業](OB_DEMO_HANDOFF.md)に従う。

### r4からr5への移行記録と復旧

旧測位稼働中の異常が新中央に残らないよう、当時の中央r4で測位をr2からr3へ更新した後、中央をr5にした。移行用の `--via-r4` は旧中央のタグを固定し、ID 4のr2・r3の照合とr2からr3への更新だけを扱う。版が揃うまでは測位が通常通信の照合対象から外れる。運転不可。中央r5以降ではこの引数を使わない。

測位config8 r2への復帰は `restore-100hz-r2` と対応するBINのハッシュを指定する。通常運転の組合せは中央r4となる。

測位config8の初版への復帰には `restore-100hz-r1` と当該版のハッシュを使用し、通常運転の版照合には対応する中央r3が必要。測位config7への復帰は `restore-50hz` と保存版のハッシュを指定する。通常運転には中央側もconfig7に対応する中継r2が必要。未配備の試験用バイナリは使わない。

- 指令混在、宛先・起動番号・UID・タグの不一致、期限切れ、異常はその場で止める。未照合の別個体への転送、走行の自動再開、自動ロールバックはしない。書込み中は状態表示13を使用する。ランプだけで成否を判定しない。
- 旧版復帰は新アプリのタグを確認した上で `restore` と旧版アプリのSHA-256を指定する。常駐ローダー待機中なら、現在版を推測せず `recover-v3` または `recover-legacy` を明示する。この2操作はBOOTを送らずローダーのINFOとUID一致を要求する。全消去や汎用SWD書込みは行わない。
- 測位V3がIMU初期化失敗を申告して通常配信できないときだけ、`restore-faulted-odom` を用意した。ID 4、既知のV3タグ、config7、異常申告、非ゼロ起動番号、UID、旧版のハッシュが必要。復帰後もIMUや配信が異常なら正常扱いにしない。
- 駆動の通信・原点・C620異常を更新で直そうとしない。通常運転と中継が混ざった場合は指令元と電源を確認する。中央V3の既知正常版は [LED対応版](../../firmware/releases/central-v3-led-20261219/manifest.json)。退避を使う場合は元の全域SHA-256と個体を照合する。

## 配置と検証範囲

- 駆動は [V3用リンカ](../../firmware/linker/STM32G474RE_V3_CAN.ld) で `0x08040000` から64 KiB。dev16と同じ起動履歴2ページを使い、原点ページは保持する。更新時も既存ローダーと個体データを配信しない。共有バスでは自局の指令・更新だけを受ける。[ST RM0440](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=1982)
- 測位は [V3用リンカ](../../firmware/linker/STM32F405RG_V3_CAN.ld) のsector 4、`0x08010000` から64 KiB。VTORも同じ位置へ移す。sector 11の起動履歴を保持する。[ST RM0090](https://www.st.com/resource/en/reference_manual/rm0090-stm32f405-415-stm32f407-417-stm32f427-437-and-stm32f429-439-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=75)
- 通常の `canonical-arm/drive_v3_g474.bin` と `odom_v3_f405.bin` はFlash先頭配置で、導入済みローダーと重なる。配布対象は上表の専用BINのみ。CRCとUIDは信頼した整備バスでの誤配信検出用。
- 配備時の3版は当時のソースからARM GCC 13.2.1で再生成一致。ホストCTest、実ローダーと新旧アプリのARM命令模擬、Python配信→C++中央→模擬CAN→実アプリ命令を確認。IDごとにDATA応答欠落、再送、再更新、旧版復帰を試験した。実機への配備結果は上記参照。物理電断、実走、Z保持は未確認。

### 再現手順（開発PC）

中央r7のソースは `6d1ca15`、配布物は `233b74f`。測位config8 r3のソースは `5dbfd84`、配布物は `14f1a50`。r7でも測位・駆動は同じBINに再生成できる。USB依存ソースは [ビルドスクリプト](../../firmware/canonical/build_central_usb.sh) の固定版、ARM模擬はUnicorn 2を使う。

```bash
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j4
ctest --test-dir central_firmware/build/host --output-on-failure
bash firmware/canonical/build_all_arm.sh --can-apps
bash firmware/canonical/build_central_usb.sh "$DEPS" --can-relay
python3 firmware/scripts/package_v3_can.py
python3 -m unittest tools.firmware_v3.test_update
python3 firmware/scripts/test_central_rx_arm.py
python3 firmware/scripts/test_v3_can_arm.py
python3 firmware/scripts/test_odom_tx_arm.py
python3 firmware/scripts/test_v3_can_integration.py
python3 firmware/scripts/test_odom_upgrade_arm.py
python3 firmware/scripts/test_rotation_arm.py
```

現在のソースから収録する新候補は中央r9のみ。測位のビルド出力は診断用で配備r3と異なる。`test_odom_upgrade_arm.py` は仮想中央r9で保存版r4からr3への復旧経路を確認する。5枚のARM模擬からROS 2点検まで通すには[機器なしの再検証](../testing/V3_ROTATION_TRIAL.md)を参照する。
