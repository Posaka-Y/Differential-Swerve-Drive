# 走行ログ形式 v1（ランディレクトリ）

作成2026-11-20。目的は次の3つ。

- 後のパラメータ同定（車輪・操舵・機体yawのモデル化、ゲイン設計）で、復号・単位・符号の解釈をやり直さずに済むこと
- AIに解析させるとき、生ログを読ませずに要約と必要な部分だけで判断できること
- 生のwire記録は失わず、再解析の正本として残すこと

ツール: `tools/linux/runlog.py`（`convert` / `summary` / `query`）。既存のrunnerログ（`canable_rc.py` のJSONL）を後から変換できる。

## 1. 構成

```
.local/runs/<YYYYMMDD-HHMMSS>_<name>/
  manifest.json        実行条件・版・設定・チャネル一覧（小）
  raw.jsonl.gz         runnerの生ログそのまま（正本）
  signals/<ch>.csv.gz  復号済みの時系列。1チャネル1ファイル、1行1サンプル
  events.jsonl         モード切替・試験イベント・異常
  summary.json         AI用の要約（目安50KB以下）
```

個体のログ・設定・原点を含むので `.local/` に置き、Gitへは入れない。公開するときは `summary.json` から個体情報を除いたものに限る。

## 2. 時刻

- `t` = runner開始からの秒（host monotonic基準）。全チャネル共通の結合キー。
- `t_host` = host monotonicの生値。
- ノード時計は別列（`t_node_s`=駆動ユニットの `time_us`、`t_capture_s`=ODOMの `capture_us`）。ノード時計とhost時計の対応（オフセット・ドリフト）は推定していない。同定で遅れを議論するときは、どの時計の差かを明記する。
- `t` は受信または送信の時刻であり、物理量の取得時刻ではない。

## 3. 単位・符号

- 列名に単位を付ける（`_deg`、`_dps`=deg/s、`_dps2`、`_rpm`、`_mm`、`_raw`=C620生値など）。
- **wire値**（各ユニット座標、各輪の生の符号）をそのまま残す。`steer_deg`/`wheel_rpm` はwireの値。
- manifestにalignment（`front_local_deg`、実効の車輪符号）を記録したときだけ、機体座標の列 `steer_body_deg` / `wheel_body_rpm` を追加する（body = wire − offset、wheel_body = wire × sign）。
- 欠測・無効は空欄。wireの `INT32_MIN` やC620の `0x8000` を数値として残さない。

## 4. チャネル

| ch | 元 | 主な列 |
|---|---|---|
| `u{n}_state` | rx 0x2B0+n（64B） | t_node_s, seq, applied_seq, steer_deg, steer_rate_dps, wheel_rpm, m1_rpm, m2_rpm, flags, validity, errors |
| `u{n}_diag` | rx 0x2D0+n（64B） | steer_mode_cmd_raw, drive_mode_cmd_raw, m1_current_raw, m2_current_raw, steer_integral_raw, drive_integral_raw, temp_c, amt_age_ms, m1_age_ms, m2_age_ms, period_us, flags |
| `u{n}_health` | rx 0x2E0+n（8B） | central/C620のTEC/REC、バスオフ回数、flags |
| `u{n}_cmd` | tx 0x230+n（48B） | seq, duration_us, steer_deg, steer_rate_dps, steer_accel_dps2, wheel_rpm, wheel_accel_rpm_s |
| `commit` | tx 0x21 | seq |
| `odom_pose` | 0x304 | t_capture_s, boot, epoch, config, seq, x_mm, y_mm, yaw_deg, vx_mps, vy_mps, yaw_rate_dps, flags, validity |
| `odom_imu` / `odom_counts` / `odom_quality` / `odom_health` | 0x314 / 0x344 / 0x354 / 0x324 | 存在する場合のみ |
| `input` | 操作行 | lx, rx, ry, deadman, mode, pending |
| `yaw_fb` | yaw状態行 | hold_active, hold_target_deg, hold_error_deg, hold_rate_rad_s, travel_ref_rpm, applied_yaw_rpm, spin_*, sign, sign_failed, hold_disabled |

未知のフレームは `raw.jsonl.gz` にだけ残し、manifestの `unknown_frames` に件数を記録する。

## 5. manifest.json

