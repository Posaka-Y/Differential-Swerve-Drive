# V3 bagpack

リポジトリ直下からオフラインで実行する。V3 はまず `eval_report.md` を読む。旧試験 JSONL は `python3 -m tools.runlog summary` を使う。

## 一括評価

```sh
SPEC=ros2_ws/src/dsd_ros2/config/trials/hold.yaml
python3 -m tools.bagpack eval bag_dir --spec "$SPEC" --baseline previous.mcap --out review
cat review/eval_report.md
tools/linux/run_trial_eval.sh --eval-only bag_dir --out-dir trial-review
tools/linux/run_trial_eval.sh --sim --spec "$SPEC" --baseline review/eval_report.json
```

- 単体 MCAP、分割 bag、bag が一つだけ入った試験フォルダに対応。`--spec`（PyYAML）省略時は /trial/status の scenario と許容値を使用。既定の出力先は入力ディレクトリ配下の eval/、単体ファイルなら拡張子を除いたパス配下の eval/。eval_report.json と .md は各 6 KiB 以内。truncated は詳細省略。異常時は windows/event_N.csv に ±0.5 秒を間引いて最大3件保存する。
- safety は safety_fault、異常遷移、bus_off、CAN・TX 破棄増分、電源 critical、位置・角度の安全限界。電源は power_critical、voltage_warning=critical、電圧喪失（0 V 以下）を確認。運用上の低電圧閾値は未確定。オフライン専用 YAML で critical_battery_v 以下を指定できる。quality は完走、逸脱・保持再回転ゼロ、同期絶対値 p95 ≤ 1000 µs、追従中と dwell 中の位置・角度ピーク。Scenario と同じ tolerance_m/rad（0.03 m、0.08 rad）と safety_m/rad（0.35 m、0.6 rad）を使う。オフライン専用の tracking_peak、hold_peak は輪速 rad/s の上限。
- `run_completed`（全行程の完了）と `return_accuracy_passed`（終点の精度）を別々に出す。multi は最終 home の 30 mm・2°、通常試験は終点の tolerance_m/rad で採点する。旧 multi の `home outside 30 mm / 2 degrees` は、既知プリセットの最終往復・最終 leg・home 静止中がそろう場合だけ完走・精度不合格とする。途中中止・終点計測なしは帰着精度 null。元の phase、理由、safety_fault は保存する。
- 新規安全異常や完走時の品質違反は FAIL。完走記録なし・試験混在は INCOMPLETE。履歴のみ、再起動・飽和・失効等で増分不明は WARN。欠測項目は UNKNOWN、PASS は観測範囲内の評価。実機の運転許可には使わない。[試験方針](../../docs/testing/TEST_POLICY.md)参照。終了0は生成成功、引数不正は2、形式・入出力エラーは1。`--strict-exit` で FAIL も1。
- `--baseline` は MCAP、digest.json、eval_report.json。双方にある指標の B（今回）− A（前回）を比較し、減少を IMPROVED、増加を REGRESSED、同値を UNCHANGED と表示。diagnostics/report.json または result.json があれば停止コードと取得可能な単発 RPM 異常の推定を併記する。
- SysID は自動（`--with-sysid` で有効、`--no-sysid` で無効）。対象信号がなければ skipped。sysid/ にデータセットと候補を作り、後半30%での駆動軸ごとの最大 RMSE・最小 R² と validated_on_holdout を表示する。試験合否とは独立。
- ラッパーは ROS 2 環境で trial + control を起動し、既定で時刻付きフォルダに収録する。`--sim` は SIL とゲームパッド、**省略時は実機**。`--eval-only` は ROS 不要。既定試験は hold。現地の開始操作を維持し、試験後に Ctrl+C で launch を終了すると bag が閉じてから eval/ に出力し Markdown を表示する。launch の終了コードは維持する。

**開発必須事項**　ファームまたは ROS 2 にログ・テレメトリ項目を追加する変更には、対応する bagpack eval の判定とテストを必ず含める。

## 個別調査

```sh
python3 -m tools.bagpack digest bag_dir --out review
python3 -m tools.bagpack window bag_dir --t0 1.2 --t1 2.2 --channels /state/drive,/state/power --max-rows 30 --format json
python3 -m tools.bagpack compare review/digest.json other.mcap
python3 -m tools.bagpack index logs
python3 -m tools.bagpack export-sysid bag_dir --dt 0.005 --out sysid_dataset
```

- Python 3.10+。単一 MCAP、直下に分割 MCAP を含むディレクトリ、または1行1件の JSONL（例 `{"t":0.01,"topic":"/state/drive","data":{"wheel_rad_s":[1,2,3]}}`。秒 t の代わりに整数 t_ns も可）。SHA-256 はファイル名順に連結した内容から計算。全メッセージをログ時刻順にメモリ上で整列し、最初を0秒とする。window は両端を含み先頭から指定行数まで。既定は CSV。
- BAGPACK_READER は auto（mcap があれば使用、なければ pure）、pure、mcap、rosbag2_py、rosbags。後二者は各ライブラリが読める rosbag2 ディレクトリを指定。非圧縮 MCAP は標準ライブラリのみ。圧縮チャンクには zstandard / lz4 または mcap を導入。CDR1 の V3 状態、Odometry、Imu、PoseStamped、PoseWithCovarianceStamped、DiagnosticArray、String の契約 JSON を展開。未知型は件数と時刻のみ。pure は CRC 検証を行わない。
- dsd-bag-digest/1 の JSON は6144バイト、Markdown は4096バイト以内。JSON で詳細を省略すると truncated が立つ。topics は [件数, 実測 Hz]。events は種類ごとに最初の1件、最大12種類。fault_count は観測した異常状態への遷移または原因不明のカウンタ上昇の件数。counters の history は初回・再起動・減少直後の既存値の合計、new はその後の増分。outcome は trial/status がなければ unknown。
- timing は絶対値。jitter_ms は各周期の中央値からのずれ、gaps は中央値の2.5倍超。clock_delta_us はトピック別のヘッダ時刻と中央時刻の差の初期値からの変化。sync_us はsync_residual_us または Central 診断等の sync_us。追加 JSON の cmd_rad_s と wheel_rad_s は ID1〜3 順。hold（省略時は trial の dwell）が真または指令ゼロの連続区間で 0.1 rad/s 以下から超過への遷移を再回転とする。slip / slip_flags、saturated / allocation_clipped は非ゼロ標本の集計。欠測は null。これらは解析指標で実機判定には使わない。
- runlog summary / events / window / compare でも MCAP を指定可能。summary は digest を作成。従来の試験 JSONL は runlog を使用。
- [同定手順](../../simulation/sysid_pipeline/README.md)
