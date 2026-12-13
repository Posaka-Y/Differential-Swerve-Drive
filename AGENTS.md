# Differential Swerve Drive 開発ガイド(Claude / Codex 共通)

差動ステアユニット3基の移動機構。M3508+C620(ユニットあたり2組)、AMT222A-V、STM32G474自作基板、中央Teensy 4.1、mini PC GUIで構成する。

## ファイル管理と作業端末

- 実機の走行ログは[帰着まで1サイクル](docs/testing/ODOMETRY_CLOSED_TRIALS.md)が既定。経路全体を事前確認し、現地Options 1回で始点・中間静止・帰着を同一試験IDに連続収録する。途中の区間ごとに開始判断を求めない。中止・異常時は自動再開しない。
- 新規作成・更新は `docs/FILE_MANAGEMENT.md` に従う。公開前は `docs/checklists/PUBLIC_RELEASE_CHECKLIST.md` を使用する。
- ロボット搭載mini PCでの作業では、DualSense入力・GUI・USB CDC・実機ログを扱う端末として認識する。実機状態は引継ぎと読戻しで確認し、Git上のソースだけから書込み済みと推定しない。
- 個体ログ/設定/原点/Flash退避は `.local/`、一時作業は `tmp/`、新規生成物は `output/`。公開用ソース・正本仕様と混在させない。
- 各セッションの開始時に上記規約を読み、終了時に追加ファイルと公開対象を確認する。

## セッション開始時に必ず読むもの

端末を切り替える場合は`docs/software/MINIPC_FIRMWARE_HANDOFF.md`も参照。実機版は`firmware/releases/CURRENT.json`、個体原点/退避FlashはGit外。旧generic flash scriptを対象未確認で使わない。

1. `PROGRESS.md` — プロジェクト全体の現在地と次の作業
2. `docs/ARCHITECTURE_DECISIONS.md` — 確定事項(ここに書いてあることを再議論しない)
3. `docs/software/README.md` — ソフトウェア設計の入口と実装状況
4. `docs/communication/OPERATION_AND_SIM_CONTRACT.md` — 運転・停止・再接続とSim-to-Realの共通設計。2026-11-03ユーザー指定の必読資料
5. `docs/software/FIRMWARE_RELEASE_MANAGEMENT.md` — 基板/ファーム/通信/設定の版、成果物と書込み履歴、公開時の管理。必読
   - 通信/制御/センサー/Sim-to-Real作業では `docs/communication/DATA_MODEL_V2.md` と `docs/communication/schemas/protocol-v2.json` も必読。周期データの意味・単位とbyte配置を合わせて確認する。
6. 作業対象に応じて `docs/PROJECT_DOCUMENT_INDEX.md` から該当ドキュメント
7. ファームを触るなら `firmware/AGENTS.md` と `firmware/PROGRESS.md`
8. シミュレーション作業では [可視化資料の一覧](output/sim-review/README.md) も確認する。

## 主要な確定事項(詳細はARCHITECTURE_DECISIONS.md)

- ユニット基板: STM32G474RET6(LQFP64)直載せ自作基板。NUCLEO-G474REは開発検証用
- 通信: 駆動基板は2バスCAN。中央向けFDCAN1はCAN FD nominal 1Mbps/data 2Mbps(BRS)、C620専用FDCAN2はClassic CAN 1Mbps。中央TeensyはCAN3=駆動、CAN1=センサー、CAN2=拡張。RS485案は廃止
- 中央制御: Teensy 4.1(汎用CANマスタボードとして設計)。mini PCとはUSB-CDC
- 給電: 中央24V→5V降圧を4線ハーネス(COMM_A/B+5V+GND)で分配。基板上で3.3V生成
- エンコーダ: AMT222A-V(12bit、5mmボア)をステア軸1:1直結。ゼロ点はMCU Flash保存
- オドメトリ: 3輪構成(AMT102 x3、Z相なし4線VCC/GND/A/B、TIM2/TIM3/TIM4 Encoder Mode)。専用STM32F405RGT6基板(unitId=4、2026-07-25にG474から変更)がx/y/θを中央CANへ配信。I2C磁気エンコーダ案は2026-07-08廃止
- コネクタ: 信号JST XH、電源XTシリーズ
- 推奨ピン割当: ユニット基板は`docs/electrical/CARRIER_BOARD_REQUIREMENTS.md`、オドメトリ基板は`docs/electrical/STM32F405_ODOMETRY_PIN_ASSIGNMENT.md`の表が正本

