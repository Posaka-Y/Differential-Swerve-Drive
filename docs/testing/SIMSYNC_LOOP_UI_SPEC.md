# SimSync Phase 4 UI/UX 仕様書（Real → Sim → Night → Field ループ）

SimSync（`simulation/workbench/`、GTK 3 + WebKitGTK + Python 標準ライブラリ）を刷新し、**「昼の実機ログ → 物理同定（Real→Sim）→ 夜間自動最適化（Sim→Control）→ 実機確認（Field）」**の二重ループを迷わず回すための UI/UX・API・実装仕様。

- **想定ユーザー**: 一人ロボコン開発者・AI 連携運用者。「中身の数式や細部設定を毎回考えなくても、頭空っぽで迷わず 1 アクションで進められる」体験を最優先とする。
- **デザイン方針**: シンプルな英語ベース（技術記事・Hackaday 等のスクリーンショットにそのまま使えるミニマルさ）。専門用語・版 ID・SHA は `<details>` に隠し、**改善推移グラフ（Error trend）**だけは Overview 前面に常設する。LLM 診断本文は日本語表示を許容する。
- **実機評価の前提**: 手計測（定規での横ずれ手入力等）は廃止し、**実機評価はすべてログ（`series_id`）からの自動判定**に統一する。
  - **フィールド完成前**: コの字プラットフォームの「出て戻る」シーケンスのログ（LiDAR＋F405）から、帰着再現性（x/y/yaw）と距離精度を自動評価する。
  - **フィールド完成後**: 特徴点の多い本番フィールドでの自己位置推定（F405＋LiDAR）へそのまま差し替え、全タスク（直動・並進・旋回・曲線・ボール拾い）の軌跡誤差を自動評価する。

---

## 0. 既存データ契約との対応

- 物理モデル版: `.local/sim-real-lab/model-refinement/current.json` および `<ver>/model.json`、`candidates/`（未作成時は公称モデル）。
- 夜間予約: `.local/sim-real-lab/night-plan.json`（スキーマ: `docs/testing/schemas/night-plan.schema.json`）。
- 夜間実行成果物: `tmp/straight-f405-lab-YYYYMMDD-night/` 配下の `run-manifest.json`・`pdca.json`・`pdca-contract.json`・`summary.json`。
  - `run-manifest.json` が無い旧形式フォルダ（例: 2026-12-07 高 rpm ラン）は `summary.json` のみ読み、旧形式として扱う。
- 朝レポート: `output/sim-review/nightly/YYYY-MM-DD/(index.html|evidence.md|drift.json)`。
- 実機確認記録（新規）: `.local/sim-real-lab/field-checks/<task>/<UTC>.json`。

---

## 1. 情報設計と状態遷移

### 画面構成（既存 URL は一切破壊しない）

```text
SimSync ─┬─ Home（/）……………… タスクカード一覧（新しい入口）
         ├─ Task（/loop/?task=<id>）
         │    ├─ Overview（既定）… 判定、次の1アクション、Error trend、Real vs Sim、昨夜要約
         │    ├─ Real   … 実機ログ一覧と Real vs Sim 比較（既存 motion_series を参照）
         │    ├─ Sim    … 採用中モデル、候補、再同定
         │    ├─ Night  … 今夜の予約（3項目＋Skipトグル）、昨夜の結果
         │    └─ Field  … 夜の候補を実機ログ（series_id）で自動照合した結果
         └─ Tools ▾（右上ドロップダウンに集約。普段は前面に出さない）
              Spin fixture → /fixture/      Manual motion → /motion/manual/
              Wall straight → /straight/    Raw history → /motion/review/
              Setup → /motion/setup/        Guided (legacy) → /motion/
```

- 変更するルーティングは `/` のみ（旧 `guided.html` から新 Home へ切替）。`/motion/` は従来の Guided 画面として残す。
- 上部バーは全 Task 画面で固定:
  `SimSync | [Task ▾] | Overview Real Sim Night Field | Copy Prompt for AI | Tools ▾`

### 状態判定（タスクごとに 1 つだけ。優先順位順）

ループ各段（Real / Sim / Night / Field）は `idle | running | done | error` を持つ。タスク全体の判定はファイル上の事実のみから次の優先順で決定する。