- `format`: `"dsd-runlog/1"`
- `source`: 元ファイル名・sha256・行数
- `git`: 変換時のcommit（runner側の版は、生ログに記録がある範囲で `notes` に書く）
- `alignment` / `notes`（任意。条件、床、速度上限、操作内容）
- `channels`: chごとの行数、実効レート（中央値の間隔から）、**ナイキスト周波数**、最大の欠落間隔
- `unknown_frames`、`decode_errors`

## 6. summary.json（AI向け）

AIや人がまず読むファイル。生ログを開かなくても、次に何を見るかを決められる内容にする。

- `run`: 長さ、チャネルの品質（レート・欠落・ナイキスト）、イベント一覧（最大50件）
- `segments`: 走行区間の自動検出（全ユニットの指令 |wheel| > 5 rpm が0.5秒以上続く区間）。区間ごと・ユニットごとに次を出す。 自動往復では `trial`・`trial_name`・`leg` も付ける。
  - `drive_load`: DIAGとSTATEの受信時刻が50 ms以内のサンプルを、適用軌道番号で指令に対応付ける。指令5 rpm以上の追従比と駆動モード電流指令rawの中央値を集計し、実測速度5 rpm以上のサンプルから実測1 rpmあたりの指令rawを求める。
  - 車輪: 指令の平均、追従誤差（中央値・p95）、実測の揺れ（std）と主周波数、その周波数の分散比
  - 操舵: 指令との誤差（p95）、実測操舵レートのstdと主周波数、送信した操舵指令レートのstdと主周波数（ホスト由来の振動の切り分け用）
  - 電流: 指令ピークのp95、上限張付き率、駆動積分のp95
  - 機体: ODOMでの変位（区間始点の機体座標）、yaw変化、yaw角速度のstd
  - yaw補正: 誤差のp95、補正量の最大と張付き率
- `warnings`: 主周波数がナイキストの80%を超える、欠落が大きい、無効サンプルが多い、など
- `how_to_query`: 詳細を見るための `runlog.py query` の例

主周波数は、等間隔に再標本化した系列で0.25Hzからナイキストまでを走査したピーク。分散比が小さい（<0.3）場合は「はっきりした振動ではない」と読む。

## 7. query

```
python3 tools/linux/runlog.py query <rundir> u1_state --cols t,steer_rate_dps,wheel_rpm --t0 10 --t1 14 --max-rows 200
```

指定範囲を最大行数まで間引いてCSVで出す。`--agg` を付けると、間引きの代わりに各区間の平均・最小・最大を出す。AIに渡すのはこの出力（数百行）にとどめる。

## 8. 圧縮ログ（2026-12-11〜）

`run_profile.py`で起動したrunnerは`manual.jsonl.zst`へ直接書く（zstd level 3、中身は従来と同じJSON Lines）。LiDAR記録はROS側Pythonに`zstandard`があれば`lidar.jsonl.zst`。

- 書込みは別スレッド（`rc_timing.AsyncWriter`）で行い、zstdブロックは最大1秒ごとに確定する。runnerが強制終了しても失うのは最後の約1秒だけで、読み側は途中で切れた末尾を無視する。
- 2026-12-07 u-frame `inward-lateral-r3` の`manual.jsonl`（7.75 MB）は0.75 MB（約1/10）。
- 読み側は`tools/linux/logio.py`の`open_text("…/manual.jsonl")`を使う。`manual.jsonl`がなければ`.zst`、`.gz`の順に探すため、既存の解析は同じファイル名のまま読める。対応済み: `runlog.py convert`、`float_bench_report.py`、`trajectory_evaluate.py`、`odom_calibrate.py`、`plant_id.py`、`pose_fb_replay.py`、`odom_leg_analysis.py`、`analyze_rc_units.py`、`tools/localization/scan_map.py`。
- 手作業で見るとき: `python3 tools/linux/logio.py cat run/manual.jsonl.zst | head`、または`zstdcat`。
- 既存ログの圧縮: `python3 tools/linux/logio.py compress .local/sim-real-lab/<dir> --remove`（level 19、展開した内容のSHA-256が元と一致した場合だけ元ファイルを消す）。
- SimSyncのground/straightセッション用スクリプト（`float_bench_session.sh`ほか）は従来どおり非圧縮。ワークベンチは名前で取得するため、切替える場合はワークベンチ側の対応が先に必要。

## 9. 今後（runner側）

- runnerが直接ランディレクトリへ書く（変換を不要にする）。
- 同定用の励振（PRBS・チャープ）区間をイベントで明示する。
- 駆動STATEの記録レートを上げる。中央V2経由で現状約60Hzのため、10Hz以上の振動の解析には不足。
