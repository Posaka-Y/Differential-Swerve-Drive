> **2026-12-18 config6/dev.12候補 (5c594bba, 未書込み):** ジャイロをODR1kHzの全サンプルで読み、サンプルごとに積分する（SPI3 750kHz→3MHz、DATA_RDYを200µs周期で確認）。従来の50Hz瞬時値ZOHによる約10msの方位遅れと25Hz超の振動の折返しを除く。bias/静止判定/輪–gyro残差と0x314/kind2は20ms窓の平均値を使い、capture時刻は窓内サンプル時刻の平均。0x364/kind7は従来どおり最新1サンプルのレジスタ値で、imu_sequenceは1kHzで増える。wire配置・周期・±2000deg/s・故障ラッチは不変。根拠: 12/17実機8の字の50Hzログでgz高周波rmsが静止0.046→走行0.62〜0.75deg/s。
> **2026-11-18 config5/dev.8 (4d284207):** config4の受理済みbias平均履歴を動作・不良窓をまたいで保持する。未完了静止窓だけ破棄し、次の短い停止で1窓のbiasへ戻さない。最大15窓相当の平均/EMAを維持、native長静止→動作→短停止テストPASS。wire/周期/静止ZARU/故障ラッチはconfig4と同じ。実機書込み・画像読戻し・selftest0確認。


## 2026-11-18 config4/dev.7 レビュー反映

配備版48f546bc。pose積算をKahan補償加算へ変更（10m原点から約1m低速移動の算術誤差<0.01mm、yaw30radから0.5rad積算誤差<1e-5radのnative試験）。これはセンサーの実精度ではない。HEALTH bit0..2はencoder状態、error bit0はwheel fault、bit1はIMU fresh/gyro faultに戻しwire契約と一致。IMU読み出しは全7値検証後に反映し途中失敗時の新旧混合を防ぐ。gyro raw端値±32760以上は飽和疑いでinvalid。静止biasは受理した窓の累積平均（最大15窓、以後1/15更新）を使い、動作を検出したら窓数をリセット。動作開始時のyaw保持は累積±2countを超えるまでで、非常に小さい移動や全輪浮き/滑りの識別限界は残る。初回bias確定とstationary_validは同時で、レビューC4の追加2秒待ちは初回には該当しない。

センサーtargetに-Os/-fltoを使用し、hashへ記録。swing Flash16104B/16KiB、RAM110244B/128KiB。LTOによるlocal BSS symbolもbuild tag照合付きRAM fetchで扱う。50Hz gyroのZOH遅れ/aliasと加速度振動は未解決で、今回の動作試験で評価し、取得周波数/FIFO変更は別の段階にする。

> **2026-11-18 config4 candidate:** config3の固定startup biasでは静止60秒でyaw−0.61deg/位置2.1mm drift（全輪count0）を実測。config4では輪から静止を判定し、100sampleの非重複静止窓でgyro biasを更新、静止成立中のyaw増分を0とするZARUを追加。同じyaw増分0を横輪補正へ使い、静止中に架空の横移動を作らない。輪の累積変化が候補原点から±2countを超えたらencoder1kHzで即解除、norm/gyro SD/周期の条件も維持。bias取得後はgyroと現biasの差が0.2deg/sを超える窓を静止拒否。QUALITY bit4=静止成立、stationary_samplesは窓内0..99（旧版の100飽和とは異なる）。gyro>50ms欠測等のfaultラッチ/invalid/boot世代、生値CANは維持。静止の判定は輪の接地・接続に依存し、全輪が滑る極低速回転は独立外部基準なしには区別不能。yawを過去の値へ戻す処理はしない。センサーtargetのみ-Os（16KiB内、build hashへ反映）。
>
> 動作中のwheel yawは独立quality比較に使用し、固定blendは適用しない。未校正wheel尺度を正解としてgyroへ押し戻さない。GUIは推定/補正gyro/独立wheel-only100msの3曲線を表示する。

