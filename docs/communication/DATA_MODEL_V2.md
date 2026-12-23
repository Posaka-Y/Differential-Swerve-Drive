# 制御・センサーデータ仕様 v2

2026-11-04追記: 同定用benchの200Hz単一snapshotは[DRIVE_IDENT_DATASET_V1.md](DRIVE_IDENT_DATASET_V1.md)と台帳`drive_ident_bench`。
本番STATEの再解釈はせず、別ID0x2F0+idで入力/応答/電流/生encoder/ageを保存する。

> **重要ドキュメント・正本仕様（2026-11-03ユーザー指定）**。定義済みの制御量・センサーデータとwire配置について、実装/Sim-to-Real/レビューの基準とする。

更新: 2026-11-03 / 状態: データ設計基準、codec・実機への移行は未実装

[運転仕様](OPERATION_AND_SIM_CONTRACT.md)に従う制御量と観測量を定義します。
従来の[wire v1](COMMUNICATION_NAMING_AND_IDS.md)をそのまま上書きせず、新ID/版で分離します。
型/offset/長さ/IDの機械可読台帳は[protocol-v2.json](schemas/protocol-v2.json)。この文書が意味・単位・検証規則を定め、台帳が配置を定めます。変更時は両方を同時更新します。
以下は周期データとセンサー分割転送の設計です。handshake・設定RPC・UDP/CAN2入力の具体的wireは別途確定するため、これだけで本番の送受信仕様が全て完成したことにはなりません。

## 1. 拡張の原則

1. 操作要求、駆動軌道、実測状態、推定結果を別の型として扱う。
2. 必須の高速データは固定長。診断や将来の観測量は独立したmessage kind/IDで追加する。
3. 既存フィールドの単位・符号・座標系・意味を変更するときは非互換版を上げる。
4. 新しいoptional messageを知らない受信機は無視できる。必須capabilityが不足する組合せでは開始しない。
5. 設定/識別の低頻度RPCは長さ付き項目で拡張可能にするが、周期軌道へ汎用TLV/JSONを持ち込まない。
6. 時刻・連番・起動世代・有効性を測定値とセットにする。受信した数値を無条件に実測値として使わない。

## 2. 単位・座標・有効性

wireはlittle-endian、符号付き整数は2の補数。構造体のメモリコピーではなく明示codecで読み書きします。

| 量 | wire型・単位 | 意味 |
|---|---|---|
| steer角 | int32、mdeg | 校正済み、連続unwrap。±180°で折り返さない |
| steer角速度/角加速度 | int32、mdeg/s、mdeg/s² | 同じsteer軸の微分 |
| wheel速度/加速度 | int32、rpm×1000、rpm/s×1000 | 出力ホイール軸。motor rotor rpmと別 |
| motor速度 | int32、rpm×1000 | C620が返すロータ軸を基準にする |
| odom x/y | int32、0.1mm | odom座標系内の車体原点位置 |
| odom yaw/yaw速度 | int32、mdeg、mdeg/s | yawは連続unwrap、速度は+Z回り |
| body vx/vy | int32、mm/s | 車体系の並進速度 |
| gyro xyz | int32、µrad/s | 指定IMU座標系の校正済み角速度 |
| accel xyz | int32、µm/s² | 指定IMU座標系の比力。重力除去済み加速度と混同しない |

車体系は+X前/+Y左/+Z上、yawは+Z軸回り反時計回り正。IMUの取付変換と車輪符号は機体設定で管理します。
odom原点はリセット可能ですが、world/map座標と同一視しません。

