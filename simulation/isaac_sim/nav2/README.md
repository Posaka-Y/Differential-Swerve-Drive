# F405とNav2 AMCLのシム再生

f405_ground_motion.py の --ball-row red または blue で取得した接地試験のJSONを使う。以下はリポジトリルートでの実行例。最初のコマンドにはシムのPython環境、2番目にはROS 2 Jazzyでnav2_amcl、rclpy、NumPyを利用できる環境を使う。ドメイン番号は未使用のものを選ぶ。

```sh
python simulation/isaac_sim/nav2_prepare_replay.py red.json red-offset.npz --gap --seed-offset .03 -.02 .0174532925
python simulation/isaac_sim/nav2/amcl_replay.py red-offset.npz red-result.json --domain 41 --initial-std-m .030 --initial-std-deg 1.5
```

--gap は2秒から4秒までのLiDAR配信を止める。正しい初期位置を与える比較では --seed-offset を省略し、初期標準偏差は .003 m と .2° を指定した。AMCLが受け取るデータは占有格子、初期姿勢、TF、LaserScan。シムの真値は初期条件の作成と誤差集計に使う。通常の尤度場と比較する場合はamcl.yamlのコピーでlaser_model_typeをlikelihood_field、do_beamskipをfalseにして --params で渡す。

2026-11-29の再評価以降、AMCL用の観測地図はUSDから5 mm格子で生成する。角材の外周1セルを占有、内部を未知、床を自由とする。これで尤度場の距離が角材表面から測られ、内部が粒子の自由空間サンプリングに入ることも防げる。経路計画用の障害物地図とは用途が異なる。既存NPZは作り直して比較する。逆向きの初期ずれは --gap --seed-offset -.03 .02 -.0174532925 で再生できる。

別軌跡の走行は f405_ground_motion.py に --ball-row red（または blue）と --corridor を指定して取得する。指令は前進12秒、正逆のその場旋回各4秒、後退8秒、停止0.6秒。準備時に --gap-start 13 を付けると最初の旋回中の2秒だけLiDARを止める。結果JSONの over_20mm_s は、最初と最後の観測時刻の間で水平位置誤差が20 mmを超えた時間の推定値。各サンプルの判定を次のタイムスタンプまで保持して集計する。

### LiDAR取付位置・方位のオフライン推定

シム側のPython環境で、正面180°・上下反転の走査を使う通路ログから推定する。

```sh
python simulation/isaac_sim/nav2/calibrate_lidar.py red-nominal.npz fit.json --initial .283 .006 1
```

初期値は車体座標のx・y（m）とyaw（度）。出力のlaserはx・y（m）とyaw（rad）で、青側の amcl_replay.py に --laser X_M Y_M YAW_RAD として渡す。対応する時刻のF405相対運動から走査間の初期変換を作り、局所的に直線とみなせる反射点を用いてpoint-to-line ICPで走査間変換を求める。複数対の並進と旋回を使い、F405の相対運動をLiDAR座標に変換したときの並進と走査間並進が整合する取付値をロバスト最小二乗で求める。地図、AMCL出力、シム真値は校正に使わない。評価側はTFだけを変更する。

### LiDAR補正の到着遅延

`python simulation/isaac_sim/nav2/latency_replay.py red.json red-turngap.npz red-turngap.json --delay-ms 0 25 50 100` で、収録済みAMCL出力を遅らせて100 Hz制御時刻の位置を比較できる。各スキャンの地図姿勢からmap→odomを計算する際、captureは取得時のF405姿勢、receiptは受信後最初の制御時刻の姿勢を使う。欠測中は最後に受け取った変換を保持する。各条件の最初の補正到着から集計し、補正出力以外の通信遅延・時計ずれ・走査内の時間差は加えない。

### 高速域のタイミング試験

