# 12/20 電流と指令の取り込み

## 実装前の判定
045244 往路で方法を決め、復路で検証。各脚1発進なので反復誤差は不明。
034034 は旧出力全配列・メタデータの一致を要求。新ログは burst_check の各信号の全窓と先頭400点の有効数一致、USB復号落ち0件、定速指令の符号と実測一致を期待。
番号対応の遅れは中央値・95%・最大を示す。5 ms周期内程度を期待。対応が一意でない点・破損・競合は推定から除外。時刻誤差は番号対応の残差と未知の系統差を区別する。
駆動コード再生は raw 完全一致率と絶対差の中央値・最大で評価。1 ms入力・初期状態が揃えば完全一致を期待し、間引き入力での差は実装差の証拠にしない。

## 実装と再現

基点 c9a4a77。DEV7/DEV4/DEV2、boot 27、mask 1、30 rpm、0.8 m往復。V3の記録と制御ソースを使用。論文・物理係数の推定なし。
tools/trace_v3.py のコピー時 SHA-256 は e8856b4a554783b2ed4ee1825f13809d2c390b7e335024a8893fe84f5306ba6a。

```sh
python -m simulation.twin.bag "$TRIAL" -o .local/twin/new
python -m simulation.twin.test_bag .local/twin/new/run.npz
python -m pytest simulation/twin/test_bag.py
```

### 追加・充足欄
B=(往路・復路, ID1〜3, −100〜804 ms)、N=2339、T=9364、R=7039、E=2390、P=469。時刻は従来の原点から秒。log_ns は受信時刻、整数の欠測は0。旧bagには追加しない。

| キー | 形 | 意味 |
|---|---|---|
| burst_cmd_raw, burst_current, burst_cmd_valid, burst_valid | B,2 | 指令、返信、各有効マスク。M1/M2順、符号付きraw |
| burst_t, burst_t_error_s, burst_ms, burst_log_ns | B | 中央対応時刻、対応半幅、駆動ms、受信ns |
| burst_applied16, burst_delay_lo_s, burst_delay_hi_s | B | ブロック先頭の適用番号下位16 bit、変化時の適用遅れ下限・上限 |
| current, current_ms, current_log_ns | N,3,2 / N,3 / N | 同じ中央usの50 Hz返信、駆動ms、受信ns |
| wheel_cmd_rad_s, steer_cmd_rad | N,3 | 直前の中央tickの確定指令。7.5 ms以上の古さは除外 |
| tick_t, tick_us, tick_log_ns, tick_epoch, tick_command, tick_committed, tick_permitted | T | 中央周期、世代、番号、確定・許可 |
| tick_wheel_cmd_rad_s, tick_steer_cmd_rad, tick_applied, tick_delay_s | T,3 | 5 ms指令、適用番号、中央で初めて適用を観測するまでの時間 |
| tick_target_mdeg, tick_rate_mdeg_s, tick_accel_mdeg_s2, tick_rpm_milli, tick_rpm_milli_s, tick_steer_mdeg, tick_measured_rpm_milli, tick_sample_us | T,3 | 指令5項と測定2項のwire値（無効INT32_MIN）、全量tickの駆動時刻 |
| motor_t, motor_us, motor_log_ns, motor_unit, motor_ms, motor_applied, motor_flags | R | CAN中央受信時刻、bag受信、ID、駆動ms、適用番号、状態 |
| motor_angle_raw, motor_rpm_raw, motor_command_raw, motor_feedback_raw, motor_age_raw | R,2 | ローターcount・rpm、指令・有効返信、年齢ms |
| steer_pi_ff_raw, drive_pi_ff_raw | R,3 | P、I、加速先行補償の順、raw |
| encoder_t, encoder_us, encoder_log_ns, encoder_ms16, encoder_count | E / 最後のみE,3 | 中央受信、測位ms下位16 bit、J4〜6 |
| power_t, power_log_ns, power_v | P / 最後のみP,2 | 電池、補助電源V |

### 実機で観測

- 034034 の npz と json は旧版とバイト一致。045244 のUSBフレーム復号落ち RX/TX 0/0、全1086ブロック。burst_check の全窓と先頭400 msの全48件の点数一致。指令は各905/905、先頭400点の返信は往路397/397、399/397、396/397、復路397/396、395/399、397/396。
- 指令は既に輪のローカル座標。輪速はπ/30000、舵角はπ/180000倍。往復の中央値は±(π,−π,−π) rad/s、舵角は両方(−60,60,0)°で実測の中央値との差は最大0.09°。50 Hz返信はfreshとvalidを要求すると往路22/2400、復路13/2406値のみ。古いデータを含むため。USB motor_feedback_raw は別時刻で各2394、2432値あり。
- 中央指令から適用番号の中央初観測まで全18596件の中央値/95%/最大は10.099/10.451/11.186 ms。往路4620件10.140/10.543/11.186、復路4618件10.142/10.535/11.034。帰りの通信と観測周期を含み予想の5 msを超えた。
- 各905 ms内で時計差一定と仮定。トリガーからk msの先頭に適用済みの指令時刻をC、駆動状態の中央受信をRとし、中央基準のトリガー時刻を max(C−k)〜min(R−k) の中点とした（各項ms、Rにはその駆動時刻に対応するkを使用）。各窓181対応、半幅は往路1.181/1.410/1.460、復路1.674/1.255/1.320 ms。ドリフト・ROS変換誤差を含まない。番号が変化した場合、最初の適用は先頭の0〜4 ms前。これと時計幅を含む遅れ上限の中央値/95%/最大は往路522件5.731/7.942/8.499、復路525件5.948/8.037/8.703 ms。下限中央値はいずれも0。厳密な適用遅れは未同定。

### 実機ログ再生

DEV4と同一の drive_v3_app.c の control() と unit_controller.c をCPUで実行。各窓で積分・フィルタ初期値ゼロ、profiled有効。5 ms先頭の番号間を線形補間して最寄りtickに丸め、番号変化をage 0とした。全量tickの実舵角とmotorの回転を駆動時刻で線形補間。通信・異常処理は対象外。
往路5430値中308一致、絶対差中央値/95%/最大54/241/2181 raw。復路11/5430、169/261/1375。発進後400 msだけでも往路20/2400、復路1/2400一致。1 msの実入力、切替時刻、積分履歴が欠け、完全再現不能。特に復路は往路の状態を引き継げない。原因別の寄与は不明。一方、同じ駆動msのmotor指令とburstは往路262/262、復路266/266一致。再生誤差と記録の整合性は区別する。
