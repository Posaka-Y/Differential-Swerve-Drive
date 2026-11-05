# ファームウェアと実機構成の管理

> **重要ドキュメント・正本仕様（2026-11-03ユーザー指定）**。ファーム版・互換性・成果物・個体への書込み履歴の管理基準とする。

更新: 2026-11-03 / 状態: 管理規約を定義。自動生成・書込み連携は未実装。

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

## 7. 実装順

最初に識別情報とmanifest生成をビルドへ追加し、その後deploy追記を既存flashスクリプトへ接続します。
バイナリの移動や現在のFlashの変更を先に行わず、既存診断ターゲットを維持したまま導入します。
Sim-to-Realの再現実験にも同じrelease/config IDを付け、物理モデル版と乱数seedを追加記録します。