high_speed_timing.py generate OUT --clock-ms 0 で合成矩形室、5.13 m移動、ピーク4.273 m/sの試験入力を生成する。raw、deskew、instant の各NPZに amcl_replay.py を実行し、出力を同名JSONにする（初期標準偏差0.003 m/0.2°）。同じ時計ずれを指定して high_speed_timing.py evaluate OUT を実行する。出力列は走査方式、時計ずれms、F405データの古さms、等速度予測の有無、水平最大誤差mm、RMSE mm、20 mm超過秒数。10 Hzで前方180°を12.5 msで取得する仮定。距離ノイズ12 mm、100 Hzの合成オドメトリには距離比1.003と移動1 mあたり0.001 radの方位誤差を加える。処理結果は走査終了から50 ms後に使用可能。走査歪み補正はオドメトリを各ビーム時刻に補間し、終了時刻のレーザー座標に再投影する。instantは同時刻・同一距離ノイズの対照条件。

generate の --scan-hz で10/20/40 Hzの比較ができる。各スキャンの走査時間は12.5 msで固定し、evaluate はAMCL出力の時刻列から各制御時刻までに到着した最新の補正を選ぶ。

高速合成試験では --room-length 7/8/14 で前壁が最初から見える、途中から見える、全区間で測距範囲外という3条件を作れる。--noise-seed は各ビームの距離ノイズ用。evaluate の末尾2列は地図x（進行方向）、y（横方向）の最大絶対誤差mm。--result にはAMCL結果JSONの拡張子を除いた名前を指定できる。amcl_beam_trial.yaml はビームモデルと小さい運動ノイズを評価する比較用。初期ずれを含む既存通路の赤青両側で共通設定より誤差が増えた。

directional_replay.py SCANS.npz AMCL.json OUTPUT.json はF405の相対運動で前回推定を進め、局所直線から得た法線方向の分布でAMCLの並進補正を射影する評価用後処理。法線が片方向に集中する区間は壁沿いの変位をF405に委ねる。OUTPUTのsupported_axesは採用した並進軸数。高速試験を --scale-error-pct で生成するとevaluateも保存した同じ距離スケールを使用する。独立した絶対位置情報が無い方向のF405スケール誤差はこの処理で補えない。

calibrate_distance.py raw.npz は、同じ静止した前壁へほぼ垂直に1 m以上走り、両端で停止したログから距離倍率を推定する。最初と最後のスキャンで壁面を当て、既知の取付TFとF405方位を用いて機体中心から壁までの距離の変化を計算し、F405変位の壁法線成分との比を取る。壁の位置、地図、シム真値は不要。同じ壁を観測したことは試験条件で担保する。生成時の --distance-gain で別ログに倍率を適用できる。走行中の滑りや前後・横輪の個別スケールはこの一定倍率の対象外。

高速接地比較は f405_ground_motion.py --straight-speed 4.273（後退は負）で駆動指令6秒＋ゼロ指令2秒を収録する。physx_timing.py LOG OUT --distance-gain 1.005 で、この接地ログの車体真値から30×4 mの仮想室の走査を生成し、F405姿勢から走査歪みを補償する。deskew.npz→AMCL beam候補→directional_replay.py の結果を latency_replay.py OUT/motion.json OUT/deskew.npz RESULT --delay-ms 50 --predict-one-tick で100 Hz採点する。距離倍率は低速PhysXログ由来の検証値。実機校正値ではない。

高速の切返し旋回は f405_ground_motion.py --straight-speed 4.273 --turn-rate 0.5（逆方向は -0.5）。2〜5秒に正弦波の旋回指令を重ねる。--travel-angle-deg 45 で前方と左方に同じ並進成分を与え、旋回中も両成分を保持する。physx_timing.py の --room-width 8 --start-y 4 で横変位を含む軌跡を30×8 mの仮想室に配置できる。

directional_replay.py の --verify-walls は初回位置合わせ後に、観測可能な各並進軸で2セルを超える補正を試し、その軸に対応する局所壁面6点以上の地図占有セルまでの距離中央値を比較する。補正によって中央値が1セルを超えて悪化した軸は採用しない。wall_checksには各軸の提案変位、予測位置での距離中央値、補正候補での距離中央値をmで保存する。1スキャンに両軸の検査がある場合は順番に評価。再生後処理の試験機能。