| # | 判定（色） | 条件 | 次の 1 アクション |
|---|---|---|---|
| 1 | **Stuck**（赤） | `pdca.status=="failed"` / `pdca.diagnostics[]` に未解消の `plateau` または `repeated_validation_failure` / `nightly.json.phase=="error"` / モデル未解決または SHA 不一致 / 1 件も消化せず `deadline_reached` | **Copy Prompt for AI**（`stuck` テンプレート） |
| 2 | **Re-fit Needed**（橙） | 採用中モデル予測と最新実機ログの差が `refit_threshold` 超過 / 採用モデルなし / モデル採用後に未照合の新規実機シリーズが増えた | **Re-fit model**（Sim タブの propose / nightly 比較を起動） |
| 3 | **Good · Field Check**（緑） | `pdca.status=="validated"` かつ、その候補の Field ログ照合が未実施 | **Run Field Check**（Field タブへ） |
| 4 | **Ready for Tonight**（青） | `night-plan.enabled==true` かつ対象 `task_id` 一致・モデル解決済み・当夜 manifest 未固定 | 主ボタンなし（`Starts 00:00 · 6 h` 表示＋補助 `Edit plan`） |
| 5 | **Good**（緑） | 最新の Field 照合が `pass` かつ以降に新規問題なし | **Plan next night**（Night タブへ） |
| — | **Idle**（灰） | `enabled==false` または他タスク予約中 | **Use tonight for this task** |

**安全契約（`OPERATION_AND_SIM_CONTRACT.md` 準拠）**
- 判定は読み取り専用で計算する。古い指令や画面再読込で勝手に再始動しない。
- POST はユーザーの明示クリック時のみ送信する。
- 当夜の `run-manifest.json` 固定後に `night-plan.json` を更新した場合は、当夜には反映されないため画面へ `Applies from next freeze` を明示する。
- 実機のフラッシュ書込みや自動発進機能は持たせない。

---

## 2. 各画面のレイアウトと表示方針

### Home（`/`）
- タスクカードを並べる（`Straight 3 m` を有効、他タスク `Translate 8-dir` / `Spin` / `Curve Tracking` / `Localization (offline)` / `Ball Pickup` はランナー実装まで灰カード `Coming soon` で予約不可）。
- 各カードに 判定バッジ・主要指標の最新値・ミニ推移スパークライン・`Open` ボタンのみ表示。

### Overview（`/loop/?task=<id>` 既定・記事スクショ用メイン画面）
- **前面に出すもの**:
  1. ステータスバナー（判定チップ＋英語 2 行要約 `headline` / `subline`＋主ボタン 1 つ）
  2. 4 段パンくず（`Real → Sim → Night → Field` の状態・最新日付）
  3. **Error trend（改善推移グラフ）**
  4. **Real vs Sim（最新ログの重ね描き＋終点誤差 3 本バー）**
  5. **Last night 要約**（ラウンド数・通過数＋AI 診断本文は日本語のまま表示）
- **`<details> Details` に隠すもの**:
  - `model_ver` / `ctrl_ver` / `fw_ver` / 入力 SHA / `holdout_id`
  - A/A noise floor と実効改善閾値
  - 採点契約（`pdca-contract.json` の `max_worst_delta`）
  - ラウンド表（`round / action / choice / passed / objective / reasons`）と有効ペア数
  - `evidence.md`・`output/sim-review/nightly/<date>/index.html`・生 JSON 表示

### Real タブ
- 実機シリーズ一覧（日付・条件・完了本数・自動評価指標）と Real vs Sim 図を表示。
- 主ボタン `Record real runs` は既存の `/motion/`（Guided フロー）へ遷移し、完了後に戻れるようにする（計測 UI の二重実装はしない）。

### Sim タブ
- 前面: 採用中モデルカード（例: `Current model · fitted Dec 6 · friction 0.45 ± 0.05`）、Real vs Sim 誤差の閾値判定、候補モデル一覧＋`Adopt` ボタン。
- `Details`: `artifact_sha256`、`parameters` 分布（`center` / `half_width` / `unit`）、`profiles` scope、SHA 不一致時の公称フォールバック理由。

### Night タブ
- 前面（予約フォームは **3 項目＋トグルのみ**）:
  1. `Task`（ドロップダウン）
  2. `Model`（`Nominal` / `Current`。`Current` 選択時は `model_profile` を自動補完）
  3. `Budget`（1–6 h スライダー）
  - `Skip tonight` トグル（`enabled` 切替）。`search_engine` と `fw_ver` は `Details` へ格納。
- 下半分: 昨夜の結果（英語ラベル: `exploring→Running`, `validated→Candidate passed`, `rejected→No improvement`, `no_candidate→Nothing to try`, `deadline_reached→Out of time`, `failed→Failed`）、最良候補、AI 所見（`pdca.diagnostics[-1].reason` / `next_check`）。

### Field タブ（ログ自動評価専用・手入力なし）
- 前面: 検証対象の夜候補（例: `Backward · lateral gain 30°/m`）と実機確認の 3 行ガイド（コの字プラットフォーム往復／本番フィールド自己位置推定）。
- 実機走行は既存 `/motion/` で行い、このタブでは **記録済み `series_id` を選んで紐づけるだけ**（手入力フォームは置かない）。
- 紐づけ時にログから自動抽出した指標（帰着位置誤差 x/y/yaw・距離再現性、フィールド完成後は自己位置推定軌跡誤差）と閾値から `pass | reject` を自動算出・保存し、Overview の判定と Error trend（●）へ反映する。

