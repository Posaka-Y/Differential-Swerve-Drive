# 機体とセンサーのTF引継ぎ

2026-11-23。既存の足回りURDFを使い、地図上で機体中心を求めるための座標系、TFの担当、実測する取付値をまとめる。既存URDFのルートから機体中心までのオフセットは、全体モデルの操舵軸3点から確定した。LiDARのスキャン原点は移設後の取付値を照合中。[機体中心とLiDARのTF正本](../control/ROBOT_TRANSFORMS.md)

## TFツリーと配信担当

```text
course
└── odom                         コース地図と局所ODOMの位置合わせ
    └── base_link                機体中心の局所位置・方位
        ├── laser                Hokuyoの測距原点
        ├── IMUリンク            リンク名はURDF照合時に確定
        └── urdf_base_link       既存URDFのCADルートに対応
            └── 足回りリンク群   既存URDFの親子関係と関節名を使用
```

`base_link` は車体の運動学上の中心を原点とし、+X前、+Y左、+Z上。位置はm、角度はradで扱い、表や試験ログでは必要に応じてmmと°を併記する。試験コースの `course` が既存設計の `map` に相当する。今回の部分地図では右壁に平行な方向を+X、床マーク位置でのLiDAR測距原点を `(0, 0)` とした。

| 親 → 子 | 配信担当の設計 | 入力と現状 |
|---|---|---|
| `course → odom` | `swerve_course_localizer` | LiDARで観測した地図上の姿勢と、同時刻のF405姿勢を対応付ける。今回の初期値はローカルファイルに保存済み。 |
| `odom → base_link` | `swerve_odom_bridge` | 中央V2経由のF405 `ODOM_STATE`（CAN `0x304`）。位置・方位はF405の起動、座標、設定の世代に結び付く。 |
| `base_link → laser` | 取付値を確定後、URDFの固定ジョイントを `robot_state_publisher` で配信するか、既存の静的TF設定を使う | LiDAR正面と機体正面の一致はユーザー確認済み。取付並進とroll・pitchは要照合。 |
| `base_link → IMUリンク` | 車体記述で固定TFを配信 | 取付位置とセンサー3軸から機体座標への回転は要照合。 |
| `base_link → urdf_base_link` | `robot_static.launch.py` | CADルートから機体中心への正本値を反転。xyzは `(+0.162025, +0.093545, +0.055000)` m、rpyはゼロ。 |
| 足回りの各親子リンク | 既存URDF + `robot_state_publisher` | 固定ジョイントは `/tf_static`、関節は `/joint_states` の時刻付き位置から `/tf` へ。実機の単位・符号・ゼロ対応は照合する。 |