gap_error.py MOTION VERIFIED 2.4 4.4 は、最後の補正から指定端点までの水平誤差を地図XY（mm）で加算分解する。順に開始位置、真値の方位で回したF405機体並進、開始方位のずれ、区間内の相対方位のずれを集計する。真値を使うオフライン診断。新しい1 ms高速接地ログは各tickの生カウント差とPhysX角速度をsensor_ticksに保持し、gyro_rate_replay.py INPUT OUTPUT --library LIB --rate-hz 200 で同じ運動を異なる模擬ジャイロ取得周期で同一F405コアに再入力できる。50 Hzでは元の全姿勢との一致を検査する。結果をphysx_timing.pyへ渡して走査歪み補正から再計算する。

--align-heading は近傍の地図壁に対応する長い走査線分の向きからヨーを推定し、直近0.5秒のF405方位との差の中央値を適用する再生オプション。gyro_rate_replay.py --wheel-yaw は同じ生カウントを既存の3輪オドメトリ関数へ入力する比較条件（シムライブラリを再ビルド）。実機の方位源は変更しない。

wheel_sensitivity.py INPUT OUTPUT --wheel J5 --pct 0.1 は指定輪の生カウントへ相対スケールずれを加える。--start と --end で秒単位の誤差区間を指定できる。gyro_rate_replay.py で姿勢を再生成する。--wheel-between-gyro は各1 msの輪由来yawでつなぎ、新しいジャイロが到着した時点で直前区間の台形積分との差を反映するSIL比較用。calibrate_wheel_balance.py TRAIN TARGET OUTPUT は別走行の50 Hz模擬ジャイロ積分と左右輪移動量から相対倍率を求め、対象の累積カウントへ対称に適用する。共通距離倍率・一時滑りは別途評価する。

wheel_disagreement.py TRAIN INPUT --hz 50 で、別走行で推定した左右輪の相対倍率を使い、過去80 msの輪由来方位変化と台形積分したジャイロの角速度換算差を出力する。試験しきい値は0.075 rad/s。gyro_rate_replay.py --rate-hz 50 --guard-wheel-yaw は、校正済みカウントを入力し、不一致を検出した時点で直前窓の方位積分差を補い、その後の重複区間は二重に補正しないシム比較。しきい値以下の小さな偏差やジャイロ側の異常を識別する機能はない。

directional_replay.py の --refine-walls は、走査で抽出した局所線分と方向が一致する近傍地図壁を用い、法線方向の残差を重み付き最小二乗で並進へ一度だけ反映する。支持が弱い軸は更新しない。--align-heading --verify-walls と併用可能。再生評価専用。latency_replay.py は最大水平誤差の時刻と、その時刻の真値機体座標での前方・左方向成分も保存可能なJSONに出す。

--track-walls は初回位置合わせにAMCLの並進を使い、以後はF405で伝播した並進に、対応が取れた地図壁の法線方向だけを反映する試験。方位には従来のAMCL方位と任意の --align-heading を使用する。追跡を喪失した場合の再初期化は未実装。

--align-heading --heading-window-s 0 は最新スキャンの方位オフセットを使う比較。既定は過去0.5秒の中央値。physx_timing.py の --noise-seed（既定834）を変更すると、接地軌跡とF405カウントを固定してLiDAR距離ノイズを変えられる。新しい走査に対してAMCLを再実行してから制御時刻で採点する。

physx_timing.py の --clock-ms はLiDARとF405間の固定時刻差を試す。正値は実際の走査時刻より遅いF405姿勢を対応づける。各ビームの歪み補正、走査端のAMCL用オドメトリ、latency_replay.py の取得時刻補正の基準姿勢に同じ差を適用する。受信遅延と真値の採点時刻は固定。ずれがある時の取得時刻補正にはNPZ内の100 Hz線形補間姿勢を使う。ドリフトや通信ジッタは含まない。

arrival_replay.py MOTION CAN_JSONL は実CANログの0x304取得時刻・ホスト受信間隔を同じ長さの高速F405軌跡上で再現し、直近2フレームの地図XY速度による現在位置予測と同時刻F405との差を100 Hzで集計する。各窓の最速到着を --base-delay-ms（既定0）と仮定する。--max-capture-gap-ms 50 で長い取得中断を跨がない窓を使える。LiDAR融合の総誤差・絶対伝送遅延はこの診断では測れない。

