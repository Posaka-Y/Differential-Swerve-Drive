# OB会　中央V3経由の駆動・測位CAN更新

2026-12-19。**今回は準備まで。下表の3候補は実機未書込み。** 現在の中央 `7e8a5608` はLED対応版で、更新中継を持たない。次回は書込みの合意を得てから中央を中継対応のV3へ更新する。V2を経由しない。上半身とLEDの更新はこの手順の対象外。

| 対象 | 現在の配備記録 | 次の候補（タグ） | BIN長 | BIN SHA-256先頭 |
|---|---|---|---:|---|
| 中央G474 | V3 `7e8a5608`（BINのSHA-256先頭） | [中継版](../../firmware/releases/central-v3-can-relay-20261219/manifest.json) `11940922` | 39,616 B | `7ac4d1aa5fee` |
| 駆動G474 ID 1〜3 | [dev16](../../firmware/releases/drive-can-maintenance-dev16/manifest.json) `cbc11e52` | [V3共通アプリ](../../firmware/releases/drive-v3-can-20261219/manifest.json) `3742ebea` | 12,168 B | `028e312f64a5` |
| 測位F405 ID 4 | [dev14](../../firmware/releases/odom-can-dev14/manifest.json) `378cf82f` | [V3 config7](../../firmware/releases/odom-v3-can-20261219/manifest.json) `b2dd32bf` | 14,728 B | `90faf3cf148e` |

`embedded_build_tag` はタグ欄をゼロにして求めたSHA-256の先頭8桁。書込みファイルの完全なハッシュは各manifestの `artifacts` と `SHA256SUMS` にある。実機版は[台帳](../../firmware/releases/CURRENT.json)とGit外の個体別記録を併用する。

## mini PCで今できる確認

次はファイルだけを読む。ポートもCANも開かない。

```bash
cd "$HOME/Desktop/dsd-sync-20261216"
ROBOT="$HOME/Desktop/Differential-Swerve-Drive"
python3 -m tools.firmware_v3 verify --robot-root "$ROBOT"
```

この照合は候補3種、復旧用2種、初回導入時の個体記録4台分に対して実行済み。UIDは端末外に出さない。駆動はDIPごとに検証済みの導入記録を1件だけ選び、測位は12/13の導入記録を使う。UID重複、ローダー、退避した全域読戻し、サイズ、ハッシュ、スタック・Resetベクタ、更新マーカー、定数を確認する。現在の基板を読み取った結果とは区別する。

## 次回の無励磁更新順

1. モーター用24 Vの物理切断、コイル解放、停止回路、基板ロジックへの給電と対象個体を現地で確認する。走行・上半身ランナー、ROS 2ブリッジなど他のUSB所有者を止める。電池状態は別計測する。中央V3の電圧監視は未実装。
2. 中央だけを [USB DFU](../../firmware/canonical/flash_central_dfu.sh) で更新する。`DSD_EXPECT_SHA256` に中継版中央BINの完全なSHA-256を指定し、新しいGit外の作業先に全域を退避する。同じUSB物理ポート・個体、全域読戻し、起動履歴と校正領域の保持、再列挙を確認する。通常ビルドと中継版を取り違えない。
3. 操作ノードを起動する前に、上記の `verify` を再実行する。中継は起動後の運転世代0、動力OFF、停止回路とクロック正常、コイル指令と端子がともにLow、運転入力を一度も受けていないときだけ開く。STOPも運転入力に含む。中央の版と定数はツールがHELLOで照合する。旧中央はここで拒否する。
4. `python3 -m tools.firmware_v3 identify` で駆動ID 1、2、3、測位ID 4を**1台ずつ**照合する。共通引数は `--robot-root "$ROBOT" --unit 番号 --motor-power-off --expected 現在のタグ`。駆動は同一起動世代のHELLO・連番の進行・AMT・校正・出力とモーター返信なし、測位はIDENT、起動世代、配信とIMUを確認する。識別だけではアプリをリセットしない。
5. 対象が一致したものだけを `install` で更新する。上記の個別引数に `--confirm-sha256` と対象アプリの完全なSHA-256を加える。駆動は同じBINを使い、個体記録は各IDに対応させる。実機側は宛先とUID、ホストはローダーの応答とUIDを照合してから転送する。駆動は起動・C620受信後500 ms以内のBOOTを拒否する。ホストは旧版照合後も550 ms以上静穏を監視する。
6. `flash_verified` のCRCと `application_hello` のタグ・新しい起動番号・実データを両方確認する。測位V3は起動直後のバイアス確定を待ち、XY・YAW・IMU・WHEELSの有効な組を2回以上確認する。ログは `$ROBOT/.local/firmware/deployments/v3-can-*/events.jsonl`。結果と配備台帳は実測後に更新する。
7. 全4台を新タグで再照合した後、配信ツールを閉じ、単一ブリッジと監視APIに切り替える。`python3 -m tools.dsd preflight --expected-build 0x11940922` で動力OFF、同期、版、測位、舵角とCAN状態を確認する。新しい `peer_mask=0xf` は3駆動と測位の受信照合を示す。上半身は別系統で個別に確認する。**この手順ではARMしない。** [OB会の残作業](OB_DEMO_HANDOFF.md)に従う。

