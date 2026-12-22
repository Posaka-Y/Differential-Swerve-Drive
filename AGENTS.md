# Differential Swerve Drive 開発ガイド

**試験・判定変更前に必読**　[試験を進めるための判断方針](docs/testing/TEST_POLICY.md)。現に危険があれば即停止する。異常履歴と現在の状態を分け、無励磁・台上・床上ごとに判断する。条件が変わらなければ同じ確認を繰り返さない。禁止条件を増やす前に対象操作と再開条件を明確にし、影響のない調査は続ける。

## ログ解析の既定手順

「ログ見て」「また止まった」「前回と比較」は [run-log-review](.claude/skills/run-log-review/SKILL.md) に従い、まず `uv run tools/review_log.py <試験IDまたはパス>`。比較は `--baseline <前回ID>`、上半身R同定は `upper-r`。直前の対象が明確なら聞き直さない。既存の要約と異常窓で不足する項目だけを追加解析する。繰り返す解析は既存ツール・テスト・この手順に反映し、毎回の使い捨てスクリプトを避ける。生ログの編集・再始動・書込みは解析に含めない。

## セッション開始

[STATUS.md](STATUS.md) で現在地を確認し、作業に関係する行だけ参照する。複数分野にまたがる作業では該当行を併用する。

| 作業 | 最初に引く資料 |
|---|---|
| V3試験 | ログ解析は [run-log-review](.claude/skills/run-log-review/SKILL.md)、点検は [v3-preflight](.claude/skills/v3-preflight/SKILL.md)、制御調整は [sil-tuning](.claude/skills/sil-tuning/SKILL.md) |
| 新アーキテクチャV3・正本4ファーム・ROS 2ハイブリッド | [中央・ホスト境界契約書 v3](docs/communication/CENTRAL_HOST_BOUNDARY_V3.md)、[正本ファーム](firmware/canonical/README.md)、[ROS 2層](ros2_ws/README.md)、[単一正本定数](config/robot_constants.json) |
| 実機操作・RC・停止／再接続・制御・Sim-to-Real | [運転・通信ライフサイクル](docs/communication/OPERATION_AND_SIM_CONTRACT.md) の該当節 |
| 通信・制御・センサー・Sim-to-Real | [データ仕様v2](docs/communication/DATA_MODEL_V2.md) と [wire台帳](docs/communication/schemas/protocol-v2.json) の対象データ |
| ファーム開発・書込み・実機の版照合 | [正本ファーム](firmware/canonical/README.md)、[ファーム作業ルール](firmware/AGENTS.md)、[ファームの現状](firmware/STATUS.md)、[版管理](docs/software/FIRMWARE_RELEASE_MANAGEMENT.md) |
| mini PCへ引継ぎ・端末切替 | [mini PC引継ぎ](docs/software/MINIPC_FIRMWARE_HANDOFF.md) の該当節 |
| 基板・配線・部品・KiCad | [基板案内](hardware/README.md)、[電気設計](docs/electrical/)、[電気・基板の確定事項](docs/decisions/ELECTRICAL_AND_PCB.md)、[調達BOM](docs/decisions/PROCUREMENT_AND_BOM.md)。KiCadのERC/DRC・部品選定は [.claudeの手順](.claude/skills/kicad-check/SKILL.md) |
| シム・モデル同定・夜間比較 | [シミュレーション](simulation/README.md)、[比較資料](output/sim-review/README.md)。夜間試験なら [夜間手順](docs/testing/NIGHT_SIM_WORKFLOW.md) |
| Git・ブランチ・並列作業・push | [Git運用ルール](docs/software/GIT_WORKFLOW.md) |
| ソフトウェア全般・該当文書が不明 | [ソフトウェア設計](docs/software/README.md)、[文書索引](docs/PROJECT_DOCUMENT_INDEX.md) |

[確定事項](docs/ARCHITECTURE_DECISIONS.md)（現行コア。電気・調達・旧試作は `docs/decisions/` へ分離済み）は作業の論点を検索して確認する。確定済みの判断は再議論せず、決定が追加・変更されたら同表に日付付きで記録する。[進捗ログ](PROGRESS.md) と [ファーム履歴](firmware/PROGRESS.md) は直近分のみ本体に置き、過去月分は `docs/archive/progress/`・`firmware/docs/archive/` へ分離済みのため、必要に応じて `rg` で検索する。

## 作業ルール

- 正本は `claude/sync-20261216` に一本化する。ビルド時の正本ソースの文字列置換パッチは禁止。
- 機能追加・移植・統合では[採用済み機能の引継ぎ確認](docs/software/GIT_WORKFLOW.md#feature-integration)を使う。変更前に残す挙動を決め、統合後の標準ビルドで利用者が結果を確認できるところまで試す。
- 並列作業は独立worktreeとファイルの排他所有を徹底し、子の直接pushは禁止。統合担当だけが干渉・混入を確認して正本をpushし、マージ後に不要なworktreeと一時ブランチを削除する。
- 実機の走行ログは[帰着まで1サイクル](docs/testing/ODOMETRY_CLOSED_TRIALS.md)が既定。経路全体を事前確認し、現地Options 1回で始点・中間静止・帰着を同一試験IDに連続収録する。途中の区間ごとに開始判断を求めない。中止・異常時は自動再開しない。
- 操作は簡単にし、古い指令や通信復旧で自動再始動させない。操作負担・機能制限・部品や配線の変更はユーザーへ相談する。
- Sim-to-Realでは制御core・状態機械・codecを共通化する。仕様策定・実装・ビルド・書込み・実機検証を区別する。試験・レビューの区切りごとに、共通ソース・設定・比較結果・mini PC引継ぎを作業ブランチへpushする。実機評価結果と書込み版は別途記録する。
- 実機版は [リリース台帳](firmware/releases/CURRENT.json) と個体の書込み履歴で確認する。原点・退避Flash・生ログはGit外。旧generic flash scriptは対象を照合してから使い、個体情報や認証情報は公開資料に含めない。
- 電気・通信等の正本は `docs/` の分野別文書。部品変更時はデータシートを確認してから要件書を更新する。ビルド用の追加スクリプトでは相対パスを使う。Windowsのcmd.exe経由で日本語パスを渡すと文字化けする場合がある。
- Ubuntuで画像・動画・PDF等の閲覧成果物を出力または案内する場合は、回答でリンクし、同じローカルファイルを `xdg-open` で開く。シムのレビュー資料は `output/sim-review/` に置き、同フォルダのREADMEへリンクと試験条件を記録する。生ログや中間データは各試験の作業ディレクトリに置く。

## 区切りの記録

- 該当分野の現状や次の作業が変わったら `STATUS.md` または `firmware/STATUS.md` の該当項目を差し替える。
- 経緯は `PROGRESS.md`、ファームの経緯は `firmware/PROGRESS.md` に日付付きで追記する。問題・試した方法・選んだ理由・確認範囲と次の作業を残し、代表ログや資料には条件と版を添える。
