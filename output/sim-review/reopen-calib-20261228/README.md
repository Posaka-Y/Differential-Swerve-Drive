# 実機再開初日「一発同定パイプライン」手順・リハーサル報告

2026-12-28 ・ パッケージ [`tools/reopen_calib/`](../../../tools/reopen_calib/) ・ [比較HTMLレポート](comparison_report.html) ・ [候補JSON](candidate_sim_params.json) ・ [検証サマリー](validation_summary.json) ・ [真値復元精度](rehearsal_accuracy.json)

> **運用上の絶対ルール（自動上書き禁止）**
> 本パイプラインは `config/robot_constants.json` および `config/camera_calibration.json` を**絶対に自動更新しない**。常に `candidate_sim_params.json`（`auto_apply: false`）と `comparison_report.html` を出力し、ホールドアウト合格・データ品質表を確認したうえで手動昇格する。判断基準は [TEST_POLICY.md](../../../docs/testing/TEST_POLICY.md) に従う。

---

## 1. 実機再開初日のワンコマンド実行

### 収録フォルダから一発同定（標準）

収録データ（CSV / JSONL / MCAP 混在可）を 1 フォルダ（例: `.local/reopen-day1/`）へ置き、リポジトリ直下で次を実行する（外部依存なし・標準 `python3` のみで動作）。

```bash
python3 -m tools.reopen_calib run \
  --input-dir .local/reopen-day1 \
  --output-dir .local/reopen-day1/report \
  --strict
```

個別ファイルを明示指定する場合：

```bash
python3 -m tools.reopen_calib run \
  --rolling .local/reopen-day1/rolling.csv \
  --suction .local/reopen-day1/suction.csv \
  --gyro .local/reopen-day1/gyro.mcap \
  --hand-eye .local/reopen-day1/hand_eye.jsonl \
  --output-dir .local/reopen-day1/report \
  --strict
```

### 合成データでの完全リハーサル再現

```bash
python3 -m tools.reopen_calib rehearsal \
  --output-dir output/sim-review/reopen-calib-20261228 \
  --data-dir /tmp/reopen_calib_rehearsal_inputs \
  --seed 20261228 \
  --strict
```

### 単体テスト実行

```bash
python3 -m unittest discover -s tools/reopen_calib -v
```

---

## 2. 現場チェックリスト（TEST_POLICY.md 段階別）

異常があれば即停止し、通信復旧や旧指令で自動再始動させない。過去の累計異常と観測中の新規異常は分けて記録する。

| 段階 | 対象モジュール | 事前確認・収録手順 | 必要サンプル目安 |
|---|---|---|---|
| **無励磁** | 共通前処理 | 動力隔離・指令元停止・カメラ/LiDAR/F405 の時刻同期と疎通確認。`config/robot_constants.json` の現在値を確認。 | — |
| **台上** | 4. Hand-Eye (`hand_eye.jsonl` / `.csv`) | 既知基準位置の床球／マーカーに対し、複数の $(\theta, R, Z)$ 姿勢（例: $\theta$ 6点 × $R$ 3点 × $Z$ 3点）で静止撮影し、カメラ検出 $(x,y)$ と既知 $(x,y)$ を記録。 | 36〜54 姿勢（学習70% / 検証30%） |
| **台上** | 2. Suction (`suction.csv`) | 静止球に対し吸着口中心を $(dx, dy)$（および必要に応じ $dz$）に振って吸着・試し上げ成否（`0/1`）を記録。境界付近（10〜18 mm）を厚めに採る。 | 80〜200 試行 |
| **床上** | 3. Gyro 180° (`gyro.mcap` / `.csv`) | 開始静止 1.5 s → ±180° 往復（CCW / CW 交互に各 4〜5 回、間に 0.6 s 静止）→ 終了静止 1.5 s を 1 サイクルで収録。 | 往復 8〜10 旋回 + 前後静止 |
| **床上** | 1. Rolling (`rolling.csv` / `.jsonl`) | 側面押し出し直後から完全停止（停止後 0.5 s 静止含む）までの球中心 $(t, x, y)$ を反復収録。 | 12〜16 試行（反発係数が必要なら衝突前後速度も併記） |

---

## 3. 入力ファイルスキーマ（自動認識）

`--input-dir` に `manifest.json`（`{"rolling": "...", "suction": "...", "gyro": "...", "hand_eye": "..."}`）を置くか、標準ファイル名（`rolling.{csv,jsonl,mcap}`, `suction.{csv,jsonl}`, `gyro.{mcap,csv,jsonl}`, `hand_eye.{jsonl,csv}`）で配置する。欠測（`NaN`/空欄）は自動除外して品質表へ件数を記録する。

