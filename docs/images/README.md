# 資料画像フォルダ (`docs/images/`)

リポジトリの [README.md](../../README.md) や紹介資料で使う代表的な画像をまとめるフォルダです。
**公開用写真はすべて EXIF / GPS メタデータを除去し、長辺最大 1400 px に最適化して配置しています。**

## 実機写真（開発の軌跡・EXIF/GPS 除去済み）

| ファイル | 時期 | 内容 |
|---|---|---|
| `robot-hero-2026-11.jpg` | 2026-11 | 現在の機体全体（3 輪差動ステア + 上半身アーム） |
| `dev-01-2026-04-single-unit-proto.jpg` | 2026-04 | 単輪差動ステア初期試作 + DualSense |
| `dev-02-2026-05-drive-unit-v2.jpg` | 2026-05 | 駆動ユニット改良（アルミフレーム + M3508 × 2） |
| `dev-03-2026-07-odometry-lidar-unit.jpg` | 2026-07 | 3 輪オドメトリ + UTM-30LX LiDAR ユニット |
| `dev-04-2026-09-drive-unit-amt222.jpg` | 2026-09 | AMT222A-V 搭載 駆動ユニット |
| `dev-05-2026-09-cnc-plates.jpg` | 2026-09 | CNC アルミプレート切削加工 |
| `dev-06-2026-09-tri-chassis.jpg` | 2026-09 | 3 輪差動ステア シャーシ仮組み |
| `dev-07-2026-11-unit-pcb-mounted.jpg` | 2026-11 | 自作 STM32G474 ユニット基板 実装 |
| `dev-08-2026-11-wiring-led.jpg` | 2026-11 | 電装配線・LED リング点灯確認 |
| `dev-09-2026-11-field-test.jpg` | 2026-11 | フィールド試走 |

## シミュレーション・自己位置推定・基板設計図

| ファイル | 内容 | 元データ |
|---|---|---|
| `sim-physx-four-ball.png` | Isaac Sim PhysX による開幕 4 球連続回収・投入の統合試験 | `output/sim-review/physx-four-ball.png` |
| `sim-to-real-replay.png` | 実機走行ログと PhysX モデルの Sim-to-Real 再現比較 | `output/sim-review/sim-real-whole-replay-20261206.png` |
| `localization-map-overlay.png` | LiDAR (UTM-30LX) + 3 輪オドメトリの自己位置推定・地図照合 | `output/sim-review/u-shape-map-overlay.png` |
| `pcb-unit-board-top.png` | 差動ステアユニット基板（STM32G474RET6）トップビュー | `output/manufacturing/unit-v2-2026-09-26/preview-top.png` |
| `pcb-odometry-board-overview.png` | オドメトリ基板（STM32F405RGT6）構成図 | `docs/electrical/figures/odometry-board-overview.png` |

## 新しく写真を追加するとき

- 生写真・動画原本は Git 対象外の `.local/photos-raw/` へ保管してください。
- 公開する写真だけ EXIF / GPS を除去し、リサイズしてからこのフォルダへ追加します。
