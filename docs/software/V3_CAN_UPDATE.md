# OB会　中央V3経由の駆動・測位CAN更新

**試験・判定変更前に必読**　[試験を進めるための判断方針](../testing/TEST_POLICY.md)。

<a id="drive-r8-h10j4b"></a>
## 2026-12-25　駆動 R8 と中央 H10J4B-R8（未書込み）

[比較・検証範囲](../../output/sim-review/r8-20261225/README.md)。以下は作業例で実行していない。既存の V3 環境へ転送する差分は [駆動 R8](../../firmware/releases/drive-v3-can-20261225-r8/manifest.json)・[中央 H10J4B-R8](../../firmware/releases/central-v3-can-relay-20261225-yaw6r8fifo-h10j4b/manifest.json) の各フォルダ全体、`tools/firmware_v3/{images.py,__main__.py}` と `tools/linux/trench_field.py`。現地に [駆動 R7](../../firmware/releases/drive-v3-can-20261224-r7/manifest.json)・[中央 H10J4B](../../firmware/releases/central-v3-can-relay-20261225-yaw6r7fifo-h10j4b/manifest.json) の両フォルダも保持する。測位 `e081dc9c` は変更しない。

24 V 物理遮断、コイル OFF、ポート解放と個体記録を現地確認し、中央が `f8d8338b` のときに限り CAN 中継を使用する。`ROBOT` は個体記録のあるルート。例は ID 1、ID 2・3 も 1 台ずつ結果を確認する。各局で現行タグを照合し、失敗時は次局へ進まない。

```bash
args=(--robot-root "${ROBOT:?}" --unit 1 --motor-power-off --via-yaw6r7fifo-h10j4b)
python3 -m tools.firmware_v3 identify "${args[@]}" --expected 487973be
python3 -m tools.firmware_v3 install-yaw6r7-r8 "${args[@]}" --expected 487973be \
  --confirm-sha256 97fc9f7b68888730540fabdbf621a3c11f0927c8fe7b6f79220e6db442d3597e
python3 -m tools.firmware_v3 identify "${args[@]}" --expected 980fce1c
```

3 局の一致後、中央を [USB DFU](../../firmware/canonical/flash_central_dfu.sh) で `53ebb5b6` へ変更。全域読戻し・再列挙・無励磁点検で中央、駆動、測位の版を照合する。対応プロファイルは `yaw6r8fifo_h10j4b`。

**復旧時**は中央を先に `f8d8338b` へ戻す。同じ中継引数で R8 の局のみ次を実行し、駆動 3 局の `487973be` と旧プロファイル `yaw6r7fifo_h10j4b` を照合する。

```bash
python3 -m tools.firmware_v3 restore-yaw6r7-r7 "${args[@]}" --expected 980fce1c \
  --confirm-sha256 ba4af60beeb404ac434ca6d61d4fc4a6ede5ddd066d78351ee29ef27f39783c3
```

中断して常駐ローダー待機を確認した局だけ、同じ中継で `recover-yaw6r7-r8` に R8 の完全な SHA-256 を指定し、`--expected` を省く。復旧中断でも一度 R8 に戻して照合後、R7 復旧を行う。自動再開しない。

12/20の[駆動候補](../../firmware/canonical/README.md)は未配備。以下の保存版と再ビルド版では駆動タグ・中央の照合対象が異なる。保存版の再現には修正前の `cc91019` を使う。

2026-12-19。**中央V3中継r7・測位config8 r3を配備済み。** r6・r7への更新対象は中央のみ。通常通信の版照合（0xf）を確認。実走未実施。[実測結果](../../firmware/PROGRESS.md)

| 対象 | 実機の起動番号 | 配備版 | BIN長 | BIN SHA-256先頭 |
|---|---|---|---:|---|
| 中央G474 | 16 | [中継r7](../../firmware/releases/central-v3-can-relay-20261219-r7/manifest.json) `d5086c95` | 45,076 B | `4d89f8b18429` |
| 駆動G474 ID 1〜3 | 198、106、119 | [V3共通アプリ](../../firmware/releases/drive-v3-can-20261219/manifest.json) `3742ebea` | 12,168 B | `028e312f64a5` |
| 測位F405 ID 4 | 132 | [V3 config8 r3](../../firmware/releases/odom-v3-can-100hz-20261219-r3/manifest.json) `2106c41a` | 15,072 B | `a296b69fd494` |