## ルール

- このUbuntu環境で動画・画像・PDFなど、人が閲覧する成果物を出力した場合は、回答にファイルへのリンクを載せ、同じファイルを `xdg-open` で既定アプリに開く。リンクだけを作成した場合も、対象がローカルの閲覧用ファイルなら同様に開く。
- シミュレーションで人が確認する画像・動画・図表・比較レポートは `output/sim-review/` にまとめ、同フォルダの `README.md` に資料へのリンクと試験条件を追記する。生ログや再現用の中間データは各試験の作業ディレクトリに置き、必要な資料から辿れるようにする。

- 操作は簡単に、内部では古い指令や通信復旧で勝手に再始動しない。通常の内部設計はこの方針で進め、細部ごとの確認を繰り返さない。操作負担・機能制限・部品/配線の変更に関わる判断はユーザーへ相談する。
- Sim-to-Realでは制御core・状態機械・codecを共通化する。仕様策定/実装済み/ビルド済み/書込み済み/実機検証済みを区別し、公開資料には個体情報や認証情報を混在させない。

- 設計判断が確定したら `docs/ARCHITECTURE_DECISIONS.md` の確定事項テーブルへ日付付きで追記する。
- **セッション終了時(またはキリの良い区切り)に `PROGRESS.md` へ「やったこと・現在の状態・次の作業」を追記する。** ファーム作業は `firmware/PROGRESS.md` 側に書く。
- 開発の経緯を後で記事にできるよう、節目の進捗に「何に困ったか・何を試したか・なぜその案を選んだか・どこまで確かめたか」を短く残す。代表的な写真・動画・比較図・ログがあれば、試験条件や版と一緒に参照先を添える。
- 作業がキリの良いところまで進んだら、進捗記録と関連変更をまとめてコミットし、作業ブランチを `origin` にプッシュする。完了時にブランチ名とコミットIDを共有する。
- docsの正本は `docs/electrical/`、`docs/communication/` 等の階層側。ルート直下の `DIFFERENTIAL_STEER_CARRIER_BOARD_REQUIREMENTS.md` 等は旧版メモ(冒頭に注記あり)。
- ネット名・信号名の命名規則は `docs/communication/COMMUNICATION_NAMING_AND_IDS.md` に従う(COMM_A/B抽象名、`_N`はLow active等)。
- 部品を変更する場合はデータシートを確認してから要件書を更新する(推測で書かない)。

## KiCad(ERC/DRCチェック・部品選定)

`.claude/skills/kicad-check/SKILL.md`参照。Codexはスキル自動起動はしないが、内容はそのまま手順書として使える。

## ビルド・書き込み(firmware)

```powershell
.\firmware\scripts\build.ps1          # Debugビルド
.\firmware\scripts\flash.ps1          # ビルド+SWD書き込み
```

ツールチェーンは `firmware/scripts/toolchain.ps1` が自動発見する(Arm GCC 14.2、STM32Cube拡張バンドルのCMake/Ninja/Programmer)。手動PATH設定は不要。

## 作業パスの注意

作業フォルダに日本語(`趣味`)が含まれる。cmd.exe経由で絶対パスを渡すツールは文字化けすることがある(CMakeのPOST_BUILDで実際に発生し、相対パス化で回避済み)。ビルド系の追加スクリプトは相対パスで書くこと。

- SimSync の制御改善は試験・レビューの区切りごとに、共通ソース・設定・比較結果・mini PC 引継ぎを作業ブランチへ push する。現地での評価結果と書込み版は別途記録する。