### デザイン規約
- 白地ベース＋グレースケール本文＋アクセント 1 色。判定 4 色（赤/橙/緑/青）は必ずテキストと併用。
- システム sans フォント、数値は `tabular-nums`。
- 外部 CDN 禁止（完全オフライン動作）。グラフはインライン SVG で描画。

---

## 3. 可視化仕様（Error trend & Real vs Sim）

### Error trend（全タスク共通 SVG コンポーネント）
- **X 軸**: 夜の日付（`manifest.started_at[:10]`）
- **Y 軸**: タスク定義の主指標（直動なら mean peak lateral [mm]、下が良い）
- **系列**:
  - `Baseline`（灰破線）: `summary.drift.points[].initial_score_m`
  - `Best candidate`（アクセント実線）: `drift.points[].candidate_score_m`（holdout 不在の夜は passed 最良 `objective` を白抜き点で表示）
  - `Field result`（塗りつぶし丸 ●）: Field ログ自動照合の実測値
  - `Model adopted`（細縦線＋▲）: `model-refinement/<ver>/model.json` の採用日
  - `A/A noise band`（薄い帯）: **`Details` 展開時のみ表示**（`pdca.aa_noise_floor_m × aa_noise_multiplier`）
- **重要ルール**: `holdout_id` または `model_ver` が切り替わった箇所では**折れ線を切断し `"new baseline"` ラベルを置く**（比較不能な条件を 1 本の線で繋がない）。見出しに初夜比の変化率（例: `−23% vs first night`）を大きく表示する。
- タスク間の指標差は `task_registry.py` の `trend_adapter` で吸収する。

### Real vs Sim
- 左: 上面 x-y 軌跡重ね描き（実機複数回＝灰細線、シム予測＝アクセント太線、終点丸＋方位矢印）。
- 右: 終点／帰着誤差の 3 本バー（`x [mm]` / `y [mm]` / `yaw [deg]`）＋閾値ライン（超過バーは橙）。
- `motion_series.state(id)` を `trace_xy(series)` で正規化し、軌跡データが無い場合は終点バーのみ描画する。

---

## 4. `Copy Prompt for AI` 仕様

上部バー常設（Stuck 時は主ボタンにも配置）。押下すると `GET /api/prompt?task=&kind=auto` を取得し、クリップボードへコピー（`navigator.clipboard.writeText`＋非表示 `textarea` の `execCommand('copy')` フォールバック）＋プレビューモーダル表示（`Copied · 4.2 KB`）。▾ から `kind` の手動選択も可能。

### テンプレート 6 種（`auto` は現在の判定から自動選択）
- `stuck`: trigger・直近連続失敗・`errors[]`・AI 診断 → 探索範囲／物理モデル／制御構造の切り分けと次の反証実験 1 件、`night-plan.json` 変更案を依頼。
- `refit`: 実機ログとシムの終点／帰着誤差、現行モデル版・分布 → 誤差を最も説明するパラメータと次照合 2 条件を依頼。
- `tonight`: `night-plan.json` と前夜結果 → 今夜予約の妥当性を 1 段落レビュー依頼。
- `field`: 合格候補パラメータとシム改善量 → コの字往復／自己位置推定での確認手順 3 行を依頼。
- `new_task`: タスク雛形と `TaskSpec` 要件 → 新タスクの `TaskSpec` 実装を依頼。
- `error`: 例外文とログ末尾 40 行 → 原因特定と最小修正を依頼。

### 秘匿・サイズ制約（単体テストで強制）
- 出力パスはリポジトリ相対パスのみ。`/home/`・SSH host（`straight-ssh.json`）・環境変数・API キーを絶対に含めない。
- 上限 12 KB（rounds が多い場合は最新 5 件＋最良 1 件のみ抜粋）。

---

## 5. バックエンド API・モジュール構成（`simulation/workbench/`）

すべて Python 標準ライブラリのみで実装し、純粋関数として単体テスト可能にする。

### 新規モジュール
- `task_registry.py`: タスク定義レジストリ（`id`, `title`, `night_task_id`, `metric`, `refit_threshold`（初期値: 位置 `10 mm` / ヨー `1.0°`、タスク別に上書き可）, `real_condition_filter`, `trend_adapter`, `field_evaluator`, `enabled`）。
- `loop_status.py`: `nights(task)`, `trend(task)`, `model_state(task)`, `verdict(task)`（manifest なし旧フォルダ互換）。
- `loop_prompt.py`: 6 テンプレート生成＋秘匿フィルタ＋12 KB トリム。
- 静的ファイル: `loop/index.html`, `loop/loop.js`, `loop/loop.css`。

