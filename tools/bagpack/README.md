# V3 bagpack

リポジトリ直下からオフラインで実行する。まず digest.md を読み、必要な時刻だけ window で確認する。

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
- timing は絶対値。jitter_ms は各周期の中央値からのずれ、gaps は中央値の2.5倍超。clock_delta_us はトピック別のヘッダ時刻と中央時刻の差の初期値からの変化。sync_us は明示的な sync_residual_us のみ。追加 JSON の cmd_rad_s と wheel_rad_s は ID1〜3 順。hold が真または指令ゼロの連続区間で 0.1 rad/s 以下から超過への遷移を再回転とする。slip / slip_flags、saturated / allocation_clipped は非ゼロ標本の集計。欠測は null。これらは解析指標で実機判定には使わない。
- runlog summary / events / window / compare でも MCAP を指定可能。summary は digest を作成。従来の試験 JSONL は runlog を使用。
- [同定手順](../../simulation/sysid_pipeline/README.md)