heading_clock.py SCANS MOTION は対応する地図壁から独立に得た方位と100 HzのF405方位を照合し、粗同期後の±20 msを探索するオフライン診断。一定方位差・線形方位ドリフトも当てはめ、角速度変化の少ない入力を棄却する。正値は壁方位の時刻ラベルが遅い。leave_block_out_ms は連続4区間の各1区間を除いた再推定値で信頼区間ではない。--label-offset-ms は評価用のラベルずれ注入、--gyro-log は同じ運動ログの50 Hz模擬ジャイロ積分との比較。推定値は走査歪みや方位源の誤差も含み、自動時計補正には未使用。

physx_timing.py と high_speed_timing.py generate の --range-max は0.1 m超〜6 mの有効距離上限を指定する。生ビームの測距時と歪み補正後に適用し、NPZに保存した上限をAMCLのLaserScan.range_maxにも使う。省略時および旧NPZでは6 m。水平視野・ビーム数は従来のまま。

高速 f405_ground_motion.py のログは各物理tickに車体姿勢（xyzw）と世界座標の角速度（rad/s）を attitude_xyzw_world_omega に保存する。attitude_replay.py MOTION --end 4.5 は世界Z、機体Z、水平面へ投影した機体前方の方位角速度をそれぞれ台形積分する。並進だけは同一の真値機体変位を用い、方位誤差だけから生じる水平変位を比較するオフライン診断。3次元姿勢を実機センサーから推定した結果ではない。

f405_ground_motion.py --straight-speed 4.273 --turn-rate ±0.5 の比較では --solver-type PGS または TGS、--solver-iterations POSITION VELOCITY でPhysXの設定を切り替えられる。指定を省略すると従来設定（シーン既定、反復12/2）で走行する。attitude_replay.py の drift は最大方位差と発生時刻を示す。lag_rmse_deg_s は、共通区間に対し角速度の隣接2点平均の参照時刻をずらし、姿勢差分との角速度RMSEを比較した値。解法ごとに接地軌跡自体も変化するので、同じセンサーログの比較とは区別する。

directional_replay.py --track-walls --align-heading --trusted-seed は開始姿勢が既知の比較用。初回から既知姿勢をF405で伝播し、その予測位置・方位の近くで対応づけられた壁の成分を補正する。初回AMCL並進やAMCLの方位を事前値に取り込まない。初期姿勢の誤差が大きい場合の再捕捉は別途評価する。

--trusted-seed --align-start は開始位置が既知で、初期方位に小さな誤差がある場合の試験。最初の壁方位を取得するとき、対応面の符号付き距離と開始位置からの回転に対する感度を使い、積算済み変位の回転角を中央値で推定する。候補位置で壁方位を確認して一度だけ適用し、以前の出力は変更しない。初期位置自体の壁接線方向の誤差は一壁では識別できない。

physx_timing.py --launch-walls 0/1/2 は前進高速ログに対し、発進点の左に有限側壁、2なら直交する短い面も合成し、走行時の地図と距離走査に含める。同じ配置で発進前の静止11走査を stationary.npz に保存する。stationary_seed.py stationary.npz --prior X Y YAW はビームごとの中央値を地図壁に照合し、観測された自由度だけを更新する。結果の seed を directional_replay.py --trusted-seed --initial-pose X Y YAW に渡せる。壁はLiDAR観測用の仮想物で、PhysX車体への接触は計算しない。

ball_occlusion_replay.py MOTION OUT --ball X Y [--ball X Y ...] は30×8 mの高速接地ログについて、直径65 mmの静止球を地図外の前景物としてローリング走査に描画する。2 m測距、低位置39.8 mm、2.5〜4.5秒欠測、正確な開始姿勢を仮定。球なし、有球、既存球候補検出で測距を除外してから歪み補正する条件、さらに --join-wall-fragments 相当を適用する条件を同じノイズで100 Hz採点する。結合は近傍地図の接線と直線位置が一致する観測片のみを用いて方位を推定する。出力occlusionは有効走査中に球で置き換わった壁ビーム数を球なしと対比較した値。球の接触・移動は含まない。