### `app.py` 追加ルート
| メソッド・パス | 役割 | 参照先 |
|---|---|---|
| `GET /`（変更） | 新 Home（`loop/index.html`） | — |
| `GET /loop/(index.html\|loop.js\|loop.css)` | 新 UI 静的配信 | `simulation/workbench/loop/` |
| `GET /api/tasks` | タスク一覧・判定・スパークライン | `task_registry`, `loop_status` |
| `GET /api/loop?task=` | Overview 用の統合スナップショット | `loop_status` |
| `GET / POST /api/night-plan` | 予約読込・検証＋原子的保存（`job_lock` 不要） | `.local/sim-real-lab/night-plan.json`, `night_plan.read_plan` |
| `GET /api/nights?task=` | 夜間実行一覧・ラウンド要約 | `tmp/straight-f405-lab-*-night/` |
| `GET /api/model?task=` | 採用モデル・候補・SHA 照合状態 | `model-refinement/`, `motion_model.resolve` |
| `GET /api/prompt?task=&kind=` | AI 用 Markdown プロンプト生成 | `loop_prompt` |
| `POST /api/field-check` | `series_id` 必須でログ自動評価し保存（`job_lock` 不要） | `.local/sim-real-lab/field-checks/<task>/<UTC>.json` |
| `GET /review/nightly/<YYYY-MM-DD>/(index.html\|evidence.md\|drift.json)` | 夜間レポート中継（正規表現でパストラバーサル防止） | `output/sim-review/nightly/` |

**`app.py` 実装上の注意**
- `do_POST` の allowlist・Origin/Host 検証・本文上限 4096 B を `/api/*` にも適用する。
- `/api/*` の POST は `job_lock` 取得前に分岐させ、Isaac 実行中でも予約保存・Field 記録をブロックしない。
- Field 記録は `series_id` 必須とし、手入力は受け付けない（422 返却）。既存処理の呼び出しは現行 POST（`/motion/propose`, `/motion/nightly`, `/motion/adopt-model`）を再利用する。

### Field 記録スキーマ
```json
{
  "schema_version": 1,
  "task": "straight_course",
  "night": "2026-12-08",
  "choice": "backward/30",
  "parameters": {"direction": "reverse", "lateral_gain_deg_per_m": 30},
  "ctrl_ver": "0123456789ab",
  "series_id": "<existing motion_series id>",
  "evaluation_mode": "u_platform_return|field_localization",
  "measured": {"return_x_mm": 3.2, "return_y_mm": 4.8, "return_yaw_deg": 0.35, "distance_error_mm": 4.1},
  "result": "pass",
  "created": "2026-12-08T05:10:00+00:00"
}
```

---

## 6. Phase 4 実装ステップ（Codex へ順に渡す単位）

1. **Registry & 状態判定**: `task_registry.py`・`loop_status.py`＋単体テスト（正常夜・plateau 夜・manifest なし旧夜の 3 fixture と全判定優先分岐）。
2. **Backend API**: `/api/tasks`, `/api/loop`, `/api/nights`, `/api/model`, `/api/night-plan`, `/review/nightly/...` を `app.py` へ追加（Origin なし 403、不正 plan 422、manifest 固定後保存の `next_freeze` フラグをテスト）。
3. **画面骨格**: `loop/index.html`・`loop.js`・`loop.css`（Home・Overview・固定上部バー・`Tools ▾`）と `/` 切替。既存 5 ルートが 200 を返す回帰テスト。
4. **Error trend SVG**: `model_ver` / `holdout_id` 切替時の線切断＋`"new baseline"`、`▲` モデル採用、`Details` 内 A/A noise band。
5. **Real vs Sim 可視化**: `trace_xy` 正規化＋x-y 軌跡重ね描き＋終点誤差 3 本バー。
6. **Night タブ**: 3 項目予約フォーム＋`Skip tonight`＋昨夜要約＋`Details` ラウンド表＋レポートリンク。
7. **Copy Prompt for AI**: `loop_prompt.py` の 6 テンプレート＋モーダル＋クリップボード代替＋秘匿テスト（`/home/`・SSH host・`KEY` 不含、12 KB 以内）。
8. **Field タブ（ログ自動照合のみ）**: `POST /api/field-check`（`series_id` 必須・自動採点・手入力なし）と Error trend（●）・Good 判定への反映。
9. **2 つ目タスク雛形とドキュメント**: `Translate 8-dir`（`enabled=False`）追加、`simulation/workbench/README.md` と `PROGRESS.md` 更新。
