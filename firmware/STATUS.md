# ファームウェアの現在地

**試験・判定変更前に必読**　[試験を進めるための判断方針](../docs/testing/TEST_POLICY.md)。

12/25 **[駆動R8 `980fce1c`（6000 raw、boots 233/137/150）＋中央H10J4B-R8 `53ebb5b6`（boot 165）＋測位 `e081dc9c`（boot 145）を実機配備・検証済み](../output/sim-review/r8-20261225/README.md)**。電流上限6000 raw、FF 4.0、停止保持10 mm、2段跳ね対応J4補償。3.0 m/s試行（214052）で実電流最大5408/4907/5033 raw・直前500 ms飽和ゼロ・CAN/ARM/J4異常ゼロを確認（ΔX −40.6＋ΔY −45.4＝60.9 mmで停止）。8192 raw（10 A）SIL比較と `polarity_probe.py` SETTLE修正も完了（mini PC反映・全ログ回収・シャットダウン済み）。復旧先は中央H10J4B `f8d8338b`＋駆動R7 `487973be`。[更新・復旧例](../docs/software/V3_CAN_UPDATE.md#drive-r8-h10j4b)

12/25 **[中央H10J4 `96a79b99`](releases/central-v3-can-relay-20261225-yaw6r7fifo-h10j4/manifest.json)（boot 162）＋駆動R7 `487973be`（boots 232/136/149）＋測位 `e081dc9c`（boot 145）を実機配備・検証済み**。H10（停止保持開始10 mm）に軌道RUN中のJ4横速度補償（IMU＋駆動3輪FK、`0x0005`）を追加。`trench_four_fast` 2.0 m/s（203537、44.88秒、補償1回30 ms）と 2.6 m/s（203917、44.72秒、実測2.675 m/s・745.8 rpm、補償2回20/30 ms、ARM最大889 µs、CAN/USB異常0）を完走。新3.0 m/s案（205914）は北行2.57 m/sでJ4の2段跳ね（復帰30 ms後の再バウンド）により100 ms再発判定で `ESTIMATOR_FATAL` 停止。2段跳ね対応版（H10J4B、駆動R7用）はビルド済み。ロールバック先は[中央H10 `34fda41c`](releases/central-v3-can-relay-20261225-yaw6r7fifo-h10/manifest.json)。[配備台帳](releases/CURRENT.json)はR6復旧時点の記録のまま（標準採用判断は第3トレンチ木枠余裕21.78 mm確認後に実施）。

12/23 [駆動R6 df06af88＋中央yaw6r6 6c341bc2](../output/sim-review/ff-window-20261223/README.md)を配備（駆動boot 226/130/143、中央boot 151）。台上手動と青1.0の1周（232836）を故障なしで完了。標準2.0は保留。復旧は中央yaw6を先、駆動R5を後。

12/24 [駆動R7 487973be＋中央yaw6r7 9af64f34](../output/sim-review/ff4-20261224/README.md)は**未書込み**の比較候補。走行加速度FFだけ2.0→4.0。現在の既定ビルドはR8。R6・R7の復旧には各保存済みリリースを使う。

12/23 上半身の実機系はDM-USB2FDCAN→J301、直近照合版 `6e8ee084`。中央CAN向けupper_v3とは別系統。[操作・原点順](../docs/software/OB_DEMO_HANDOFF.md)はZ下限→上限→25 mm下で保持→R収納→伸展。閉500 µs、開1600 µs。空荷Rのモデル候補は未学習3区間で位置RMSE 1.386 mm、速度11.189 mm/s。次は荷重時の検証。設定・配備は据置。

12/23 [中央FF40 165e5bc5](../output/sim-review/ff40-20261223/README.md)を無励磁配備（boot148、読戻し一致）。223157で1.0 m/sを1周完走、最大差33.7 mm。標準2.0の223812は46.09 mm・4.42°で完走。[yaw6 d907aa09](../output/sim-review/yaw6-20261223/README.md)はFF40の方位Pのみ6.0にした版で、boot149で配備。230051で1.0を1周完走（方位最大2.20°）。次は標準2.0×3周、復旧先FF40。

12/23 [中央B40 d8e81b2b](../output/sim-review/b40-20261223/README.md)を無励磁配備（boot147、読戻し一致）。215255で1.0 m/sを1周完走。復旧先はR15 eee8800c。実機南下の行き過ぎは平面SILで過小評価。

12/22 B20 8a5cfc23・B40 d8e81b2bは[比較候補](../output/sim-review/inset-home-20261222/README.md)。B20は未書込み、B40は12/23に配備。

12/22 実機は[中央R15](releases/central-v3-can-relay-20261222-r15/manifest.json) eee8800c（boot145で照合）。時刻補正候補3d83f9c3はARMビルドと模擬起動・回転まで。未配備。減速先行はSILのみ。

12/21 **中央R13 `a51f4fca`（boot 140）・駆動R5 `c4144fb8`・測位 `e081dc9c` 配備完了・自動極性キャリブ＋床上5往復＋USD地図フィールド35 m自己位置推定を達成**。中央IK操舵角レート制限（540°/s）により35.15 m（最大1.25 m/s・1.41 rad/s）の手動RCで全3輪 `fault=0`（ICR通過 `LIMITS` 落ち解消）。床上 `hold` は Options 1回で `mask=2` 自動判定・逆方向検証・キャッシュ保存・5往復（位置誤差16.7 mm）まで一発完走。Hokuyo＋USD `/map` 自己位置推定は `LOST=0`・`MODE_FULL` 残差中央値 `17.2 mm`。モニターのフィールド地図・軌跡表示も統合済み（`1347705a`）。[実機記録](PROGRESS.md)・[台帳](releases/CURRENT.json)。以下は過去記録。

12/21 **中央R12 `e3bad2f9`（boot 139）・駆動R5 `c4144fb8`・測位 `e081dc9c` で台上 `turn-lift` 一発完走**（`ob-turn-lift-1lc0jlxf`、epoch 1）。全3輪が40〜100 msで始動（後半平均38.9/38.6/35.8 rpm、舵角残差≤0.70°）、1 kHz FR01連続7803/7797/7807点（欠落・エラー全0）、自動OFF（`motor_en=0`、異常0/0/0）。次は目視極性の記録と床上 `turn-ground` 確認。[実機記録](PROGRESS.md)・[旋回仕様](../docs/testing/V3_ROTATION_TRIAL.md)。以下は過去記録。

12/21 中央R11 `e70bf3c6`・駆動R5 `c4144fb8` 配備済み。台上18.36 rpmでWheelError停止。最大輪速はID1/2/3順に25.68/1.06/15.68 rpm。中央OFF、24 V物理遮断は未確認。ID2始動の切り分けを優先。接地保留。測位 `e081dc9c` 据置。中央候補 `e3bad2f9` は未書込み。台上直接選択・Fault復帰・収録を開発PCで検証（CTest 25/25、Python 79合格・1スキップ、ROS 43/43、候補ARM 3/3）。非常停止後のR5停止保持は継続。[実機記録](PROGRESS.md)・[収録仕様](../docs/testing/V3_FULLRATE_CANONICAL.md)。以下は過去記録。

12/21 **中央R10 `23bc4eee`、駆動R4 `6c84ad27` を無励磁配備**。[1 kHz収録](../docs/testing/V3_FULLRATE_CANONICAL.md)は仮想5枚で連続復号。初回点検で監視失効、別ドメイン20秒で合格。再給電なし。ID3始動と実機収録は未確認。以下は過去記録。

12/21 **中央R9 `f0672d46` のみ更新**。C620電流返信とローター角の記録を追加。boot 135、出力OFF、24 V遮断のまま無励磁点検合格。実機の信号収録は未実施。ID3の低速始動は未解決。[記録](PROGRESS.md)。以下は過去の記録。

12/21 **中央R8・駆動R3配備**。旧低速PI台上試験2回でID3が始動せず。中央boot 134 epoch 2、Fault・出力OFF。次は実電流・ローター角の切り分け。接地保留。[記録](PROGRESS.md)・[比較](../output/sim-review/r8-id3-20261221/README.md)。以下は過去の記録。

12/21 **中央R5 `d0a0e25a` 配備**。台上で接線整列後、低速回転時にWheelError（boot 132 epoch 4）。中央Fault・出力OFF、全輪静止。[低速始動の模擬再現](../output/sim-review/r5-onset-20261221/README.md)済み。[R6候補と低速PI比較](../output/sim-review/r6-onset-20261221/README.md)済み。[R7候補](../output/sim-review/r7-imu-load-20261221/README.md)でARM模擬SPI途絶21〜34 ms。未配備。次は旧PIの定速誤差と駆動候補の検証。実極性未確定、接地再試験保留。[記録](PROGRESS.md)。以下は過去の記録。

12/21 **中央R4 `fed8011a` 配備**。接地プローブは並進上限で中断、出力OFF。取付角変換の修正と台上確認が先。[記録](PROGRESS.md#probe-r4-20261221)。以下はR3以前の記録。

12/21 **起動待ち修正版（中央R3 `9ad1b1b4` / 駆動R2 `f5cd6423` / 測位据置 `e081dc9c`）で台上浮上試験完了**（[記録](PROGRESS.md)・[台帳](releases/CURRENT.json)）。`turn-power` 合格（`ob-turn-power-omtqu5gg`/`kwgxaisr`、C620応答 `1.70..1.74 s`、自動OFF）。`mode:=teleop`（`bench-teleop-20261221-171232`、励磁 `80.77 s`、舵角344〜525°、±377 rpm、Ready 28窓）でFault 0・新規ドロップ全0・`>150 rpm`スパイク0・整定1 s後の`>5 rpm`再回転 `[0,0,0]`・`/sysid/telemetry` 10,581件取得・`motor_en=0`確認済み。床上試験・駆動輪の実極性・荷重下HOLDは未確認。以下は前回R2配備時の記録。

12/21 **統合V3を無励磁配備済み**（[記録](PROGRESS.md)・[台帳](releases/CURRENT.json)）。中央R2 **`28fc6e69`**（boot 129、未整列VFP修正＋2ページ循環ジャーナルへ移行）、駆動ID1〜3 **`ec29cbb6`**（boot 215/119/132、CRC32 `41c839f7`）、測位ID4 **`e081dc9c`**（boot 137、CRC32 `67366692`）、LED **`a61706eb`**（据置・稼働確認）、Upper **`6e8ee084`**（据置・J601は下記の単体往復で確認済み）。`preflight --stage unpowered` PASS（`peer_mask=0xf`、`motor_en=0`、INA228 J511 23.084 V / 0.500 A、J512 23.035 V / 0.111 A、ODOM `tx_drops=0`・`errors=0`・`alst=0`・`RAW 9995..10006 us`、`sync=29.0 us`、`drive reasons=[0,0,0]`）。24 V遮断維持、動作・走行試験は未実施。mini PC作業ツリー `~/Desktop/dsd-v3-20261221`。

12/21 [Wave 3統合候補](../PROGRESS.md#wave3-20261221)の以下は上記配備前の記録。

12/20 [D・E・F](../output/sim-review/stop-sil-20261220/README.md)はホストSIL限定。次の検証候補はD。配備はDEV7 Aのまま。

12/20 07:55 [DEV7 A反復試験](../docs/testing/V3_REPEAT_C.md)中止。1往復のみ静止成立、2往復目帰着でID1の保持中に29 ms輪速超過。出力OFF。C未配備。

12/20 07:51 [最新配備](../docs/testing/V3_REPEAT_C.md)。駆動3台DEV7 A 88922300、中央DEV9、測位DEV2。出力OFF。C bbd6fe80未配備。以下のDEV6・C旧版は更新前。

12/20 [単発RPM対応候補88922300](../output/sim-review/rpm-spikes-20261220/README.md)は隔離ビルドのみ。実機はDEV6で始点静止中止。Cの反転補正とは別版。

12/20 [反転積分C](../docs/testing/V3_REPEAT_C.md)は隔離ビルドedf788ff、未配備。専用3往復ホストはmini PCで模擬試験済み。実機の駆動3局はDEV6のまま。

12/20 [駆動B・C単体SIL](../output/sim-review/drive-hold-sil-20261220/README.md)は開発PCのみ。反転時積分Cを追加検証する候補とし、既定は両方無効。実機はDEV6のまま。[4速度の後続試験](../docs/testing/V3_RPM_TRIALS.md)は完走、ID3とID2の保持挙動は調査継続。

12/20 [全区間1 kHz評価](../docs/testing/V3_FULLRATE.md)。中央DEV9 91fa9b2e boot 34、駆動DEV6 d7b726bd boot 212/116/129、測位DEV2据置。帰着時ID2輪速で静止判定中止、出力OFF。下記は過去の記録。

12/20 駆動の[停止時BUS表示修正](PROGRESS.md)は開発PCのみ。候補 `a0c5c159` は未配備。次は使用中の中央とのタグ照合と停止時のC620診断の実測。

更新 2026-12-19（中央r8・測位r4のオフライン検証）。以下は記録上の到達点。書込み前は [公開リリース台帳](releases/CURRENT.json)、個体の書込み履歴と実機の応答を照合する。[版管理](../docs/software/FIRMWARE_RELEASE_MANAGEMENT.md)

**OB会の再開点**　[既存4版の照合と引き継ぎ](../docs/software/OB_DEMO_HANDOFF.md)を参照。上半身は12/17の `6e8ee084` が直近の実機収録版。下表の12/16以前の上半身記録にある版・サーボ極性は当時のもの。操作切替はSILで確認済み。実機は無励磁の準備段階。

| 対象 | 検証済みの範囲と次の作業 |
|---|---|
| OB会用V3 CAN更新 | 実機は中央r7、測位r3を維持。測位が32.403 ms途絶え、ODOM linkの再点検でFAIL。給電確認・旋回は保留。mini PCは停止要求受理・SSH切断。[実機記録](PROGRESS.md) |
| 未配備の候補 | [中央r8](releases/central-v3-can-relay-20261219-r8/manifest.json) `add36648` と [測位r4](releases/odom-v3-can-100hz-20261219-r4/manifest.json) `673182e2`。駆動は配備版と同一。5枚のARM模擬、更新・復旧、ROS 2の静止再生まで。mini PC同期・実機照合・書込みなし。[再開手順](../docs/software/V3_CAN_UPDATE.md#r8-offline) |
| 上半身・Z試験 | **実機配備済み**: 統合駆動版 `upper_rzs_drive_f405` **`5c09dce8`**（12968 B, CRC32 `7209e63c`, 12/16 安全順自動キャリブ＋3 軸手動操作・かご持ち上げ 180 s 完走）。[記録](PROGRESS.md#2026-12-16-j601サーボ動作固定とr-z-サーボ統合駆動安全順自動キャリブかご持ち上げ成功)<br>**SysID 候補（ビルド＋ホスト検証済み・実機未書込み）**: `upper_rzs_drive_f405` **`ef74ca51`**（16660 B, CRC32 `0b2a1118`, FLASH 25.42%, RAM 100304 B / 76.53%, 作業ツリー `dsd-worktrees/can-maintenance`）。共通 `axis_servo.c`＋Mode 1/4＋96 KiB トレース（250 Hz Z / 1 kHz R）＋`TRDB`/`ZGET`/`RGET` を搭載。次は mini PC で書込み→SysID 収録。[記録](PROGRESS.md#2026-12-17-上半身zrモデル同定基盤の実装と簡素化レビュー候補ef74ca51未書込み) |
| 中央G474 | [中継r7](releases/central-v3-can-relay-20261219-r7/manifest.json) `d5086c95`、BIN先頭 `4d89f8b1`。boot 15の異常記録を保存し、書込みなしで1回再起動。boot 16で動力OFF・運転世代0。電池監視は未実装。 |
| 駆動G474 | 12/19、[V3 CANアプリ](releases/drive-v3-can-20261219/manifest.json) `3742ebea` を3枚に配備。CRC32 `d62d0fb9`、ID1〜3のboot 198・106・119、AMT/CALあり、出力OFF。旋回に必要な実極性と動力投入時のU3モーター側の状態は未実測。 |
| F405オドメトリ | [V3 config8 r3](releases/odom-v3-can-100hz-20261219-r3/manifest.json) `2106c41a`、boot 132、CRC `f18adc71`。仲裁負け111・送信エラー0・再送5・最終破棄106。中央再起動後も同じ累計で点検FAIL。J4正逆は未実測。 |
| LED F303K8 | **12/19、[dev8.2](releases/led-can-xmas-dev8-2/manifest.json) `a61706eb` をCAN配備**。CRC32 `589a04e6`、12段の更新バーとDMA完了96回、STATUS受理0→1→0、再接続後0、拒否0を確認。既定は通常表示。[ROS 2切替](../docs/software/MINIPC_FIRMWARE_HANDOFF.md#led-theme)。実際の色と明るさは別途目視。 |
| 上半身 F405 | 12/15に `codex/g474-can-maintenance` のCANブートと監視版 `9010512e` を導入。J301でアプリ更新2回と全域一致。6接点は押下High、θ・Rの両端が設計と逆。別電源でJ401のZとC610を確認。設定後に監視版へ復帰。Zは受信2／返信18で再給電後も一致。C610は1。θはZを切るとACKなし、設定未変更。**逆接修正後の一括給電でも約3.41秒で電流表示25.275 Aにより停止。原因負荷の切り分け待ち**。[実測記録](PROGRESS.md#2026-12-15-上半身f405のcan更新と動力試験中断) |
| 上半身の出力 | 12/21、[J601の単体往復](PROGRESS.md#j601-20261221)で閉500 µs・開1600 µsを目視確認。J801のLEDはMCU側転送250組、目視で発光なし。原因未確定。[試験記録](PROGRESS.md#2026-12-15-上半身j801の低輝度ledテープ試験) |
| 吸引ESC | 機能別の検証／配備履歴は [ファーム履歴](PROGRESS.md) を検索する。基板の仕様と配線は [基板案内](../hardware/README.md)。 |

端末移行は [mini PC引継ぎ](../docs/software/MINIPC_FIRMWARE_HANDOFF.md)、作業制約は [ファーム作業ルール](AGENTS.md)。