retime_encoders.py SOURCE OUTPUT --target-mps SPEED は100 Hz真値差分によるピーク速度を基準に、同じ軌跡の時刻を伸縮する合成入力を作る。累積カウントを補間後に再量子化し、角速度も時刻倍率に合わせる。接触力・速度依存の滑りの再シミュレーションは含まない。出力に実際の補間後ピークを記録する。gyro_rate_replay.py の --guard-wheel-yaw --speed-scaled-guard は過去80 msの測定輪前後移動量で不一致しきい値を変える試験で、4 m/s時0.075 rad/s、下限0.025 rad/s。ball_occlusion_replay.py の --gap-start は2秒の欠測開始時刻を指定する。

gyro_rate_replay.py --guard-wheel-yaw --speed-scaled-guard --repair-longitudinal は輪とジャイロの不一致を検出した時点で、左右各輪から旋回成分を引いた速度と検出窓直前の速度傾向を比較する。一方だけが外れ、過去の加速度と速度変動が十分小さい場合、同じ不一致区間に対するカウント差を識別した輪のみに加えて前後変位を補う。方位補正との二重適用を避けるため、方位増分は元の輪カウントから計算する。wheel_repairs は適用tickと補正対象の入力index（1=J5、2=J6）、加算カウント。シム専用の単一輪異常仮説であり、急加速や同時滑りでの識別は保証しない。

gyro_rate_replay.py --guard-wheel-yaw --nominal-gyro-weight W は、各ジャイロ取得時点で直前区間の車輪方位とジャイロ台形積分の差をW倍だけ補正する。滑り検出窓は残りの1−Wだけ補正し、過去に加えた補正を二重に使わない。輪の側識別には従来の生の不一致を使用。--static-gyro-csv CSV --static-window-s S は全輪停止、IMU有効、2000 deg/sフルスケールのスイング静止記録を比較用に重畳する。先頭5秒で平均を引き、選択した後続区間を線形補間する。低周波残差の感度試験であり、走行振動や欠落した高周波成分は再現しない。

pose_rate_reference.py INPUT OUTPUT --gain G はシムの姿勢角をunwrapし、物理刻みで中央差分した角速度にGを掛けて、ログのジャイロ入力だけを差し替える（両端は片側差分）。PhysXの姿勢変化と角速度出力の不一致を切り分けるオフライン対照試験用。出力をgyro_rate_replay.pyへ渡すと同じ輪カウント・ジャイロ取得周期で比較できる。--static-gyro-csvで実機静止時の残差も重畳できる。姿勢の真値を使うため実機の精度評価には独立した実走ログが必要。

ball_occlusion_replay.py の --range-max は球除外・歪み補正を含む有効測距、--gap-start と --gap-duration は走査を渡さない半開区間の開始時刻・長さ（秒）。長さ0で全走査を使用する。同じ軌跡・球配置・ノイズseedで開始時刻と長さを別々に変えると、測距範囲に壁が入らない時間と、配信が止まる時間の影響を比較できる。

competition_speed_replay.py MOTION OUT --side red --lane trench --begin 2.8 --duration .6 --mapped-faces は、F405の走行ログから高速度の一部分を切り出し、大会USDの木枠・初期球・かごの水平断面で2 m測距を描画する。木枠だけを既知面にし、かごは断面外周の円で近似する。--seed-error DX_M DY_M YAW_DEG と --outage START_S END_S で初期誤差と未配信時間を指定する。used_facesは走査ごとに採用した「木枠部材名/方角」。選択は地図、予測姿勢、受信ビームのみを使う。center_clearance_mは走査高さで車体中心から最近接物体までの距離。車体外周での衝突検査やコース内での加減速は含まない。

