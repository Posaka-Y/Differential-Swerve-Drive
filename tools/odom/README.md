# F405 ODOM / IMU CAN表示

既存sensor-v2/Classic CAN 1Mbpsを使う。送信するのは0x6B4の診断購読OD2だけ（100ms周期、終了後500msで失効）。モーター指令、原点変更、Flash書込みはしない。

現行config5/4d284207はF405内でgyro yaw＋wheel translationを計算しCAN配信。実機CAN/GUI確認済み。静止輪判定でyaw保持とbias更新、gyro欠測時はinvalidラッチ。生値配信は独立に維持する。

## 起動

CANableがslcan firmwareの場合、実際のCOM番号を指定する。

```powershell
pwsh -NoProfile -File tools/odom/start-viewer.ps1 -Port COM11
# 初回は有限・画面なしで通信だけ確認できる
pwsh -NoProfile -File tools/odom/start-viewer.ps1 -Port COM11 -Seconds 10 -NoGui
```

COM11は例。BluetoothポートをCANableとして開かない。candlelight/gs_usbの場合は`-Interface gs_usb -Serial <USB serial>`を使う。USBドライバ/実際のfirmwareを確認し、viewerのためだけにCANableを勝手に再書込みしない。

保存先はGit外`.local/firmware/can-view/can-日時/`。`raw-can.jsonl`に生CAN（受信と購読送信）、`decoded.jsonl`にCRC・世代・連番検証後のサンプル、`session.json`と`summary.json`に設定とエラーを保存する。既存フォルダへの上書きは拒否する。

## 表示と制限

- 3輪raw count（表示開始時からの差分、50Hz）
- F405推定の機体速度/位置（100Hz配信を描画時にまとめる）
- 推定yaw rate・独立wheel-only100ms rateと、qualityのbias有効時だけ補正した`−gyro Z`（gyro50Hz）
- センサー固有軸gyro XYZ、重力を含むaccel XYZ
- 各ストリームのage、MISSING/STALE、health、rejected、配信連番gap、CRC/組立エラー

位置は機体基準の未校正ODOMであり、治具回転中心の位置や真値ではない。IMU yawをposeへ融合する。整数IMU生値は通常10Hz、`--raw-imu-hz 50`で診断50Hz。400mmは試験の回転中心〜J4距離で、ファーム内の機体中心〜J4=200mmを置換しない。間欠的な輪の低応答を補間/係数合わせで消さない。

同じログの再生:

```powershell
.local/firmware/can-viewer-venv/Scripts/python.exe tools/odom/can_viewer.py --replay .local/firmware/can-view/RUN/decoded.jsonl
```

再生画面にはFILE REPLAYと表示する。受信エラーや欠測のある記録を「正常な受信」とは扱わない。

## 環境

今回の専用環境は`.local/firmware/can-viewer-venv`（system-site-packagesあり）。追加パッケージはpython-can4.6.1、gs-usb0.3.1、libusb-package1.0.30.1。matplotlib/pyserial/Tkは既存Pythonから利用。再作成時は既存依存の有無も確認する。

```powershell
python -m venv --system-site-packages .local/firmware/can-viewer-venv
.local/firmware/can-viewer-venv/Scripts/python.exe -m pip install python-can==4.6.1 gs-usb==0.3.1 libusb-package==1.0.30.1
python -m unittest discover -s tools/odom -p test_sensor_v2.py
```

## 直進・横流れ・回頭の切り分け

`python3 tools/odom/motion_components.py decoded.jsonl` で有効なF405融合pose（0x304）を解析する。試験の範囲は `--start-us` と `--end-us` でcapture_usを指定する。設置基準や地図照合で測った「開始時の機体前方方位 − コース方位」があれば `--initial-heading-error-deg 2.0` のように与える。左回り正。指定しなければ初期機体軸からの横ずれだけを求める。boot、frame epoch、設定版、欠番、無効pose、50 ms超の間隔で分割し、再開区間に開始時の方位基準を引き継がない。