- 計測int32のINT32_MINはinvalid。validity bitも0にする。正常な0と欠測を区別する。
- 指令int32ではINT32_MINを禁止。範囲/機体制約を超える指令は拒否し、黙ってオーバーフロー/切捨てしない。
- 計測範囲を超えた場合はinvalidと飽和/overflow理由を報告。飽和値を正しい実測に見せない。
- int16のinvalidはINT16_MIN、uint16のinvalidは0xffff。その他の特殊値はメッセージ表で定義。
- mdeg/int32は約±214万度、0.1mm/int32は約±214kmの範囲。範囲接近は警告し、リベースはOFFでframe_epoch更新を伴う明示操作とする。
- node capture timeは受信時刻とは別。ノード間の時刻同期なしにtimestamp同士を直接減算しない。
- reservedは送信0。制御要求の未知bit/未知長は拒否。telemetryの未知追加メッセージは無視する。

## 3. 駆動バスCAN3

標準11bit CAN FD、nominal 1Mbps/data 2Mbps、BRS。id=1〜3のみ。
v1との混在を開始時に拒否し、旧SET_ENABLEから出力を許可しません。

| ID | メッセージ | 長さ | 周期 |
|---|---|---:|---|
| 0x010 | ESTOP（既存停止専用の意味を維持） | 既存合法長 | イベント |
| 0x021 | COMMIT_V2 | 24 | 200Hz |
| 0x230+id | TRAJECTORY_V2 | 48 | 200Hz/各輪 |
| 0x2B0+id | DRIVE_STATE_V2 | 64 | 200Hz/各輪 |
| 0x2D0+id | DRIVE_DIAG_V2 | 64 | 初期20Hz/各輪 |

handshake/識別のIDは本表では未割当。CAN ID台帳で衝突検査してから追加します。

### TRAJECTORY_V2（48byte）

| offset | 型 | フィールド |
|---:|---|---|
| 0 | uint64 | central_boot_id |
| 8 | uint64 | control_epoch |
| 16 | uint32 | trajectory_sequence |
| 20 | uint32 | duration_us、初版5000 |
| 24 | int32 | steer_start_mdeg |
| 28 | int32 | steer_start_rate_mdeg_s |
| 32 | int32 | steer_accel_mdeg_s2 |
| 36 | int32 | wheel_start_rpm_milli |
| 40 | int32 | wheel_accel_rpm_milli_s |
| 44 | uint32 | reserved、0必須 |

**値は区間終点ではなく区間開始時の参照値**。COMMIT受信からの経過秒をt、区間長をTとし、0≦t≦Tで

```text
steer_ref(t) = steer_start + steer_start_rate*t + 0.5*steer_accel*t*t
steer_rate_ref(t) = steer_start_rate + steer_accel*t
wheel_ref(t) = wheel_start + wheel_accel*t
```

単位は上表の倍率を復号してから計算します。中央は連続区間の参照値と微分を整合させ、局所制御の速度/電流制約を維持します。
次COMMITが遅れた場合はt=Tでclampし終端位置/ホイール速度を保持します。駆動R5は齢5 msから全FFを0にします。V3駆動R6候補は齢5・6 msに限り終端のsteer rateと両加速度のFFを維持し、齢7 msから0にします。制動中・復帰スルー中は引き続きFFを無効にし、新規COMMITで直ちに置き換えます。
この保持は指令timeoutまでの限定動作で、無期限外挿ではありません。
制御開始時は実測steer角、wheel参照0、全微分0。停止へ切替える場合は合意済みのsteer目標保持を優先し、plannerに残っていた微分を0にします。
将来jerkや区間終端条件を明示する場合は新しいtrajectory kind/capabilityを追加し、reservedを黙って再解釈しません。

### COMMIT_V2（24byte）

offset0 central_boot_id:uint64、8 control_epoch:uint64、16 trajectory_sequence:uint32、20 controller_time_us:uint32。
controller_time_usは診断/相関用。時刻同期なしでノードの適用予定時刻として解釈しません。
同じboot/epoch/sequenceのpendingのみ適用。sequenceはuint32半周比較で重複・逆行・半周差を拒否します。
再接続時は運転仕様のhandshakeを必須とし、sequenceの巻戻りだけで受理状態を初期化しません。

### DRIVE_STATE_V2（64byte）

