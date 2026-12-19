# OB会　中央V3経由の駆動・測位CAN更新

2026-12-20 中央DEV1 `b02d6f6b`、駆動3台DEV2 `ce1d4f43`、測位DEV1 `7bb9b4a6`。浮上後の駆動異常表示ゼロ。停止期限・ID2実方向・2回目の始動は要確認。動力切断、接地走行なし。 [台帳](../../firmware/releases/CURRENT.json)を参照。下記の配備履歴は更新前のもの。

現行開発版の運転手順は[10行シート](../testing/V3_FIRST_MOTION.md)。以下のr10/r11配備記録や旧試験CLIは各版当時のもの。DEV1では中央を先に対応させ、同じ通信版・幾何の駆動または測位を個別に更新できる。停止、動力隔離、運転ホスト終了後、`--via-dev` に設置中央のタグ（16進）を指定して別の整備接続を開く。照合・書込み用の個体、対象イメージ、ダイジェストの確認は従来どおり。開発版の配布物はこの変更に含まない。

開発用の `identify` と `install` は `--via-dev`、`--expected`、`--unit` で中央タグ・現在の対象タグ・局番を指定する。対象の登録だけを参照する。`install` の入力は `--dev-bin` で指定したCANローダー用BINで、`--confirm-sha256` による全体照合、役割・配置・互換番号の照合がある。更新用の動力隔離条件は変わらない。運転ホストは更新後に起動し直す。中央の再起動は不要。

2026-12-20。中央r10・駆動r2・測位r3を照合済み。24 V切断、無励磁。DualSense未接続で180秒点検は未実施。[実測結果](../../firmware/PROGRESS.md)

| 対象 | 実機の起動番号 | 配備版 | BIN長 | BIN SHA-256先頭 |
|---|---|---|---:|---|
| 中央G474 | 18 | [中継r10](../../firmware/releases/central-v3-can-relay-20261220-r10/manifest.json) `33bb37fb` | 46,504 B | `5899b5e92643` |
| 駆動G474 ID 1〜3 | 200、108、121 | [駆動r2](../../firmware/releases/drive-v3-can-20261220-r2/manifest.json) `ce277259` | 12,288 B | `98a8a1e52dfb` |
| 測位F405 ID 4 | 133 | [V3 config8 r3](../../firmware/releases/odom-v3-can-100hz-20261219-r3/manifest.json) `2106c41a` | 15,072 B | `a296b69fd494` |

`embedded_build_tag` はタグ欄をゼロにして求めたSHA-256の先頭8桁。書込みファイルの完全なハッシュは各manifestの `artifacts` と `SHA256SUMS` にある。実機版は[台帳](../../firmware/releases/CURRENT.json)とGit外の個体別記録を併用する。

<a id="r11-offline"></a>
## 2026-12-20　中央r11候補（未書込み）

[中央r11](../../firmware/releases/central-v3-can-relay-20261220-r11/manifest.json) はタグ `43881433`、46,520 B、BIN SHA-256 `5fd8f44cd849796db231116a00589a4642a42a677a46c98e580d61b319e59fc3`。駆動r2、測位r3を固定。ソース `481d8b3`、ARM GCC 13.2.1で2回生成し全バイト一致。駆動も配布済みr2と一致。

現地報告ではr10の給電確認でC620の最終返信開始が給電から約1.75秒、Readyの約230 ms後に理由4で停止。駆動r2は未許可のPREPAREを受信から2000 msで取り消す。給電確認は許可を出さず、Ready後300 msの観測中にこの期限に達した。