3輪の名目幾何では前進=(左+右)/2、輪による回頭=(右−左)/輪間隔、左向き移動=横輪移動−横輪の前後オフセット×回頭（各輪は機体座標へ符号変換後）。実配信の融合poseではジャイロで回頭を求め、横輪の回頭成分もその角度で取り除く。解析位置はF405のオドメトリ基準点。別の機体基準点で評価するときは、その点までの固定TFを姿勢ごとに適用する。

各取得区間のSE(2)差分から機体の前後・左右の符号付き移動と回頭を復元する（区間内は一定ツイスト）。コース左方向への寄与は、前進量を開始時の方位誤差で投影した分、走行中に向きが変わってその投影が変化した分、機体の横移動を投影した分に分ける。和が終点の横ずれ。左右に往復すると正味値は相殺するので `peak_abs_left_m` も確認する。動きの原因となる車輪滑りやセンサー誤差まで、この分解だけで同定することはできない。

### 同一PCでのLiDAR・F405同時収録

ROS 2の /scan が動作しているPCで、F405のセンサーCANに接続したSLCANと python-can、pyserial を使用する。PORTはCANableの永続デバイスパスを指定する。

```bash
python3 tools/odom/capture_scan_pose.py --port "$PORT" --seconds 30 --output .local/scan-pose/run01
```

既存ベンチのOD2購読を使い、can/ にCAN生フレーム・復号結果・統計、scans.jsonl にLaserScanの全フィールドをCDRのBase64で記録する。読み戻しは rclpy.serialization.deserialize_message(base64.b64decode(row['cdr_b64']), LaserScan)。CANの decoded.jsonl の host_s（最終フラグメント受信秒）とスキャンの host_perf_ns（コールバック開始ns）は同じPCのperf_counter基準。各スキャンにはROS現在時刻を挟むホスト時刻、元のheader時刻とビーム間隔も保持する。summary.jsonの重複件数はCAN姿勢の最初と最後の受信の間に届いたスキャン数。途中欠落はCAN統計と受信列で確認する。記録だけではセンサー時計の絶対オフセットは定まらない。

同じ平らな壁面が発進前と停止後に見える収録では、両方の静止区間の壁法線を使って、F405から独立に旋回角を比較できる。窓は最初の0x304受信からの秒、角度範囲はLaserScan座標系でその壁面だけを囲む度数。上下反転した水平LiDARは --laser-z-sign -1、正立は1。下の数値は引数の例で、実際のログの停止時刻と壁の見える角度を使う。

```bash
python3 tools/odom/wall_turn.py .local/scan-pose/run01 --before 1 3 --after 17 19 --before-sector -25 25 --after-sector -10 40 --laser-z-sign -1
```

各走査で幅0.5 m以上の壁に直線を当て、短い手前の物体を外れ値として除く。両停止区間それぞれ5走査以上を使用し、壁法線の全幅も出力する。error_degはF405の相対方位変化から壁の相対方位変化を引いた値（左回り正、±180度で折り返し）。同じ側から同じ壁面を見ること。別の壁面の選択、壁の反り、LiDARのロール・ピッチ変化による系統差は角度誤差に含まれる。姿勢リセットや欠番をまたぐ収録は評価しない。

発進ジグから材別の地図補正を求める場合は、同じ同時収録に対して以下の2段を使う。1段目はROS 2・NumPy環境、2段目は既存のUSD・SciPy対応シム解析環境で動く。GPUとシムの起動は不要。以下の座標はテストデータの例。現地では地図上のジグ姿勢と、F405基準でのレーザー取付TFを入力する。水平走査を仮定し、上下反転は1段目の符号で指定する。

```bash
python3 tools/odom/stationary_scans.py RUN stop.npz --window 1 3 --laser-z-sign -1
python3 simulation/isaac_sim/nav2/survey_timber.py stop.npz --bay Bay1 --jig .5 2.481 5.72958 --mount .275 0 0 > survey.json
```

有効・連続したF405姿勢で挟まれた静止区間から、異なるヘッダー時刻の走査を使う。ビーム角と本数はLaserScanの値を保持し、観測できた材だけを補正する。出力はcompetition_speed_replay.py の --mapped-faces --saved-survey survey.json で再利用できる。

