# Differential Swerve Drive

差動ステアユニット3基で構成する移動機構の、機構・制御・基板・ファームウェアをまとめた開発リポジトリです。

各ユニットはM3508+C620を2組とAMT222A-Vを持ち、ユニット内で差動の操舵・駆動制御を完結します。現行のRCではmini PCがDualSense入力から各輪の軌道を計算します。中央V2（STM32G474）がUSB-CDCで軌道を受け、駆動CANへ中継し、モーター電源の許可を管理します。

## 現在の構成

```text
DualSense → mini PC (操作・軌道生成・ログ)
  | USB-CDC
中央V2 STM32G474 (USB/CAN中継・安全I/O)
  |-- J301 駆動CAN: 差動ステアユニット x3
  |     `-- STM32G474RET6 + C620 x2 + M3508 x2 + AMT222A-V
  |
  `-- J401 センサーCAN: オドメトリ/IMUノード (unitId=4)
        `-- STM32F405RGT6 + AMT102 x3 + ICM-42688-P
```

- 中央–駆動はCAN FD nominal 1 Mbps / data 2 Mbps（BRS）。ユニット内C620とODOMはClassic CAN 1 Mbpsの別バス。
- 手動・浮上・接地・自動直進の各セッションは中央V2と同じUSB接続で駆動状態とF405の姿勢を受信する。[現行の運転手順](docs/communication/CANABLE_RC_V2_BENCH.md)
- 制御系は中央の24V→5V降圧から`COMM_A / COMM_B / +5V / GND`で分配し、各基板で3.3Vを生成する。
- 確定事項の唯一の正本は[docs/ARCHITECTURE_DECISIONS.md](docs/ARCHITECTURE_DECISIONS.md)。

## まず読むもの

| 目的 | 文書 |
|---|---|
| 文書全体の案内 | [docs/PROJECT_DOCUMENT_INDEX.md](docs/PROJECT_DOCUMENT_INDEX.md) |
| 現在地・次の作業 | [PROGRESS.md](PROGRESS.md) |
| 設計上の確定事項 | [docs/ARCHITECTURE_DECISIONS.md](docs/ARCHITECTURE_DECISIONS.md) |
| 全体構成と責務 | [docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md) |
| ユニット基板・中央基板・オドメトリ基板 | [docs/electrical/](docs/electrical/) |
| 制御・運動学 | [docs/control/](docs/control/) |
| CAN・ネット名・メッセージ | [docs/communication/COMMUNICATION_NAMING_AND_IDS.md](docs/communication/COMMUNICATION_NAMING_AND_IDS.md) |
| ファームウェア | [firmware/README.md](firmware/README.md) と [firmware/PROGRESS.md](firmware/PROGRESS.md) |
| KiCad基板設計 | [hardware/README.md](hardware/README.md) |

階層化済みの`docs/control/`、`docs/electrical/`、`docs/communication/`などが更新対象です。`docs/`直下の旧メモは履歴として保存しており、更新対象ではありません。

## よく使うコマンド

リポジトリルートで実行します。

```powershell
# STM32G474 ファームウェア
.\firmware\scripts\build.ps1
.\firmware\scripts\flash.ps1

# KiCad設計のERC・PDF・DRC確認
.\tools\kicad\check.ps1
```

ファームウェア用ツールチェーンはスクリプトが自動検出します。パスに日本語を含むため、ビルド系スクリプトでは絶対パスを`cmd.exe`経由で渡さず、相対パスを使います。

## リポジトリ構成

```text
docs/       設計仕様、設計判断、試験計画
firmware/   STM32G474向けファームウェアとベンチ検証記録
hardware/   KiCadプロジェクト、共通ライブラリ、参照回路
tools/      KiCad検証などの補助スクリプト
```

## 開発時のファイル管理

保存先・命名・mini PCの個体データ・公開手順は[ファイル管理ルール](docs/FILE_MANAGEMENT.md)。公開前は[チェックリスト](docs/checklists/PUBLIC_RELEASE_CHECKLIST.md)を使います。