r11でも電源OFFでPREPAREし、全輪のboot・epoch・要求番号とREADYを照合してから給電する。[起動契約](../communication/OPERATION_AND_SIM_CONTRACT.md#自動handshake)を維持し、給電確認だけ給電開始と同じ制御周期に3台へ同じ世代のDISABLEを送る。駆動r2は準備を解除し、世代を保持して状態を送信する。観測中も起動番号と世代、エラー、鮮度を監視し、軌道・COMMIT・正の許可はゼロ。台上旋回・手動・軌道の開始順序、全体2000 ms、停止条件は変更なし。

### 中央だけを更新・復帰する手順

1. 現地承認後、動力24 Vを物理切断し、コイル解放・停止回路・個体・ロジック給電を確認。全USB所有者を閉じ、下記の `verify` で15版と4台分の個体記録を照合。中央r10と下位4台の版・起動番号を記録する。
2. [中央USB DFU](../../firmware/canonical/flash_central_dfu.sh) の通常書込みで `/dev/dsd-central` に [r11配布BIN](../../firmware/releases/central-v3-can-relay-20261220-r11/artifacts/central_v3_g474.bin) を指定する。`DSD_EXPECT_SHA256` は上記64桁。Git外の新規退避先を使い、512 KiBの読戻し一致と同一USB経路での再起動を確認。下位は書き換えない。
3. 無励磁のまま各IDに `python3 -m tools.firmware_v3 identify --via-r11 --robot-root "$ROBOT" --motor-power-off --unit ID --expected TAG`。ID 1〜3は `ce277259`、4は `2106c41a`。中央の新boot・タグと下位の照合後、中継を閉じて `bash tools/linux/ob_demo.sh check --candidate-r11 --verify-turn-handoff --seconds 180`。候補指定は点検専用。
4. 書込みと照合を実測記録し、台帳更新と併せて配備後専用の運転版切替コミットを取り込む。点検合格と各段階の現地承認後に限り、[旋回手順](../testing/V3_ROTATION_TRIAL.md)の `turn-power` → `turn-lift`。故障停止の「動力OFF確認済み」は新着の中央指令OFFと3台出力なしを示す。残留するC620返信は出力と区別する。故障は不合格、物理遮断は別途確認。
5. 不一致・中断時は動力隔離を保って終了し、自動再開しない。原因確認と承認後、同一個体へ上表のr10配布BINとr10の完全なSHA-256で通常DFU。中断して同じUSB経路でROM DFU待機を確認した場合だけ `--recover`。経路不明なら中止。読戻し・再起動・`identify --via-r10` を確認し、運転版を切替済みならr10に戻して無励磁で再点検。給電確認は再開しない。

### r11のオフライン検証

- [ホスト](../../central_firmware/tests/rotation_trial_test.cpp)と[5枚のARM模擬](../../firmware/scripts/test_c620_startup_arm.py)で各24条件。最終返信開始を給電から0、500、1000、1750、1900、2100 msに設定。U2は60 ms前、U3は20 ms前（最短0）。各条件で給電確認・台上旋回・手動・軌道の4種を試験。1900 msまで20件が開始し、2100 msの4件は開始受理から2000 msでコイルOFF、出力許可なし。ホストでPREPAREの伝搬を0にして両期限が同時に来る場合も追加確認。台上旋回は駆動故障優先でFault・コイルOFF、給電確認はStartTimeout・OFF。
- r10配布BINの1750 ms条件は給電から1770 msでReady、2000 msでFault・理由4・出力なし。r11は同条件の給電確認で開始受理から1775 msでReady表示、2175 msで正常OFF。起動余裕は単純差250 ms、4モードのReady表示では215〜225 ms、1900 ms条件で最小65 ms。各条件1回、仮想時計・合成センサー。実バス遅延や電流、機械の運動は未検証。
- 追加でU2だけ給電直後のDISABLEを欠落させると、1750 ms条件で理由4の故障停止・コイルOFF、許可と軌道は0。故障理由と元例外を併記し、試験は不合格のまま。
- 通常ARM 4ターゲット、PowerShell Debug、CTest 22/22、ARM模擬8本、ROS 2 80/80（localhost、domain 56）、候補指定の30秒無励磁再生は19 PASS・3 SKIP（CAN1負荷・全CAN欠落・独立IMU有効性）。toolsは410合格・3 SKIP。r10同様、旧依存の2ファイルとRC共有ライブラリを作業用に復元し、旧USB試験の参照先を作業コピーだけで `legacy_bringup` に修正。旧ランタイムの長距離2件と上半身の実記録1件は対象外。

<a id="r8-offline"></a>
<a id="r9-offline"></a>
<a id="r10-offline"></a>
## r10配備時の受動記録

[初動手順](../testing/V3_FIRST_MOTION.md)で判定する。運転は未承認。

| 候補 | タグ | BIN長 | BIN SHA-256 |
|---|---|---:|---|
| [駆動r2](../../firmware/releases/drive-v3-can-20261220-r2/manifest.json) ID 1〜3共通 | `ce277259` | 12,288 B | `98a8a1e52dfbbbe189f311ecbe560ada3846ff0a7ef779be5bc063c7345b11fd` |
| [中央r10](../../firmware/releases/central-v3-can-relay-20261220-r10/manifest.json) | `33bb37fb` | 46,504 B | `5899b5e926434064a58ba0f0fc0a4fe24d008a027a22ba5cfecc8d9040473406` |

駆動はV2実機の舵調整値。輪の摩擦先回しは未導入。中央はr9に舵反転のBounded制御（舵指令差は5 msごとに最大2.7°、待機解除後の輪速復帰は2000 rpm/s、5 msで最大10 rpm）を加え、駆動r2と測位r3だけを照合する。位置・方位追従ゲインはともに0。[中央r9](../../firmware/releases/central-v3-can-relay-20261219-r9/manifest.json) は未配備のままr10で置換え。r8は過去の送信破棄で運転禁止、測位r4は連続失敗の模擬で破棄106件を防げず、いずれも書込み対象外。測位は更新しない。

- 中央r10・測位r3でブリッジと監視APIだけを起動し、 `python3 -m tools.dsd.record_power .local/firmware/tests/power.jsonl --api-port 8780` を別端末で実行する。起動は `ros2 run dsd_ros2 dsd_central_bridge --ros-args -p transport:=serial -p port:=/dev/dsd-central -p ob_mode:=inspect` と `ros2 run dsd_ros2 dsd_monitor_api`。`ob_demo.sh check` の監視APIは使わない。最初のFAILで終了し、異常の瞬間に記録が切れる。出力は毎回新しいファイルを指定。記録側はGETのみ。Enterで「切断」「接続」を交互に記録し、文字入力で任意の印、qで終了する。
- 測位診断は約250 ms周期。各増分をAPIで観測した時刻で、最寄りの印の前後各1秒と印なしに分ける。比較不能は `?`。中央時刻・各boot・LED鮮度・初回異常を照合し、CAN波形・ロジック電源の実測と突き合わせる。24 V操作との因果は未確定。
- 通常の点検・運転はこの3版を照合する。点検は `check --verify-turn-handoff --seconds 180`。[判定と原点変更](../communication/CENTRAL_HOST_BOUNDARY_V3.md)

## mini PCの再開後に行うファイル確認

次はファイルだけを読む。ポートもCANも開かない。

```bash
cd "$HOME/Desktop/dsd-sync-20261216"
ROBOT="$HOME/Desktop/Differential-Swerve-Drive"
python3 -m tools.firmware_v3 verify --robot-root "$ROBOT"
```

中央r4・r7、下位配備版2種、復旧用5種、初回導入記録4台分はmini PCで照合済み。個体記録はGit外で保持する。中央r11候補と保存版を含む15版のファイル照合は開発PCで実施。実機ではr10経由で4台を再識別済み。

<a id="migration"></a>
## 移行済み（再実施不要）　r7経由で駆動3台を更新し、最後に中央をr10へ

1. 現地で動力24 Vの物理切断・コイル解放・停止回路・ロジック給電・対象個体を確認。ブリッジを含む全USB所有者を止め、上記の `verify` で14版と4台の個体記録を照合。中継には起動後の運転世代0、動力OFF、停止回路とクロック正常、コイル指令と端子ともLow、運転入力（STOPも含む）なしが必要。電池状態は別計測する。
2. 以下は `python3 -m tools.firmware_v3 操作 --robot-root "$ROBOT" --unit 番号 --motor-power-off` に各引数を追加する。中央は既定でr7に固定。まず `identify --expected 3742ebea` をID 1、2、3、`identify --expected 2106c41a` をID 4へ個別に行う。各bootとタグ、駆動は連番進行・AMT・校正・出力とモーター返信なし、測位はIDENT・配信・IMUを確認。照合だけではリセットしない。
3. **ID 1→2→3を1台ずつ** `install-drive-r2 --expected 3742ebea --confirm-sha256 駆動r2のBIN SHA-256全桁` で更新。各IDで550 ms以上静穏を確認後、宛先・ローダー応答・個体を照合して転送する。`flash_verified` のCRC、`application_hello` の新しいboot・タグと `identify --expected ce277259` の再読一致を待って次のIDへ進む。途中の通常通信は照合不足で運転不可。測位は触らない。
4. r7で新駆動3台と測位r3を再度 `identify`。全件一致して配信ツールを閉じてから、[中央USB DFU](../../firmware/canonical/flash_central_dfu.sh) の通常書込み手順で中央だけをr10へ。対象ポートは `/dev/dsd-central`、入力はr10の配布BIN、`DSD_EXPECT_SHA256` は上表の中央BINのSHA-256全桁。新しいGit外の退避先を使い、全域読戻し・同一ポートでの再起動を確認。
5. `identify --via-r10` にID別の `--expected`（1〜3は `ce277259`、4は `2106c41a`）を付ける。r10指定は識別専用。全4台のboot・タグが第4項と一致し、中央の新boot・タグを確認したら中継を閉じ、[無励磁点検](../testing/V3_FIRST_MOTION.md)へ。記録は `$ROBOT/.local/firmware/deployments/v3-can-*/events.jsonl` とDFU退避先に保存。配備台帳と個体別履歴は実測後に更新。

### 中断と旧版復帰

- 不一致、期限切れ、応答欠落が再送上限に達した場合はその場で終了。動力を隔離したままログを保存し、他のIDには進まない。復帰は原因確認とユーザーの明示承認後。自動継続・自動復帰なし。
- 中央が既にr10なら先に同一個体へr7の配布BINを上記DFUで戻す。DFU中断時は同じUSB経路のROM DFU待機を確認できる場合だけ `--recover` でr7を指定。中央を識別できなければ中止。r7稼働中は中央を書き直さない。
- r7で各IDの実際の状態を再照合。旧駆動のままなら書込み不要。新駆動のみ `restore-drive-r1 --expected ce277259 --confirm-sha256 旧駆動のBIN SHA-256全桁`。旧駆動は[復旧版](../../firmware/releases/drive-v3-can-20261219/manifest.json) `028e312f64a536ee8b7818d2a091efaa5b80d1d63063aa8c9e3bc6b51d36426c`。汎用の `restore` はV2用なので使わない。
- 駆動の書込み中断で常駐ローダー待機を確認した個体だけ、`recover-v3 --confirm-sha256 旧駆動のBIN SHA-256全桁`（`--expected` なし、BOOT送信なし、INFOと個体一致必須）。無応答だけで判定しない。復帰後も第2項と `bash tools/linux/ob_demo.sh check` で旧構成・OFF・`peer_mask=0xf` を再確認。運転は再開しない。

### r4からr5への移行記録と復旧

旧測位稼働中の異常が新中央に残らないよう、当時の中央r4で測位をr2からr3へ更新した後、中央をr5にした。移行用の `--via-r4` は旧中央のタグを固定し、ID 4のr2・r3の照合とr2からr3への更新だけを扱う。版が揃うまでは測位が通常通信の照合対象から外れる。運転不可。中央r5以降ではこの引数を使わない。

測位config8 r2への復帰は `restore-100hz-r2` と対応するBINのハッシュを指定する。通常運転の組合せは中央r4となる。

測位config8の初版への復帰には `restore-100hz-r1` と当該版のハッシュを使用し、通常運転の版照合には対応する中央r3が必要。測位config7への復帰は `restore-50hz` と保存版のハッシュを指定する。通常運転には中央側もconfig7に対応する中継r2が必要。未配備の試験用バイナリは使わない。

- 指令混在、宛先・起動番号・UID・タグの不一致、期限切れ、異常はその場で止める。未照合の別個体への転送、走行の自動再開、自動ロールバックはしない。書込み中は状態表示13を使用する。ランプだけで成否を判定しない。
- V2への復帰は新アプリのタグを確認した上で `restore` と旧版アプリのSHA-256を指定する。常駐ローダー待機中なら、現在版を推測せず `recover-v3` または `recover-legacy` を明示する。この2操作はBOOTを送らずローダーのINFOとUID一致を要求する。全消去や汎用SWD書込みは行わない。
- 測位V3がIMU初期化失敗を申告して通常配信できないときだけ、`restore-faulted-odom` を用意した。ID 4、既知のV3タグ、config7、異常申告、非ゼロ起動番号、UID、旧版のハッシュが必要。復帰後もIMUや配信が異常なら正常扱いにしない。
- 駆動の通信・原点・C620異常を更新で直そうとしない。通常運転と中継が混ざった場合は指令元と電源を確認する。中央V3の既知正常版は [LED対応版](../../firmware/releases/central-v3-led-20261219/manifest.json)。退避を使う場合は元の全域SHA-256と個体を照合する。

## 配置と検証範囲

- 駆動は [V3用リンカ](../../firmware/linker/STM32G474RE_V3_CAN.ld) で `0x08040000` から64 KiB。dev16と同じ起動履歴2ページを使い、原点ページは保持する。更新時も既存ローダーと個体データを配信しない。共有バスでは自局の指令・更新だけを受ける。[ST RM0440](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=1982)
- 測位は [V3用リンカ](../../firmware/linker/STM32F405RG_V3_CAN.ld) のsector 4、`0x08010000` から64 KiB。VTORも同じ位置へ移す。sector 11の起動履歴を保持する。[ST RM0090](https://www.st.com/resource/en/reference_manual/rm0090-stm32f405-415-stm32f407-417-stm32f427-437-and-stm32f429-439-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=75)
- 通常の `canonical-arm/drive_v3_g474.bin` と `odom_v3_f405.bin` はFlash先頭配置で、導入済みローダーと重なる。配布対象は各manifest記載の専用BINのみ。CRCとUIDは信頼した整備バスでの誤配信検出用。
- 配備時の3版は当時のソースからARM GCC 13.2.1で再生成一致。ホストCTest、実ローダーと新旧アプリのARM命令模擬、Python配信→C++中央→模擬CAN→実アプリ命令を確認。IDごとにDATA応答欠落、再送、再更新、旧版復帰を試験した。実機への配備結果は上記参照。物理電断、実走、Z保持は未確認。

### 再現手順（開発PC）

中央r7のソースは `6d1ca15`、配布物は `233b74f`。測位config8 r3のソースは `5dbfd84`、配布物は `14f1a50`。r7でも測位・駆動は同じBINに再生成できる。USB依存ソースは [ビルドスクリプト](../../firmware/canonical/build_central_usb.sh) の固定版、ARM模擬はUnicorn 2を使う。

```bash
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j2
ctest --test-dir central_firmware/build/host --output-on-failure
bash firmware/canonical/build_all_arm.sh --can-apps
bash firmware/canonical/build_central_usb.sh "$DEPS" --can-relay
python3 firmware/scripts/test_loss_arm.py
python3 firmware/scripts/test_development_arm.py
python3 firmware/scripts/test_low_speed_handoff_ros.py
python3 -m tools.firmware_v3 verify
python3 -m unittest tools.firmware_v3.test_update tools.dsd.test_readiness tools.dsd.test_record_power tools.test_rotation_trial
# r7のシンボルを旧ソースから復元。DEPSとARM_TOOLCHAIN_BINには絶対パスを指定。
old=$(mktemp -d firmware/build/r7.XXXXXXXX)
git archive 6d1ca15 firmware/{canonical,include,linker,src,upper_body} central_firmware/{include,src} | tar xf - -C "$old"
bash "$old/firmware/canonical/build_central_usb.sh" "$DEPS" --can-relay
r7="$old/firmware/build/canonical-relay"
python3 firmware/scripts/test_central_rx_arm.py
python3 firmware/scripts/test_v3_can_arm.py
python3 firmware/scripts/test_odom_tx_arm.py
python3 firmware/scripts/test_v3_can_integration.py
# r11の配布版を前提とする回帰と新しいDEV1を分ける。
r11=$(mktemp -d firmware/build/r11.XXXXXXXX)
git archive d3acec1 firmware/{canonical,include,linker,src,upper_body} central_firmware/{include,src} | tar xf - -C "$r11"
bash "$r11/firmware/canonical/build_central_usb.sh" "$DEPS" --can-relay
export DSD_R11_BUILD="$r11/firmware/build/canonical-relay"
python3 firmware/scripts/test_odom_upgrade_arm.py --r7-build "$r7"
python3 firmware/scripts/test_drive_upgrade_arm.py --r7-build "$r7"
python3 firmware/scripts/test_rotation_arm.py
# r10配布BINを再現し、実際のシンボルを使ってr11と比較。
prior=$(mktemp -d firmware/build/r10.XXXXXXXX)
git archive d8d9f9e firmware/{canonical,include,linker,src,upper_body} central_firmware/{include,src} | tar xf - -C "$prior"
bash "$prior/firmware/canonical/build_central_usb.sh" "$DEPS" --can-relay
python3 firmware/scripts/test_c620_startup_arm.py --r10-build "$prior/firmware/build/canonical-relay"
```

測位のビルド出力は診断専用で、配備r3とは異なる。`test_odom_upgrade_arm.py` のr4→r3は中継の模擬試験に限る。r10・r11指定の現地CLIは書込みを許可しない。5枚のARM模擬からROS 2の点検までは[機器なしの再検証](../testing/V3_ROTATION_TRIAL.md)を参照。

### 2026-12-20の開発PC検証

- ソース `db57a57`、ARM GCC 13.2.1。両候補を2回生成してバイト一致。保存r7・r9も同じツールで再現。通常4ターゲットとPowerShellのDebugビルドも成功。
- `arm-none-eabi-nm -S -C` でr9時点と比較。駆動はBIN +120 B、`drive_init` +96 Bと既存の一様ブレーキ設定関数20 Bのリンク。中央はBIN +340 B、`coordinate_twist` +376 B、既定設定 +4 B、`main::app` のBSS +24 B。構造体変更でCentralAppとCentralRtCoreの他の関数サイズも変化した。r9ソース `2253760` に舵配分のヘッダーと実装、駆動初期化、ビルド時タグ指定の4ファイルだけを移した対照ビルドで両BINが完全一致。
- [移行試験](../../firmware/scripts/test_drive_upgrade_arm.py)は配布BINとUnicornで実施。中央r7/r10 × 新旧駆動の8組、測位r3固定。全16組へ同じ中立→Options＋ARMを入力し、不一致14組では世代・コイル・正の出力許可・走行指令が全て0。整合2組でのみ世代1・コイルON。r7でID 1のみ更新なら照合マスク0xe、2台後0xc、3台後0x8、r10へ切替後0xf。
- 同一起動のr7で3台を順次更新、r10の全4台識別、r7で3台を旧版へ復帰。各ID単独の更新後再起動と復帰、DATA応答1回欠落後の再送、DONE時の4 KiB書込み地点のFlashで再起動してローダー待機から旧版復旧を確認。ID 1のDATA応答全欠落ではDONE前に中断、旧版のFlashは不変。中央は仮想基板のBINを交換した。実DFU、物理電断、実バスのタイミング、実極性・実走は未確認。
- CTest 22/22、ROS 2 72/72（localhost、domain 52）、更新・点検・記録・旋回のPython試験50/50。ARM模擬7本成功。30秒のROS 2無励磁再生で19 PASS・3 SKIP（CAN1占有率、全CAN欠落、独立IMU有効性）、診断289標本、模擬同期残差最大5 µs。実機の通信品質の根拠には使わない。
- tools全体の補足検証は405件合格・3件SKIP。旧依存を含むため、RC共有ライブラリはSILの旧ソースからビルドし、`float_profile` と `pose_feedback` は `58026dd` から作業用ディレクトリへ展開。旧USB試験1件は旧パスのままではエラー。作業用コピーで `bringup` を現行の `legacy_bringup` に対応させ、同モジュール33件を別実行した。SKIPは旧ランタイムの長距離経路2件と実機の上半身記録1件。