既知の平面性を持つ広い壁を静止観測した別収録があれば、fit_range_bias.py WALL.npz --wall-sector MIN_DEG MAX_DEG（simulation/isaac_sim/nav2/）で定数の測距偏りを試算できる。角度範囲はstationary_scans.pyの上下反転適用後、同じ壁の面だけを指定する。壁までの距離と法線も同時に推定する。JSON出力を survey_timber.py --range-calibration FILE で適用すると、その補正値が材別測量とともに保存され、competition_speed_replay.py --saved-survey FILE でも走行スキャンに適用される。距離と偏りを分離できない狭い角度域はエラーになる。壁の反りは測距偏りと混同されるため、面の平面性は別途確認する。

走行中に見えた部材と方位観測の間隔を調べる場合は、下記の順で収録を処理する。位置・角度は例。--jig は最初の有効F405姿勢での地図上の機体姿勢、--mount はその機体座標でのレーザー光学前方軸のTF。first-pose-receipt-lag-ms は先頭F405の取得からホスト受信までの時間、clock-rate-ppm はF405時計からホスト時計への換算倍率のppm偏差。実測していない値を使う場合は時刻仮定を変えた感度試験として扱う。

```bash
python3 tools/odom/prepare_route_capture.py RUN route.npz --jig 1.4 1 90 --mount .275 0 0 --laser-z-sign -1 --first-pose-receipt-lag-ms 3
python3 simulation/isaac_sim/nav2/route_timber.py route.npz --only West Bay3_South Bay2_South Bay2_West --trace
```

F405姿勢の校正値を試す場合は1段目に `--f405-yaw-lead-ms`（方位の実効遅れ、ms）と `--f405-distance-gain`（並進距離の実測倍率）を指定する。既定は0 msと1倍。方位補償には全姿勢の有効な `yaw_degps` が必要。先頭姿勢を基準に方位差とJ4の200 mmオフセットによる横変位を補正してから走査を歪み補正する。NPZの `f405_yaw_lead_ms` と `f405_distance_gain` に使用値を保存する。時計換算の `--first-pose-receipt-lag-ms` は別途指定する。

出発ジグの地図姿勢と終端壁の位置が既知なら、走行収録から距離倍率を求められる。例えば地図の x=22 m にある壁を最後の有効走査で観測し、歪み補正後のレーザー方位35～75°にその面だけが写る場合、次を実行する。

```bash
python3 simulation/isaac_sim/nav2/calibrate_distance.py route.npz --surveyed-wall 0 22 --wall-sector-deg 35 75
```

壁の指定は地図上の単位法線の方位（+Xから反時計回りの度）と、地図原点からの符号付き法線距離（m）。例の数値は実際の測量値とビーム範囲に置き換える。法線方向に1 m以上移動した走行を使う。出力の `distance_gain` は入力収録に適用済みの倍率を含む絶対値で、別走行の `--f405-distance-gain` にそのまま渡す。`wall_residual_mad_mm` は選択した反射点の面法線方向のばらつきで、壁位置やジグの測量誤差は別に残る。

走査先頭のROS時刻を同時記録のROS/ホスト時刻で変換し、各ビームの時刻でF405姿勢を補間して走査終了時に歪み補正する。受信窓の端で姿勢が不足する走査数はNPZのskippedに残す。CAN欠落や姿勢リセットのあるログは連続区間ごとに切り分ける。2段目のtraceは各時刻に実際に使った面と方位観測の成否、max_heading_gap_sは記録端を含む最長の方位観測間隔。材別測量のJSONも --saved-survey で使用できる。測距補正を含むときは1段目にも同じ --range-calibration を指定する。位置の真値を含まない実走収録で得られる指標は観測の可用性まで。

