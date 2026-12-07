# Differential Swerve Drive

差動ステアユニット 3 基と上半身回収機構で構成する移動ロボットの、機構・自作基板・ファームウェア・自己位置推定・Isaac Sim 統合シミュレーションをまとめた開発リポジトリです。

各駆動ユニットは **M3508 + C620 × 2 組** と **AMT222A-V（12 bit 絶対エンコーダ）** を備え、自作の **STM32G474RET6 基板** 内で差動の操舵・駆動制御を完結します。中央の **Teensy 4.1** が 3 ユニット・オドメトリノード・安全系を統合し、**mini PC** が LiDAR 自己位置推定・上位制御・GUI・Sim-to-Real 検証を担います。

| 現在の機体全体（2026-11） | フィールド試走（2026-11） |
| :---: | :---: |
| ![現在の機体全体](docs/images/robot-hero-2026-11.jpg) | ![フィールド試走](docs/images/dev-09-2026-11-field-test.jpg) |

---

## 開発の軌跡（2026年4月〜11月）

| 2026-04: 単輪差動ステア初期試作 + DualSense | 2026-05: 駆動ユニット改良（アルミフレーム + M3508×2） | 2026-07: 3 輪オドメトリ + UTM-30LX LiDAR ユニット |
| :---: | :---: | :---: |
| ![単輪初期試作](docs/images/dev-01-2026-04-single-unit-proto.jpg) | ![駆動ユニットv2](docs/images/dev-02-2026-05-drive-unit-v2.jpg) | ![オドメトリ+LiDAR](docs/images/dev-03-2026-07-odometry-lidar-unit.jpg) |

| 2026-09: AMT222A-V 搭載 駆動ユニット | 2026-09: CNC アルミプレート切削加工 | 2026-09: 3 輪差動ステア シャーシ仮組み |
| :---: | :---: | :---: |
| ![AMT222搭載ユニット](docs/images/dev-04-2026-09-drive-unit-amt222.jpg) | ![CNCプレート加工](docs/images/dev-05-2026-09-cnc-plates.jpg) | ![3輪シャーシ仮組み](docs/images/dev-06-2026-09-tri-chassis.jpg) |

| 2026-11: 自作 STM32G474 ユニット基板 実装 | 2026-11: 電装配線・LED リング点灯確認 |
| :---: | :---: |
| ![ユニット基板実装](docs/images/dev-07-2026-11-unit-pcb-mounted.jpg) | ![電装配線とLED](docs/images/dev-08-2026-11-wiring-led.jpg) |

---

## シミュレーション・自己位置推定・基板設計

| 開幕 4 球回収・投入の PhysX 統合試験 | 実機走行 vs PhysX の Sim-to-Real 比較 |
| :---: | :---: |
| ![Isaac Sim PhysX 4球統合試験](docs/images/sim-physx-four-ball.png) | ![Sim-to-Real 再現比較](docs/images/sim-to-real-replay.png) |

| LiDAR + 3 輪オドメトリ 地図照合 | ユニット基板 (STM32G474) | オドメトリ基板 (STM32F405) |
| :---: | :---: | :---: |
| ![LiDAR + オドメトリ自己位置推定](docs/images/localization-map-overlay.png) | ![ユニット基板トップビュー](docs/images/pcb-unit-board-top.png) | ![オドメトリ基板構成](docs/images/pcb-odometry-board-overview.png) |

> 画像一覧・追加ルールは [`docs/images/README.md`](docs/images/README.md)、その他のシミュレーション比較図・動画は [`output/sim-review/README.md`](output/sim-review/README.md) にまとめています。

---

## システム構成

```text
mini PC (Ubuntu / GUI / LiDAR UTM-30LX / 自己位置推定 / SimSync / ログ)
  │ USB-CDC (host-usb/1)
Teensy 4.1 (中央制御・協調制御・安全I/O)
  ├─ CAN3 (CAN FD: nominal 1 Mbps / data 2 Mbps BRS): 差動ステアユニット ×3
  │    └─ STM32G474RET6 自作基板
  │         ├─ FDCAN2 (Classic CAN 1 Mbps): C620 ×2 + M3508 ×2
  │         └─ SPI: AMT222A-V (ステア軸 1:1 直結・ゼロ点 Flash 保存)
  ├─ CAN1: オドメトリ / IMU ノード (unitId=4)
  │    └─ STM32F405RGT6 自作基板 + AMT102 ×3 (TIM2/3/4) + ICM-42688-P
  └─ CAN2: 拡張バス (上半身・LED ノード等)
```

