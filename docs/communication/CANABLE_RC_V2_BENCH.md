# 中央V2 USBでのRC運転とCANable直結ベンチ

通常のランナーは `tools/linux/drive_rc.py`。mini PCのDualSense入力を共通制御coreで各輪の軌道に変換し、中央V2（STM32G474）のUSB経由でJ301の駆動3基に送る。J401に接続したF405の姿勢も同じUSBから受信する。ランナーは既定で出力禁止監視を行う。

| 運転・試験 | リポジトリルートから使うランチャー |
|---|---|
| [DualSense手動運転](#中央v2のdualsense手動運転) | `tools/linux/manual_rc_session.sh` |
| 浮上・接地の計画試験 | `tools/linux/float_bench_session.sh`（第4引数は `float` または `grounded`） |
| [LiDAR監視付き自動直進](../testing/AUTO_STRAIGHT_LOOP.md) | `tools/linux/auto_loop_session.sh` |

各ランチャーは中央をソフト再起動し、無励磁で接続を確認してから操作者のOptions入力を待つ。3種類とも駆動の期待タグは `73b11c18`。別の駆動版を使うときは、書込み記録と照合した8桁を環境変数 `DRIVE_TAG` に指定する。浮上・接地ランチャーでは第3引数が優先される。無励磁確認と運転で同じタグを照合する。

次節は `tools/linux/canable_rc.py` でCANableを駆動バスに直接接続した場合の仕様と開発履歴。

## CANable直結ベンチの初版（2026-11-07）

2026-11-07 / 状態: dev6ストリーミング方式を実装・ホスト試験済み、実機未書込み。正本は本書と既存v2 schema。

mini PC–CANable–駆動CAN FD 1Mbps/2Mbps BRSで手動操作する暫定bench。
中央Teensyの代わりにmini PCで共通OperationController、3輪IK、操舵軌道を実行。
`drive_rc_g474.elf`は従来の有限drive_closedとは別ターゲット。
原点/bootページ位置を保持し、旧bench START/UPDATE/校正保存から運転を迂回できない。

## 直結ベンチ初版の操作と範囲

DualSense USB/Bluetooth共通。現在のユーザー指定は**右stick上下=車輪速度、左stick左右=3基平行ステア**。
右上=前進、右下=後退。左stick左=+90deg方向、右=-90deg方向、中央=正面0deg。
左stick上下と右stick左右は操作/中立判定へ使わず、速度軸と舵角軸を独立deadbandで処理。
全選択基へ同一の機体舵角・同一の機体wheel目標を送り、動的な180deg反転はしない（各ユニットの前進姿勢は固定）。
**取付幾何（2026-11-07最終訂正、schema3）:** ジグ0では3輪が放射状に120deg間隔、ID3のジグ0が機体正面。
前進平行姿勢はID1時計回り60deg・ID2反時計回り60deg・ID3=0deg、すなわち局所`front=[-60,+60,0]`。
ID1/2は180deg同値の姿勢になるため、wheel符号`[-1,-1,+1]`を固定で掛ける。
機体目標thetaに対して局所目標は`front+theta`（機体/局所とも反時計回りが正）、wire wheel=`sign×機体wheel`、機体feedbackは`local-front`。
hostは「+rpm方向の機体headingが120deg間隔の放射状」でない設定を拒否する。旧schema2（ID2正面）とschema1（個別仮正面）は拒否。
共有例`tools/linux/canable_rc_geometry.example.json`、実設定`.local/firmware/config/canable-rc-alignment.json`。Flashジグ原点は保持。
wheel符号と物理平行は未実測。初回は10%で全輪が同じ向きに進むことを確認する。
**2026-11-16 実測:** 前進指令でID2のみ逆回転（当初ID3と申告、同日ユーザー訂正）（C620 IDはインジケータで正しいとユーザー確認、原因はモーター配置/機構で未切分け）。姿勢チェック（同一モジュール前提）は維持し、個体設定に `drive_polarity`（既定+1、ID2=−1）を追加してwire/feedback両方のwheel符号へ乗算する。
**2026-11-16変更（ステアと移動の同時操作）:** 旧実装は最終目標角（stick）と実角を比べたため、15degを超える操舵入力のたびに全輪が0へ減速していた。現在は**現在の軌道参照角**と実角の差の最大値で全選択基のwheel要求を同一倍率で絞る（5deg以下1.0→30degで0のcos taper、wrap安全）。twist modeはさらに各輪を目標角方向へ射影（cos(目標−参照)）。回帰 `central_firmware/tests/canable_rc_bridge_test.cpp`。平行ステアでは参照角同士のspreadにも同じtaperを掛ける（開始時seed差で非平行のまま走らない）。**最遅輪同期:** wheel要求は指令方向で最も遅い輪の実速度+50rpmを上限とする（減速は制限しない）。

中立でOptions新規押下→準備、R1保持後にstick操作。接続時押しっぱなしでは開始しない。
開始時は実測角を保持し、自動正面合わせを行わない。初回の手動入力後は、R1保持中の左stick中央で正面へ戻す。
これは旧body-twistモードの「中立で最後の舵角保持」からのユーザー指定変更。
R1解放・○停止では最後の操舵参照を固定してwheel減速、R1再保持は中立確認を要求。
○は減速後出力OFF、入力150ms失効・プロセス再接続は停止、復帰のみで開始しない。
PCの開始許可応答待ちは非blockingで、元のstartup2秒期限内だけzero軌道を継続・許可要求を再送。
**通信方式（dev6、ストリーミング）:** PCはリアルタイムでないため、毎周期の応答待ちをしない。
各周期はTRAJECTORY×選択基→COMMITを連続送信するだけ（再送なし）。根拠: USB-SLCAN往復実測 p50 6.0ms/p99 7.4ms/max 15.6ms（all-aligned-dev5-r01）で、10ms周期内の同期往復は成立しない。
基板はTRAJECTORYが欠けた/20ms超古いCOMMITを**無視**し、適用中区間を終端clampで保持する（DATA_MODEL_V2の保持規定）。dev5までの「即停止」を廃止。
基板の停止はCOMMIT 50ms失効・センサー・バス・明示STOPのみ。PCは`STATE.applied_sequence`を窓で監視し、送信後150ms経っても適用されないsequenceがあれば全基STOP。単発欠落は許容。
基板のREADYはPREPARE/許可/停止・許可状態の変化時に即時、それ以外は10Hz。stage/COMMITごとの応答は廃止（バス/USB負荷削減）。

指令COMMIT50ms失効、センサー異常、CAN異常、ノード再起動で出力OFF。

本番の中央電源制御/非常停止入力/ODOM監視はこの直結経路に存在しない。
`--run --external-power-bench`で明示する暫定構成であり、ソフトが物理電源を遮断したと表示しない。
ODOM監視必須の本番運転とは区別。電力供給/遮断は外部操作。
選択unitだけを操作できる。全3基未更新で3輪運転可能とはしない。
PC指令100Hz/STATE50Hz（本番設計200Hzとは別）、DIAG10Hz、入力poll約25ms以内。
Bluetooth電波断からevdev切断検出までのOS遅延は未測定。入力pollの健全性と無線packetの鮮度は同義ではない。

速度リミッター（指令上限）は方向キー→で+10・←で−10ポイント（2026-11-16ユーザー指定で↑/↓から変更）、新規押下ごと、10〜100％、起動時20％。押しっぱなし自動連打なし、R2倍率はRCでは使用しない。
100％はモーター減速後469rpmからwheel約1364rpm（公称半径で約4.64m/s、純旋回約18.57rad/s）。
wire受理上限±1400rpm、共有coreのモーター469rpm配分制限を維持。rotor異常停止は±10000rpm（定格8911/無負荷約9158rpmに対するguard）。操舵90deg/s・360deg/s²、電流4000rawは維持。
100％の実回転数到達/速度精度は指令範囲とは別で、未測定。
PC/coreの輪半径32.5mm・取付半径250mm/位相150degは設計公称値。実効半径/取付符号は走行未検証。
駆動coreは既存unit_controller/profile11を共用、wheel加速300rpm/s。**2026-11-16変更:** 操舵追従誤差15deg超でwheel要求0とする硬い切替を廃止し、自基のwheel要求へcos(参照−実角)を掛ける（90deg以上0）。RC版の操舵hard guardはhost profile（90deg/s・360deg/s²）の2倍の30rpm・120rpm/sへ（ADR「ユニット内ステアrate rampの責務」）。回帰 `firmware/tests/drive_rc_test.c`。実機未検証・未書込み。

## CAN wire

2026-11-15: hostのJSONLに選択unitのDIAG (`0x2D0+id`, 64byte) 生payloadも保存する。
mode電流指令・motor電流feedback・validityをSTATE/送信軌道の時刻と合わせて負荷解析する。
DIAG受信は運転許可・通信健全性・軌道適用の判定には使用しない。

2026-11-16 dev9: RC版のみ、中央向け3段TX FIFO満杯をCAN物理故障と区別する。
DIAGは満杯なら当該サンプルを破棄して次の10Hzサンプルへ進む（debug[32]で計数）。
STATEは最新値を非blocking再送し、受付成功時だけ20ms周期の起点を進める。
連続20ms受付不能ならBUS停止（debug[31]は満杯試行回数、debug[33]は期限停止回数）。
再試行で期限を延長せず、成功で窓を解除する。STATE/DIAG sequenceの欠番は破棄/再生成を含む。
READY/HELLOは従来の受付待ち再送。TEC増加、bus-off、C620送信失敗、COMMIT50ms、
host STATE freshness100ms/適用監視150ms、センサー・明示STOPは維持。非RC版には適用しない。
実機の捕捉はID3のDIAG送信失敗分岐（dev8 PC=0x08000c38）、捕捉時両CAN ECR0/RF0L0。
TX FIFOはCPU停止中にも排出されるため、後刻レジスタの空きは失敗時の満杯を否定しない。

全て標準ID・FD/BRS・little-endian。既存[DATA_MODEL_V2.md](DATA_MODEL_V2.md)とschemaの
TRAJECTORY(0x230+id/48byte)、COMMIT(0x021/24byte)、STATE(0x2B0+id/64byte)をそのまま使用。
TRAJECTORY有効区間5〜20ms（PCは20ms）、区間終端保持・外挿なし。pending受理から20ms以上のCOMMITは無視（dev5までは停止）。
dev6ではstage応答を待たずにCOMMITする。1周期だけ一部unitが旧区間を保持する部分適用は許容し（手動RCでは10ms分の参照差）、
窓監視150ms/基板COMMIT50ms失効で持続的な欠落だけを停止にする。本番Teensyの200Hz全基同期commitの要件は変更しない。

| ID | bytes | 内容 |
|---|---:|---|
| 0x400+id HELLO | 32 | node_boot u64、build_tag u32、protocol_major u32=2、capability u32=1、unit_id u8、reserved3=0、selftest u32=0、reserved4=0 |
| 0x410+id PREPARE | 32 | central_boot u64、epoch u64、対象node_boot u64、request_sequence u32、flags u32=0 |
| 0x420+id READY | 48 | PREPARE同順の3個u64・request u32、flags u32(bit0 prepared/bit1 permitted/reason bits8..15)、staged_sequence u32、applied_sequence u32、reserved8=0 |
| 0x430+id OUTPUT_PERMISSION | 32 | PREPAREと同順、flags=1で許可要求 |
| 0x680+id / 0x010 STOP | 任意 | 出力OFF、session破棄。旧STOP/ESTOPを維持 |

JG1(0x6A0+id)は診断購読のみで運転許可/COMMIT期限を延長しない。dev5で旧bench由来の購読失効時運転停止を除去。RC session中はJG1失効後もSTATE/READYを配信し、運転はCOMMIT50ms・センサー/バス/明示STOPで監視する。
RCではHELLOがbuild/boot識別を兼ね、旧INFO/BOOTとの同時配信はしない。RCでのSTATEはcentral_boot/epoch/applied_sequenceを実際の値で送る。
PREPAREは出力OFFで新しいcentral_boot/epochだけ受理。同一request再送は期限を延長しない。
central_bootは.localの排他・fsync付き永続単調カウンター（暦時計後退でも再利用なし）。
node_bootは既存Flash journal。STOP/失効後は同epochのPREPARE/permission/trajectoryで復帰しない。
初期許可はfresh校正/両motor静止/ゼロwheel/実角から0.5deg以内の初期軌道COMMIT後のみ。
本書のHELLOはrole=drive/board=G474自作基板固定のbench capabilityであり、汎用本番HELLO完成とはしない。

## CANable直結ベンチのビルド・実行（dev.6の例）

```sh
cmake --preset debug -S firmware
cmake --build firmware/build/debug --target drive_rc_g474.elf
cmake -S central_firmware -B central_firmware/build/canable-rc -G Ninja
cmake --build central_firmware/build/canable-rc --target canable_rc_bridge
# 書込み（1基ずつST-Link差替え）。DIP/MCU照合→全Flash退避→書込み→全読戻し比較→記録まで1コマンド。
# DIP不一致・SHA不一致・読戻し不一致では書かない/停止。--dry-runは照合と退避のみ。
.venv/bin/python firmware/scripts/flash-drive-unit.py --unit 1 --release output/firmware/releases/drive-rc-0.1.0-dev.6 --motor-power-off
# tagはRC build_id先頭8桁。monitorはSTART/許可を送らない
.venv/bin/python tools/linux/canable_rc.py --tag <tag> --units 3 --seconds 5 --output .local/firmware/tests/<run>/monitor.jsonl
# 取付幾何設定。実設定がなければ共有例から作る（基板原点の再保存は不要）
cp tools/linux/canable_rc_geometry.example.json .local/firmware/config/canable-rc-alignment.json
# 起動だけでは動かず、DualSenseの新規Options押下が必要
.venv/bin/python tools/linux/canable_rc.py --tag <tag> --units 3 --run --external-power-bench --output .local/firmware/tests/<run>/rc.jsonl
```

2026-11-16: PC処理の遅れを捕捉する場合は `--timing-output .local/firmware/tests/<run>/timing.json` を追加する。
CAN送受信、USB read/write/flush、入力snapshot、軌道計算、状態機械、JSONL保存、表示、loop sleepの
回数/最大時間と、5ms以上の区間のhost monotonic時刻・wall/当該thread CPU時間を記録する。
遅い区間は最大2048件（古い順に上書き、dropped_eventsを明記）、動作中はメモリーだけに保持し、
CAN終了後に別JSONへ保存する。既存ファイルは上書きしない。タイミング計測自体のオーバーヘッドがあり、
wallとCPUの差だけでUSB/OS待ち等の根本原因を断定しない。JSONL/consoleは今回同期のままで、
これらの遅延を除去した実装やreal-time保証ではない。運転許可・期限・再接続条件は変更しない。

実装・build・Flash verify・出力OFF通信・実動作の結果はfirmware/PROGRESS.mdを参照。

## 2026-11-16 高応答化・その場旋回（ユーザー指定）
- **応答（3〜4倍）:** host操舵profile 270deg/s・1440deg/s²・jerk20000、wheel加速1000rpm/s。RC FW（dev12〜）のunit guardは2倍（操舵90rpm・480rpm/s、wheel 2000rpm/s）、TRAJECTORY wire範囲も rate±540000mdeg/s・accel±2880000mdeg/s²・wheel accel±2000000へ拡大（dev11以前はこのprofileを拒否するため組合せ不可）。最遅輪同期の先行量80rpm。
- **その場旋回:** 右スティック横で常に旋回（右→時計回り、左→反時計回り）。モード判定は主軸＋ヒステリシス: 平行→旋回は|X|≥0.3かつ|X|≥|Y|（水平±45deg、右親指で左へ倒すと左上へ弧を描くため）、旋回→平行は|Y|≥0.3かつ|Y|≥2|X|、左スティック横は平行。要求が150ms継続し全wheel 15rpm未満で姿勢切替。旋回要求の保留中は平行モードでも走行しない。runnerは毎周期のstick値・mode・保留をJSONLへ記録。旋回姿勢は各ユニット位置（schema3放射モデル: ID1 240/ID2 120/ID3 0deg）+90degの接線、各ユニットは±180同値のうち現参照に近い方を選びwheel符号を反転。全ユニットの**実角**が各目的角へ到達するまでwheelを保持し、最遅輪同期する。放射モデルの内外が逆なら回転方向が逆になるだけで輪同士は対立しない。回転方向は低速で実機確認が必要。

## 2026-11-16 CAN健全性とバスオフ復帰（dev13〜）
- 発端: dev12接地r03で、高速走行・大舵角中にID3の中央FDCAN1がバスオフ（TEC248、PSR BO=1、CCCR INIT=1、CPUは正常）。FWにバスオフ復帰がなく、リセットまでSTATE/HELLOとも沈黙した。ID3は過去のJOG_BUS停止も多く、物理層（配線/コネクタ/終端/大電流時ノイズ@2Mbps）を疑う。
- 方針: どちらのFDCANでもバスオフ時は運転停止をラッチ（JOG_BUS、再開は明示PREPARE/許可）し、100ms後にコントローラだけをバスへ復帰させて報告を継続。復帰で運転は再開しない。
- 新フレーム 0x2E0+id（8byte、DIAGと同時10Hz、streaming中のみ）: [0]中央TEC [1]中央REC [2]C620 TEC [3]C620 REC [4]中央バスオフ回数 [5]C620バスオフ回数 [6]中央TEC最大 [7]flags(b0-2中央BO/EP/EW、b3-5 C620 BO/EP/EW、b6 C620 TEC最大≥128)。hostは記録のみで健全性判定には使わない。


## 2026-11-20 ODOMフィードバック（ヘディング保持・旋回角速度、PC側のみ・任意）
- 入力: F405 ODOM_STATE 0x304（sensor-v2、config≥3のgyro融合yaw。実機はconfig5/dev.8 build 4d284207）を中央V2 USBモニターの `odom-bin` 経由で受信（`tools/linux/odom_feedback.py`、復号は `tools/odom/sensor_v2.py`＝origin/mainと同一）。yaw/yaw_rate validity（bit2/bit5）とGYRO_USEDが揃い、受信後60ms以内のサンプルだけを使用。boot/epoch/config変化で保持yawを取り直す。
- 有効化は `--odom-feedback`（既定OFF＝従来と同一動作）。ODOMの途絶/無効時は補正0の開ループへ戻るだけで、運転許可・停止条件には影響しない。
- **ヘディング保持:** 平行モードで走行指令|wheel|≥40rpmの間、走行開始時のyawをPI（Kp3/s、Ki1/s²、最大0.8rad/s）で保持。出力は接線yaw rpmとして新ブリッジ `rc_parallel_yaw_targets` に渡し、各ユニットを wheel·u(angle)+yaw·u(接線) へ向ける（補正は|wheel|の20%以内＝各輪約11deg以内、走行なしでは無視、yaw=0は `rc_parallel_targets` とbit一致）。平行性チェックと最遅輪同期は補正分を差し引いて判定。停止0.5s以上で目標解放、旋回後は取り直し。誤差25deg到達でセッション中は無効化。
- **旋回角速度:** 旋回モードで、スティック要求の接線rpmに対しgyro実測角速度でPI補正（Kp0.6、Ki3/s、補正は要求の±30%以内）。全輪が要求の50%以上で回り始めるまで積分しない。
- **符号の安全確認:** 旋回モデルの内外が逆なら回転方向が逆＝両ループが正帰還になるため、最初の旋回（≥60rpm、実回転≥15deg/s、0.3s）で符号を確認するまで両ループOFF。確認済みの符号は `--odom-yaw-sign ±1` で渡せ、その場合も逆向きを0.3s観測したらセッション中OFF。イベントはconsole/JSONLへ出力、毎周期のodom値・age・ループ状態もJSONLに記録。
- 検証範囲: C++/Pythonのhost試験とyaw模擬プラント（4deg/sドリフト除去、逆符号で25deg以内に停止、遅延150msでも行き過ぎ<1deg）。実機走行は未実施。駆動CAN（CANable）と中央V2 USBを同時に使う構成が前提。
- 2026-11-20追記（共通core化）: 上記の制御則はPython実装から共通C++ core `central_firmware/src/control/yaw_feedback.{h,cpp}` へ移し、`odom_feedback.YawFeedback` はbridge（`rc_yaw_*` C ABI）のctypes wrapperのみ。ゲイン・閾値はcoreの `default_yaw_feedback_config()` が正本。中央V2（G474）ファームから同じcoreを呼ぶ前提で、Cortex-M4F（-Os、no exceptions/RTTI、-Wdouble-promotion）で警告なし約1.2KB。駆動が中央V2経由へ移行したらrunnerの `Link`/`OdomFeed` の2本立ては1本へ統合する。

### 中央V2 USBでの3輪浮上試験

中央V2の `CENTRAL_V2_RC_BENCH` で初期の20 rpm浮上試験を再現する場合の例。`DRIVE_TAG` には参加する全駆動基板のHELLOと一致するタグを指定する。

```sh
.venv/bin/python tools/linux/drive_rc.py --run --units 1 2 3 \
  --tag "$DRIVE_TAG" --seconds 19 --output .local/firmware/float-rc.jsonl
```

J301の駆動指令とJ401のODOM pose監視を同じUSBで扱います。3輪分の軌道とCOMMITを一括転送し、既存のDualSense中立・Options・R1・CAN期限判定を使用します。車輪指令は20 rpm上限、1回最大20秒です。yaw補正はログに出力されます。浮上時は車体yawの符号確認と、補正を適用する試験を行いません。

中央V2の接地低速旋回では、現個体で観測したモデル→IMU符号−1を使い、`--central-v2-spin-feedback --odom-yaw-sign -1` で旋回角速度補正を試験できます。通常のシャドー動作から明示的に切り替えるオプションです。低速試験プロファイルは8 rpm以上でP補正、補正量は基準の15%以内、適用速度は指定した車輪指令上限以内です。ODOM失効・姿勢未到達では補正なし。逆符号が続けば試験中の補正を無効化します。直進のヘディング補正は適用しません。

### 中央V2のDualSense手動運転

リポジトリ直下から `tools/linux/manual_rc_session.sh` を実行する。中央V2をソフト再起動し、駆動3台とODOMを無励磁で確認してから `manual_waiting_for_options` を表示する。ログは `.local/manual-rc/`。

- スティック中立・R1を離した状態でOptionsを一度押して離す。`manual_armed` の表示後、スティック中立でR1を押す。車輪駆動をゼロに保ち、各輪の実舵角が前進姿勢の±5°以内で150 ms安定したら `manual_steering_ready` が表示され、走行できる。
- R1を押しながら、右スティック上下で前後、左スティック左右で車輪の向き、右スティック左右でその場旋回。左スティック中立での前後移動に現行の方位保持PI（Kp 1.0、Ki 0.5）を使う。十字キー右／左で走行と旋回の上限を3 rpmずつ上げ下げする（起動時15 rpm、範囲3〜30 rpm）。
- R1を離すと動作を止める。○で励磁OFF・セッション終了。非常停止、通信断、ODOM失効でも終了する。再開時は起動し直し、Options操作を行う。

F405から中央V2経由で受ける融合ヨー角を前後の方位保持に使い、ヨー角速度を旋回の速度補正と `rate-ff` の直進補正に使う。手動の位置・横ずれはスティックで調整する。直進の方位偏差が10°に達するとセッションを終了する。

Claudeの角速度ループと学習フィードフォワードで試す場合は、`tools/linux/manual_rc_session.sh rate-ff` を使う。角速度ゲインは1.5、学習率は0.5/s。学習値はセッション開始時に0で、停止を挟んだ前後移動へ引き継ぐ。前後直進への適用条件と既存の方位PI、補正上限、旋回・停止操作は共通。引数なしは従来PIの比較用。

#### 並進と旋回を合成する手動RC候補（2026-12-05）

`tools/linux/manual_rc_session.sh pi 600 blended` で起動する。右スティック上下は並進速度、左右は機首の旋回速度。斜め入力では両方を合成してカーブする。左スティック左右で並進方向を調整する。起動時の速度段は15 rpmで、十字キーで並進・その場旋回とも600 rpmまで選べる。合成時は3輪を同じ比率で縮め、どの輪も選択中の上限を超えない。スティック中立、R1解放、○、非常停止、通信・ODOM失効には既存の停止契約を適用する。

ランチャーはmini PCの制御ライブラリをビルドし、現行の中央V2 USB中継を使う。基板への書込みは不要。従来の操作で比較する場合は、第3引数を `manual` にする。ホストで切替・混合時の上限・停止を確認済み。実車での切替の滑らかさと600 rpm旋回は未評価。

#### 600 rpm中継版での手動試験

2026-11-25の手動試験は車輪指令上限600 rpm、当時の駆動3基はdev.14タグ `dffe3202`。中央V2に600 rpm中継版を適用してから `tools/linux/manual_rc_session.sh pi 600` で手動試験できる。PCはOptions待ちに入る前に中央の `rc_wheel_limit_rpm` を確認する。上限引数を省略した場合は30 rpm。

600 rpmを選んでも起動は15 rpm。十字キーで 15 → 30 → 40 → 60 → 90 → 120 → 180 → 300 → 450 → 600 rpm の上限を選ぶ。各段で加速とR1解放時の停止を確かめてから上げる。その場旋回は選択中の速度段と90 rpmの小さいほうが上限。90 rpmでの公称角速度は約70°/s。旋回への切替では全輪が15 rpm未満になるまで待つ。

600 rpm設定の前後直進では、旋回・斜め移動・停止からの発進と前後切替で、3輪の実舵角が前進姿勢の±5°以内に150 ms揃ってから駆動を開始する。車輪速度要求の立ち上がりは400 rpm/s。低速で舵の収束、F405方位偏差、各輪速度差を確認してから速度段を上げる。

最高速の測定は `tools/linux/manual_rc_session.sh rate-ff 600 top-speed`。十字キーで上限を選び、R1と右スティック上で前進する。R1を離すとその走行の減速を記録し、静止確認後に励磁OFFで終了する。○と非常停止は途中でも有効。走行ログは `top_speed_complete` にODOMのピーク、0.5秒持続速度、R1解放時速度、静止までの変位と時間を残す。

2026-11-21の1200 rpm中継版と600 rpm超の手動試験結果は [プロジェクト進捗](../../PROGRESS.md) に記録している。
