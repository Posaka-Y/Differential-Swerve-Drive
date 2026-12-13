# 駆動G474REのCAN更新・初回試験

**対象は自作駆動基板のSTM32G474RET6（512 KiB）と、中央V2のUSB CDC。** 2026-12-13実機評価版。初回のみ駆動基板ごとにST-Linkでローダーを導入する。以降のアプリ更新と再起動は中央V2のUSBケーブル1本で行う。中央V2の書換えは不要。設計時の中央参照版は release `central-v2-rc600-odom-counts-4c2e8b9`。実機試験は12/11 IMU・I²C修正版（1200 rpm設定、動力OFF）を使用。Matek、中央基板、F405にはこの駆動用イメージを使用しない。

**導入済み基板はUSB再配信のみ。** 初回のSWD導入と旧版復旧は通常の更新には使わない。初回例のID1は対象基板のDIPに合わせて読み替える。個体別UIDは共有資料へ転記しない。

## 原点の扱い

各個体の原点はバンク2の最終ページ（0x0807F800〜0x0807FFFF）に残す。起動時にCRCと確定印が有効な最新レコードを選び、最初のステア角をその原点から求める。CAN更新用の共通イメージには個体値を入れない。機体正面への変換と車輪極性はmini PCの既存設定で扱う。今回の全3基では原点ページの更新前後一致と校正済み状態を確認した。基板交換やセンサーの取付け変更時は別途校正状態を確認し、他個体の退避を流用しない。

## 初回は1台

試験中はモーター24 Vを物理的に切り、中央・駆動のロジック電源と通常の駆動CAN配線を使う。ランナーとシリアルモニターを閉じる。Linux側にはOpenOCD（ST-Link、stm32g4x対応）、Python、python-can、pyserialが必要。下記は同梱キットのルートまたは作業ブランチのルートから実行する。ROBOTは普段のmini PC作業ツリーのパスに設定する。UIDは初回に各実機から採取するメモリ順の24桁で、ログ・Flash退避とともにGit外で管理する。

```bash
ROBOT="$HOME/Desktop/Differential-Swerve-Drive"
PY="$ROBOT/.venv/bin/python"
REL=firmware/releases/drive-can-maintenance-dev16
(cd "$REL" && sha256sum -c SHA256SUMS)
# 既存駆動アプリ動作中にST-Linkを接続。対象ID、UID、全Flash退避を確認する。
"$PY" firmware/scripts/install-drive-can-loader.py "$REL" --robot-root "$ROBOT" --unit 1 --motor-power-off
```

初回書込み時に旧版の先頭を同梱の a9ee42c4 と照合する。別の旧版の場合はその基板の配備履歴を確認し、対応する旧配置リリースのディレクトリを導入・復旧ともに `--previous` で指定する。表示したDIPが対象の基板と一致し、512 KiBの退避ファイルが保存できたら、同じ基板に対して次を行う。DIPは既存駆動アプリが設定したPC6〜PC8から読む。初期状態が不明な素のMCU向けの手順ではない。ローダー導入時点でその基板は旧アプリから起動できなくなる。

```bash
read -r -p 'ID1のUID（24桁）: ' UID1
"$PY" firmware/scripts/install-drive-can-loader.py "$REL" --robot-root "$ROBOT" --unit 1 --install-uid "$UID1" --motor-power-off
"$PY" tools/linux/drive_can_update.py "$REL" --robot-root "$ROBOT" --target "1=$UID1" --motor-power-off
```

**導入時のログに表示された保存先を保持する。** バックアップだけの初回コマンドとは別ディレクトリになる。USB機器が複数ある場合は `--port /dev/serial/by-id/…` を指定する。終了の目印はログの `flash_verified` と `application_hello`（候補タグ `cbc11e52`）。後者で駆動アプリの起動を確認する。結果・UIDは `$ROBOT/.local/firmware/deployments/`。初回試験ではモーター電源を切ったまま同じファイルをもう一度USBだけで配信し、再更新を確認する。ST-Linkは初回評価の読戻し用に残せる。配信コマンド自体はSWDを使用しない。