> **2026-11-18 config3 candidate:** F405内でgyro yaw＋wheel translationを1kHz計算しCANへ配信。静止bias確定後にローカル原点を開始し、それ以前はpose全値INT32_MIN/validity0。gyroは-gz-biasを因果的ZOHで積分、同じyaw増分をJ4の200mm補正とSE(2)へ使用。輪だけのposeは独立に保持しquality比較に使用。gyro age>50ms、異常wheel/周期、非有限gyroでpose invalidをラッチし、wheelへ自動fallbackしない。回復は再起動/new boot。pose100Hzは最新encoder stepのcapture時刻。nominal未校正のDEGRADEDは維持。元のwheel-only config2は配備済み旧版で、下記歴史記述と区別する。
>
> **生値CAN:** 0x344/kind5の3輪累積count50Hzは推定器fault後も読取差分を保存する（サンプリング遅延による16bit半周越えは復元保証せずhealth/quality faultを参照）。0x314/kind2は未補正センサー軸IMU50Hz（config6以降は20ms窓平均）。0x364/kind7はICM42688の整数値そのもの。payload24byte: temp/ax/ay/az/gx/gy/gz i16@0..12、gyro fullscale u16@14=2000deg/s、accel fullscale u16@16=16g、validity u16@18=127、imu_sequence u32@20。IMU capture時刻/boot/config/連番は共通ヘッダ。OD2 byte3=1で整数10Hz、3で診断50Hz、他の値は拒否。lease500msとmotors無関係のbench購読を維持。rawも融合も保存し、古い値をfreshに見せない。

# ODOM推定ファーム初版

> **2026-11-18 config2 bench更新:** 現スイング/CAN版は`odom-swing-0.1.0-dev.2`/4f4de930。配信wireは同じsensor-v2でconfig_revision=2、raw countsを10→50Hzへ。静止biasは累積2count以内・100 sample・gyro SD≤.15deg/sで取得し、取得間隔>50msやpose faultでは候補窓を破棄。輪/gyro残差は100ms平均速度差（初版の瞬時差ではない）、閾値`.04rad/s + .35×max(|wheel|,|gyro|)`を2窓連続で超えると不整合の疑い。経験的な診断設定で滑りの一意検出/精度保証ではない。取得直後/欠測時の残差はinvalid。nominal geometry・wheel-only poseは維持、尺度係数は候補のみで未適用。実CANとBODY表示を確認済み。初版config1の説明は以下へ履歴として保持する。

更新2026-11-04。FW 0.1.0-dev.3、role odometry、purpose bench、node4。
寸法と符号は[機体寸法](../control/ODOMETRY_GEOMETRY.md)。設計値による推定、精度校正は未実施。

## 推定

- 径58mm・直結1:1・2048PPR×4=8192count/rev。中央輪X=0をユーザー確認済み。
- 左J6の前進変位L、右J5の前進変位R、中央J4の左向き変位Tとする。
- raw count符号はL=+J6、R=-J5、T=-J4。
- Δyaw=(R-L)/160、機体前進Δx=(L+R)/2、機体左向きΔy=T-200×Δyaw（mm/rad）。
- 横輪の前方200mmによる旋回分を除去し、SE(2)の定ツイスト積分で機体中心のodom座標へ積算。
- 左右輪の前方193mmは、前後方向の輪の観測式へは現れない。横滑り方向の成分はその輪で測定しない。
- 初版はwheel odometryのみ。GYRO_USED=0。IMUを搭載しただけで融合済みにしない。
- 取得/積分1kHz（ジャイロはconfig6から全サンプル積分）、pose100Hz、IMU50Hz、health/raw/quality各10Hz。
- dev.2はHSE8→PLL48MHz、APB1=24MHz、CAN BRP3/8TQ/75%、SPI3=750kHz。dev.1のHSE8MHz動作から処理余裕を増やす。
- 起動時原点0、frame_epoch=1。実行中の原点リセットコマンドは初版では未実装。

## IMUと軸

ICM-42688-PをSPI3で読み、±2000deg/s・±16g・ODR1kHzへ設定。初版のIMU_SAMPLEは未補正の**センサー固有軸**、sensor_frame_id=1、重力除去/姿勢変換なし。
ユーザーの取付申告はX/Z反転、Y同方向、取付基準の+Z上。yaw診断には-gzを使用する。
設計説明の+X左/+Y前/+Z上は右手系の軸組ではないため、XYの入替をそのまま3D回転と扱わない。
3軸の機体座標変換は取付図で最終照合するまで未実装。wheel poseの制御座標は+X前/+Y左/yaw左回り正。
ジャイロbiasは、wheel countほぼ静止・|gz|<0.1rad/s・加速度大きさ約1gが100回連続（約2秒）成立した時だけ取得。
成立しない場合はbias invalidのまま。bias取得はposeへ影響しない。加速度による位置積分も行わない。