| offset | 型 | フィールド |
|---:|---|---|
| 0 | uint64 | central_boot_id（未参加0） |
| 8 | uint64 | control_epoch（未参加0） |
| 16 | uint64 | node_boot_id |
| 24 | uint32 | sample_sequence |
| 28 | uint32 | applied_trajectory_sequence |
| 32 | uint32 | snapshot_time_us、ノード局所時刻、wrapあり |
| 36 | int32 | steer_mdeg |
| 40 | int32 | steer_rate_mdeg_s |
| 44 | int32 | wheel_rpm_milli |
| 48 | int32 | motor1_rotor_rpm_milli |
| 52 | int32 | motor2_rotor_rpm_milli |
| 56 | uint16 | status_flags |
| 58 | uint16 | validity |
| 60 | uint32 | error_flags |

status_flags: bit0 OUTPUT_PERMITTED、1 TARGET_FRESH、2 AMT_OK、3 MOTOR1_FEEDBACK_OK、4 MOTOR2_FEEDBACK_OK、5 CALIBRATED、6 ESTOP_LATCHED、7 TRAJECTORY_MISSING、残り0。
validity: bit0〜4はoffset36〜52の各値、bit5はapplied sequenceが存在すること、残り0。
2026-12-20 駆動候補のbit11。tick開始時に準備・許可・保留軌道・確定軌道が全て無効かつ両電流指令ゼロの場合のみ、C620へのゼロ電流送信失敗とC620側のTEC高止まり・パッシブを一時事象として扱う。次のSTATE送信キュー受理まで保持し、継続中は再報告する。新規PREPAREで旧世代の事象を破棄する。実際のバスオフ、中央側の通信異常、準備・運転中に立った異常の保持は変えない。STATEの配置と出力許可条件は不変。

error_flagsは既存のERR_AMT22_TIMEOUTからERR_CONFIG_CRCまでbit0〜8を維持、bit9 TRAJECTORY_MISSING、bit10 LOCAL_COMMAND_TIMEOUT、bit11 LOCAL_BUS_OFF、bit12 MEASUREMENT_OVERFLOW、残り予約。
通信成功だけでOUTPUT_PERMITTEDや計測validityを立てません。

snapshot_timeはまとめた時刻であり、C620とAMTの同時サンプリングを保証しません。
各測定値は自身のage条件を満たす場合だけvalid。source ageはDIAGへ載せます。
sample_sequenceは新しいsnapshotごとに進み、再送で進めません。受信freshnessはsample sequenceの進行と受信時刻で判定します。
applied sequenceが同じでも停止保持中なら正常です。指令の適用進行監視とは別に扱います。

### V3実装のV2_CURRENT（16 B、50 Hz）

駆動R3は0x2D0+IDで [drive_v2_current_t](../../firmware/include/protocol/drive_v2.h) を送る。下記の旧設計64 BとはDLCが異なる。符号付き指令2値、C620電流返信2値、ローター角2値、駆動時刻。中央R9の[USB診断](CENTRAL_HOST_BOUNDARY_V3.md)はこの標本を使う。

### DRIVE_DIAG_V2（64byte、optional）

offset0/8/16はcentral_boot/epoch/node_boot:uint64、24 sample_sequence:uint32、28 snapshot_time_us:uint32。
後半は以下。全て同一診断snapshotとして更新します。高速制御の必須入力にはしません。

| offset | 型 | 内容 |
|---:|---|---|
| 32/34 | int16各 | steer/drive mode電流指令raw（実測電流ではない） |
| 36/38 | int16各 | C620 motor1/2 feedback電流raw（Aへの換算は別の明示変換） |
| 40/42 | int16各 | steer/drive積分項raw |
| 44 | uint16 | bus_voltage_mv |
| 46 | uint8 | max_temperature_c、invalid=255 |
| 47/48 | uint8各 | planned/hard scale、0〜250=0〜1、invalid=255、251〜254禁止 |
| 49 | uint8 | reserved=0 |
| 50/52/54 | uint16各 | AMT/C620_1/C620_2 age_us、65535=unknown/範囲超過 |
| 56 | uint16 | control_period_us、65535=invalid |
| 58 | uint16 | constraint_flags（bit0 planned limit、1 hard limit、2 anti-windup active） |
| 60 | uint32 | validity、bit0〜14をoffset32,34,36,38,40,42,44,46,47,48,50,52,54,56,58の順に対応 |

