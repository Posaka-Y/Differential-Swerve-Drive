# V3 オフライン回帰試験　2026-12-26

[検討6](../software/v3-review-20261222/index.html#fix)の入口を [verify_v3_fortress.py](../../tools/verify_v3_fortress.py) にまとめた。初版 `88d12b63` のレビュー後に、FAULT 解除時の判定を修正し、停止・通信の故障注入を追加した。実機操作、書込み、ARM・ROS・GPU 実行、配備台帳の変更はない。

|Linux ホストの実行環境|CTest|Python|UBSan で全 CTest|合成 21 本|実録|
|---|---:|---:|---:|---|---|
|システム `python3`|28/28|45/45|28/28|異常 7/7、誤警報 0/14|NumPy・SciPy なし。自動選択時は SKIP|
|`$HOME/isaacsim-env/bin/python`|28/28|45/45|28/28|異常 7/7、誤警報 0/14|異常 7/7、誤警報 0/14、R13 帰着判定一致|

```sh
python3 tools/verify_v3_fortress.py
"$HOME/isaacsim-env/bin/python" tools/verify_v3_fortress.py --logs /path/to/.local/firmware/tests
```

- CMake・C++17・Python 3.10 以上・PyYAML と既存 SIL の Git 履歴 `72640db9`・`7a054209` が必要。一時ディレクトリで全件ビルドする。未コミット変更があれば HEAD に `+dirty` を付ける。UBSan は別ビルドで C/C++ に `-fsanitize=undefined -fno-sanitize-recover=all -fno-omit-frame-pointer` を指定した。
- `.local/firmware/tests/2026-12-18_*` があれば自動選択する。ビルド前に NumPy・SciPy を確認し、欠けていれば自動選択分のみ SKIP して他の検査を続ける。`--logs` 明示時の依存不足はビルド前に終了 1、明示・自動とも再生時の12/18の入力欠損は失敗。`--fixtures-only` で合成のみ。最終行に実録の実施有無を明記する。R13 MCAP は存在時だけ追加採点する。圧縮 MCAP には対応 reader が必要。生ログは保存しない。

## E5・E6　[12/18 の台帳](../../tools/runlog/fortress.py)と実測

[既存の21走](../../output/sim-review/odom-recal-20261218/imu-odom.json)の ID と組を固定した。先行時間は host の manual_end − 初めて判定できた受信時刻。合成は既知の時刻に合わせた 50 Hz の段差・凍結、正常走ごとの閾値内の揺れ、READY と終了理由でオフライン回帰を固定する。先行時間を独立に確認するのは下表の12/18実録のみ。実録は config 6 の初期静止基準、計数区間中央への IMU 補間、欠測をまたがない再生を使う。両方ともビルドした CentralFusion を通す。

|走行|分類と根拠|許容先行 ms|実測 ms|
|---|---|---:|---:|
|b1|J5/J6 と gyro の差 PAIR|12–23|17.573|
|b2|PAIR|3950–3960|3955.174|
|b3|host の方位限界 10.1°|0|0|
|b4|PAIR|10550–10561|10555.872|
|s1|PAIR、走行自体は完了|14515–14526|14520.582|
|h2_t420|U3 READY 0x103 → 0x800、JOG_BUS、IMU 欠測 1 区間|3–7|4.753|
|h2r_t420|J4、縮退比較で負の Y 移動を回復|301–312|306.561|

融合警報は5本。b3 は終了時の記録から分類し、極性の原因や事前検知を保証しない。h2 は U3 の遷移を必須とする。見逃し2件、正常誤報との相殺、別種・余分な警報、期限違反、入力欠損を拒否する負例を追加した。旧 replay_wp4_fusion の単独終了値は合否に使わない。

[bagpack](../../tools/bagpack/README.md) は R13 hold の最終 leg 9、帰着 16.75 mm・方位差絶対値 2.28° を `run_completed=true`、`return_accuracy_passed=false`、判定 FAIL と採点。元の aborted と安全記録は保存する。途中の同じ理由での中断を完走にしない。

ゲイン `e6bfc77b` の7値、機体 `cc9ba9fa`、取付角、生成済み C/Python、正本へのリンクを照合。中央の CONTROL_DIAG、SIL の実フレーム、夜間既定値を渡した V3 共有ライブラリの読戻しを検査する。実機配備版の一致は未検証。別設定の駆動加速度 FF は夜間の倍率 2 × 基準 2 = 4、正本の初期値 2。過去の比較条件を維持し、この倍率は7値の照合対象外とした。

## [故障注入](../../central_firmware/tests/central_chaos_fuzzer_test.cpp)

seed 0–511 の従来 16 系列に、seed 512–1007 の 31 条件 × 16 回を追加した。合計 1,008 seed、解除の個別試験を含め中央 86,590 tick。正本の中継付き CentralApp に host-bin/3、CAN1、模擬3局の V2 STATE・READY を入力した。毎 tick で期待状態、受理回数、epoch・boot・全局鮮度、コイルと motor_en（同一 tick 内の一瞬の許可も含む）、出力許可、有限値、舵角速度 540°/s、輪速・加速度・モーター配分上限を検査した。停止中の入力失効時は減速用の給電を許す。

- **A4**　履歴 106 は始動可。単発エラーから再送成功なら継続。新規最終破棄 106→107 は新鮮な測位でも即 Fault、1 秒間不健全。単発を警告扱いにする比較は試験内限定で、診断失効・世代違い・飽和・複数増分を区別した。実際の途絶では 25 ms 継続、30 ms で遮断。融合の fatal は 50 ms 超で別判定。
- **B4**　走行中に CAN の IMU 1 組が欠けても復帰し、無効な測位 3 組連続で fatal。別途、正本 F405 の 1 kHz 入力を走行・静止で 8/9/10/11 回欠落。8 回は復帰。9 回でも次の有効標本まで 10 ms となり GAP が残る。10・11 回は欠落中に GAP。静止確認後だけ試験から明示的に再基準化し、複合故障は解除できないことを確認した。自動解除は追加していない。
- **始動**　1 局の READY だけ epoch、request、node_boot、central_boot、flags を個別に改変。正しい応答まで OFF で PREPARE を保持し、4 秒ちょうどの遅着は StartTimeout。次の試行は新 epoch を要する。
- **駆動**　単発欠落、1 局の途絶、古い連番の連投、減速中の途絶を比較。期限 30 ms、走行・減速中の boot 変更、旧 epoch、非常停止で同 tick に遮断。STATE の errors、STOPPED、OUTPUT・CAL・AMT・MOTORS 欠落、validity=31、無効な輪速・舵角、中央 boot 不一致、駆動タグ違いは DriveLost。
- **COMMIT**　新鮮な STATE でも 1 局の適用番号が凍結すると 10 tick 走行後、最初の未確認 COMMIT から 50 ms で DriveLost。未送信の番号（+3）と bus-off は Configuration。軌道送信 1 件を拒否した tick は COMMIT なし。全3局の新しい軌道がそろった次の番号で再開した。
- **測位通信**　給電中の boot 変更は Configuration、タグ違いは SensorLost。WHEELS の同一連番再送は 30 ms で失効。YAW と WHEELS の連番不一致は 3 組連続で融合 fatal。
- **停止**　20 rpm で 24 tick、解放→Options＋ARM、非ゼロ入力＋RUN_TELEOP、RUN_TRAJ と新チャンクを繰り返しても減速・舵角固定を維持。静止 100 ms 後に OFF、再始動予約なし。操舵 6°/s、10 ms 古い 1 局の STATE は静止と認めない。時計周回をまたぐ停止は再 STOP が来ても 1 秒で StopTimeout。
- **軌道**　R1 解放、スティック介入、50 ms チャンク枯渇の各条件で StopRequested。停止前の未来チャンクが有効な時刻に再 HELLO なしで再始動し、旧軌道の破棄と新 epoch の同番号受理を確認した。
- **時刻・操作**　4.5–5.5 ms の揺れ、32 bit µs と ms の周回、STATE・測位連番の周回、逆順・重複、非有限入力、同時 Options＋停止、明示切断、149/150/151 ms、再 HELLO を検査。149 ms のみ有効。押しっぱなしと古い中立を拒否。短押しは同一 tick 内の押下・解放と公称 5/10/20 ms。C03 は TeleopMapper に届いた入力から stepped SIL まで新規2押下で2始動。evdev のポーリング間に消える事象は対象外。
- **FAULT 解除の修正**　初版の CentralApp で 0 ms に中立解放、5 ms に非常停止、10 ms に CLEAR_FAULT、15 ms に ARM とすると、新しい解放なしで PREPARE が成立した。[OperationController](../../central_firmware/src/control/operation_controller.cpp) は解除時の新規標本を必須とし、古い解放を許す設定を削除した。修正後は非常停止時に Options を押した場合も含めて 15 ms に OFF・コイル無許可・epoch 0。解除時または解除後の中立解放と次の押下で始動する。FAULT 中だけの解放も拒否。修正は今後のビルドに適用され、配備済みバイナリは変わらない。

## B2　[静止保持の比較](../../central_firmware/sil/stationary_hold_sweep.cpp)

[12/20 ID1](../../output/sim-review/hold-trial-20261220/README.md) の残差 +0.146、−0.293、+0.410、−0.469、+0.234、−0.381° を到着時に付与。現在の正本駆動にある静止判定を使い、感度比較用の SIL 候補だけ進入角を 0.35→0.50° に拡大。静穏 180 tick、解除 0.70° は共通。保持中の舵角追従・摩擦補償停止、操舵 I 絶対値の非増加、再発進時の即解除を検査した。

静摩擦を設定した場合だけ、速度がゼロをまたぐ tick でトルクが離脱閾値内なら速度をゼロに戻す。両方向で再静止、閾値超過による再離脱、閾値ゼロの従来モデルを確認した。5 秒保持、1 kHz、静摩擦 650/850 raw、外力 −300/0/+300 raw を 300 ms、両方向に 200 rpm/s で再発進。各速度 72 対。数値は基準→候補。

|再発進|210 ms 時点保持|保持観測中の再回転|5 wheel rpm 到達の追加遅れ最大|候補の最終100 ms平均の最小|
|---|---:|---:|---:|---:|
|15 rpm|36→72|36→0|0 ms|10.32 rpm|
|30 rpm|36→72|36→0|0 ms|30.65 rpm|

候補の 5 rpm 到達は全件 80 ms。観測中の最大操舵 I は 383.63→29.97 raw、操舵出力 851.32→29.97 raw。最大残差は 0.448→0.469° と 0.021° 増えた。別途 −0.85°、+0.85° 外乱で直ちに保持を解除し、終了時残差は順に 0.036°、0.427°。再回転は 210 ms 以降の操舵共通成分がローター換算 3 rpm 以上。仮定した静摩擦と対称軸の感度試験であり、実機の個別ローターや再発率は未検証。15 rpm の定常追従には不足が残る。次は無励磁で ID1 の引っ掛かりを確認し、同一 hold と再発進条件で 1 kHz の両ローター・角度・I を比較する。候補の書込みなし。