--move-bay Bay1 --bay-offset .010 .010 .2 は物理側のBay1区画だけを中心回りに0.2度回し、地図座標のX/Yへ各10 mm移す。光線生成には移動後、初期地図には図面位置を使う。--survey は既知の静止姿勢で別の12走査を生成し、選択区画の独立2面と方位が確認できた走査5件以上から剛体変換の中央値を推定する。--survey-seed-error で設置時のXY（m）と方位（度）の誤差を指定できる。出力JSONを保存し、別走行では --mapped-faces --saved-survey FILE で同じ補正を再利用する。単独部材の反りや区画内で別々に動く木枠はこのモデルの範囲外。

--move-member Bay1_North は --move-bay Bay1 と併用し、物理側の移動を一本に限定する。--survey --individual-survey は既知姿勢の静止走査から、観測できた材ごとに法線方向の位置ずれと角度を推定する。材に沿う変位は一つの面から決まらないため0に固定。繰り返し走査で支持された面だけを保存し、走行時の単一走査の方位判定は既定のまま。出力JSONは --saved-survey に渡せる。

competition_speed_replay.py の --range-bias-mm は静止測量と走行スキャンの測距値に同じ定数を加える。--mapped-faces --surveyed-only は保存済みまたは直前の材別測量に含まれる部材だけで姿勢を更新する。未測量材も光線の遮蔽判定には含む。シム診断用の選択肢で、実機の測距オフセットや有効範囲は実測を要する。

route_timber.py PREPARED.npz --range-max 2 --mirror は記録済み経路のF405と走査から、各時刻でどの基準軸を木枠面が拘束したか集計する。未カバーの時刻・軸の組を最も多く追加する順に部材名を返す。--mirror は大会フィールドの180度対称な反対陣営用。出力membersの先頭候補を competition_speed_replay.py --mapped-faces --route-members NAME ... に渡して別走行で評価できる。経路選択用の候補であり、未知の別経路に転用する場合は観測回数も確認する。

木枠観測を3状態（地図上のX・Y・方位）の拡張カルマンフィルタで融合するオフライン比較には `route_timber.py route.npz --ekf` を使う。既定は従来の固定ゲイン。EKFはF405の移動量と方位誤差の結び付きを共分散に反映し、照合できた面の法線残差と、観測できた走査の方位を更新に使う。初期標準偏差はXY各8 mm・方位0.20°、移動1 mあたりの追加分散はXY各4 mm²・方位(0.035°)²というシム用仮定。壁面の反射ノイズには法線方向の残差から推定した中央値の標準誤差と2.5 mmの下限を使う。固定ゲインとの比較は同じNPZと同じ基準時刻で行う。

近くの長い木枠面で反射点が短い範囲に集中する場合は、`route_timber.py --short-face-position` で通常の照合と比較できる。有効な反射が12本以上、壁に沿った広がりが0.06 m以上0.25 m未満、距離の中央値が0.75 m以下なら、その面から法線方向の距離を求める。壁の傾きの推定には広がり0.25 m以上の面を使う。地図上で候補となる部材の最小長0.4 mは従来どおり。球候補除去と走査の歪み補正は事前に行う。

実走の独立基準で採点する場合は、prepare_route_capture.pyで作成したNPZと route_timber.py の --reference-csv FILE を使う。CSV列は host_s,map_x_m,map_y_m。時刻はCAN受信と同じホスト単調時計に同期した基準点の観測時刻、座標はフィールド地図内の基準点位置。--marker-xy X Y は車体原点から基準点までの前方・左方向距離（m）。--match-delay-ms は走査と補間用F405がそろってから位置補正が利用可能になるまでの遅延の仮定。各F405受信時刻までに利用可能な補正で採点し、外部基準がない端点や --max-reference-gap-ms を超える補間区間を除く。scored と receipt_count、最長採点間隔も確認する。4.273 m/sの等速直進では時計の相対ずれ1 msで基準位置が4.273 mmずれる。

実収録形式で短い欠落を再生する場合、prepare_route_capture.py の --allow-short-odom-losses を指定すると同一boot・frame_epoch・config_revision、前後の姿勢が有効、欠落5件以下かつcapture間隔60 ms以下の区間を補間できる。NPZの lost_odom_frames と max_odom_interval_ms で欠落数と最長間隔を確認する。既定は連番必須。外部基準の受信時刻採点は欠落区間内を採点しない。