測量地図を使う場合、走行NPZの `edges` は地図座標の線分（各行 x0, y0, x1, y1、m）、`face_names` は線分ごとの物理面名（例 `West/east`）。同じ材の別の側面には別の名前を付ける。`route_timber.py route.npz --ekf --survey-seams --trace` で、同名の面が正確に端点を共有し、折れ角が0.5度以内のときに継ぎ目をまたいで照合できる。各ビームの残差は当たった線分の法線で計算する。分岐、すき間、照合候補外の線分で区切り、`--only` による候補選択も適用する。

独立基準の `--reference-csv` と `--trace` を併用すると、最大誤差時と最初の20 mm超過時の `axis_matches` に、地図X/Y各軸に近い法線（絶対成分0.9以上）を持つ面の名前、走査取得時刻、補正利用可能時刻が出る。各時刻はホスト秒。`previous` は採点時までに届いた最後の補正、`following` は次に届く補正で、該当する走査がない側はnull。

近距離と遠距離で偏りが違う場合、独立した既知距離の壁で得た `measure_wall_returns.py` の `radial_bias_mm` をそれぞれ1000で割ってmにする。校正JSONの `range_bias_m` に近距離の偏り、`range_split_m` に切替距離、`far_range_bias_m` に遠距離の偏りを入れる。生の斜距離が切替距離を超えたビームから遠距離の偏りを引く。静止測量・走行再生の両方に同じJSONを指定する。一定値の校正JSONは従来どおり使える。

ホスト側の受信遅延を調べる場合、raw-can.jsonl の受信行は read_start_host_s（読み出し呼出し直前）と host_s（復帰直後）を持つ。between_reads_s は直前の読み出し復帰から今回の呼出しまでで、途中のログ処理・購読送信・OSによる待ちを含む。空読みも含む全呼出しの最大間隔と最大呼出し時間は summary.json の max_between_reads_s と max_read_duration_s。decoded.jsonl の first_fragment_host_s と host_s の差はホストから見た分割フレームの組立時間。取得から最初のフラグメントまでの時間には別途センサーとホストの時計対応が必要。これらの追加項目は新しい収録から利用できる。

旧収録からも、同一世代の先行観測より配送がどれだけ遅くなったかを arrival_delay_bounds.py decoded.jsonl で調べられる。取得間隔Δcとホスト受信間隔Δhは秒。F405時計が連続し、ホスト経過時間がF405経過時間の (1 + rate_bound_ppm × 10⁻⁶) 倍以下なら、後着サンプルの取得→ホスト受信の遅延は少なくとも Δh − Δc × (1 + rate_bound_ppm × 10⁻⁶)。--window-s（既定1秒）内の過去サンプルから最も強い非負の下限を選ぶ。--rate-bound-ppm の既定1000は解析仮定。上限や絶対時計オフセットは推定しない。

Teensy出力禁止USBモニタの開発版dev.5以降で tools/usb/teensy_monitor.py が保存したログは arrival_delay_bounds.py USB_LOG.jsonl --usb-monitor で解析する。同じサンプルが複数回表示された場合は最初のfreshなホスト受信だけを使う。ここで求めるのはF405取得からUSBホストでの読取りまでの遅延の下限であり、CAN直収録とは経路が異なる。

静止した木枠の2〜4 m測距を調べるときは、各設置位置でLiDAR原点から面への垂直距離と、LaserScan座標での最近点方位を別に測る。木枠だけを覆う角度範囲を選び、例えば python3 tools/odom/measure_wall_returns.py CAPTURE/scans.jsonl --distance-m 3 --normal-deg 0 --sector-deg -3 3 で採点する。角度ごとの予測斜距離に対する有効反射の平均誤差・標準偏差・絶対誤差95%点、無効ビーム率、対象範囲の全反射が欠けた連続走査数を表示する。走査自体の受信抜けはmax_inter_scan_sで別途確認する。設置距離・面の傾き・途中の遮蔽物も残差に入る。

