# ファームウェアと実機構成の管理

> **重要ドキュメント・正本仕様（2026-11-03ユーザー指定）**。ファーム版・互換性・成果物・個体への書込み履歴の管理基準とする。

更新: 2026-11-03 / 状態: 管理規約を定義。自動生成・書込み連携は未実装。
2026-11-22: 試験結果を新ファームへ反映する流れを[§8](#8-試験結果を新ファームへ反映する流れ2026-11-22ユーザー指定)に追加。

目的は「どの基板に、何が入っていて、どの組合せで動作確認したか」を一意に辿れることです。
ソースは既存の一つのGitリポジトリで管理し、基板ごとのコピーや日付付きソースフォルダーを増やしません。

## 1. 版を混同しない

| 項目 | 意味 | 例（命名例でありリリース済みではない） |
|---|---|---|
| role | 基板の役割 | central / drive / odometry / gateway / led |
| hardware_revision | 配線・MCU・基板版の対応 | 明示したboard profile名 |
| firmware_version | 役割ごとのソフト版 | 0.1.0-dev.1 |
| protocol_version | バスごとのwire契約 | drive-can/2 |
| config_version + hash | 機構・制御・通信期限等の設定 | machine/1 + SHA-256 |
| build_id | 実際に生成したビルドの識別 | ソース/設定/ツール情報から生成 |
| artifact_sha256 | 書込み対象ファイルそのもの | HEX/BINごとに別計算 |
| release_id | 検証した複数基板の組合せ | robot-0.1.0-rc.1 |

同じソースcommitでもターゲット、ビルド設定、設定値が違えば別buildです。
全基板のfirmware_versionを無理に揃えず、release manifestが互換な組合せを固定します。
互換性は単なる「版番号が新しい」ではなく、役割・ハード版・対応protocol major・必要capabilityで判定します。

firmware_versionはMAJOR.MINOR.PATCH形式とし、非互換な操作/設定変更はMAJOR、互換な機能追加はMINOR、修正はPATCHを上げます。
開発中は`-dev.N`、検証候補は`-rc.N`を付けます。通信の非互換変更はFW番号とは独立してprotocol majorも更新し、0.xの開発中でも暗黙互換とは扱いません。
同じ版名でバイナリを作り直して配布せず、新しい版/候補番号とbuild_idを発行します。

2026-11-06補足: 全体の保存先・公開手順は[ファイル管理ルール](../FILE_MANAGEMENT.md)。下記outputはローカル候補/完全版の保存先。Git引継ぎ用に選別したportable HEX/BIN・manifest・SHA256SUMSは`firmware/releases/<release_id>/`へ置き、`CURRENT.json`から参照する。ELF/MAP・個体校正・全Flash退避はportable版に含めない。

## 2. 保存先と名前

```text
firmware/                       STM32ソース（既存）
central_firmware/               Teensyと中央core（既存）
esp32_gateway/                 中継ソース（既存）
docs/communication/            通信と運転の正本
docs/software/                 管理規約
output/firmware/releases/<release_id>/
  manifest.json                基板別buildと互換な組合せ
  CHANGELOG.md                 変更点・検証内容・既知の制約
  artifacts/                   ELF/HEX/BIN/MAP
  evidence/                    テスト結果・公開可能な検証記録
.local/firmware/deployments/    個体への書込み履歴（Git対象外）
.local/firmware/config/         個体校正・ローカル設定（Git対象外）
```

既存buildディレクトリは作業用。リリース保存先にコピーしてハッシュを確認するまで配布物としません。
既存output/bringupの履歴は移動/削除せず、旧記録として残します。

成果物名: `<role>_<board-profile>_<purpose>_<firmware-version>_<build-id>.<ext>`。
purposeは`diagnostic`、`monitor`、`bench`、`production`。同じ名前で上書きしません。
`latest.hex`や`final2.hex`を正本にせず、必要ならlatestはmanifestへの参照だけとします。

## 3. 現在のソースへの対応

| role | ソース入口 | 確認済みの既存ビルドターゲット例 |
|---|---|---|
| central | central_firmware | central_diag / central_fd_diag / central_status_monitor / central_coil_bench |
| drive | firmware | unit_diag_g474 / unit_fd_diag_g474 / unit_status_g474 |
| odometry | firmware | odom_diag_f405 |
| gateway | esp32_gateway | 同ディレクトリのplatformio.iniで指定 |
| led | firmware | led_diag_f303 |

この表は書込み済み一覧ではありません。現行Flashは実測したdeploy記録を正とします。
開発ボード向けmacro名から自作基板への適合を推定せず、実際のピン/MCU/リンカーをboard profileへ対応付けます。
現物のハード版を未確認ならunknownとして記録し、製品名から勝手に補完しません。

## 4. Release manifestの必須情報

- schema_version、release_id、作成UTC、release状態（candidate/validated）。
- ソースcommit、clean/dirty、dirtyなら差分と未追跡の必要ソースを含むsnapshotのハッシュ。
- 役割ごとのboard profile、purpose、firmware_version、build_id、protocol対応範囲。
- ツールチェーン/SDK/dependency lockの版、ビルドオプション、設定hash。
- 各artifactの相対パス、サイズ、SHA-256。
- host/SIL/HIL/実機で実施した試験、結果、証跡への相対リンク。未実施をPASSにしない。
- 既知の制約、必要な移行操作、戻せるリリース。

通常の公開releaseはclean commitから生成します。開発中のdirty buildは禁止しませんが、commitだけで再現可能と扱わずsnapshotを保存します。
snapshotへ秘密情報/外部依存キャッシュを無差別に含めず、必要ソースと依存版を明示します。
manifestのbuild情報はビルド時に埋め込み、起動ログ/識別応答でも照合できるようにします。

## 5. 書込み記録

書込みはreleaseと別イベントです。ビルド成功で「実機更新済み」にしません。

1. 対象role、物理個体、ハード版、MCU、接続先を照合。
2. manifestの対象artifact hashを検証。
3. 書込み/verifyの成否を記録。
4. 起動後のbuild_id/protocol/設定hashを読み返して照合。
5. RAM marker等の起動証跡と結果を記録し、確認できた時点で現在の個体台帳を更新。

JSONL等の追記履歴にUTC、個体ID、旧/新build、artifact hash、結果、ログ参照を保存します。
既存ファームが識別応答を持たない場合は方法と限界を明記し、想定buildを読み返し確認済みにしません。
ロールバックも新しい履歴として追記し、校正/設定schemaの下位互換を確認します。
Flash書込み・校正消去・実機起動は、文書整理やrelease生成の副作用として実行しません。

## 6. 公開するとき

公開入口は[ソフトウェア設計ガイド](README.md)。正本仕様は相対リンクで辿り、日々の作業ログは別にします。
公開releaseはartifact、manifest、変更点、検証範囲、既知の制約を一組で配布します。
PC絶対パス、ユーザー名、ポート履歴、個体の追跡情報、Wi-Fi認証情報、トークンを公開パッケージへ含めません。
公開ログは単に元ファイルをコピーせず、必要な項目へ絞って個体を匿名化します。
既存文書やGit履歴の秘密情報監査は別途必要であり、この規約追加でリポジトリ全体の公開準備完了とはしません。

## 8. 試験結果を新ファームへ反映する流れ（2026-11-22ユーザー指定）

一まとまりの試験で改善を確認したら、その変更を新しい版として各基板へ書き込む。
対象は駆動基板（G474×3）とセンサーモジュール（F405 ODOM）の2系統。中央も同じ流れに従う。
書込みは毎回ユーザーの了承を得てから行い、自動では行わない（§5「副作用として書き込まない」を維持）。

### 8.1 共通の流れ

| 段 | 内容 | 次に進む条件 |
|---|---|---|
| 1. 試験計画 | 比較する変更（候補）と基準、条件、回数、判定指標、合格線を**試験前に**決める。基準と候補は交互に走らせる | 計画をログの先頭と試験文書に記録してある |
| 2. 試験 | 一まとまり（例: 同一条件で4往復×2セッション）を実行する。全ログにbuild_id・設定hash・ODOM世代を残す | 計画した回数を完走し、異常停止があればその理由が分かっている |
| 3. 判定 | 指標が基準より良く、差が試行のばらつきより大きいこと。安全側の指標（停止距離、fault、記録間隔の警告、方位・横ずれの最大値）が悪化していないこと。2セッション以上で再現すること | 判定結果を表で記録し、ユーザーが反映を了承する |
| 4. 反映先の決定 | 変更がどこにあるかを確認する: mini PC/ROSのパラメータ、中央、駆動、ODOM。**ファームにある変更だけを書き込む。** mini PC側の変更は設定ファイルの版で管理し、書込みは行わない | 反映先が決まっている |
| 5. 版の作成 | ソースへ取り込み、hostテストを実行して、版（`-dev.N`→`-dev.N+1`、検証候補は`-rc.N`）を上げる。build、manifest、SHA-256、CHANGELOG（判定表と証跡へのリンク）を作る | clean commitから作ってあり、`scripts/check.sh` が全PASS |
| 6. 書込み | 下の役割別手順で書き込む。書込み前にFlash全体を退避する | 読戻し一致、識別情報が一致 |
| 7. 確認走行 | 無励磁の確認のあと、判定に使った条件の一部を新しい版で再現する | 判定時の改善が再現している |
| 8. 台帳の更新 | `.local/firmware/deployments/` の履歴、`firmware/releases/CURRENT.json`、`firmware/PROGRESS.md` を更新する | 実機の現状と台帳が一致している |

再現しない、または新たな異常が出た場合は、前の版へ戻す。戻すことも新しい書込み記録として追記する。
混在した版のまま走行しない。駆動3基が同じbuildになり、release manifestで組合せが確認できてから走らせる。

### 8.2 駆動基板（G474×3）

- 3基とも同じartifactを使う。個体の違いはFlashの校正領域（原点など）だけにし、個体ごとのビルドを作らない。
- 書込みは `firmware/scripts/flash-drive-unit.py` で行う。このスクリプトは、DIPとunit番号の照合、Flash全体の退避、書込み後の校正・BOOT領域が変わっていないことの確認を行う。駆動24 Vが物理的にOFFであることを現地で確認する。
- 順番: まず1基だけ書き込んで無励磁の確認（全周期の受理、エラー0、原点の読戻し）を行う。問題がなければ残りの2基を書き込み、3基そろった状態で無励磁の確認をもう一度行う。
- 原点は書込み後にジグの基準で読み取って確認する。保存値は変更しない。
- 書込みで変わる制御量（ゲイン、ランプ、上限など）は、CHANGELOGに変更前と変更後の値を並べて書く。

### 8.3 センサーモジュール（F405 ODOM）

ODOMはログによる誤差の評価が進むたびに更新する。書き込む前に、**生カウントの記録を使い、PC上で効果を確かめる。**

1. **誤差の評価:** 次のデータで誤差を見積もる。
   - 6 m直動の印間距離（`odom_leg_analysis.py`）
   - 回頭試験
   - 自己位置推定の壁観測とのずれ（`/localization/status` のinnovation）
   - 見積もる項目は、距離スケール（車輪径）、左右輪の間隔160 mm、横輪のレバー長200 mm、ジャイロのスケールとbias、滑りを疑う閾値。
2. **ログを使った事前検証:** 記録した生カウント（0x344）とIMU（0x314）を、ホスト向けにビルドした**同じ推定コード**へ入力し、新旧の設定で再計算する。パラメータを決めるのに使ったログとは別のログで、誤差が減ることを確認する（同じログだけで判断しない）。
3. **版の区別:** パラメータだけを変える場合は `config_revision` を上げる。ロジックを変える場合はfirmware_versionを上げる。どちらの場合も、受信側は新しいODOM世代として扱い、新旧のログを1つの評価で混ぜない。
4. **書込み時の注意:** sector11の永続boot_idの記録を消さないこと（イメージはsector0の16 KiB以内、全面消去をしない）。書込み前にFlash全体を退避し、書込み後に読み戻して確認する。
5. **確認:**
   - IDENTでbuild_tag・config・自己テストを確認する。
   - 静止時にvalidになることと、bootが1つ進んだことを確認する。
   - 同じ治具で再試験し、事前検証で予想した誤差の減り方と比べる。
6. **推定側の更新:** ODOMを更新したら、自己位置推定の雑音パラメータとコース定義の評価をやり直す。新しいODOM世代で取ったログだけを使う。

### 8.4 必要な道具（未実装、Codex向け）

| 道具 | 内容 |
|---|---|
| 判定表の生成 | 試験ログから、基準と候補の指標・ばらつき・安全側の指標を表にする（`auto_loop_report.py` を拡張） |
| F405推定のホストビルドと再生 | ファームと同じ推定コードをhostでビルドし、生カウントのログを入力して新旧の設定を比べる |
| F405の保護付き書込み | 初回SWD退避とsector0照合、sector11の起動履歴保持に対応。運用中は中央USBとCANを使用する |
| CURRENT.jsonの更新 | 2026-12-13時点の駆動・ODOM・中央・LEDを個体記録に基づき反映済み。引き続き書込み時に更新する |

## 9. 実装順

最初に識別情報とmanifest生成をビルドへ追加し、その後deploy追記を既存flashスクリプトへ接続します。
バイナリの移動や現在のFlashの変更を先に行わず、既存診断ターゲットを維持したまま導入します。
Sim-to-Realの再現実験にも同じrelease/config IDを付け、物理モデル版と乱数seedを追加記録します。

## CAN配下基板への展開

2026-12-13決定。通常の更新はmini PCから中央V2のUSB一本で行い、基板側のコネクタ着脱を初回導入と必要時のSWD復旧に限る。ホスト側の対象指定、成果物ハッシュ照合、個体別の書込み記録、再起動後の版確認を共通化する。配信先は基板の役割・対応ハードウェア・個体UIDで識別する。特にF405を共用するオドメトリと上半身では、互いのイメージが拒否されることを試験する。

| 基板 | 現在地 | 次に確認すること |
|---|---|---|
| 駆動 G474RE | ID1〜3に導入。中央USBから再更新、全Flash・原点・起動履歴と無励磁100周期を確認 | 予備機で書込み中の電断と旧版復元を試験。[試験手順](../../firmware/docs/DRIVE_CAN_MAINTENANCE.md) |
| オドメトリ・状態推定 F405RG | dev10、J401経由の更新2回と起動履歴・姿勢・IMU・生カウントを確認 | 間欠欠落の原因調査、予備機で電断・旧版復旧を確認。[手順](../../firmware/docs/CLASSIC_CAN_MAINTENANCE.md) |
| LED F303K8 | dev5、J401経由の更新2回と全域読戻し・電源OFF表示・DMA進行を確認 | 目視・電断・旧版復旧を確認。[手順](../../firmware/docs/CLASSIC_CAN_MAINTENANCE.md) |
| 上半身 F405RG | 12/15に[上半身専用ローダーと監視アプリ](../../firmware/docs/UPPER_CAN_MAINTENANCE.md)をSWDとJ301のUSB-CAN直結で導入。役割マーカーとUID照合、CAN配信2回、全域一致 | 中央経由の更新は未実装。J401は未応答。Z軸24 Vコネクタ発熱・短絡申告により機体の動力再投入保留 |

中央V2のa2e11ebdは駆動CAN FDとJ401の保守に対応する。J401では対象ごとに更新モードを分け、32 Bの論理パケットを5フレームへ分割する。[IDと形式](../communication/COMMUNICATION_NAMING_AND_IDS.md#2026-12-13-j401-classic-can-整備用)

### 2026-12-13 CAN更新の共通表示

現在は中央8506565f、LED dev7（cbd9aac1）。駆動3基はdev16、ODOMはdev10のまま。機体のテープは全宛先のCAN配信に連動する。LED用の新ツールは現在の版を照合して表示付き更新を自動選択する。mini PCでは `$ROBOT/.local/firmware/can-update-display-20261213/update-display-kit/` を使う。再配布は `output/handoff/can-update-display-20261213.zip`。個体情報は含めない。旧キットに含まれるLEDはdev5なので日常更新には使わない。[照合、書込みなしの確認、配信と復旧](../../firmware/docs/CAN_UPDATE_WAVE.md)
