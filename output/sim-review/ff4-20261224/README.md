# 走行加速度FF 4.0の実機比較候補（2026-12-24）

**未配備、採用保留。** 次はまず現行R6で青1.0 m/sをもう1周。R7の模型では遅れが27〜28 ms縮む一方、FF失効時の電流指令段差は約2倍、軽い空転では120 rpm指令を5.21 rpm超えた。書込み可否と、台上・床上それぞれの運転可否は分けて判断する。標準2.0は計算のみ。

## 保存版と差分

|役割・manifest|タグ|BIN SHA-256|
|---|---|---|
|[駆動R7](../../../firmware/releases/drive-v3-can-20261224-r7/manifest.json)|487973be|ba4af60beeb404ac434ca6d61d4fc4a6ede5ddd066d78351ee29ef27f39783c3|
|[中央yaw6r7](../../../firmware/releases/central-v3-can-relay-20261224-yaw6r7/manifest.json)|9af64f34|0869b215d6b63243fead3e0e5684810942a1a428095d3cf0b5447b3e65e06074|
|[現行駆動R6](../../../firmware/releases/drive-v3-can-20261223-r6/manifest.json)|df06af88|d2771e4d17001600e6a93fbca8f9d390de7083001b1d190a7b5a425eb941cfe8|
|[現行中央yaw6r6](../../../firmware/releases/central-v3-can-relay-20261223-yaw6r6/manifest.json)|6c341bc2|257bc58f3371b67dcccdddef0c1c45ff4c94368284183920c4c021162f7e979e|

438ac717から7ca2c0edへ。[drive_init](../../../firmware/canonical/drive_v3_app.c)の走行係数だけ2→4。加減速とも符号付き輪加速度 rpm/s × 係数 ÷ 2.90909。舵FF、PI、齢7 ms未満、補間5 ms、30 ms制動、50 ms復帰禁止、650 ms遮断、120°保護、4000上限を維持。駆動21,204 Bの差はタグ（先頭から540 B）と命令の即値（864 B）のみ。

中央61,372 Bは先頭0起算で59436〜59439が自己タグ、59444〜59447が許可駆動タグ、他は全バイト同一。[ホスト試験](../../../tools/fullrate/test_extended.py)と書込み前のauditで検査。yaw6・先行/先読み40 msを維持。機体定数cc9ba9fa、CAN測位e081dc9c、非中継中央・通常測位・上半身のBINも変更前後で一致。台帳と既定版は不変。

## 同じモデルでの対比較

[最終ソースの再計算](routes.csv)は[探索](../upper-load-20261223/EXPLORATION.md)のbase全指標と保存精度で一致。別々の正本ライブラリから[実際の初期値と両符号のFF](expiry.csv)を取得し、探索で係数を指定するWheelLoadのq[0]にその値を渡した。格納姿勢18.516652 kg、B=10.25、μ=0.45、初期舵90/90/270°、舵倍率・加速度倍率1。遅れは5 ms標本で推定した局中央値、位置・方位は適用参照との差の最大、舵は局別p95の平均、飽和は全局全tick。

|青、R6→R7|遅れ ms|位置 mm|方位 °|舵 °|合成飽和 %|停止後再交差/局窓|
|---|---|---|---|---|---|---|
|1.0|123→96|27.32→21.96|0.176→0.170|1.284→0.481|0.733→0.213|窓なし→0/15|
|標準2.0|122→94|32.88→25.25|0.171→0.167|0.932→0.520|0.757→0.225|1/9→0/15|

再交差は窓数が揃わず改善判定不可。232836では模型が方位差を約2.41°過小評価。舵・飽和・停止と床上の安全性は確定できない。

- [指令途絶](expiry.csv)。固定帰還、±200 rpm/s、齢6→7 msでFF絶対値137.5→0と275→0、片軸指令段差137→275 raw。5 ms周期を1回欠落した試験の最大段差は初齢0/1で138/137→275/275。30 ms制動後、この小指令は50 msまでに出力OFF。長い制動・復帰禁止・期限は別のCTestで確認。
- [加速中にゼロ指令](stop.csv)。200 rpm/sで300 ms加速し即ゼロ、2秒保持。直後10 msの最大片軸段差は接地1801→1955、空転2024→2178 raw。停止指令後の最大輪速は28.63→35.07、52.19→58.55 rpm。全条件で500 ms以降残速0、終端3局保持、再交差0。
- [既存の反転試験](bench.csv)。こちらは従来のwheel_load.bench（接地B=9.6、空転は接地反力なし）。18.36、120、−120、0 rpm。ゼロ通過指令から−1 rpm未満まで接地79→59 ms、空転慣性2.5で110→77 ms、1.5で109→75 ms。絶対輪速ピークは空転で116.95→122.03、117.86→125.21 rpm。軽い空転のFF消失時の差動電流指令段差p95は213→420 raw。全条件で合成飽和0、終端3局保持、再交差0。物理的な制動距離や実電流の保証はない。