負荷推定、摩擦推定、DOB出力などは新しいDIAG messageで追加します。必須statusの意味を変えません。

## 4. センサーバスCAN1

F405のClassic CAN 1Mbpsを維持し、1フレーム8byteを超える論理サンプルは分割します。
ノード内部の1kHz取得/積分とバスの配信周期は分離します。初期配信はpose100Hz、IMU50Hz、health10Hz。
rawエンコーダは常時必須にせず、既存の「ノード側で積分」を維持。任意の診断配信としてのみ追加します。

| ID | kind | payload長 | 内容 |
|---|---:|---:|---|
| 0x300+id | 1 | 32 | ODOM_STATE、id=4 |
| 0x310+id | 2 | 32 | IMU_SAMPLE、id=4 |
| 0x320+id | 3 | 16 | SENSOR_HEALTH、id=4 |
| 0x330+id | 4 | 24 | POSE_COVARIANCE、optional |
| 0x340+id | 5 | 24 | ENCODER_COUNTS、optional診断 |
| 0x350+id | 6 | 24 | ODOM_QUALITY、optional診断（2026-11-04追加） |

### 共通論理ヘッダ（32byte）

| offset | 型 | 内容 |
|---:|---|---|
| 0 | uint8 | schema_major=2 |
| 1 | uint8 | kind、CAN IDとの一致必須 |
| 2 | uint16 | payload_length、kindごとの固定値 |
| 4 | uint64 | node_boot_id |
| 12 | uint32 | sample_sequence |
| 16 | uint64 | capture_time_us、局所単調時計での取得/推定時刻 |
| 24 | uint32 | frame_epoch、原点/座標定義リセットの世代 |
| 28 | uint32 | config_revision、HELLO/設定descriptorでhashと対応付け |

ヘッダ＋payloadの後ろにCRC32:uint32を付加します。CRCはIEEE CRC-32（反転多項式0xEDB88320、init/final XOR=0xffffffff、反射入出力、check "123456789"=0xcbf43926）、送信little-endian。
CANのCRCに加え論理ブロックのCRCを使う目的は、分割の欠落・混在を検出することです。認証ではありません。

### 8byteフレームへの分割

sample_sequenceはkindごとに進めます。ただし共分散は対応するposeの番号を引用します。原点/設定変更はOFFで実施し、frame_epoch/config_revisionを更新して受信側の保留データを失効させます。

byte0〜1=transfer_tag:uint16（sample_sequence下位16bit）、byte2=fragment_index:uint8（0起算）、byte3〜7=論理ブロックの5byte。
最終片の余りは0。フレーム数はceil((32+payload_length+4)/5)。ODOM/IMUは14フレームです。

- キーはCAN ID＋transfer_tag。index0から始め、順序通りの断片だけを受ける。
- 同じindexの同一再送は無視し、内容不一致・欠落・逆順・長さ不一致・padding非0なら破棄。再組立は開始から20msで失効し、断片到着で延長しない。
- 各IDで最新ブロック1件のみ保持。新しいindex0へ切替えたら前ブロックは欠測とし、古いブロックをqueueに溜めない。
- 全片・CRC・kind・boot・frame_epoch・config・sample_sequenceを確認してから、制御へimmutable snapshotを一括公開。途中のxと前回のyを混ぜない。
- 完成後の32bit sequenceで重複/逆行を拒否。16bit tagだけでfreshnessや起動世代を判断しない。
- 送信queue/受信再組立の滞留は20ms以内。転送tagが一周するまで古い断片を保持しない。破棄/CRC不一致数をhealthへ報告。
- 既知bootの変更/未知configは値を即採用せず再識別へ戻る。欠測時に前値を表示してもage/invalidを併記し、freshにはしない。

