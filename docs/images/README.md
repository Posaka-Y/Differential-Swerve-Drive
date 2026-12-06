# 資料画像フォルダ (`docs/images/`)

リポジトリの [README.md](../../README.md) や紹介資料で使う代表的な画像をまとめるフォルダです。

## 現在登録している画像

| ファイル | 内容 | 元データ |
|---|---|---|
| `sim-physx-four-ball.png` | Isaac Sim PhysX による開幕4球連続回収・投入の統合試験 | `output/sim-review/physx-four-ball.png` |
| `sim-to-real-replay.png` | 実機走行ログと PhysX モデルの Sim-to-Real 再現比較 | `output/sim-review/sim-real-whole-replay-20261206.png` |
| `localization-map-overlay.png` | LiDAR (UTM-30LX) + 3輪オドメトリの自己位置推定・地図照合 | `output/sim-review/u-shape-map-overlay.png` |
| `pcb-unit-board-top.png` | 差動ステアユニット基板（STM32G474RET6）トップビュー | `output/manufacturing/unit-v2-2026-09-26/preview-top.png` |
| `pcb-odometry-board-overview.png` | オドメトリ基板（STM32F405RGT6）構成図 | `docs/electrical/figures/odometry-board-overview.png` |

## 実機写真を追加するときの推奨ファイル名

実機写真を追加する場合は、このフォルダへ以下の名前で配置すると [README.md](../../README.md) からそのまま参照しやすくなります（公開前に背景の映り込み・個人情報・個体ID等がないか確認してください）。

- `robot-overview.jpg` — 機体全体の外観写真
- `drive-unit-closeup.jpg` — 差動ステアユニット単体のクローズアップ
- `pcb-assembled.jpg` — 実装済み自作基板（ユニット基板 / 中央基板 / オドメトリ基板）
- `upper-body-suction.jpg` — 上半身アーム・30 mm EDF 吸着機構