- **Rolling**: `trial_id`, `t_s`, `x_m` (or `x_mm`), `y_m` (or `y_mm`), 任意 `split` (`train`/`holdout`), `v_before_m_s`, `v_after_m_s`
- **Suction**: `dx_mm` (or `dx_m`), `dy_mm` (or `dy_m`), `success` (`0/1`), 任意 `dz_mm`, `split`, `trial_id`
- **Gyro**: `t_s`, `gyro_z_rad_s` (or `gyro_rad_s` / `gyro_z_deg_s`), 任意 `segment_id`, `phase` (`rest`/`turn`), `known_angle_deg`, `split`（MCAP 生ストリームのみの場合は自動セグメント分割にも対応）
- **Hand-Eye**: `theta_deg` (or `theta_rad`), `r_m` (or `r_mm`), `z_m` (or `z_mm`), `cam_x_m`, `cam_y_m`, `ref_x_m`, `ref_y_m`, 任意 `split`, `pose_id`

---

## 4. 合成データ完全リハーサル結果（seed `20261228`）

現実的な測定ノイズに加え、欠測（NaN / フレーム欠落）と外れ値（LiDAR 30–65 mm スパイク 5%、吸着ラベル反転 3%、IMU 単発スパイク 3.5 rad/s、カメラ誤検出 28 mm ずれ）を注入した 4 系統（CSV / JSONL / MCAP 混在）でエンドツーエンド検証を実施。**全 4 モジュールのホールドアウト合格ゲートおよび全 17 項目の真値復元チェックが PASS。**

### モジュール別ホールドアウト検証

| モジュール | 入力形式 | 欠測除外 / 外れ値抑制 | Train / Holdout | ホールドアウト成績 | 判定 |
|---|---|---|---|---|---|
| 1. Rolling Resistance | CSV | 欠測 76 / 外れ値 63 | 10 / 4 試行 | 停止予測 RMSE **19.86 mm**・95%ile **28.76 mm**（基準 ≤45 / 85 mm） | **PASS** |
| 2. Suction Envelope | CSV | 欠測 3 / 反転抑制 2 | 147 / 50 試行 | 精度 **86.0%**・90%安全域適合率 **100.0%**（9/9） | **PASS** |
| 3. Gyro 180° Scale | MCAP | スパイク除去 19 / 欠落 0 | 6 / 4 旋回 | 残差 RMSE **3.36° → 0.101°**（方向別 **0.028°**） | **PASS** |
| 4. Hand-Eye Check | JSONL | 欠測 1 / 外れ姿勢 4 | 36 / 18 姿勢 | 2D 残差 RMSE **9.72 → 0.99 mm**・95%ile **1.49 mm** | **PASS** |

### 真値復元精度（抜粋・全 17 項目 PASS）

| モジュール | パラメータ | 真値 | 推定値 | 絶対誤差 | 許容誤差 |
|---|---|---:|---:|---:|---:|
| Rolling | `rolling_decel_m_s2` | 0.4200 | 0.4119 | 0.0081 | 0.0300 |
| Rolling | `rolling_mu` | 0.0428 | 0.0420 | 0.0008 | 0.0030 |
| Rolling | `restitution` | 0.0800 | 0.0765 | 0.0035 | 0.0200 |
| Suction | `r_safe_90_mm` | 7.8689 | 8.0603 | 0.1914 | 2.0000 |
| Suction | `anisotropy_ratio` | 1.3182 | 1.4442 | 0.1260 | 0.2500 |
| Suction | `center_bias_mm` | (1.80, −1.20) | (0.53, −1.77) | (1.27, 0.57) | 1.5000 |
| Gyro | `scale_factor` | 1.0185 | 1.0185 | <0.0001 | 0.0025 |
| Gyro | `bias_deg_s` | −0.2406 | −0.2471 | 0.0065 | 0.0400 |
| Gyro | `asymmetry_pct` | +0.1200% | +0.0900% | 0.0300% | 0.2500% |
| Hand-Eye | `mount_offset_r_mm` | +6.4000 | +6.3986 | 0.0014 | 1.0000 |
| Hand-Eye | `mount_offset_t_mm` | −3.8000 | −3.9045 | 0.1045 | 1.0000 |
| Hand-Eye | `z_slope_r / t (mm/m)` | +12.50 / −8.20 | +12.51 / −8.27 | 0.01 / 0.07 | 2.5000 |
| Hand-Eye | `theta_zero_offset_deg` | +1.3500° | +1.3442° | 0.0058° | 0.3500° |
| Hand-Eye | `base_origin_offset_mm` | (+2.70, −1.90) | (+2.83, −1.80) | (0.13, 0.10) | 1.0000 |

---

## 5. 生成物一覧

- [comparison_report.html](comparison_report.html) — 4 モジュール比較 SVG グラフ・品質表・候補 JSON プレビュー（単体完結 HTML）
- [candidate_sim_params.json](candidate_sim_params.json) — シム・制御反映用の候補 JSON（`auto_apply: false`）
- [validation_summary.json](validation_summary.json) — ホールドアウト検証結果・ゲート合否・データ品質統計
- [rehearsal_accuracy.json](rehearsal_accuracy.json) — 合成リハーサル真値復元チェック全 17 項目