- **給電:** 中央の 24V→5V 降圧から 4 線ハーネス（`COMM_A / COMM_B / +5V / GND`）で分配し、各基板上で 3.3V を生成。
- **上半身:** アーム機構 + 30 mm EDF ボール吸着（24V ベンチで吸着・40,000 rpm 到達を確認済み）。
- **直近試験時のODOM接続:** 実機の直近試験ではODOMをCAN2に接続（通常設計はCAN1）。[mini PC引継ぎ](docs/software/MINIPC_FIRMWARE_HANDOFF.md)で現在の構成を確認する。
- **確定事項の正本:** [`docs/ARCHITECTURE_DECISIONS.md`](docs/ARCHITECTURE_DECISIONS.md)

---

## 現在の到達点（2026-12 時点）

- **ハードウェア / 自作基板:** 駆動ユニット・オドメトリ・中央基板の設計・製造を実施し、足回り実機は稼働中。上半身の実機統合はこれから。
- **オドメトリ / 自己位置推定:** STM32F405 + ICM-42688-P のジャイロ融合ファームを実機評価済み。UTM-30LX LiDAR と組み合わせた 2D 点群地図・自己位置推定コアをオフライン検証中。
- **シミュレーション / Sim-to-Real:** Isaac Sim PhysX 上で開幕 4 球回収・投入の通し試験を通過。実機ログとの同期ワークベンチ（`simulation/workbench/`）でモデル同定と制御改善を継続中。

---

## まず読むドキュメント

| 目的 | 文書 |
|---|---|
| プロジェクト全体の現在地・次の作業 | [`PROGRESS.md`](PROGRESS.md) |
| 設計上の確定事項（正本） | [`docs/ARCHITECTURE_DECISIONS.md`](docs/ARCHITECTURE_DECISIONS.md) |
| 文書全体の案内 | [`docs/PROJECT_DOCUMENT_INDEX.md`](docs/PROJECT_DOCUMENT_INDEX.md) |
| ソフトウェア設計の入口 | [`docs/software/README.md`](docs/software/README.md) |
| 運転・停止・再接続と Sim-to-Real 契約 | [`docs/communication/OPERATION_AND_SIM_CONTRACT.md`](docs/communication/OPERATION_AND_SIM_CONTRACT.md) |
| 通信データモデル (Protocol v2) | [`docs/communication/DATA_MODEL_V2.md`](docs/communication/DATA_MODEL_V2.md) |
| 基板設計（ユニット / 中央 / オドメトリ） | [`docs/electrical/`](docs/electrical/)・[`hardware/README.md`](hardware/README.md) |
| 制御・運動学・TF・自己位置推定 | [`docs/control/`](docs/control/) |
| ファームウェア開発・リリース管理 | [`firmware/README.md`](firmware/README.md)・[`docs/software/FIRMWARE_RELEASE_MANAGEMENT.md`](docs/software/FIRMWARE_RELEASE_MANAGEMENT.md) |
| シミュレーション可視化資料一覧 | [`output/sim-review/README.md`](output/sim-review/README.md) |

---

## リポジトリ構成

```text
firmware/          STM32G474 駆動ユニット / STM32F405 オドメトリ / 上半身ファームウェア
central_firmware/  Teensy 4.1 中央制御・協調制御・安全状態機械・ホストテスト
hardware/          KiCad 基板プロジェクト（unit-board-v2 / odometry-board-v2 / central-board 等）
simulation/        Isaac Sim PhysX シーン・SimSync ワークベンチ・制御評価スクリプト
tools/             自己位置推定・オドメトリ解析・USB/DualSense・実機計測ツール群
exports/           URDF モデル（公開時は完成版 STEP もここまたは Release で提供予定）
docs/              設計仕様・確定事項・通信契約・試験計画・資料画像 (docs/images/)
output/sim-review/ 人が確認するシミュレーション図表・比較レポート
mobile/            モバイル監視コンソール
esp32_gateway/     ESP32 ゲートウェイ関連
```

> **CAD ファイルの運用方針:** 設計途中の生 CAD（`.f3d` / `.SLDPRT` 等）は Fusion 側で履歴管理し、本リポジトリでは追跡しません。完成版のアセンブリ STEP は URDF とあわせて公開予定です。

---

## ビルド・テスト

```powershell
# STM32 ファームウェア (Windows / PowerShell)
.\firmware\scripts\build.ps1
.\firmware\scripts\flash.ps1
```

```bash
# 中央制御ホスト単体テスト (Linux / CMake)
cmake -S central_firmware -B central_firmware/build -DCENTRAL_BUILD_TESTS=ON
cmake --build central_firmware/build
ctest --test-dir central_firmware/build --output-on-failure
```

## 開発時のファイル管理

保存先・命名・mini PCの個体データ・公開手順は[ファイル管理ルール](docs/FILE_MANAGEMENT.md)。公開前は[チェックリスト](docs/checklists/PUBLIC_RELEASE_CHECKLIST.md)を使います。