### ODOM_STATE payload（32byte、pose100Hz）

| offset（payload内） | 型 | 内容 |
|---:|---|---|
| 0/4 | int32各 | x/y、0.1mm、odom座標 |
| 8 | int32 | yaw_mdeg、連続unwrap |
| 12/16 | int32各 | vx/vy、mm/s、車体座標 |
| 20 | int32 | yaw_rate_mdeg_s |
| 24 | uint32 | estimator_flags |
| 28 | uint32 | validity、bit0〜5が上記6値 |

estimator_flags: bit0 WHEEL_ODOM_USED、1 GYRO_USED、2 BIAS_VALID、3 DEGRADED、4 RESET_OCCURRED、残り0。
RESET_OCCURREDはリセット後最初のサンプルのみ。検出の正本はframe_epochであり、フラグ1回の受信には依存しません。
ODOM_RESETはOFF中の明示要求だけ受理し、frame_epochを増やす。旧epochの遅着を拒否し、推定器/中央へ座標の不連続を通知します。
実装済み推定器に合わせてused flagを立て、IMU搭載だけでGYRO_USEDにしません。

### IMU_SAMPLE payload（32byte、初期50Hz）

offset0/4/8=gyro xyz:int32 µrad/s、12/16/20=accel xyz:int32 µm/s²、24=temperature:int16 0.01℃、26=sensor_frame_id:uint16、28=validity:uint32（bit0〜6がgyro3/accel3/temp）。
これはセンサー観測で、姿勢推定のquaternionではありません。座標変換/重力除去/バイアス推定の適用範囲はconfig descriptorで明示します。
姿勢や外部定位を将来追加するときはQUATERNION/LOCALIZATION等の新kindにし、pose yawやraw gyroを転用しません。

### SENSOR_HEALTH payload（16byte、10Hz）

offset0=status_flags:uint32、4=error_flags:uint32、8=bus_voltage_mv:uint16、10=temperature_centi_c:int16、12=dropped_samples:uint32（起動からの飽和カウンター）。
status bit0〜2=各エンコーダ正常、3=IMU正常、4=設定正常。error bit0=encoder fault、1=IMU fault、2=config mismatch、3=overflow、4=publish overrun。未定義bitは0。
healthだけ届いてもpose/IMUのfreshnessを延長しません。

### Optional観測

- POSE_COVARIANCE: float32×6、順序xx,xy,x-yaw,yy,y-yaw,yaw-yaw。SIのm/radに対する対称共分散上三角。有限、対角非負、半正定値を検証。意味のある推定値を算出できない場合は配信せずcapabilityを未対応とする。unknownを全0の高精度推定にしない。
- 共分散は対応するODOM_STATEとboot/frame_epoch/sample_sequence/capture_timeを一致させる。poseが有効でも共分散未取得は許す。
- ENCODER_COUNTS: int64×3、設定descriptorで固定した測定輪順の累積quadrature count。optional診断。config1 benchは10Hz、2026-11-18のconfig2 benchは50Hz。位置推定の必須データにしない。

### 帯域

ODOM_QUALITYの意味は[ODOM推定初版](ODOMETRY_STATE_V1.md)の24byte表を正本とする。
pose連続性のfault、nominal設定、gyro bias取得状態、旋回不整合の疑い、取得周期・拒否数を報告する。
浮き/滑りを一意に検出したという意味にはしない。フラグからモーター出力許可を直接生成しない。
初版benchではraw countsとqualityを各10Hz配信するため、下記基本予算へ各12片×10Hz（約3.84%合計）を追加する。
config2 benchはraw50Hz＋quality10Hzで約11.52%を追加し、基本35.4%と合わせ約46.9%（購読/IDENT等は別）。実CAN負荷の測定は別途、productionでraw常時配信を必須にしない。qualityのconfig2意味は上記正本を参照。