同じ収録で木枠面への入射角による劣化を調べる場合は、measure_wall_returns.py に `--incidence-edges-deg 45 60 75` などを追加する。入射角は測量した面の法線と各ビームのなす角の絶対値で、0°は正面。各区間の全ビーム数・有効反射数・欠測率・斜距離の偏りと標準偏差を表示する。ビームが入らなかった区間の欠測率はnull。距離依存と区別するには、斜距離の近い収録間で結果を比較する。 木枠の15〜30°を距離別に比較するときは、同じコマンドに `--incidence-edges-deg 15 30 --range-edges-m 1 2 3 4` を指定する。`range_incidence_bins` の距離は測量した面から計算する予測斜距離（m）で、反射が欠けたビームも該当セルの分母に入る。区間の下限を含み、上限を含まない。最終距離区間の上限はnull。各距離・角度セルの `scans_without_returns` は対象ビームすべてが無効だった走査数、`longest_empty_run_scans` はそれが連続した最長走査数。対象ビームがないセルではどちらもnull。収録されなかった走査はこの連続数に含まれない。対象面だけが占める角度範囲を各設置で選ぶ。

出発ジグの方位を外部基準で確認するには、機体に固定した2点A/Bを地図座標で同時測定し、置き直すたびに別の placement を付ける。CSV列は placement,marker,host_s,map_x_m,map_y_m。1フレームにつき同じ placement と host_s のA行・B行を1組にする。各設置が静止している時間を使い、A/Bの順序をそろえる。

```bash
python3 tools/odom/check_jig_heading.py jig_markers.csv --baseline-m .5 --point-bound-mm .10 --target-deg 90 --marker-axis-deg 0 --axis-bound-deg .02
```

数値は例。baseline は水平面へ投影した2点間距離、marker-axis は車体+Xを基準とするA→B方位、target は地図上の車体目標方位（反時計回りの度）。point-bound は各点の水平位置誤差の上限で、標準偏差とは区別する。axis-bound にはマーカー軸と車体軸の校正、外部測定系とフィールド方位の整合を含める。独立に確認できた上限を使用する。

出力は設置ごとの符号付き方位差、全フレーム中の最大絶対差とその測定誤差を含む上下限、および設置間の平均方位差の最大値。全設置で上限が0.1°以内なら within、下限が0.1°を超えた設置があれば exceeds、それ以外は unresolved。例えば基線500 mm・各点0.10 mm・軸校正0.02°では角度誤差上限が約0.043°となる。判定は測定した設置に限る。

同じ測定から車体中心の半径5 mmも判定するには、例えば上のコマンドに `--target-xy-m 3 4 --midpoint-xy-m .18 -.12 --center-setup-bound-mm .4` を追加する。最初は目標中心の地図XY、次は車体中心からA/B中点への車体座標XY（前・左を正とするm）。最後は、その取付位置の校正と目標座標への位置合わせに残る水平誤差の合計上限（mm）。フィールドへの外部基準のずれは測定位置における上限で評価する。 各設置の `center.mean_signed_map_xy_mm` は、測った車体中心から目標中心を引いた地図X/Yの平均偏差（mm）。公称位置を初期推定値に使った場合の「推定−真値」とは逆符号になる。繰り返しフレームで共通の測定誤差は残るため、半径の判定には同じ `center_bound_mm` を使う。

中心推定は測定したA/Bの中点から、測定方位で回した取付ベクトルを引く。中心誤差上限には各点の水平位置誤差上限、取付・位置合わせの上限、方位不確かさで取付ベクトルが描く弦長を加算する。各設置の `center` が中心の判定、`pose_status` が中心と方位を合わせた全設置の判定、従来の `status` は方位だけの判定。

## 通路の幅と中心線の静止測量

両側の壁が見える場所で stationary_scans.py の静止NPZを作る。独立した外部測量から、その設置での車体中心と方位を --jig に指定する。例は地図Y方向の公称0 mと5 mの側壁を、通路に沿って停止した車体から測る場合。

```bash
python3 tools/odom/survey_corridor.py stop.npz --jig 10.725 2.5 0 --mount .275 0 0 --normal-deg 90 --wall-offsets-m 0 5
```

