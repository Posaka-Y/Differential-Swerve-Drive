# ROS 2 自己位置推定とXY軌跡表示

2026-11-20。表示原点、ROS座標、データ接続の設計。現在はHokuyoの /scan と記録済みODOMの /odom/replay を検証済み。ライブODOM、LiDAR取付TF、地図照合は実装待ち。

## XYビューア

始動位置を表示上の (0, 0) にする。試験開始後の最初の有効な車体姿勢を p0 とし、各点を (x − p0.x, y − p0.y) で描く。座標系の向きを保ち、XYはmで等縮尺。車体方位は同じ座標系のyawを使う。このオフセットはROSメッセージ、TF、地図、ファームの原点へ伝えない。

- 試験座標を選ぶ場合は、始動時の車体方位を使って表示だけを回転する。今回のY往復では前方が+Y、右が+X。試験中はこの向きを固定し、地図やスキャンも重ねる場合は共通の表示変換を適用する。ROS座標の表示も選べる設計とする。
- 原点はセッション単位で保持する。再生は元ログの開始点、ライブは試験開始時に固定し、画面を再読み込みしても読み戻す。
- 将来 map 表示を選んだ場合、地図、スキャン、軌跡に同じ表示オフセットを適用する。地図上の絶対XYも表示できる。
- ODOMと地図補正後の軌跡を比較する際は、比較用の固定座標系に両方を揃え、共通の始動原点を使う。ODOMの軌跡は比較開始時の map–odom 変換を固定して表示し、時変の地図補正を適用した推定軌跡との差が見えるようにする。

AMCL再生の比較には [座標ビューアー](../../tools/linux/trajectory_viewer.html) をブラウザで開き、同じ走行を再生したJSONLをまとめて選ぶ。各行は共通時刻 `host_s` と、コース座標の `odom`・`amcl` の `[x_m,y_m,yaw_rad]` を含む。等縮尺のXY、各系列の始点を基準にした横変位、同時刻の座標と方位を表示する。データはブラウザ内で読む。

## ROS側の責務