配信は購読設定とcapabilityで管理し、optional streamの要求に対して帯域不足なら理由付きで拒否します。
計画用にClassic1フレーム当たり160bitの余裕枠を置くと、pose14片×100Hz＋IMU14片×50Hz＋health11片×10Hzで約35.4%相当です。
これは計画予算であり実測bus load/規格上の最大値ではありません。再送、他ノード、制御要求を加え実ハーネスで定常50%以下の既存目標を確認します。
初期は共分散/raw count等をOFF。配信頻度を上げる場合は同じ予算へ計上します。

## 5. 時刻同期と拡張

初版の制御watchdogは中央の受信時計を基準にし、ノード時刻は同一boot内の順序/間隔の確認に使います。
将来のセンサー融合用に、別TIME_SYNCサービスで中央時刻へのoffset/driftとuncertaintyを推定できるよう、取得時刻を最初から保持します。
同期が未成立なら`time_domain=node`、`sync_valid=false`として外部へ出し、中央時刻へ換算済みに見せません。
USB/GUI出力は生のwire値だけでなく、SI変換値・frame_id・capture/receive時刻・age・validity・boot/config版を含む論理データを使用します。

## 6. 次の実装と検証

- ID台帳と型/offsetは機械可読schemaへ登録済み。次はcodec・ログdecoder・仕様表の不一致を継続検査する仕組みを実装する。
- 各messageの既知byte列、端値、invalid、符号、予約bit、長さ違い、wrapをhostテストする。
- sensor分割の欠落/混在/重複/逆順/boot変更/CRC異常と、同一sampleのatomic公開をSILで検証する。
- 時刻ずれ、ODOM_RESET、座標変換、rotor/wheel rpm変換を実機と同じadapterで確認する。
- 非周期handshake/設定/入力wireが揃ってから、本番v2対応をrelease manifestへ記載する。

### 2026-11-18 config3 bench extension: IMU_RAW

CAN1標準ID0x364=0x360+unit4、kind7、payload24byte。正本layoutはschemaのimu_raw_payload。ICM42688のtemp/accelXYZ/gyroXYZを符号付き16bitのまま、fullscaleとvalidity・imu_sequence付きで配信する。sensor frame、取得時刻は当該IMU読取時刻で、補正/フィルタ前。既存SI IMU kind2と輪count kind5を維持。OD2のbyte3 flags1で整数10Hz、flags3で診断50Hz（500ms lease、未定義flags拒否）。本番handshakeとoptional能力交渉は未実装。

160bit/frame計画枠ではconfig2の46.88%へ整数10Hzを1.92%追加し約48.8%。診断50Hzは9.6%追加し約56.48%となるため共有バスの通常設定にしない。実CAN負荷/他ノード/再送は別途測定。kind7を知らない旧受信機は無視し、config3の融合poseをwheel-onlyと誤表示しない。

config4 ODOM_QUALITY bit4は輪に基づく静止成立（gyro yaw ZARUと連続bias更新）。stationary_samplesは現在の100sample窓の進捗0..99。上記既存のconfig2/3動作とは設定版で区別する。ODOM_STATEのbit0..3とraw wireは同じ。

## 駆動R4の1 kHz収録（2026-12-21）

CAN3 FD+BRSの0x5C0は中央boot・epoch各LE u64とASCII FR01の20 B。0x5E0＋IDは32/48/64 Bのブロックまたは24 Bの終端。0x5F0＋IDは32 Bの続き。[形式と条件](../testing/V3_FULLRATE_CANONICAL.md)。50 HzのV2_CURRENTと併用する。

R11/R5の0x5C0はFR01のほか、発進窓用に同じboot・epochのみの16 Bも受理。0x5B0＋局IDは48 Bの5点発進窓、0x5A0＋局IDは64 Bの診断でbus bit7がRPM保留。詳細は[収録仕様](../testing/V3_FULLRATE_CANONICAL.md)。
