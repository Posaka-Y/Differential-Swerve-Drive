# 実機走行ログ要約 dsd-run-summary/1

リポジトリ直下から実行する。まず一覧、次に必要な1走行の要約、疑問が残る箇所だけ時間窓を読む。試験の単位は帰着までの1サイクル。要約・窓・元ログはGit外に置く。実機への接続、送信、走行再開機能はない。

```bash
R=.local/firmware/tests
A=$R/2026-12-18_fig8-spring2/h2_t420
B=$R/2026-12-18_fig8-spring2/h2r_t420
python3 -m tools.runlog index "$R"
python3 -m tools.runlog summary "$B" --out /tmp/run-review/h2r
python3 -m tools.runlog events "$B"
python3 -m tools.runlog window "$B" odom_counts --t0 12 --t1 12.41 --cols j4,j5,j6 --max-rows 12
python3 -m tools.runlog compare "$A" "$B"
```

- Python 3.10以上。標準ライブラリで基本集計。既存の測位解析と同じ NumPy・SciPy があると静止LiDAR照合と測定輪診断を追加する。未導入時は `unavailable` を確認する。キャッシュ生成は一時領域内のみ。
- `summary` は試験ディレクトリ内の summary.json と summary.md を置換する。読み取り専用の保管庫には必ず別の `--out` を指定する。単独ファイルを渡した場合の既定出力は同階層の拡張子を除いた名前のディレクトリ。他のコマンドは保存済み要約に依存せず、同じ入力から再計算する。
- 入力は rc.jsonl、なければ manual.jsonl、counts.jsonl の順。静止収録は static-dev14.jsonl 等を個別指定。停止後の post-observe*.jsonl は health のみ読む。plan.json は条件とファイルSHA-256に使用。旧 [runlog.py](../../tools/linux/runlog.py) の変換済みディレクトリ用 convert/summary/query は維持し、CAN・復号済み odom_rec・runner 行のデコーダと分位計算を共用する。旧 convert による生ログ複製は行わない。odom_feedback のバイナリ復号は収録済み。trajectory_evaluate の直進専用評価と区別し、多区間の独立基準には [既存再生](../../tools/localization/odom_spring_review.py) を使う。
- `events` は時系列JSONLで既定16件。`window` は両端込みの秒指定、CSV先頭列 t_s、最大16列を指定。既定30行、超過時は両端を含む等間隔の標本インデックスを選ぶ。1行なら先頭。ピーク検出には要約を使う。主なチャンネルは odom_pose、odom_imu、odom_counts、trajectory_fb、u1_cmd、u1_state、u1_ready、u1_health（u2/u3も同様）。列名は旧デコーダと同じ。trajectory_fb は数値のみ。
- `index` は試験ルート配下の相対パス単位のTSVで既定100行。読めない試験は `read_error` として残し、後続も集計して終了1を返す。理由は標準エラーに出す。対象外の上半身CSV、収録前の中止等は発見できた範囲で no_jsonl。上記3コマンドの `--max-rows` は1〜500。`compare` は主要指標の差だけをTSVで表示。B−A は数値同士のみ。比較前に計画、機体構成、完走可否を確認する。
- 終了コード0は処理成功（走行中断・部分集計を含む）、1は入力/出力エラーまたは非対応、2は引数構文エラー。

## JSON正本

UTF-8、1オブジェクト、目安8 KiB以内。長さは mm/m、角度 deg、速度 mps/rpm、時間 s/ms、計数 counts。時刻は最初の trajectory/drive/spin 手順のホスト単調時計を0秒とし、ない場合は最初の時刻付き記録を使う。負は準備中。欠測をゼロとみなさない。算出不能値は null、空辞書、または省略し、主な理由を unavailable に格納する。