route_timber.py の --reference-csv と --at-reference-times を併用すると、最初と最後のF405受信の間にある外部基準の各観測時刻で採点する。最新の受信済みF405から照会時刻へXYを外挿し、約100 Hzの5点が連続すれば20 ms区間2つの速度差で加速度を推定する。履歴不足では利用可能な直近速度、1点のみではその位置を使う。方位には直近の角速度を使う。max_scored_odom_age_ms は採点時の最新F405観測の最大経過時間。欠落中のスコアは外部基準の観測分解能に依存する。

prepare_route_capture.py の --floor-ball SCAN_HEIGHT_M DIAMETER_M で、走査面高さと球直径から球候補を検出し、候補のビームを取得順で除いてから歪み補正する。上下反転は --laser-z-sign に従う。大会シムの寸法例は --floor-ball .0398 .065。出力NPZの ball_candidates と ball_beams_removed は各走査の候補数と除外ビーム数。元の収録はそのまま保持する。

木枠照合の並進補正量は route_timber.py の --translation-gain で指定できる（0〜1、既定1）。例えば0.35なら、観測された軸でF405予測と木枠照合位置の差の35%を反映する。方位の補正率は --heading-gain で個別に指定する。

route_timber.py は F405取得時刻と走査準備時刻を含む収録で timber_update_timing も出力する。地図X/Yの各軸と木枠面の単位法線の内積絶対値が0.9以上になる補正、および独立した方位補正について、走行区間内の反映回数と最長空白の開始・終了を秒で示す。端の空白を含み、時刻は最初のF405取得を0秒とする。--match-delay-ms は走査準備後の想定処理遅延。木枠の観測可用性を示す指標で、mm単位の実走精度は独立した位置基準で採点する。

同じ収録の scan_input_timing は、準備済み走査の終了時刻間隔 end_spacing_ms と、走査終了からスキャン受信・F405補間用姿勢がそろうまでの end_to_ready_ms の最小・中央値・95%点・最大を出力する。スキップされた走査は時刻間隔に反映される。--match-delay-ms はここに加算しない。時計換算で負の遅延が出た件数は negative_age_count に残す。

木枠の反射が面法線に近い方向に限られる観測条件を検討する場合は、route_timber.py に --max-face-incidence-deg 30 のように指定できる。地図上で最初に当たる面とビームの予測入射角を照合前に確認する。手前の面が角度条件を外れたビームは捨てる。角度は面法線からの度数で、指定を省略すると従来の照合条件を使う。現物の角度依存性は別に測量する。

外部マーカーの測定上限が分かっている場合、--reference-csv とともに --reference-bounds POSITION_MM CLOCK_MS MARKER_MPS を指定できる。順に、マーカーの地図XY位置（校正・座標合わせ・取付を含む半径誤差）、時刻同期の絶対誤差、そのマーカー自体の移動速度の上限。回転時は車体中心から離れたマーカーの速度も考慮する。各採点時刻の測定誤差に、位置上限＋同期誤差中の移動距離を加減して真の誤差の範囲を出す。外部基準を時刻補間する場合は両端からの移動距離を補間係数で重み付けした上限も加える。reference.sampled_marker_bounds は採点した時刻・基準点での最大誤差の上下限と半径20 mmの判定。採点間の運動や車体中心への換算は別途評価する。--at-reference-times で外部基準自身のサンプル時刻を採点できる。

地図を分割して収録したNPZでは、edges（地図座標mのN×4、x0,y0,x1,y1）と face_names（長さNのUnicode文字列配列）を一緒に保存すると、route_timber.py がその地図を照合に使う。名前は `部材/面` 形式で、一本の物理面を分割して表した区間には同じ名前を付ける。端点を共有し、分岐せず同一直線上に並ぶ同名区間は照合前に一本化する。間隙、折れ、別名の部材は個別に照合する。--trace は物理面名、--only は部材名を使う。face_names を含まない従来の大会収録はCAD断面を使用する。