--normal-deg は地図+Xからの反時計回り角度。--wall-offsets-m は各壁の地図上の法線座標を小さい順に指定する。既存の距離校正を適用するときは --range-calibration FILE を加える。既定では各公称壁から±0.12 m以内、面法線から12°以内の反射を選び、両壁で各12本以上が得られた走査の中央値から width_m と center_offset_m を求める。両壁を同時観測した走査が5件未満なら推定を打ち切る。laser_map_xy_m は測量位置、center_mad_mm は有効走査間のばらつき。地図原点への位置合わせ誤差は別途評価する。

中心線の曲がりを調べるには長手方向の複数地点で繰り返し、地図を作るのに使わなかった地点でも照合する。共通の座標原点のずれは同じ測定系による照合で相殺されるため、フィールド基準に結び付いた点を別に確認する。

各地点の `survey_corridor.py` の標準出力をJSONに保存する。同じ地図座標系・法線方向・測距補正を使って、左右の壁の法線座標を別々に補間する。下の例で `nominal.npz` は元の地図線分 `edges` と物理面名 `face_names` を含み、`wall0/face`、`wall2/face` は平行な公称壁の低座標側、高座標側の名前。実際の面名に置き換える。

```bash
python3 tools/odom/build_corridor_map.py nominal.npz measured.npz \
  --faces wall0/face wall2/face --stations start.json middle.json end.json \
  --check check_a.json check_b.json
python3 simulation/isaac_sim/nav2/route_timber.py route.npz --face-map measured.npz \
  --survey-seams --ekf --range-max 4 --trace
```

`--check` の地点は補間に使わず、地図の法線座標からその地点での測量値を引いた左右それぞれの残差をmmで返す。測量範囲内の別収録を指定する。壁端までを測れなかった場合、最初・最後の測量位置の外側には最寄りの測量値を使う。公称壁に接する他部材の端点は接続を保つように移動する。出力は地図専用NPZで、複数の走行で再利用できる。`--range-max` には現場で有効性を確認した測距上限を指定する。

測量地図生成時のJSONの `intervals` は、隣り合う地図作成地点ごとに、内部の確認地点数、確認点を挟まない最長区間の始点・終点・長さ、観測された最大絶対残差の壁側・場所・符号付き残差を返す。残差は確認地点での値で、地点間の壁形状をどこまで調べたかは区間長と併せて読む。残差の大きい確認地点を地図作成に採用した後は、別の地点で再照合する。

各確認地点の `width_error_mm` は地図の通路幅から左右の測量面間距離を引いた値、`center_error_mm` は両面の中点の法線座標について同じ差を取った値。正負は壁単独の残差と同じく地図−測量。片側の壁のずれを調べるときは、幅と中心に加えて `low_error_mm`、`high_error_mm` を個別に読む。

独立基準の時刻で採点する `--at-reference-times` は、50 msを超えるF405取得間隔で予測用の姿勢履歴を切る。復帰直後の1フレームでは、そのフレームに有効な車体速度・角速度があれば等速旋回で予測する。姿勢だけを保存した旧NPZでは次フレームまで最新姿勢を使う。F405取得から100 msを超えた照会は採点対象外となるため、採点サンプル数と最大採点間隔も確認する。 ログ変換では、短欠測を許可しても、取得間隔50 ms超をまたぐ走査や、その空白内の瞬時走査を除外する。NPZの skipped_odom_gap はその走査数。独立基準による採点の skipped_queries は、取得時刻が未来、姿勢が期限切れ、基準位置の補間不可の各件数を示す。

走行中の車体中心を直接採点するには、同時露光した外部マーカーA/Bを同じホスト時刻・地図座標系のCSV（`host_s,marker,map_x_m,map_y_m`、1点1行）に記録する。例のA/Bは車体座標でそれぞれ (−0.07, −0.12) m と (0.43, −0.12) m。各同時ペアから外部方位を求め、マーカー中点から車体中心に戻す。機体推定の方位はこの基準位置の計算に使わない。

```bash
python3 simulation/isaac_sim/nav2/route_timber.py route.npz --ekf \
  --reference-csv pair.csv --reference-pair-xy -.07 -.12 .43 -.12 \
  --at-reference-times --reference-bounds .5 .5 4.3 --pair-setup-bounds .4 .02
```