### 中断と復帰

- 指令混在、宛先・起動番号・UID・タグの不一致、期限切れ、異常はその場で止める。未照合の別個体への転送、走行の自動再開、自動ロールバックはしない。書込み中は状態表示13を使用する。ランプだけで成否を判定しない。
- 旧版復帰は新アプリのタグを確認した上で `restore` と旧版アプリのSHA-256を指定する。常駐ローダー待機中なら、現在版を推測せず `recover-v3` または `recover-legacy` を明示する。この2操作はBOOTを送らずローダーのINFOとUID一致を要求する。全消去や汎用SWD書込みは行わない。
- 測位V3がIMU初期化失敗を申告して通常配信できないときだけ、`restore-faulted-odom` を用意した。ID 4、既知のV3タグ、config7、異常申告、非ゼロ起動番号、UID、旧版のハッシュが必要。復帰後もIMUや配信が異常なら正常扱いにしない。
- 駆動の通信・原点・C620異常を更新で直そうとしない。通常運転と中継が混ざった場合は指令元と電源を確認する。中央V3の既知正常版は [LED対応版](../../firmware/releases/central-v3-led-20261219/manifest.json)。退避を使う場合は元の全域SHA-256と個体を照合する。

## 配置と検証範囲

- 駆動は [V3用リンカ](../../firmware/linker/STM32G474RE_V3_CAN.ld) で `0x08040000` から64 KiB。dev16と同じ起動履歴2ページを使い、原点ページは保持する。更新時も既存ローダーと個体データを配信しない。共有バスでは自局の指令・更新だけを受ける。[ST RM0440](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=1982)
- 測位は [V3用リンカ](../../firmware/linker/STM32F405RG_V3_CAN.ld) のsector 4、`0x08010000` から64 KiB。VTORも同じ位置へ移す。sector 11の起動履歴を保持する。[ST RM0090](https://www.st.com/resource/en/reference_manual/rm0090-stm32f405-415-stm32f407-417-stm32f427-437-and-stm32f429-439-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=75)
- 通常の `canonical-arm/drive_v3_g474.bin` と `odom_v3_f405.bin` はFlash先頭配置で、導入済みローダーと重なる。配布対象は上表の専用BINのみ。CRCとUIDは信頼した整備バスでの誤配信検出用。
- ARM GCC 13.2.1で再生成して3候補とも一致。ホストCTest、実ローダーと新旧アプリのARM命令模擬、Python配信→C++中央→模擬CAN→実アプリ命令を確認。IDごとにDATA応答欠落、再送、再更新、旧版復帰を試験した。実バスのタイミング、物理電断、実機への新候補の書込み・走行、Z保持は未確認。

### 再現手順（開発PC）

リポジトリ直下で実行する。USB依存ソースは [ビルドスクリプト](../../firmware/canonical/build_central_usb.sh) の固定版、ARM模擬はUnicorn 2を使う。

```bash
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j4
ctest --test-dir central_firmware/build/host --output-on-failure
bash firmware/canonical/build_all_arm.sh --can-apps
bash firmware/canonical/build_central_usb.sh "$DEPS" --can-relay
python3 firmware/scripts/package_v3_can.py
python3 -m unittest tools.firmware_v3.test_update
python3 firmware/scripts/test_v3_can_arm.py
python3 firmware/scripts/test_v3_can_integration.py
```