|キー|意味|
|---|---|
|schema, id, date, kind, source|固定文字列 dsd-run-summary/1、試験名、親フォルダの日付 YYYY-MM-DD、種類、入力名。識別には親パスも使う|
|started_at, upper_body, nodes|任意。収録開始のオフセット付きISO日時、上半身装着の真偽、ノード別 fw と config_sha256|
|drive_tag, config_revision, plan|待機時の駆動タグ、最初のODOM設定世代、輪速上限・速度・追従限界・計画時間・legs・sha256 等の記録された条件。タグは書込み証明ではない|
|outcome, duration_s|completed は終了理由・完了イベント・実行手順・trajectory完了が揃った場合。aborted は中断、unknown は確定不可、no_data は標本なし。時間は0秒から manual_end または最終記録まで|
|steps_total, steps|先頭16手順。step は0始まり、kind、t_s、planned_s、duration_s、status。trajectory は done、その他は次手順への遷移か完了で pass。失敗 fail、未実施 not_run、判定不能 unknown。完走と機器健全性は別に扱う|
|worst|trajectory_fb の位置追従差と停止理由の位置差の最大 peak_mm、手順と時刻。手順の p50_mm / p95_mm はフィードバック標本だけの最近順位。これは参照と機上推定の差|
|events, event_counts|時刻 t_s、node、reason、付随数値。先頭16件まで（gap、validityより他を優先）、理由別件数は全件。Markdownは8件。停止理由は既知の分類のみで未知は other_stop|
|errors.timing|ODOM姿勢・IMU・計数の標本数、取得周期 p50_ms / p95_ms、末尾validity。連番不連続、取得間隔が非正または20/30/30 ms超、受信間隔100 ms超の隣接区間を各1 gap とする。片道遅延は時計同期なしでは不明|
|errors.estimate|初期静止から各静止手順までのLiDAR変位−地図方位へ回したODOM変位。前+x_mm、左+y_mm。config6・外枠地図・有効な静止窓を要する。中断を帰着として集計しない|
|errors.allocation|参照から各ユニットへの配分差。現行ログは同じ時刻のユニット別参照がなく null|
|errors.tracking|同じユニットの送信seqと受信applied_seqを結び、validity bit2・5有効時の輪速絶対差 p95_abs_rpm と送信から状態受信までの p95_tx_rx_ms。後者は通信と処理を含む。bit5なしは別項 unverified_seq の参考値のみ|

任意の rc.meta.json（単独ファイルも拡張子を .meta.json に置換）には上記 started_at、upper_body、nodes を記録できる。nodes のキーは central、odom、u1〜u3、upper。値は fw（英数字と .+_-、48文字以内）と config_sha256（小文字16進64桁）。台帳から推測せず収録時の照合済み情報のみとし、個体番号・認証情報を含めない。

READY理由8への変化を JOG_BUS、中央側TEC最大値の初期非ゼロを TEC_initial、以後の非ゼロ変化を TEC_max とする。停止後の観測時刻は故障発生時刻と異なる。J4_IMU_mismatch は既存の横速度変化差が同符号で2回連続0.16 m/s超。count_drop は検出直前の計数標本から最長320 msの正味変化率が直前5周期の10%未満で、連続5周期以上ある場合の事後確認。delta_counts は J4,J5,J6 順。wheel_disagreement は既存J5/J6の200 ms差が同符号2回連続25 mm超。いずれも診断候補で物理原因を確定しない。

## 回帰とV3

```bash
python3 -m unittest tools.runlog.test_runlog
python3 -m tools.runlog.verify_dec18 "$R"
```

後者はGit外ログ、NumPy、SciPyが必要。出力先は既定で一時領域。[12/18基準](../../output/sim-review/odom-recal-20261218/imu-odom.md) の c1〜c3 横往復後、h1r位置差、h2保護停止、h2r計数・validity・中断を照合する。

V3 rosbag2 MCAP は [トピック契約](../communication/ROS2_NODE_CONTRACT_V3.md) と [bag_profile](../../ros2_ws/README.md) に従う予定。records(path) は（ホスト秒、チャンネル、値辞書）の反復を返す境界。現状 .mcap は明示エラー。実録入手後に分割bag、CDR型、時計対応、/odom・/state/drive・参照の同期と欠落を検証する。/localization/pose の独立性は入力系統を確認してから判断する。
