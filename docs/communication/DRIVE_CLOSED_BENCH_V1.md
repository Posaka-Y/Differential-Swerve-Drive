# 前回の空走制御を自作基板で再開する試験

## 0.2.0-dev.2 機構修理後の再開

ユーザーが周期的な引っかかりを修正したと申告し、再開を指示。
その機構不良向けの角度80〜235degの局所摩擦上乗せを、現在の駆動benchでは無効化する。
共通configにsteer_position_friction_gainを追加し、旧Flash既定は1で維持、修理後benchは0。
通常のfriction FF200・observer/車輪速度によるtaperは維持する。
自己testはlegacy gain1で角度一周の同値性を検査し、修理後benchのgain0も確認。
再開後のログは修理後として分離し、修理前との変化をソフト変更だけの効果とは扱わない。

## 0.2.0-dev.1 実用速度の連続運転

ユーザーの連続運転指定により、1起動1運転を維持したまま最大90秒までの有限runを追加。
wheel上限±600rpm、rotor guard±6000rpm、電流上限4000raw、steer速度60rpmは維持。
通常の入力期限150ms・IWDG・STOP・異常停止は従来どおり。STARTのduration上限90000ms。

新しいUPDATEは駆動バス0x620+id・FD/BRS32byte、LE:
boot u64、run_sequence u32（START時のsequence）、request_sequence u32（直近JG1）、
wheel_rpm×1000 i32、run開始実測角からのsteer_offset_mdeg i32、reserved u64=0。
応答0x630+id・FD20byte: boot u64、run_sequence u32、request_sequence u32、accepted u8、reserved3byte=0。

受理は同一boot/run・fresh lease/センサー・activeに限定。前区間の参照速度/加速度が0に戻り、
新軌道と最終減速を元のrun期限までに完結できる場合だけ次区間を作る。
wheel/steer参照は前区間の終点から五次軌道で連続につなぎ、制御器/I状態をリセットしない。
steer offsetはrun原点から±90deg以内で、更新を重ねて角度範囲を拡大しない。
同一sequence/同一payloadの再送は応答だけで区間時刻を更新しない。
異なるpayloadの同一sequence、逆行、途中区間、STOPPING/期限不足、停止済みでは拒否。
UPDATEでrun開始時刻・終了期限・停止ラッチを更新/解除しない。

実機program例は90秒で60→150→265→500→265→0→−150→−265→−500→−150→0rpm、
操舵はrun原点から0/±45/±90deg。途中のMCUリセット/再ARMなし。
このbench用runは本番の中央epoch/3輪同時COMMITとは別。先の版の記述と範囲は以下に保存。

## 0.1.0-dev.5 目標速度による連続gain schedule

候補11を追加・暫定既定とする。五次軌道と減速FF1.0、drive積分floor0を使用し、
blend=min(abs(profiled wheel reference)/30rpm,1)でdrive P=90−30blend、Ki=100−50blend。
停止/操舵時は90/100、30rpm以上の走行中は60/50となり、途中は線形に変える。
格納済み積分値をリセット/拡大せず、次tickからの係数だけを変える。
参照速度自体が五次軌道で連続なので、ゲイン切替に段差を作らない。
MCU自己testで両端のgainと切替時の積分値維持も確認する。

## 0.1.0-dev.4 低速PIの追加比較

比較候補8=五次軌道/減速FF1.0/drive P60・Ki50・積分floor0、
9=候補8のKi100、10=候補9のP90。暫定既定8。
ステアPIと電流上限4000は維持。0〜7の候補は不変。
低速平均偏差・RMS・立上がり・角度保持を同じ±30rpm/6秒で測定し、
積分強化による立上がり改善と変動増加を分けて判断する。

## 0.1.0-dev.3 比較追加と減速区間の完結

独立レビューの指摘を反映し、減速窓は最低1000msとしつつwheelの五次軌道所要時間が
長い場合はその時間まで広げる。開始前にsteer軌道とwheel加速が減速開始までに完了する
要求だけを受理。300rpmでは減速窓1875msを確保する。上限速度で末尾を切る回帰testをMCU自己testへ追加。
比較候補5=profile1＋driveKi100、6=profile5＋減速FF1.0、7=profile6＋制動Kp1.5を追加。
暫定起動既定5。既存0〜4の意味は不変。CFGはprofile0〜7まで受理し、動作中の変更は引続き拒否。
hostはheartbeat送信直後を避けてCFG/STARTを送る。CAN優先順位でCFGがheartbeatを追い越した場合の
拒否は、未開始の範囲で次のfresh heartbeatを参照して再試行する。拒否そのものでは始動しない。
分析はノード時計を使い、初回帯内100msと最終的に帯内を維持する整定時間を区別する。

## 0.1.0-dev.2 制御の比較・改善

ユーザーより前回実装の踏襲に拘らず自律的に改善する指定。
共通coreの角度依存摩擦補償を0〜360degへ正規化し、連続角でも一周ごとに同じ補償とする。
新しい共通motion_profileはrest-to-rest五次式10u³−15u⁴＋6u⁵を使い、位置・速度・加速度を解析式で生成。
時間Tは1.875×距離/速度上限とsqrt(5.773503×距離/加速度上限)の大きい方（最低0.2秒）。
steerは360deg/s・2250deg/s²、wheelは300rpm/s・1500rpm/s²。
steer速度/加速度は/6で既存coreのrpm/rpm/s FFへ渡す。wheelは同じ形で始動/最終1秒内の減速。
durationがwheel加速時間＋最終1秒に足りない要求は拒否し、途中目標の不連続を作らない。