各親子TFに配信者を一つ割り当てる。LiDAR固定ジョイントをURDFに取り込む場合は、その辺の配信を `robot_state_publisher` にまとめる。この端末で今回のROSノード一覧に現れたのは `/urg_node2`。表は統合時の担当であり、実機のTFツリー全体は未照合。推定・配信の実装状況は既存の設計書に従う。[自己位置推定の座標系とノード構成](LOCALIZATION_FRAMEWORK.md#2-座標系) · [ROS 2の入出力とTF](ROS2_LOCALIZATION_AND_TRAJECTORY.md#ros側の責務)

## 既存URDFとの照合

全体モデルの履歴には、開発PCの `Desktop/URDF/differential_swerve_description` にある2026-10-28書き出しが記録されている。ルートは `base_link`、22リンク・21 continuousジョイントと記録されている。mini PCではプロジェクトのURDF本体を確認できていないため、最新のルート姿勢、ジョイントの `origin xyz/rpy`、`axis xyz` は開発PCの正本で照合する。[全体URDFの書き出し履歴](../../PROGRESS.md#2026-10-28全体urdf差動連動ビューアーlinuxへの受け渡し)

1. 既存URDFを接続する際は、CADルートの名前を `urdf_base_link` に変更し、直下のジョイントの親名を合わせる。制御とF405の `base_link` は機体中心を表す。固定ジョイントをURDF側に持たせる構成を選ぶ場合は、その辺の静的配信をURDF側へ一本化する。
2. 駆動ID1〜3とURDFのステア・駆動輪関節の対応を確認する。ビューアーで確認した対応は `steering1/wheel1`、`steering2/wheel2`、`steering3/wheel3`。実機から表示へ渡す値は舵の機械原点、取付角、回転軸の向きと合わせ、関節角度radとして表す。
3. F405の3輪は `base_link` の前方にある。既存の配置設計値を制御座標に直すと、J6左縦輪は `(x, y) = (193, +80) mm`、J5右縦輪は `(193, −80) mm`、J4横輪は `(200, 0) mm`。これはCAD照合用の設計値で、URDFの `z/rpy` または実測値は別途確認する。[ODOM輪の寸法と軸対応](../control/ODOMETRY_GEOMETRY.md)

## 固定TFの採寸表

| 子フレームの基準点 | `base_link` からの前後・左右・高さ | 回転と確認方法 |
|---|---|---|
| LiDARの測距原点 | `x, y, z` 未実測。前・左・上を正として採寸する。 | yawは0°の取付をユーザー確認。既知位置の前方・側方の物体をスキャンし、roll・pitchを含む実装値と照合する。 |
| IMUのセンサー原点 | `x, y, z` 未実測。基板端よりセンサーチップ位置を基準にする。 | 取付基準に対する既存の軸情報を使い、静止時の重力と既知方向の旋回で3軸を照合する。現行の融合yawを使う系統は、同じジャイロを独立観測として重複投入しない。 |

LiDARオフセットはケース外形の中心と測距原点が異なる場合を含めて測る。寸法と符号を記録したら、静止状態で `course → odom → base_link → laser` をつないで確認する。[Hokuyoの設定](HOKUYO_LIDAR_SETUP.md) · [IMUの取付と軸情報](../control/ODOMETRY_GEOMETRY.md#imuの初版方針)

`robot_static.launch.py` はスキャン原点の `laser_x/y/z` と `laser_roll/pitch/yaw` をm・radで明示入力する。CADのXYと水平取付を仮定した静止プレビューは次の値でTFを照合済み。移設後のスキャン原点のXYと姿勢を確認した値を実機設定に使う。

```sh
ros2 launch swerve_localization robot_static.launch.py \
  laser_x:=-0.000080 laser_y:=-0.267845 laser_z:=0.051500 \
  laser_roll:=0 laser_pitch:=0 laser_yaw:=0
```

## 地図始点と機体中心の求め方

`T_A_B` は座標系Bの点を座標系Aへ変換するTFとする。地図照合がLiDAR姿勢を返す場合、同時刻の機体中心と `course → odom` は次の順に求める。

```text
T_course_base_link = T_course_laser × inverse(T_base_link_laser)
T_course_odom      = T_course_base_link × inverse(T_odom_base_link)
```

床マークを初期姿勢として、試験の前後・横変位とF405の融合方位変化はゼロから始める。コースX軸に対する発進方位は地図側の初期角として保持する。F405のファーム原点やIMUバイアスは、この試験座標の設定と独立して扱う。F405の `boot / frame_epoch / config_revision` が変わったときは、床マークか地図照合で再初期化する。

今回の地図と始点の関連ファイルは `.local/odom-tests/` の長距離試験始点記録にある。`map-start-pose.json` はLiDARの地図上の姿勢、`evaluation-origin.json` は走行評価のゼロ、`map-center-start-provisional.json` はCAD由来の取付候補から算出した機体中心姿勢と `course → odom` の初期値を持つ。移動中の照合では、スキャン取得時刻のTFを使用し、静止と既知方向への直進・旋回で座標の向きを検証する。