## 現地手順

各コマンドは対象段階で個別に実行する。**各局・中央・復旧を含む書込みのたびに、ユーザーが現地で24 V物理遮断を確認する。** コイルOFFやC620無応答から遮断を推定しない。支持・指令元停止・ポート解放を確認する。異常時は該当操作を中止し、自動再開しない。

### 1. 現行の再走行後、無励磁で駆動から更新

先に下記3の環境設定（ROOT=$PWD）と現行版の点検、4の床上手順のAを完了し、ログと現地判断から比較を進める場合のみ実施。mini PCの同期済みルートで作業。個体台帳と退避先はGit外。起動直後で一度も運転していない中央yaw6r6、epoch 0、motor_en=0が必要。走行後はOFFだけではepochが戻らない。隔離後に中央を再起動し、新boot・HELLOを再照合。許可タグ不一致でも保守中継可能。

```bash
ROOT=$PWD
D6=drive-v3-can-20261223-r6
D7=drive-v3-can-20261224-r7
C6=central-v3-can-relay-20261223-yaw6r6
C7=central-v3-can-relay-20261224-yaw6r7
for r in "$D6" "$D7" "$C6" "$C7"; do
  (cd "firmware/releases/$r" && sha256sum -c SHA256SUMS) || break
done
python3 -m tools.firmware_v3 verify --robot-root "$ROOT"
S7=ba4af60beeb404ac434ca6d61d4fc4a6ede5ddd066d78351ee29ef27f39783c3
S6=d2771e4d17001600e6a93fbca8f9d390de7083001b1d190a7b5a425eb941cfe8
relay=(python3 -m tools.firmware_v3 --via-yaw6r6 --robot-root "$ROOT" --motor-power-off)
n=1  # 1、2、3を個別指定。各局の確認後に次へ
"${relay[@]}" identify --unit "$n" --expected df06af88
"${relay[@]}" install-yaw6r6-r7 --unit "$n" --expected df06af88 --confirm-sha256 "$S7"
"${relay[@]}" identify --unit "$n" --expected 487973be
```

4件のSHA一致を確認。verifyは既存カタログ用で、新ペアの監査はvia-yaw6r6選択時。アプリのみ更新。駆動読戻しはローダーのFlash CRC32（R7 d7abc5ab、R6 4b89a324）、新boot、IDENTで確認。全BINをホストに吸い出す方式ではない。途中は混在で運転不可。

### 2. 3局照合後に中央を書込み、読戻し

```bash
F=firmware/canonical/flash_central_dfu.sh
B="$ROOT/.local/firmware/deployments"
H7=0869b215d6b63243fead3e0e5684810942a1a428095d3cf0b5447b3e65e06074
H6=257bc58f3371b67dcccdddef0c1c45ff4c94368284183920c4c021162f7e979e
DSD_EXPECT_SHA256="$H7" bash "$F" /dev/dsd-central "firmware/releases/$C7/artifacts/central_v3_g474.bin" "$B/yaw6r7-$(date +%s)" --yes
```

旧Flash退避、512 KiB読戻し一致、起動台帳・校正保持、CDC復帰、新boot、中央9af64f34、駆動487973be×3、測位e081dc9c、mask=15、不一致0、OFFを確認。実機版台帳と個体履歴は確認後に別途記録。以下の --current はその台帳更新後のみ使う。

### 3. 点検・台上

```bash
source /opt/ros/jazzy/setup.bash
source ros2_ws/install/setup.bash
export PYTHONPATH="$PWD:$PWD/ros2_ws/src/dsd_ros2:$PYTHONPATH"
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export ROS_DOMAIN_ID="${DSD_OB_DOMAIN:-94}"
ROOT=$PWD
LOGS="$ROOT/.local/logs"
ros2 launch dsd_ros2 robot.launch.py sim:=false mode:=inspect use_monitor_api:=true
# 別端末、同じ環境。点検後はinspectを終了しポートを解放
python3 -m tools.dsd preflight --stage unpowered --no-upper --expected-build 0x9af64f34  # Aは0x6c341bc2
python3 tools/linux/v3_preflight.py --mode bench
bash tools/linux/ob_demo.sh check --current --stage bench --no-upper
```