`embedded_build_tag` はタグ欄をゼロにして求めたSHA-256の先頭8桁。書込みファイルの完全なハッシュは各manifestの `artifacts` と `SHA256SUMS` にある。実機版は[台帳](../../firmware/releases/CURRENT.json)とGit外の個体別記録を併用する。

<a id="r8-offline"></a>
## 未配備の候補　中央r8・測位r4

2026-12-19。リリースのソースは `700481f`、配布物は `f8c928e`。現物は上表のまま。駆動3枚の再生成結果は配備BINと一致する。上半身・LED・原点・ローダーの変更はない。

| 対象 | タグ | BIN長 | BIN全体のSHA-256 |
|---|---|---:|---|
| [中央G474 中継r8](../../firmware/releases/central-v3-can-relay-20261219-r8/manifest.json) | `add36648` | 45,536 B | `3f2cfdda8bd026ac217b10c478ceddd91690079a7e52679b0eb78ecb25180d43` |
| [測位F405 config8 r4](../../firmware/releases/odom-v3-can-100hz-20261219-r4/manifest.json) | `673182e2` | 15,524 B | `5c2b8e5f89b408802e4b707574688a4f1ecd48b12943103161a4d1c0fb95ddfb` |

候補は[送信失敗の処理と初回診断](../communication/CENTRAL_HOST_BOUNDARY_V3.md)を変更した。実機で仲裁負けが集中した理由や駆動24 V切断との因果は未確定。ログは保全済み。測位のCAN配線とロジック給電を現地確認し、動力を物理切断したまま、書込み対象と再起動の許可を確認してから移行する。点検FAIL中に運転や異常解除へ進まない。

1. mini PCの作業版を同期し、下記のファイル・個体記録の照合を行う。配備版のタグと起動状態を別に読む。異常の記録を保存する。
2. 移行する場合は中央r7を使ってID 4だけを先に切り替える。専用の `install-100hz-r4` は送信元r7、現在の測位r3、更新先r4の組合せに固定。下記の個別引数とr4のBIN全体のSHA-256が必要。r7のまま測位r4を `identify` で確認できるが、通常運転の版はまだ一致しない。
3. 測位の配信確認後に中央r8をUSB DFUの既存手順で照合・退避・更新し、全域読戻し、USBの再認識、タグと起動番号を確認する。r8では `identify --via-r8` で駆動3局と測位を個別照合。駆動の更新はしない。
4. 整備接続を閉じ、`bash tools/linux/ob_demo.sh check --candidate-r8 --verify-turn-handoff --seconds 180` で無励磁確認する。候補指定は点検専用。通常の点検と運転の既定は中央r7・測位r3。台帳、運転対象の版、試験記録は現物の照合後に更新する。
5. 復旧を別途行う場合、測位r4からr3への `restore-100hz-r3` にも現在版と戻し先の完全なハッシュの指定が必要。中央がr8のときだけ `--via-r8` を指定。通常運転には中央もr7との組合せに戻す。失敗時の自動再試行・自動復旧は行わない。

## mini PCの再開後に行うファイル確認

次はファイルだけを読む。ポートもCANも開かない。

```bash
cd "$HOME/Desktop/dsd-sync-20261216"
ROBOT="$HOME/Desktop/Differential-Swerve-Drive"
python3 -m tools.firmware_v3 verify --robot-root "$ROBOT"
```

中央r4・r7、下位配備版2種、復旧用5種、初回導入記録4台分はmini PCで照合済み。個体記録はGit外で保持する。候補の中央r8・測位r4を加えた11版の照合は開発PCで実施。mini PCは停止中で、候補の同期と個体別照合は未実施。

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
- ARM GCC 13.2.1で再生成して3候補とも一致。ホストCTest、実ローダーと新旧アプリのARM命令模擬、Python配信→C++中央→模擬CAN→実アプリ命令を確認。IDごとにDATA応答欠落、再送、再更新、旧版復帰を試験した。実機への配備結果は上記参照。物理電断、実走、Z保持は未確認。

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

現在のソースで生成する組合せは中央r8・測位r4。`test_odom_upgrade_arm.py` はr8経由の測位r4→r3を調べる。旧r7を同じツールチェーンで再現したディレクトリ（BINとsymbols）を `--r7-build` に指定すれば、配備BINとの完全一致を確認した上でr7経由のr3→r4も先に試験する。5枚のARM模擬からROS 2点検まで通すには[機器なしの再検証](../testing/V3_ROTATION_TRIAL.md)も参照する。