TFは [REP 105](https://raw.githubusercontent.com/ros-infrastructure/rep/master/rep-0105.rst) に沿って map → odom → base_link → laser とする。車体は機体中心、+X前、+Y左、+Z上。各TFは表の担当が一つだけ配信する。

| 入力・TF | 担当と契約 |
|---|---|
| /scan | 公式 urg_node2 の sensor_msgs/msg/LaserScan。frameは laser。 |
| /odom/wheel（予定） | ROSブリッジがF405の ODOM_STATE を nav_msgs/msg/Odometry に変換。poseは odom、twistは base_link、SI単位。F405の推定は車輪とジャイロを含むため、同じジャイロを独立観測として二重に使わない。 |
| odom → base_link（予定） | 初期はF405のROSブリッジ。ローカル推定器の導入時は配信担当を切り替える。局所姿勢の連続性を担当。 |
| base_link → laser（予定） | 車体記述または静的TF。取付位置・姿勢は実測し、正面・左右の既知位置の物体で検証する。 |
| map → odom（予定） | SLAMまたは地図照合器の一方。地図補正を担当。再局在による不連続は軌跡に区切りを表示する。 |
| /odom/replay | 実装済みの記録再生。専用フレームと相対時刻を使用し、ライブTF・融合入力と区別する。 |

共分散を評価するまではODOMを観測・比較に使う。既存の再生bagの共分散は表示用の仮値。融合入力を有効にする際は接地ログで推定精度と観測間の相関を確認する。

## 時刻・世代と入出力

- ライブのROSアダプタは、中央USBを所有する既存プロセスからデコード済みODOMを受け取る。上限付きの非同期経路で最新データを受け、ROS側の処理待ちを駆動ループに返さない。
- F405の取得時計をmini PCのROS時刻に対応づける。元の capture_us、ホスト受信時刻、boot、frame epoch、config revision、sequence、validityを診断・記録に残す。時刻対応の誤差が未評価の間、受信時刻での重ね合わせは診断用途に限る。
- LiDARは LaserScan の取得時刻でTFを引く。許容時刻差は実測速度と位置誤差の予算から決める。走査中の移動による歪みが大きい場合は time_increment と姿勢履歴を使う。
- 取得時刻の巻き戻り、欠測、無効、TF未取得、世代変更では軌跡を区切り、表示上で状態を示す。F405原点リセット後は、停止中の新セッションか、連続性を検証した再基準化を経て odom TFを再開する。

記録再生とライブは同じブラウザ描画に接続する。各系列は source、frame_id、session_id と原点を持ち、点は t_s（セッション内の秒）、x_m、y_m、yaw_rad、segment_id を持つ。ROS座標から表示原点を引く処理は共通描画側に置く。ROSの購読・時刻付きTF変換はmini PC側で行い、ブラウザはローカルHTTPで表示用データを受け取る。点を時刻順に描画し、segment_idをまたいで線を引かない。

## 実装・確認順

1. /odom/replay を共通描画につなぎ、現行往復ログの開始点と終点を照合する。欠測・世代切替で表示が区切れることを再生で確認する。
2. ライブODOMを分岐し、/scan、/odom/wheel、/tf、/tf_static を同じbagに記録する。停止・直進・旋回で、時刻差、軸の向き、取付TFを実測する。
3. 地図照合を導入し、同じ走行のODOMと補正後の軌跡を比較する。地図補正の不連続が局所ODOMには伝わらないことを確認する。

## ライブ軌跡

mini PC でコース用 ROS 環境を読み込み、走行時と同じ DDS ドメインでビューアーを起動する。

```bash
ROS_DOMAIN_ID=96 .local/ros2/run bash -c '
  source .local/ros2/course/install/local_setup.bash
  exec python tools/linux/trajectory_live.py --reference "$1"
' _ /path/to/map-center-start.json
```

ブラウザで [ライブ軌跡](http://127.0.0.1:8767/?live=1) を開く。走行ログの `--odom-monitor-udp 47812`、ROS ブリッジ、AMCL を使い、同じドメインの `/odom/wheel_state` と `/localization/amcl_pose` を購読する。参照 JSON の `course_from_odom` で F405 をコース座標へ変換し、AMCL の地図座標と重ねる。表示は毎秒4回更新し、各系列の最終受信からの経過時間を示す。AMCL は停止中に更新間隔が長くなる。ビューアーは購読と表示だけを行う。

### 地図上の試験原点

ライブ起動時に `--map-id <地図と座標系を識別する名前>` を付ける。同じ地図・同じ座標系のときは同じIDを使い、地図や座標系が変わったら別のIDにする。実機を床マークに合わせて停止させ、原点名を入力して「現在地を登録」を押す。そのときのAMCLの機体中心姿勢を、地図IDごとにこのブラウザへ保存する。同じブラウザとURLで再読み込みすると再選択できる。

原点を選ぶとXYに原点と方位が出る。前後・左右・方位差は現在の車体軸で表示し、正は前・左・左回り。F405の有効な速度が0.5秒以上、並進5 mm/s未満かつ回頭0.5°/s未満のとき、静止判定の開始以降に受信した30秒以内のAMCL姿勢を使う。停止後にAMCL更新が来ないときは、AMCLの比較用DDSドメインで `ros2 service call /request_nomotion_update std_srvs/srv/Empty '{}'` を実行すると、次のスキャンで更新を求められる。

まず手動で床マークへ戻し、表示残差を実測と照合する。足回りの直動・高速化試験の結果が揃ってから走行中のAMCLフィードバックを検討する。

## 保存ログからの地図生成

2026-11-24。［オフライン実装済み］25 mm・10 mmの既存候補を再現。入力の実測ログと取付値は `.local/` に、生成物は `output/localization/<作業ID>/` に置く。Python 3.10以上を使用する。走行スキャンを使う3コマンドにはNumPyが必要。既存のNumPy入り環境で実行できる。

| コマンド（`tools/linux/`） | 地図の作成方法 |
| --- | --- |
| `augment_course_map.py` | 発進・折返し前の静止スキャンで空き・占有を追加。比較再生から除外する採用スキャン時刻は `augmentation.json` に保存 |
| `drive_map.py` | 既存地図へ往路と復路の両方で支持されたセルを追加。解像度は入力地図を継承 |
| `resolution_map.py` | 静止測量の反射点を指定解像度で再投影し、往復ログから地図を拡張 |
| `wall_aligned_map.py` | 再投影に加え、右壁CSVから走行スキャンの横位置・yawを補正 |
| `merge_3m_map.py` | 同一グリッドの別地図から未観測セルを補完し、食い違う観測は基準地図の値を保持 |
| `export_map_overlay.py` | 地図と保存済み軌跡を自己完結型HTMLへ出力 |

先頭4コマンドは入力の `--seed`（地図YAML）、`--drive` と `--lidar`（JSONL）、`--calibration`（変換JSON）、`--output`（新規出力先）を明示する。地図は原点のyawがゼロで、占有0・未観測205・空き254のP5 PGM。変換JSONには `course_from_odom`（`x_m`、`y_m`、`yaw_rad`）、`body_center_to_laser`（`xyz_m`、`rpy_rad`）、`odom_generation`（記録済みODOMの世代欄と値）を含める。再投影と右壁補正には静止時の `laser_pose`（`x_m`、`y_m`、`yaw_rad`）と、`median_endpoints_m` を含む `--survey` のJSONが必要。取付roll・pitchはゼロの平面モデルを使用する。

```bash
python tools/linux/resolution_map.py \
  --seed .local/maps/reference/course-map.yaml \
  --drive .local/maps/training/drive.jsonl \
  --lidar .local/maps/training/lidar.jsonl \
  --calibration .local/maps/reference/calibration.json \
  --survey .local/maps/reference/survey.json \
  --resolution 0.010 \
  --output output/localization/YYYY-MM-DD_course-map/10mm
```

25 mmで作成するときは `--resolution 0.025` と別の出力先を指定する。右壁補正は同じ引数に `--wall-csv` を加える。CSV列は `run,direction,host_s,wall_y_error_mm,wall_angle_error_deg`、方向は `out` と `back`。走行IDは既定でdriveログの親ディレクトリ名、`--run-name` で指定できる。

合成は `merge_3m_map.py --baseline <基準YAML> --extension <拡張YAML> --output <新規出力先>`。重ね合わせは `export_map_overlay.py --map <地図YAML> --source-view <軌跡を埋め込んだHTML> --output <出力HTML>`。重ね合わせに `--calibration` を指定すると、JSONの `laser_pose` と `center_pose` を参照点として表示する。

走行点の配置ではF405取得時刻をホスト時刻へ近似変換し、LiDARログの受信時刻で姿勢を補間する。実測した取付と床基準による絶対精度の評価は別途行う。