ID2、ID3にも同じ初回導入を行った後、次の形で一括配信できる。対象順に1基ずつアプリの再起動とHELLOまで確認する。途中の異常で終了した場合、先に完了した基板は新版のため、完了ログで確認し、残りを指定して再試行する。全基一斉の切替・ロールバックは行わない。

```bash
"$PY" tools/linux/drive_can_update.py "$REL" --robot-root "$ROBOT" \
    --target "1=$UID1" --target "2=$UID2" --target "3=$UID3" --motor-power-off
```

レポジトリの通常の無励磁チェックは全3基のタグ一致が前提。1台先行中は対象のHELLO・原点・起動世代を確認し、全台導入後に `central_v2_dry_check.py` の `--drive-tag cbc11e52` で確認する。試験プロファイルを後で使う場合はコピーしたJSONの `drive_tag` に今回のタグを指定する。旧版のランナーや製造用の一括消去スクリプトをローダー導入済み基板のアプリ更新に使うとローダーが消える。

## 更新中に停止した場合

- 転送は全イメージを駆動MCUのRAMに受けてからCRC、長さ、ベクタ、機種マーカーを照合する。転送中断ではアプリFlashに書かない。同じUIDで新しいコマンドを実行すると先頭から再送する。
- 書込み開始後は有効印を先に消し、Flashからの再検証が通ったときだけ最後に有効印を書く。無効イメージではローダーが駆動CANで待機する。ロジック電源を戻し、同じリリースとUIDでUSB再配信する。ローダー自体はCAN更新の書込み範囲外。
- 初回SWD中断・ローダー応答欠落時は同じ基板のST-Linkと個体別バックアップを使う。バックアップにはUID・校正・起動履歴が含まれる。通常のCAN再配信を先に試し、SWDで復旧する場合はUID照合・全体退避・書換えページ照合を行い、個体間のFlashコピーと起動履歴の巻戻しを避ける。中断時に以前のアプリへ自動で戻る機能はない。
- 初台の合格条件は、ST-Linkの直前退避と導入後読戻しの一致（指定ページ以外）、USB経由で連続2回書込みとHELLO確認、原点保持・起動世代の増加。転送途中とFlash書込み途中の電断試験は予備基板で行う。今回の実機評価は転送中の送信停止まで。

### 中断時の判断

- BOOT送信後は250 ms、RUN!送信後は最大1.5秒、USBを受信しながら次の送信を待つ。DATAは同じセッション・オフセット・内容で最大9回まで送信する。中央が停止した場合や状態が古い場合は中止し、通信復帰だけでは再開しない。
- BEGN受理後は自動的に旧アプリへ戻らない。状態と対象を確認して、新しい配信コマンドで先頭からやり直す。アプリがBOOTを受け取れないときは、中央が通信を維持できる条件で、配信側のINFO探索（約8秒）と駆動ロジック再起動直後の待受（約1秒）を重ねる方法がある。これは未試験。中央が停止する場合はログを確認し、無条件に再試行しない。
- ログの retries は要求ごとの再送回数。overrun_events と dropped は中央の両バスの直近累積値で、更新だけの損失数ではない。

### 旧版のSWD復旧

動力を切ったまま、同一個体の**導入時**の保存先（record.json の status が installation_started または loader_verified）を使う。次の1行目の入力にはそのディレクトリを指定。UID1は同じ個体で確認したUID。最初のコマンドはファイルのみを検査する。実際に旧版へ戻すときだけ2番目を使う。

```bash
read -r -p '導入時の退避ディレクトリ: ' BACKUP
"$PY" firmware/scripts/install-drive-can-loader.py "$REL" --robot-root "$ROBOT" --unit 1 --motor-power-off --restore-from "$BACKUP"
"$PY" firmware/scripts/install-drive-can-loader.py "$REL" --robot-root "$ROBOT" --unit 1 --motor-power-off --restore-from "$BACKUP" --restore-uid "$UID1"
```

