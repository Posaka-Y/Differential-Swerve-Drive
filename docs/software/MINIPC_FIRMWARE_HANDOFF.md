# mini PCへのファーム開発引継ぎ

## 2026-12-20　ROS 2十字往復ホスト

[実走結果](../testing/V3_CROSS_CYCLE.md#trial-050630)。既存の試験用 `~/Desktop/Differential-Swerve-Drive/.local/firmware/tests/ros2-checkout-AvI8mJbJ` で `cb21fad` の roundtrip_node.py、trial_recorder_node.py、test_roundtrip_ros.py の3ファイルを更新。旧版は同ディレクトリの `before-cb21fad/source.tar`。既存の同一起動中の校正設定を使用。通常ワークスペースやファームは変更していない。test_roundtrip_ros、test_bridge_sync、tools.test_trace_v3 計25件合格。

試験用環境を再利用する場合は同ディレクトリで `source /opt/ros/jazzy/setup.bash`、`source trace-install/setup.bash`、`export PYTHONPATH="$PWD:$HOME/Desktop/dsd-sync-20261216:$PYTHONPATH" ROS_DOMAIN_ID=105 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`。起動は[往復手順](../testing/V3_CROSS_CYCLE.md)を参照。静止収録と実走記録は同ディレクトリの親に保存。

## 2026-12-20　接地校正成功と30 rpm直進

中央DEV4でID1の追加反転を接地校正し、次の始動で再利用。30 rpmで前進約900 mm、左4.7 mm、方位+0.52°（中央推定）。後退は途中で終了、帰着未確認。動力指令OFF。

同一起動中は有効なV3保存結果を使用。脱着後は再測定する。30 rpmは直進時の設定であり、この速度では逆旋回検証が不成立。校正成功時は40.4 rpm。

## 2026-12-20　V3駆動極性の自動校正（中央DEV4配備済み）

mini PCのホスト `2b5f1eb` と中央DEV4 `0e36a1e7` を同期済み。駆動DEV2、測位DEV1は変更不要。接地時は `bash tools/linux/ob_demo.sh dev --ground`、脱着後は `--calibrate` で強制再測定。中立Options後、校正待ちで中立R1を保持すると自動旋回する。通常の `dev` は自動旋回せず、有効なV3保存結果のみ適用する。旧版キャッシュと原点Flashは不変。実機では未検証。

## 2026-12-20　中央DEV3と接地試験

中央DEV2 `876aab83` boot 22で取付角を変換し、DEV3 `13e00560` boot 23で停車操舵に対応。各512 KiBの全域照合済み。mini PCは `599515f`。足回りdevは右上下で前後、左左右で舵角、右左右で旋回。上半身併用manualとは異なる。

12/17の自動極性校正は旧ホスト専用。V3 devは未対応。12/18の別起動の保存値は + − − のID1反転で現在の固定値 − − − と一致。脱着後の正しさは未検証。30 rpm接地試験でID3の追従不足を確認。再始動せず運転ホスト終了、動力指令OFF。

## 2026-12-20　中央の取付角補正候補（未配備）

接地後の観察は接線方向。ID1左前、ID2右前、ID3後ろを確認。旧版 `592d1c0` のホスト側で行っていた取付位置・舵角・輪速の変換がV3中央に欠落。中央候補 `876aab83` で位置60°・300°・180°、前向き舵角−60°・+60°・0°を適用。実機は中央 `b02d6f6b` のまま。接地走行なし。

## 2026-12-20　DEV1

2026-12-20 中央DEV1 `b02d6f6b`、駆動3台DEV2 `ce1d4f43`、測位DEV1 `7bb9b4a6`。浮上後の駆動異常表示ゼロ。停止期限・ID2実方向・2回目の始動は要確認。動力切断、接地走行なし。

作業先は `~/Desktop/dsd-sync-20261216`、配備ブランチは `claude/dev1-20261220`。[操作手順](../testing/V3_FIRST_MOTION.md)参照。旧試験と同じ上限の場合は `bash tools/linux/ob_demo.sh dev --speed 0.2`。下記は過去の記録。

## 2026-12-19　OBデモの現行入口

mini PCはログ照合後にSSHからOS停止を要求し、受理と切断を確認。停止時の作業版は `bbc9702`。開発PCで用意した[未配備の中央r8・測位r4](V3_CAN_UPDATE.md#r8-offline)はまだ同期していない。再開時は同じ作業ブランチ `claude/sync-20261216` の変更を確認し、Git外の個体データとログを保持して同期する。確認はファイル照合から始める。

`~/Desktop/dsd-sync-20261216` から `bash tools/linux/ob_demo.sh sim` で機器なしのリハーサル。中央 `d5086c95` boot 16、測位 `2106c41a` boot 132。無励磁再点検で測位の送信破棄累計106件が残り、終了1。動力切断を維持。給電・回転は保留。[経緯](../../firmware/PROGRESS.md)・[旋回試験](../testing/V3_ROTATION_TRIAL.md)

## 2026-12-19　OB会用のV3中継とCANアプリ（r2時点）

`~/Desktop/dsd-sync-20261216` に候補と復旧用ファイルを配置し、`python3 -m tools.firmware_v3 verify --robot-root "$HOME/Desktop/Differential-Swerve-Drive"` で4個体の記録を照合済み。中継r2 `7281d543` は中央に配備済み。下位も駆動3枚 `3742ebea` と測位 `b2dd32bf` に更新し、全局の照合に成功した。再書込みは不要。測位受信間隔と上半身の点検は未完了。 [無励磁での更新順・復旧](V3_CAN_UPDATE.md) と [OB会の再開点](OB_DEMO_HANDOFF.md) を参照。現在は動力を入れない。

<a id="led-theme"></a>
## 2026-12-19　LEDテーマの切替

中央V3 `7281d543`（初回切替確認時 `7e8a5608`）・LED F303 `a61706eb`。mini PCの `~/Desktop/dsd-sync-20261216` でJazzyと `ros2_ws/install/setup.bash` を読み込む。稼働中の中央ブリッジと同じROSドメインで、オンは `ros2 param set /dsd_central_bridge led_christmas true`、オフは同じコマンドの最後を `false` にする。USB所有者は1つ。起動時の既定はオフ。操作にARMは不要。

`/diagnostics` の `led_fresh=1` と `led_seq` の進行を見て、`led_requested` と `led_theme` がともに1または0になったことを確認する。動力OFF時は `led_display=15` を維持したまま演出だけが変わる。警告・更新表示中はそちらを優先する。**中央V3の電池電圧測定は未実装。LEDが通常表示でも電池の状態は判定できない。** [配備記録](../../firmware/PROGRESS.md)

## 2026-12-19　8の字シムのIMU入力

測位F405 dev.14（`378cf82f`、config6）のジャイロ積分周期に合わせ、[12/19の制御比較](../testing/NIGHT_SIM_WORKFLOW.md#gyro-20261219)を途中から新しい試験に分けた。1 kHzの試験だけを同条件内で比較する。推定角速度は模擬入力で、IMUのバイアスや配信欠落は未再現。走行設定、実機ファーム、測定輪係数の変更はない。実機評価へは自動反映しない。J4とU3の事前確認事項は継続。

## 2026-12-19　OB会の手動デモ

[照合済み4版と次回の確認順](OB_DEMO_HANDOFF.md)。駆動3基、中央V2、測位、上半身の保存BINを再現した。上半身は12/17の `6e8ee084`、測位は12/18のdev.14を参照する。切替は未実装。前回の[U3・J4の中断記録](../../output/sim-review/odom-recal-20261218/imu-odom.md)を確認し、既存の走行用・上半身用ランナーを同時起動しない。

## 2026-12-18　測定輪・IMU試験の終了と次回の確認

- 走行用mini PCはOS停止を要求しSSH切断。直前に静止と中央 `idle / motor_en=0` を確認。外部24 Vの物理遮断は別途現地で確認。**中断した8の字の残りは実行しない。** h2はU3のJOG_BUS、h2rはJ4の計数急減と追従差超過。機構はユーザーが修正予定。[測定結果とファーム案](../../output/sim-review/odom-recal-20261218/imu-odom.md)
- 収録時は駆動 `cbc11e52`、ODOM dev.14 `378cf82f` / config6（`claude/odom-imu-1khz` の記録 `10d99bc`）。本ブランチのリリース台帳だけで配備版を決めない。次回は現地の修正内容を確認し、新条件IDで駆動3基・ODOM・U3両バスの状態を出力OFFのまま照合。測定輪の引っ掛かり、J4正逆のカウントとLiDAR側壁の変位を無励磁で確認する。以前の極性キャッシュや開始要求を新しい起動に持ち越さない。
- [次の走行](../testing/ODOMETRY_CLOSED_TRIALS.md)は新しい経路確認と現地Optionsで開始する。低速横・前後サイクルから再評価。前回は上半身装着、カメラ `--lens-h-mm 153.7`。8の字を再評価する場合は計画に加え、`curve_slowdown` 対応の [path_planner.py](../../tools/linux/path_planner.py) と [trajectory_follower.py](../../tools/linux/trajectory_follower.py) をそろえて事前に読み込む。改善案の判定値はログ再生専用。
- 生ログと実行ファイルは手元の `.local/firmware/tests/2026-12-18_preservation/` に圧縮保全。展開済みの各試験フォルダを含めてGit外。比較資料には集計だけを掲載する。

## 2026-12-17 駆動輪の極性キャリブ（起動ごとに1回）

- mini PC起動後の最初の走行は、プロファイル付きで `tools/linux/drive_rc_with_polarity.py [--odom-cycle] -- <canable_rcの引数>` を使って起動する。最初に約2〜3.5秒、その場旋回して反転輪を判定し、補正したうえでプロファイルへ進む。
- 結果は `~/.cache/dsd-drive-polarity.json` に boot_id と一緒に保存する（`/dev/shm` は ssh のセッション終了時に systemd-logind が消すため不可）。同じ起動中の次の走行からは、保存結果を適用して旋回を省く。mini PCを再起動するか位置合わせファイルの符号が変わると、再びプローブする。
- 保存結果がない状態でプロファイルなしの手動走行を始めた場合、プローブは行わず、位置合わせファイルの符号で走る（ログに `polarity_probe_pending` が出る）。
- 中央V2は給電1回ごとに、書込みなしの再起動（`tools/linux/central_v2_restart.sh`）が必要。
- 実機確認：1輪・2輪・全輪・反転なしのすべてで正解（`.local/firmware/tests/2026-12-17_polarity-probe/run4`〜`run9`）。保存と省略は実機で確認した（run10 で保存、run12 で適用して旋回を省略）。

## 2026-12-17 上半身 Z・R SysID 候補ファーム（ef74ca51）と自動収録手順

- **対象ファーム**：作業ブランチ `upper-z-encoder-watch`（`dsd-worktrees/can-maintenance`）の統合駆動候補 `upper_rzs_drive_f405` **`ef74ca51`**（`.bin` `16660 B`、CRC32 `0b2a1118`、C ホスト模擬通過・**実機未書込み**）。現行配備版 `5c09dce8` から書込み前に [公開リリース台帳](../../firmware/releases/CURRENT.json) と個体履歴を照合する。
- **ビルド・ホスト事前確認（実機無通電）**：
  ```sh
  # host テスト（C_INCLUDE_PATH を設定しないこと）
  cmake --build firmware/build/upper-can --target check_upper_rzs_drive
  # ARM ファームビルド（newlib ヘッダ指定）
  C_INCLUDE_PATH=../Differential-Swerve-Drive/tmp/arm-toolchain/usr/include/newlib \
    cmake --build firmware/build/upper-can --target upper_rzs_drive_f405.elf
  # スケジュール事前確認（実機・DualSense 不要）
  python3 tools/linux/upper_rzs_sysid.py --suite all-empty --dry-plan
  ```
- **書込み後の実機モデル同定（Options 1 回で安全順原点→連続収録→動力遮断）**：
  1. 空荷スイート（段階別に実行する場合は `z-basic` → `r-basic` → `posture-z`、一括は `all-empty`）:
     `python3 tools/linux/upper_rzs_sysid.py --suite z-basic --out .local/sysid/z_basic`
  2. かご把持スイート（把持後に Options で開始。R 原点時は安全 Z 上限-25 mm 保持、姿勢床 R=180→Z≥100 mm / R=320→Z≥140 mm）:
     `python3 tools/linux/upper_rzs_sysid.py --suite basket --out .local/sysid/basket`
  3. 検証用 hold-out（学習非使用動作の答え合わせ）:
     `python3 tools/linux/upper_rzs_sysid.py --suite holdout --payload basket --out .local/sysid/holdout`
  - 注意：`○` ボタンまたは電源・通信異常時は即時停止して電源 OFF（自動再開しない）。`--max-power` で通電上限秒数を明示変更できる（既定: `z-basic 360 s`, `r-basic 420 s`, `posture-z 600 s`, `basket 720 s`, `all-empty 1080 s`）。
- **オフライン 3 段階同定と検証**（Z・R の実機データ回収後、解析環境で実行。合格まで `simulation/isaac_sim/upper_actuators.json` は自動更新しない）：
  ```sh
  /home/posaka/isaacsim-env/bin/python simulation/isaac_sim/upper_sysid.py \
    --input .local/sysid/z_basic --extra-input .local/sysid/r_basic \
    --extra-input .local/sysid/posture_z --extra-input .local/sysid/basket \
    --extra-input .local/sysid/holdout --output tmp/upper-sysid-real
  ```

## 2026-12-15 Z軸の再開点

上半身の実機は通常監視版 `9010512e`。ZのID再照合まで。試験版 `97a7ee91` はビルドのみで未配備。次回は作業ブランチ `codex/g474-can-maintenance` でホスト側と停止試験から再開。USB再接続後はアクセス権と接続先を再確認。外部動力の状態は中央の表示と独立。[保存記録](../../firmware/PROGRESS.md#2026-12-15-z軸試験版の作業中断)

- 12/13 地図経路は [オフライン手順](../../simulation/map_route/README.md) と [単体HTML](../../output/sim-review/map-route.html) で確認する。JSONは比較専用。速度段階の比較はCLI末尾に `--compare` を追加する。実機ランナーには渡さない。ファーム変更なし。

初めに [作業ガイド](../../AGENTS.md) と [ファームの現在地](../../firmware/STATUS.md) を確認する。以下から、引き継ぐ機器・試験・環境の節を参照する。

## 2026-12-15 J601とJ801

J601は機械側を切り離し、DS3225の小幅往復を確認。リンクを組んだ開閉範囲は未確認。J801はMCUの信号検出とDMA完走を確認したがテープは発光せず、端子実測は保留。各試験後に上半身の通常監視版へ復帰した。[実機記録](../../firmware/PROGRESS.md#2026-12-15-上半身j801の低輝度ledテープ試験)

## 2026-12-15 上半身のCANとZのID

上半身の現在の実行版は監視版 `9010512e`。Zは受信2、返信18（0x12）で電源入れ直し後に照合済み。M2006用C610は1（0x201）。θはLED消灯。Zだけ給電を切ると宛先1・2のどちらもACKなし。θのIDは未確認。θの電源経路とドライバーを先に点検する。C610が1のときはDMの受信1と重なるので、全接続でIDを書き換えない。[保存と読戻し記録](../../firmware/PROGRESS.md#2026-12-15-zのdm3519を受信2返信18に設定再給電後も一致)

## 2026-12-15 上半身の動力試験中断

**機体全体の動力再投入を保留。** 逆接修正後はコンタクタからの給電約2.9秒でJ401のC610とDMのフレームが各545件増加。約3.41秒で入力電流の絶対値25.275 Aを検出して停止。原因負荷不明。[再試験記録](../../firmware/PROGRESS.md#2026-12-15-逆接修正後のコンタクタとj401の通信)

修正前の状況も記録しておく。 給電時に入力2系統の電圧が低下し、過大な電流表示が8報続いた。現地で短絡とZ軸24 Vコネクタの発熱を申告。点検が済むまで同経路での給電・走行・原点出しを進めない。中央の最終読戻しはidle・motor_en=0。機体側の大元の電源バスで逆接の申告あり。リレー外の外部給電ではJ401でZのDMとC610の応答を確認。外部電源のON/OFFは中央のmotor_enから判定できない。

上半身のJ301はmini PC → DM-USB2FDCAN直結、上半身のJ401はモーター用。作業ブランチ `codex/g474-can-maintenance` の上半身専用CANブート・監視アプリ `9010512e` を導入済み。中央8506565f経由の上半身配信は未実装。設定中は一時的に `e8991d1a` に切り替わる。UID・実行版と外部電源を照合し、設定後は監視版の復帰を確認する。θ・R両端は実機と設計の対応が逆。[実測記録](../../firmware/PROGRESS.md#2026-12-15-上半身f405のcan更新と動力試験中断)

## 2026-12-15　上半身を装着、走行時は収納固定

- 走行時の実機はアームを奥まで引き、低く固定する。シムでは[低い収納姿勢](../../output/sim-review/upper-transfer-20261215/low-pose.md)を照合の基準にする。R +305 mm・Z −156 mmはCADの仮定。アームの向き、実際の高さと全備重量は未測定。シムの姿勢値を実機の指令・原点に使わない。
- 12/13の外枠試験は台車のみ。上半身装着後は条件IDを分け、アームの向き・高さ・引き込みと積載状態を記録する。[今回のシム](../../output/sim-review/upper-transfer-20261215/README.md)は固定2姿勢で、実機の重量・姿勢は未照合。T181 / T305は比較候補に留め、従来の1.7 / 2.0 m/sプランを装着後の初走に流用しない。新しい設定の配備・書込みなし。
- 無励磁で外枠3面・センサー・駆動状態を再照合。上半身を含む外周と停止余裕を経路全体で確認し、現行の[低速4区間](../testing/ODOMETRY_CLOSED_TRIALS.md)を1回のOptionsで帰着まで連続収録する案。各静止点でJ4〜J6とLiDARを照合し、追従差と停止指令後の移動を分けて比較する。中断時は再開しない。

## 2026-12-15　夜間比較は実機反映保留

[2 m/sの未使用条件](../../output/sim-review/nightly/2026-12-15/README.md)でT181は全条件成立が最多だが、方位上限停止8走と整定時間切れ3走が残った。今回の自動推薦はなし。ゲイン3の比較案も未配備。実機設定・ファーム・夜間予約に変更なし。

## 2026-12-14　制御候補の実機照合

- [4プランと判定項目](../../output/sim-review/control-screen-20261214/README.md) は未配備。上半身なし、駆動 `cbc11e52`、F405 config5、12/13の延長試験と同じホスト `c31c62dd` を前提にした。曲線減速対応の追従器と経路計画器を両方揃える。古い追従器では `curve_slowdown` を読めない。作業ブランチ側の接地距離上限は変更していない。
- 変えるのは `kp_xy` の2から3だけ。ゲインの常設変更や配備、機体操作は行っていない。前回の停止位置と外枠の照合、全体の停止余裕、版、状態モニターを確認してから実機で検証する。夜間シムは解析PCで完結する。

## 2026-12-14　夜間シム結果の取扱い

12月13日のログに対する[独立検証](../../output/sim-review/nightly/2026-12-14/evidence.md)は再現未達。候補176・177の比較は未実施。追加同定結果や各輪の方向差は未採用。mini PCや実機に転記していない。

## 2026-12-13　夜間シムは保存済みログで実行

12月14日0〜6時はUbuntu解析PCの既存タイマーで[実機ログの再生と独立検証](../testing/NIGHT_SIM_WORKFLOW.md)を行う。mini PCへの接続、通電、書込み、走行操作は不要。駆動版 `cbc11e52`、F405 config5のログを使用。各輪の実効方向差には滑りも含まれる。シムの探索値を機体の原点・ゲイン・測定輪倍率へ転記しない。次回は最終停止位置を無励磁で再照合する。

## 2026-12-13 実機ログは帰着まで1サイクル

- 最終の延長8の字後は中央 `idle / motor_en=0`。今回の出発点から前31 mm・右127 mm、地図作成時のAから後ろ18 mm・右258 mm・右0.84°。終了後に位置戻しは行っていない。次の開始前に無励磁で外枠に再照合する。前回の補正経路は再利用しない。
- 実走は上半身なしで駆動 `cbc11e52`、F405 config5。高速直進は `outer_speed_v4` で折り返し時に舵角保持、8の字は別の単一軌道。旧8の字は通常のホスト制御ライブラリ `f2e6b029`、延長2走のみ `c31c62dd` を専用プロセスで選択。常設ライブラリやファームは置換していない。試験用mini PCと作業ブランチの接地走行距離上限はそれぞれ5.5 mと2.0 m。作業ブランチの上限は変更していない。
- [全経路の確認と収録手順](../testing/ODOMETRY_CLOSED_TRIALS.md) に従う。現地のOptions 1回でAからAへ。途中の計測静止では通電を維持し、次の区間へ進む。中止・異常・切断時は残りの経路を破棄する。帰着後に中央の出力無効とLiDARでの帰着差を確認する。
- 実機で確認した `outer_axis_v1` は右1 m、左1 m、後退0.8 m、前進0.8 m。個別走の既定RC経路を変更せず、専用プロセスで `canable_rc.py` を読み込む前に `odom_axis_cycle.install()` を1回呼ぶ。生成時と実行時で `odom_axis_cycle.py`、`odom_cycle_plans.py`、`odom_linear_yaw.py` を揃える。試験用の閉ループ設定、85 rpm、接地用ランナーを使う。ファーム書込みなし。
- 走行前の動作確認は `PYTHONPATH=tools/linux python3 -m unittest test_odom_axis_cycle`。指定のPython環境で `python3 tools/linux/odom_axis_cycle.py` を実行するとJSONを標準出力に生成する。これらのコマンドは機体を動かさない。
- 1試験IDにつき連続した手動RCログとLiDAR生ログを1組保存する。低速4区間は全9ステップと4つの軌道終了、最後の完了イベントを照合する。モニターは対象ログを追従し、中央USBはランナーが使用する。INA228の2系統、F405の3種、駆動3輪を確認する。[結果と固定地図](../../output/sim-review/outer-frame-20261213/README.md)
- J4の横移動から得た倍率候補は旋回の固定面法線方向の差を縮めなかったため、未適用。シム側も左旋回で測定輪カウントの差が残る。[比較結果](../../output/sim-review/odom-alignment-20261213.md)

## 2026-12-12　トレンチで外部補正が途切れる区間の計測

- [走行別の結果](../../output/sim-review/f405-field-drift-20261212/index.html)と[次回の試験手順](../testing/ODOMETRY_IMU_EVALUATION_PLAN.md)。上半身なしの過去ログをオフラインで採点。実機設定・ファーム・制御・夜間予約の変更なし。直線から得た前後倍率は別走で悪化し不採用。右壁とF405方位で停止時に横ずれが減ったのは再生上の結果で、実機へ適用していない。
- 実機試験前に現地の中央・F405の版と記録経路を確認。姿勢 `0x304`、SI IMU `0x314`、J4〜J6 `0x344` の同時収録を静止ログで確認する。旧中央V2の `--odom-counts` だけではIMUの併録を保証しない。12月11日の8の字18走はカウントなし。単走の記録数と最大間隔は `python -m tools.localization.f405_field_drift --session "$run_dir" --output tmp/f405-session.json` で確認できる（静止を含む帰着ログ用）。
- 入口と片道終端の床位置・方位を別に測る。LiDARがない場合も `python -m tools.localization.f405_floor_check "$run_dir/manual.jsonl" "$marks_json"` でF405単体を採点できる。別走のカウントや指令距離を実測として補わない。

## 2026-12-12　F405追従のシム比較

- [夜間予約](../testing/curve-validation-night.json)は実機の[8の字](../../simulation/isaac_sim/curve_validation_route.json)と後退18 mで、現行・#176・#177を同一条件で比較する。中央制御ソースは `72640db`、駆動プロファイルは `a9ee42c4`、今回の比較用ライブラリのSHA-256先頭は制御 `082c6c47`、F405 `e745e107`。F405の速度を読む関数をシム用ライブラリに追加。条件とハッシュは試験ごとの `validation-contract.json` に保存する。
- **両候補とも実機採用を保留。** [ログ照合と映像](../../output/sim-review/curve-validation-20261212/index.html)の現行設定で、12月11日の実機は3走とも終端到達。元の円柱駆動輪・凸包測定輪のシムは序盤で位置差停止。測定輪の近似や駆動輪の球面化は参考記録に限る。制御の成績で物理モデルを選ばない。mini PCへの配布、実機の設定変更・書込み・動作試験は実施していない。
- 4反復288走は現行・#176・#177とも各96走で位置差停止。実機のF405記録を直接追従器に与えると、12月11日の3走・610点で並進速度指令差RMSは走行ごとに1.79〜3.18 mm/s、角速度指令は保存精度で一致。実機の記録時刻間隔は中央値13.5〜13.8 msで、Lab固定20 msとは異なる。追従器単体の再現と、測定輪を含む物理シムの再現を区別する。
- 横加速度上限2.8 m/s²、シム摩擦0.45の1走では、1.14秒までのJ4／J5／J6の無滑り換算は約383／−102／−101 mm、シム関節は179／0／0 mm。判定は計画とF405の差154 mmで発動。物理位置とF405の差228 mmとは別。まず同じ時間帯の実機の測定輪カウント・同期状態・輪速と照合する。今回の8の字ログでは実機の3輪生カウントは未収録。比較には現行制御を固定し、別の実走で再現性を確かめる。
- 実機の版は `firmware/releases/CURRENT.json` と現地の書込み履歴を参照。以下の過去の試験記録を現行版と混同しない。

## 2026-11-05時点の状態

| 対象 | 既知の実機版 | 検証範囲 |
|---|---|---|
| 駆動ID1/2/3 | 0.3.0-dev.3 / 189f01a4 | 原点保持、共有CAN3で約1分35248STATE/欠落0。通信修正版でのモーター動作は未再試験 |
| Teensy4.1 | central-usb-monitor0.1.0-dev.4 / 28efc1a1 | GPIO2/8 LOW固定。USB13群、駆動3枚＋ODOMの同時受信。運転許可なし |
| ODOM F405 | 0.1.0-dev.3 / ac71d16c | pose/IMU/health/raw/quality受信。輪poseはnominal、精度校正/融合は未実施 |
| LED F303 | led-v1 0.1.0-dev.3 / c75fd0b2 | 過去の初期動確、詳細はPROGRESS/manifest。今回の共有CAN試験には含まない |

操作経路はDualSense→mini PC→USB CDC→Teensy→駆動3基。今回はODOMを**CAN2**で試験したため
TeensyのPlatformIO環境は`central_usb_monitor_can2`。通常設計のODOM CAN1とは区別する。
駆動3基はCAN3 FD1M/2M/BRS、ODOMはClassic1M。

現在のTeensyは出力禁止の診断版。`input_probe`の速度/ボタンを受けても動かない。
本番INPUT/Options開始・○停止/運転session/3輪軌道送信はまだ未接続。
次はmini PC入力adapterとoperation_controllerのテスト、本番中央↔駆動v2統合へ進む。

## Gitと環境

```sh
git clone https://github.com/Posaka-Y/Differential-Swerve-Drive.git
cd Differential-Swerve-Drive
git pull --ff-only
python3 -m venv firmware/build/host-tools
. firmware/build/host-tools/bin/activate
python -m pip install -r firmware/requirements-host.txt
python -m serial.tools.list_ports -v
```

既存cloneでは作業をcommitしてからpullする。端末切替前にcommit/push、次の端末でpullする。
同じファイルを2台で同時に編集しない。Windows側の未commit基板/CADは別作業として保持している。
Python環境、build、原点Flash/生ログはGit同期対象外。

USBはTeensyとCANableを取り違えないよう`/dev/serial/by-id/`でも確認する。
Linuxのserial/USBアクセス権はそのOSに合わせて設定する。Teensy書込み用udevルールは
[PJRC公式](https://www.pjrc.com/teensy/49-teensy.rules)を使い、必要なときだけ導入する。

まず出力禁止版のまま監視する（portは実機のものへ置換）:

```sh
python tools/usb/teensy_monitor.py --port /dev/ttyACM0 \
  --output .local/firmware/tests/minipc-first.jsonl --seconds 20 --require-nodes
```

古いbench JG1の購読連番は中央の前回値より大きい必要がある。中央だけ再起動した場合に再購読が遅れる制約と、
診断用`--subscription-after`は[モニター仕様](../communication/TEENSY_USB_MONITOR_V1.md)を参照。
本番epoch/sessionを置換するものではない。

## ビルドと書込み

- STM32: CMake≥3.22/Ninja/Arm GNU embedded toolchainが必要。`sh firmware/scripts/build.sh debug`でビルド。
  最新駆動のターゲットは`drive_closed_g474.elf`、ODOMは`odom_state_f405.elf`。
- Teensy: PlatformIOを用意し、`python -m platformio run -d central_firmware -e central_usb_monitor_can2`でビルド。
  依存版はplatformio.iniへ固定している。
- host回帰: `sh firmware/scripts/test-host.sh`、`bash central_firmware/scripts/test-host.sh`。
  新しいoperation_controllerは保存途中で動作テスト未実施。既存testが通っても同coreの完了とはしない。
- Python dataset: `python firmware/tests/drive_dataset_test.py`。

通常main用の旧`firmware/scripts/flash.sh`を今回の駆動/ODOMへそのまま使わない。
対象MCU・DIP・版/hashを照合し、全Flash退避、適切なターゲット/HEXを指定、原点/boot予約領域を保持して書き、
読戻しと実行を確認する。TeensyはbootloaderがUSB HIDで見え、実行後にCDCポートへ変わる。
CAN3のDAR修正は[原因資料](../communication/CAN3_RETRANSMISSION_FIX_2026-11-05.md)を引き継ぐ。

## 更新を追いやすくする

検証済み配布物は[portable release一覧](../../firmware/releases/CURRENT.json)と各SHA256SUMS。
新たに配布/実機投入する変更はdev番号を進め、source/config/compiler・artifact hash・対象基板・確認結果を残す。
同名releaseを上書きしない。新しいtoolchainで再buildしたものを元の検証済みbinaryと同一と扱わない。
今回同梱HEX/BINは元の検証済みバイト列。ELF/MAPと個体Flashは含めない。

原点は各G474 Flashに保持済み。接続端末の変更だけで再保存する必要はない。
Windows上の原点/Flash backup・約1分のSI snapshot等の生ログは`.local/firmware/`に残し、Gitへは公開可能な要約を送る。

## 2026-12-15 球とかごの画像処理

mini PCの ~/ak-vision-1215 に専用 .venv とperceptionを配置。[撮影と負荷測定](../../simulation/isaac_sim/perception/README.md#mini-pc直接処理2026-12-15)を参照。撮影と認識は別プロセス。上限固定の暫定校正で、制御接続なし。

## 2026-12-15 mini PC軽量版と保持表示

同じ専用環境で --fast --reduced --preview を使用。検出約30 Hz、表示10 Hz。上端の吸着部の外観をGRIPに表示する。[手順と制約](../../simulation/isaac_sim/perception/README.md#2026-12-15-軽量処理保持の表示とシム)。保持信号は制御に接続しない。
