# ファイル管理・公開ルール

更新: 2026-11-06 / 適用: 人・Codex・Claude共通。新規ファイルと今後の更新から適用する。

## 作業開始とこの端末

ロボット搭載mini PCはDualSense入力・GUI・実機ログを扱い、USB CDCで中央V2（STM32G474）に接続する。
開発PCから引き継いだソースと、この端末の実機状態を区別する。端末の変更だけでFlash書込み・原点再保存を行わない。
作業はリポジトリルートで開始し、AGENTS.mdの必読資料とgit statusを確認する。
実機への接続・現在の検証範囲は[mini PC引継ぎ](software/MINIPC_FIRMWARE_HANDOFF.md)を参照する。
端末固有のパス・ポート・接続設定は.local/へ置く。共有手順には例・相対パスを使う。

## 保存先を一つに決める

| 内容 | 保存先 | Git・公開方針 |
|---|---|---|
| STM32ソース・テスト | firmware/ | Git管理。複製した日付別ソースを作らない |
| Teensy・中央core | central_firmware/ | Git管理 |
| ESP32 | esp32_gateway/ | Git管理。現在のUSB操作経路とは区別 |
| mini PC入力・操作・USBツール | tools/linux/、tools/usb/ | Git管理。設定例と実設定を分ける |
| KiCad編集元・共通ライブラリ | hardware/ | Git管理。基板別READMEで現行プロジェクトを指定 |
| 機構CAD編集元 | cad/current/ | 所有・再配布可能なデータのみ。mini PCでは取得省略可 |
| 正本仕様・手順 | docs/の分野別階層 | Git管理。既存の正本文書を更新する |
| 作業の現在地 | PROGRESS.md、firmware/PROGRESS.md | 結果・未確認・次の作業を短く追記 |
| 決定理由 | docs/ARCHITECTURE_DECISIONS.md | 日付・決定・詳細へのリンク |
| 生成PDF・製造出力・検証要約 | output/<用途>/<作業ID>/ | 原則ローカル。公開する必要のある成果物だけ明示追加 |
| 再現用・引継ぎ用FW | firmware/releases/<release_id>/ | 選別したHEX/BIN・manifest・SHA256SUMS。CURRENT.jsonから参照 |
| 実機ログ・原点・Flash退避・個体台帳 | .local/firmware/ | Git対象外。消去せず別媒体へバックアップ |
| その他の端末設定・秘密情報 | .local/ | Git対象外。共有用には匿名化した設定例を作る |
| 試作スクリプト・一時ファイル | tmp/<作業ID>/ | Git対象外。再利用する処理はtools/等へ移して手順を残す |
| ビルド・仮想環境・キャッシュ | 各プロジェクトのbuild/、.pio/、.venv/等 | Git対象外 |
| 廃止資料 | archive/<作業ID>/ | 必要時に移動元・後継・理由を記載。秘密情報の保管先にはしない |

新しいトップレベルフォルダは増やさない。output/に統一し、outputs/には新規保存しない。
既存のCNC/・stl/・exports/・outputs/および既存output履歴は互換性のため残す。
CAD由来の新規生成物はoutput/cad/<作業ID>/へ置く。既存の自動出力先はスクリプトと参照を一緒に直してから変更する。

## 名前と文書の増やし方

- 新しいディレクトリとスクリプトは英小文字の意味のある名前。スクリプト名は既存分野の慣例に合わせる。
- 継続更新する仕様は既存のUPPER_SNAKE_CASE.mdに合わせ、日付を名前に付けず同じ正本を更新する。
- 一回の検証・製造・調査はYYYY-MM-DD_<topic>を作業IDにする。同日の再試行は-r02等で分ける。
- final・final2・最新版・コピー・backupを版識別に使わない。ソースの過去版はGit履歴で辿る。
- 一つの事実を複数文書へ全文コピーしない。READMEは要約と正本への相対リンク、PROGRESSは結果と証跡へのリンクにする。
- 新しい資料には目的・日付・状態（案/採用/廃止）・検証範囲・正本/出典を記す。文書索引にも入口を追加する。
- 既存ファイルの大量改名・移動を通常作業に混ぜない。移動は専用変更で行い、参照・生成スクリプト・ビルド設定も確認する。

## 毎回の終了時

1. git status --shortで追加・変更を確認し、成果物・個体情報が混ざっていないか見る。
2. git addは対象パスを明示する。特にoutput/やhardware/を無確認で一括追加しない。
3. git diff --cached --statとgit diff --cachedを確認する。大きなバイナリは必要性・出所を説明する。
4. 関連する文書入口とPROGRESSを更新。実装済み・ビルド済み・書込み済み・実機検証済みを分ける。
5. 端末切替は変更を保存してから同期し、次の端末では作業状態を確認してgit pull --ff-only。同じファイルを2台で同時編集しない。

.local/はGitでは同期されない。原点・Flash退避・重要な生ログは独立したバックアップを保持し、Gitの整理で削除しない。
.gitignoreはすでに追跡中のファイルや過去のcommitを非公開にしない。

## 公開の進め方

公開は「リポジトリ全体を公開する」と「選別した配布物をReleaseへ添付する」を区別する。
リポジトリ全体を公開する場合は過去のGit履歴も対象。配布ZIPはリポジトリ全体から作らず、対象ファイルを列挙して作る。

1. docs/checklists/PUBLIC_RELEASE_CHECKLIST.mdを公開版ごとに複製し、output/releases/<release_id>/で記録する。
2. ソースはclean commitで固定。ソースcommit・依存版・再現手順・対象基板・通信版を揃える。
3. README・ライセンス・第三者素材の再配布条件・検証範囲・既知の制約を確認する。権利不明のメーカーCAD/インストーラは配布しない。
4. firmwareの候補・完全な検証成果物はoutput/firmware/releases/に保持し、Git引継ぎ用には必要なportable版だけfirmware/releases/へ選別する。版の詳細は[FW管理](software/FIRMWARE_RELEASE_MANAGEMENT.md)に従う。
5. 配布ファイル一覧・manifest・SHA256SUMS・CHANGELOGを一組にする。相対リンクと展開後の手順を確認する。
6. 実施した検証だけ記録し、同じrelease_idで配布物を上書きしない。変更は新しい候補番号で出す。

既存資料の整理・履歴監査・ライセンス決定は別作業。規約を置いただけで公開準備完了とはしない。