この例の仮定はマーカーごとの水平位置上限0.5 mm、時計同期ずれ上限0.5 ms、車体中心の速度上限4.3 m/s、マーカー中点の取付・地図登録の合計上限0.4 mm、A→B方向の取付誤差上限0.02度。A/Bの水平間隔は校正済みとし、各数値を実際の測定値に置き換える。片側だけの時刻は `incomplete_pair_times` に数え、同時ペアの基準点から除く。`sampled_center_bounds` は採点できた時刻での最大誤差の範囲を示す。走行中の評価では `scored` と `max_scored_spacing_including_edges_s` も確認する。

外部トラッカーの時計がホストと異なる場合、基準CSVの時刻列に露光時の `tracker_s` を入れ、上の採点コマンドに `--reference-sync-csv sync.csv --reference-rate-bound-ppm 100` を追加できる。同期CSVは同じイベントを両時計で捉えた `tracker_s,host_before_s,host_after_s` を取得順に記録する。ホストの2値はイベントが起きた時刻を確実に挟む下限・上限で、`odom_host_capture` と同じ単調時計の秒。受信した時刻だけでは露光の下限を決められない。トラッカーの時計がリセットされた場合は区間を分ける。

100 ppmは例で、対象区間での `|ホスト経過秒/トラッカー経過秒 − 1|` の上限を指定する。各同期イベントから許される時刻区間をレート上限で広げて重ね、その中点を採点に使う。`reference.clock_mapping` に同期イベント数、全基準時刻での換算不確かさの最大値、同期イベント列の外側で換算した時刻数を返す。`--reference-bounds` の第2値はこの方式では**追加**の時刻誤差上限（ms）。露光タイムスタンプの量子化や未補正遅延など、同期区間に含めていない誤差をここに指定する。換算と追加誤差を合算した値を採点に使う。

木枠再生の少数反射比較には --pair-sparse-scans を追加する。直前50 ms以内の有効走査と同一線分の端点を組にし、壁面法線方向の位置観測を作る。[偏り・欠測を含むシム比較](../../output/sim-review/localization-paired-scans.md)

木枠再生の --ekf --trace は、各走査の updates に採用した面名、単走査法線・2走査法線・方位の種別、観測残差 innovation と観測標準偏差 sigma（法線はm、方位はrad）、その観測による地図姿勢の更新量 delta_map（x m、y m、yaw rad）を出す。同一走査の delta_map の合計がEKFの姿勢補正になる。

### 静止収録から木枠面の距離偏りを補正する

測量した面だけが写る静止区間を、走行NPZの地図と同じ物理面名で指定する。距離はLiDAR原点から面までの垂直距離、法線と照合セクターはLaserScan座標での角度。下の入力例の数値は仮値。pathはmanifestからの相対位置。1面を複数の設置位置で収録した場合は同じfaceの行を追加する。

    {
      "incidence_band_deg": [15, 30],
      "base_calibration": {"range_correction_m": 0.0},
      "captures": [
        {"face":"West/east","path":"station1/scans.jsonl","distance_m":0.8,"normal_deg":0,"sector_deg":[17,27]}
      ]
    }

    python3 tools/odom/fit_face_range_profile.py stations.json > face-profile.json
    python3 simulation/isaac_sim/nav2/route_timber.py route.npz --face-range-profile face-profile.json --ekf --trace

base_calibration は走行NPZ作成時のレンジ補正とそろえる。分割補正ならrange_split_mとfar_range_correction_mも指定する。fitでは各ビームの生測距からこの補正を先に引き、測量面からの予測斜距離との差を面ごとに有効反射本数で平均する。出力はm。再生時は現在の推定姿勢から見た最初の地図面に限り、指定した入射角帯（下限含む、上限除く）で残差補正を引く。面名やベース補正の不一致はエラーになる。未登録の面の補正はゼロ。距離や角度による帯域内変動はこのモデルでは平均化される。[シムでの校正・走行比較](../../output/sim-review/localization-static-faces.md)