旧版と退避のハッシュ、実機UIDと構成、ローダー範囲以外のバンク1を照合する。dev16は先頭6144 Bだけを復元し、バンク2のアプリ・META・履歴・原点を現状のまま保持する。全512 KiBを照合し、自動再起動はしない。照合成功後に動力OFFでリセットし、旧タグ・起動世代・原点を再確認する。実機での復元は未試験。実機での初回書込み、オフラインの退避検査、模擬Flashでの復元は確認済み。

## 配置と通信

| 領域 | アドレス | 用途 |
|---|---|---|
| バンク1先頭 | 0x08000000 | ST-Linkで導入する常駐ローダー。最大32 KiB |
| バンク2先頭 | 0x08040000–0x0804FFFF | この配置でリンクした最大64 KiBの駆動アプリ |
| バンク2ページ124 | 0x0807E000 | 長さ・CRC・有効印。最後のdoublewordで確定 |
| バンク2ページ125–127 | 0x0807E800–0x0807FFFF | 既存の起動履歴2ページと個体原点。CAN書込み範囲外 |

DBANK=1、BFB2=0、ソフトウェアIWDG、通常のバンクマップ、初回SWDはRDPレベル0を前提とする。ローダーはFDCAN1 PA11/PA12だけを開き、C620への出力を行わない。アプリの更新移行は休止状態で宛先UIDを照合してソフトリセット。中央側はモーター出力OFFを新鮮な状態テレメトリーで確認する。

中央版 `4c2e8b9` の `rc_frame_ok()` が既に許可する標準ID 0x411〜413、32バイトを使用する。オフセット28の `UPD1` が非ゼロなので旧版の `drive_rc_prepare()` はこれを拒否する。PARAMの `PRM1` とも区別する。応答は0x5d1〜3、32バイトの `UPA1`。駆動側HELLOまでは既存の `both` / `keep` 購読を利用する。UIDは宛先照合、CRCは転送・読戻し検査に用いる。署名検証・暗号認証・耐ロールバックは今回の実装に含まれないため、管理下のローカル整備バス用とする。

## 参照した資料

- STM32G47xxx/48xxxの内蔵ブートローダーの対象インターフェースを確認した。[ST AN2606](https://www.st.com/resource/en/application_note/cd00167594-stm32-microcontroller-system-memory-boot-mode-stmicroelectronics.pdf)・[STM32G474REについてのSTの回答](https://community.st.com/stm32-mcus-products-25/fdcan-bootloader-in-stm32g474re-133922)
- 初回SWD導入・以後CAN配信という役割分担は既存のモーターコントローラーの実例を参照した。今回のアドレスとプロトコルはこの駆動基板用。[mjbots moteus の更新手順](https://github.com/mjbots/moteus/blob/main/docs/reference/firmware.md)
- FlashのEOPフラグはEOPIE有効時にのみ立つため、ポーリング実装ではBSY解除・エラー・読戻しを使う。[ST RM0440 §3.7.5](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=134)

この候補はツールチェーン `arm-none-eabi-gcc 13.2.1`、CMakeオプションはリリースのmanifestに記録。再ビルドはリポジトリの同じソースコミットから行う。

```bash
cmake -S firmware -B firmware/build/can-maintenance -DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi-gcc.cmake \
    -DCMAKE_BUILD_TYPE=Release -DDRIVE_CAN_MAINTENANCE=ON -DSIMSYNC_STEER_CANDIDATE=ON \
    -DRC_DRIVE_COULOMB_FF=450 -DRC_VARIANT_VERSION=0.1.0-dev.16-can-maintenance.1
cmake --build firmware/build/can-maintenance --target drive_boot_g474.elf drive_rc_g474.elf
```

各更新版は移設用ビルド・新しい版情報とmanifestを用意する。共通ソースの変更は従来配置のRC版・閉ループ版を再ビルドした場合のタグにも反映される。