## 異常・浮き/滑りの疑い

- 取得間隔が0.5〜5ms外、または2048PPR時AMT102の7500rpm相当を超えるcount差を検出したら、該当サンプルを積算しない。
- poseは連続性不明としてfaultラッチ、wire位置/速度をinvalidで出す。正常値の後着だけで自動解除しない。初版の解除は再起動。
- 物理速度限界はエンコーダの上限。機体の運動上限・動的な滑り判定閾値は未校正。
- 3輪だけでは浮きを一意に検出できない。カウント0だけで浮き/断線と断定しない。
- bias有効時、wheel yaw rateと補正gyro yaw rateの差が0.8rad/sを200ms継続すると「旋回不整合の疑い」。閾値は未調整。
- 横輪だけの浮き/滑り、両縦輪が同時に同じ割合で滑る場合等は検出保証なし。これは安全停止用の接地検出器ではない。
- エンコーダ入力には自己診断線がないため、healthの各encoder正常は取得処理の正常を示す。接続/接地そのものを保証しない。

## 通信

Classic CAN1Mbps、標準11bit。周期データは[データv2](DATA_MODEL_V2.md)と[protocol-v2.json](schemas/protocol-v2.json)の32byteヘッダ＋payload＋CRC/5byte分割を使用。
0x304 pose、0x314 IMU、0x324 health、0x344 raw counts（J4/J5/J6順）、0x354 quality（今回追加optional）。
共分散0x334は未配信。config_revision=1、設定hashはrelease manifest。HELLO/本番購読handshakeとの統合は未実装。
bench配信要求0x6B4: DLC8、byte0..3=`O D 2 01`、byte4..7=host連番（診断）。要求から500msだけ配信、要求100ms周期で継続。停止/未接続時は無制限送信しない。駆動許可を操作しない。
dev.3ではCAN送信失敗を検出したら購読と保留送信を失効し、次の購読要求まで送信を停止する。
IDENT 0x6C4: build_tag u32LE、byte4 schema=2、byte5 config=1、byte6 WHO_AM_I、byte7自己テスト結果（0=PASS）。
起動世代はF405のsector11（0x080E0000〜0x080FFFFF）へ16byte単位で追記する永続boot_id。自動消去なし、満杯/書込不一致では送信開始しない。
未完書込の記録も消費して再利用しない。イメージはsector0の16KiB以内へ限定しjournalを上書きしない。
同一node個体の通常reset/書込みでbootが進むことを検証する。全Flash消去/個体交換時の台帳管理は別途必要。

### ODOM_QUALITY payload 24byte、kind6

| offset | 型 | 内容 |
|---:|---|---|
| 0 | u32 | flags: bit0 pose fault、1 nominal未校正、2 gyro bias有効、3 旋回不整合疑い |
| 4 | u32 | 起動後の最大取得間隔 us |
| 8 | u32 | 積算拒否step数 |
| 12 | i32 | wheel yaw rate - 補正gyro rate、µrad/s、invalid INT32_MIN |
| 16 | i32 | yaw gyro bias、µrad/s、invalid INT32_MIN |
| 20 | u32 | bias取得に使った連続静止sample数 |

IMU欠測時は現在のageでinvalid。pose fault/取付未校正等を隠さず表示。qualityは疑い情報でありwheel poseの精度保証ではない。

## 検証・版管理

MCU起動自己テストで前進/後退/横移動/純旋回/円弧/異常カウント/周期異常、codec CRC checkと分割/paddingを検査する。実センサー値への模擬入力混入は行わない。
CANableで分割CRC・boot・連番・値・validityを復号し、結果を保存。車輪手回し/走行精度は今回未実施とする。
旧Flash全1MBは.local/firmwareへ退避。release manifest/source/config/artifact hash、書込み/読戻し/実行証拠を保存する。
参考: [TDK DS-000347](https://product.tdk.com/system/files/dam/doc/product/sensor/mortion-inertial/imu/data_sheet/ds-000347-icm-42688-p-v1.6.pdf)、[ST F405定義](https://github.com/STMicroelectronics/cmsis-device-f4/blob/master/Include/stm32f405xx.h)。