pre-start限定の設定RPCを追加。駆動バス0x650+id（FD/BRS16byte）:
boot u64、直近JG1 host_sequence u32、profile u8、reserved3byte=0。
0x640+id（FD16byte）の応答はboot u64、profile u8、accepted u8、reserved6byte=0。
同一boot/最新heartbeat/有効lease/未使用/未activeでのみ設定でき、動作中や停止ラッチの解除には使えない。
設定はRAM限定・開始前だけ。既存START32byte/予約領域の意味は変更しない。

| profile | 試験候補 |
|---|---|
| 0 | 旧step・共有Flash既定（比較基準） |
| 1 | 五次軌道＋速度/加速度FF・共有既定 |
| 2 | profile1＋制動Kp倍率2、減速FF2.5 |
| 3 | profile2＋drive Ki100（起動既定・比較中） |
| 4 | profile2＋drive Ki50、drive積分floor0 |

DIAGのI項validityと実制御周期validityも明示。停止中の周期はinvalid。
採用判断は角度overshoot/整定/最終偏差、低速wheelの追従RMS/静止割合/立上がりと角度保持で行う。
空走で改善しても接地性能の合格とはしない。以下はdev.1の導入時記録。

2026-11-04 / drive-closed/1 / FW0.1.0-dev.1 / purpose=bench。
7月31日の `unit_controller.c` をそのまま使用し、main.cの既定設定を
`config/unit_control_defaults.c`へ式・値・コメントを変えずに移して共用する。
ステア上限60rpm/加速度600rpm/s、電流4000raw、steer PI120/50、drive PI30/20、
I上限1200、速度LPF2ms、observer50ms、friction FF200を引継ぐ。
300rpm/4500rawのGUI/RAM候補ではなく、実績のあるFlash既定を使用。

新しいのはG474自作基板とFD監視/有限試験adapter。原点とbootページは保持。
既存jig/有限raw pulseイメージと成果物は残す。raw pulseは今回以降の試験に使わない。
生電流同値では片方だけ先に動くため、両モーターの速度PIと角度制御で補正する。

- STARTは駆動バス0x660+id、標準FD/BRS32byte、LE。
  offset0 node_boot:u64、8直近JG1 host_sequence:u32、12 wheel_rpm×1000:i32、
  16現在角からのsteer_delta_mdeg:i32、20duration_ms:u32、24reserved:u64=0。
- wheel±300rpm、steer差±90deg、duration1500〜8000ms。目標はfresh実測角から作る。
- 1起動1試験、重複・別boot・古いheartbeat・異常前提では受理しない。
- 最終1000msはwheel目標0へ既存の減速rampで落とし、ステア目標を保持。
  duration終了で出力OFF。明示STOP/通信・センサー異常は即ゼロ指令。
- JG1の150ms監視、BOOT/INFO、STOP0x680+id、結果0x690+id、IWDGは有限pulse版を継承。
  結果modeは3。STATEのboot/epoch0はbenchのまま、本番運転許可ではない。
- rotor RPMは必ず19で割って既存制御へ渡す。STATEはmotorから計算した
  steer速度（sum/2×8/11）・wheel RPM（difference/2×32/11）も有効時だけ配信。
- rotor4000rpm、周期5ms超、角度誤差120deg超、非有限値、freshness/温度/bus異常で停止。
- native host testのWindows制限を回避せず、MCU起動自己testで目標初期化、
  電流制限、期限/時計wrap、再要求・異常復帰拒否を確認する。

原点の再保存、中央/ODOM/LEDへの書込み、接触器操作は行わない。
本番boot/epoch handshakeと中央の3輪同時運転は未統合。
試験結果・到達角・速度・停止後状態はfirmware/PROGRESS.mdとrelease validation参照。

## 2026-11-06 接続診断時のRUN表示

現行drive_closed_mainは停止時RUNを1秒周期で100ms点灯し、動作時は連続点灯する。RUNの点滅回数からDIPのIDを判定しない（ID回数表示はunit_status診断版）。IDはINFOのidフィールド/STATE IDまたはSWDのdrive_closed_debug[2]で読戻す。起動時DIPはPC6〜8のON=LOWを反転、1〜3以外はfault停止する。

### 2026-11-07 中央経由ID3固定試験
`central_id3_motion` / `bringup/id3_motion_main.cpp`: CAN3 FD1M/2M BRS、ID3のみ。USB `h` heartbeat、`a`給電許可、`g`固定START（wheel0/現在角+5deg/2000ms）、`s`停止。1起動1給電試行・1START試行、最大給電8秒、heartbeat150ms、ESTOP/電源fault/受信異常で停止。既存駆動電流上限4000rawを維持。自動START/再試行なし、校正保存なし。通常monitorとは別FW。初回実機はESTOP入力未成立で開始前拒否、動作未検証。結果はfirmware/PROGRESS.md。

2026-11-07診断dev.6: USB rは給電中/START前の1回限り、意図したID3再起動の次boot（直前+1）を1000ms待ちする。SWD resetはホスト側で別実行し、待機中STARTは禁止。aによる再アームは解除入力が最終エッジから100ms以上安定しfaultなしの場合だけIRQラッチをクリア。解除だけで給電しない。購読開始23000000。実機a試行はpermit/出力DR1と端子読取り0の不一致で停止、r/gは未送信。GPIO2 mux/方向/DRとgate_active/estop_tripをUSB表示。正常励磁/回転検証済みとはしない。