診断鮮度、累計の開始・終了値、boot、電流出力なしを照合。履歴と新規異常を分け、FAILは解消まで運転保留、SKIPは未確認。全輪浮上、機体固定、上半身の動力隔離と支持、可動域・非常停止を確認。各試験の承認後に駆動給電し、給電確認→正方向の台上試験。各回の現地操作は[旋回手順](../../../docs/testing/V3_ROTATION_TRIAL.md)に従う。

```bash
bash tools/linux/ob_demo.sh turn-power --current --stage bench --no-upper --rotation-authorized
bash tools/linux/ob_demo.sh turn-lift --current --stage bench --no-upper --rotation-authorized
```

**再起動後の極性に注意。** turn-liftは片方向だけ。前回は補正未適用で局2が逆回転した。現行の台上手動は同一ホスト・中央bootの検証済み極性が必須。再書込み後は旧キャッシュ失効。無効化・手編集・旧mask流用はしない。新しい有効な記録がなければ手動反転と青走行を保留する。[既存の極性プローブ](../../../ros2_ws/README.md#v3-wheel-polarity)は浮上では成立しない。別途接地での旋回を承認し、台上正方向確認・接地範囲・停止手段・測位の確認後に限り次を使える。接地を許可しない場合はこの段階で止める。

```bash
ros2 launch dsd_ros2 robot.launch.py sim:=false mode:=probe use_monitor_api:=true bag_profile:=control
```

現地中立Options、Ready後R1保持。DONE・検証済み保存とOFFを確認し終了。再び動力を隔離して全輪を浮かせ固定し、同じbootで再点検。起動が変わればキャッシュは失効する。

```bash
ros2 launch dsd_ros2 robot.launch.py sim:=false mode:=teleop use_polarity_cache:=true use_monitor_api:=true bag_profile:=control fullrate_dir:="$LOGS/ff4-bench-$(date +%s)/fullrate"
```

中立Options、極性ACK確認後R1保持で低速加速→減速→中立ゼロ保持→低速逆方向→中立→R1解放・停止。実方向、両軸rpm・角差分、指令と実電流、飽和、停止後再回転、振動を確認。FF失効はログ上の該当窓で照合し、実機通信を意図的に切らない。未観測は未確認。終了後OFFと全局無出力を確認。

### 4. 床上青1.0と判定

Aは現行yaw6r6の再走行、Bは上記試験を経たyaw6r7。両方とも同期済みJazzy環境、同一専用ROSドメイン、LiDARをlidar_linkで別途継続、LOGSはGit外。上半身の姿勢・荷物、床、初期舵、充電、出発姿勢を揃えて記録。232836は上半身姿勢未記録。全経路・旋回域・周囲・停止手段、測位、点検と記録を確認。

```bash
profile=yaw6r6  # Bのときだけ yaw6r7
python3 -m tools.linux.trench_field --profile "$profile" --speed 1.0 --logs "$LOGS" --check-only
python3 -m tools.linux.trench_field --profile "$profile" --speed 1.0 --logs "$LOGS"
uv run tools/review_log.py "$A" --baseline 232836
uv run tools/review_log.py "$B_RUN" --baseline "$A"
uv run tools/review_log.py "$B_RUN" --baseline 232836
```

現地中立Options 1回で始点から帰着まで同一ID。A、B_RUNは取得した各試験ID。**60 mm・5°は維持**。意図しない動作、持続振動、危険な滑り、制御通信途絶、非常停止・保護作動で即中止。再接続で再始動しない。帰還専用は別途経路確認と新規操作が必要。

[232836実測](../upper-load-20261223/validation.csv)は局1/2/3の1 kHz輪速遅れ125/117/127 ms、中央値125 ms、舵差p95 2.077/2.189/2.071°、診断時の合成飽和1.475/0.985/0.926%、停止後再回転0/4・2/4・2/4、[位置・方位差](../upper-load-20261223/closed_check.csv)33.91 mm・2.583°。両Aに対して同一定義で局別・中央値を比較し、舵の行き過ぎp95も同じ折返し窓で集計。局2の逆転、帰着時の局3、停止窓の分母と実回転を個別照合。遅れ短縮がA間の変動に埋もれる、舵差・行き過ぎ・飽和・再回転・位置方位差が悪化、診断不足なら追加Bを保留。単走で採用・高速化を決めない。

### 中断・R6復旧

中央を先にyaw6r6へ戻す。既に同版なら省略。CDC正常なら下記1行目、ROM DFU待機を確認した場合のみ同じ物理USB経路をUSB_PATHに指定して2行目を選ぶ。各回24 V遮断を現地再確認。新しい退避先を使い、最初の正常時バックアップを保持。

```bash
DSD_EXPECT_SHA256="$H6" bash "$F" /dev/dsd-central "firmware/releases/$C6/artifacts/central_v3_g474.bin" "$B/yaw6r6-$(date +%s)" --yes
DSD_EXPECT_SHA256="$H6" bash "$F" --recover "$USB_PATH" "firmware/releases/$C6/artifacts/central_v3_g474.bin" "$B/recover-$(date +%s)" --yes
```

中央の読戻し・6c341bc2・epoch 0・OFF確認後、各局の状態を再確認。R6済みは省略。正常R7局はrestoreのみ。更新・戻しのどちらで中断しても、ローダー待機確認済みの局だけrecoverでR7を一度確定する。応答不明から待機を推定しない。各行を必要時のみ実行。

```bash
"${relay[@]}" recover-yaw6r6-r7 --unit "$n" --confirm-sha256 "$S7"
"${relay[@]}" identify --unit "$n" --expected 487973be
"${relay[@]}" restore-yaw6r6-r6 --unit "$n" --expected 487973be --confirm-sha256 "$S6"
"${relay[@]}" identify --unit "$n" --expected df06af88
```

全局の新boot・CRC・版・mask=15・OFFを再照合し履歴を記録。復旧後も改めて点検し、明示操作まで再始動しない。

## オフライン検証と再現

Arm GCC 13.2.1。変更前に両保存BINとcmp一致、変更後は新規出力先から2回ビルドし駆動・中央・測位をバイト照合。ビルド中の正本置換なし。PowerShell build.ps1 Debugも成功。CTest 30/30、pytest（tools/firmware_v3、tools/fullrate、tools/linux、tools/dsd/test_readiness.py）153合格・6 skip。旧固定ツリー前提3、現行の短経路制限2、ROSなし1。後者はJazzyで別実行し合格。旧Linux補助は3b3f870d、RC bridgeはad76bab7から隔離ビルド。Jazzyのtest_ground_trial.py 281合格、監視1合格。非推奨警告2種。

Unicornは実BINを使用。ID1〜3のR6→R7→R6、CRC・中断、中央boot 129/130/257、旋回、仲裁・SPI・非常停止・入力喪失後のOFFを確認。yaw6r6経由のID1で仮想USBからの往復、DATA応答欠落と再送、往路・復路それぞれ32 B後に中断、ローダーからR7確定→R6復旧、コイルOFFと予約領域保持を確認。yaw6r6＋局1だけR7、yaw6r7＋局1だけR6の双方でmismatch=4、peer_mask=14、ARM前拒否、許可・指令・コイル出力なし。実時間、実CAN、物理電断、中央DFU実機復旧、接地・実負荷は未検証。

各版のルートで次を実施。DEPSは[固定依存](../../../firmware/canonical/build_central_usb.sh)の親。438ac717でv=r6、候補でv=r7。初回のcanonical-relayとr6ビルドを候補側のfirmware/build/base/canonical-relay、firmware/build/r6に保存。再ビルド時は既存のcanonical-canとcanonical-relayを別名で退避する。

```bash
python3 tools/constants/gen_robot_constants.py --check
bash firmware/canonical/build_all_arm.sh --can-apps
DSD_YAW6=1 DSD_TRAJECTORY_LEAD_MS=40 DSD_TRAJECTORY_PREVIEW_MS=40 bash firmware/canonical/build_central_usb.sh "$DEPS" --can-relay
cmake -S central_firmware -B "firmware/build/$v" -DCMAKE_C_FLAGS=-O2 -DCMAKE_CXX_FLAGS=-O2
cmake --build "firmware/build/$v" -j8
```

候補側で[比較スクリプト](../../../simulation/isaac_sim/ff4_compare.py)を実行。基準側には同じ試験オブジェクトをリンクし、drive_initは基準側アーカイブから呼び出す。

```bash
d=firmware/build
ctest --test-dir "$d/r7" --output-on-failure
c++ "$(find "$d/r7/CMakeFiles/drive_v3_app_test.dir" -name drive_v3_app_test.c.o)" "$d/r6/libcanonical_drive.a" -o "$d/r6/probe"
export PYTHONPATH=.:ros2_ws/src/dsd_ros2:simulation/isaac_sim OPENBLAS_NUM_THREADS=1
runner=(uv run --with numpy --with scipy --with mcap --with pyyaml --with unicorn --with pyelftools --with pyserial python)
"${runner[@]}" simulation/isaac_sim/ff4_compare.py
"${runner[@]}" firmware/scripts/test_v3_can_arm.py
"${runner[@]}" firmware/scripts/test_central_boot_arm.py --candidate
"${runner[@]}" firmware/scripts/test_rotation_arm.py --candidate
"${runner[@]}" firmware/scripts/test_yaw6_drive_arm.py "$d/base/canonical-relay"
```
