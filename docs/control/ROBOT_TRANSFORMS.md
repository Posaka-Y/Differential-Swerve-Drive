# TF・座標変換

## 2026-11-29 低位置・反転CAD（シム暫定値）

| 親座標 → センサー走査座標 | xyz (m) | roll, pitch, yaw (rad) |
| --- | --- | --- |
| 11月29日CADの車体中心 → laser | (0, −0.275, +0.006) | (π, 0, −π/2) |
| LiDAR正面を+Xとする走行座標の車体中心 → laser | (+0.275, 0, +0.006) | (π, 0, 0) |

接地シムの車体中心高33.8 mmから走査面は床上39.8 mm。反転でセンサー固有の正のビーム角は走行座標の右側を向く。大会シムおよび直動の `--lowered-lidar` はこの変換を使用する。直動の壁モデルは水平断面の局所平面で、上下方向の障害物や車体ピッチによる遮蔽は再現しない。11月24日の実ログは設計変更前の記録。実機の固定TF採用には、荷重時の走査面高、ピッチ、ドライバの角度順を現地で照合する。


## 2026-11-28版のIsaac Sim / ROS 2

11月28日のFusion出力 [URDF.urdf](../../exports/urdf/URDF_description/urdf/URDF.urdf) は、Ubuntu引き継ぎコミット `5ba8522` のURDFと同一。30リンク・29ジョイントを収録している。操舵軸3点のXY平均はルート `base_link` から1 µm未満で、`base_link` が機体中心のフレーム。車体リンク `139` はその子で、固定変換の xyz は `(0.162025, 0.093545, 0.055000)` m、rpy は `(1.570796, 0, 2.094395)` rad。

Isaac SimのROS 2ランナーは `dsd_sim/odom → dsd_sim/base_link` と可動ジョイントの姿勢を `/tf` に配信し、固定ジョイントは `/tf_static` に配信する。各リンク名と親子関係は11月28日版URDF、可動リンクの位置と姿勢はPhysXの実状態を使う。姿勢・時刻は `/dsd_sim/odom` と共有する。起動は [Isaac SimのROS 2手順](../../simulation/isaac_sim/README.md) を参照。

LiDARはこのURDFでは車体メッシュに含まれる。11月28日のCAD抽出で筐体原点は機体中心基準 `(-0.000080, -0.268215, -0.009000)` m。スキャン原点の取付座標は未確定で、`laser` と `imu_link` はURDFに単独リンクがないため、ランナーからの配信は保留する。

11月28日版のUSDでは、Hokuyoの光学窓・筐体背面から照合したスキャン正面はCADの−Yを向く。実機で使う「LiDAR正面＝走行座標の+X」に合わせるため、Isaac Simのキーボード操作は走行指令をCADの−90°へ変換する。

## 2026-10-28版の記録
対象は2026-10-28出力の全体URDFと、移設後の北陽電機 UTM-30LX。[LiDARのROS 2接続手順](../software/HOKUYO_LIDAR_SETUP.md)ではスキャン配信の `frame_id` は `laser`。

## 機体中心とLiDAR

現行URDFのルートは `base_link`。軸は +X が前、+Y が左、+Z が上。以下の `body_center` は資料上のフレーム名で、原点のXYを3つの操舵軸の平均位置、ZをFusion設計原点の高さとする。軸の向きは `base_link` とそろえる。オドメトリ実装で使う回転中心と取り付け座標は[オドメトリの寸法・軸対応](ODOMETRY_GEOMETRY.md)を参照。

| 親 → 子 | xyz (m) | rpy (rad) | 根拠 |
| --- | --- | --- | --- |
| `base_link` → `body_center` | `(-0.162025, -0.093545, -0.055000)` | `(0, 0, 0)` | 操舵軸のXYとFusion設計原点の高さ |
| `body_center` → LiDARのCAD原点 | `(-0.000080, -0.267845, +0.005000)` | `(0, 0, 0)` | **2026-10-28出力の旧配置** |
| `base_link` → LiDARのCAD原点 | `(-0.162104, -0.361390, -0.050000)` | `(0, 0, 0)` | **旧配置**。Fusion上の両原点の差 |
| `body_center` → LiDARのCAD原点 | `(-0.000080, -0.267845, -0.009000)` | `(0, 0, 0)` | **移設後**。旧配置から鉛直に14 mm下降として計算 |
| `base_link` → LiDARのCAD原点 | `(-0.162104, -0.361390, -0.064000)` | `(0, 0, 0)` | **移設後**。旧配置から鉛直に14 mm下降として計算 |
| `body_center` → LiDARのスキャンフレーム | Zの設計値は `+0.051500` m | 未確認 | CAD原点が筐体底面にあり、筐体が正立・水平という前提で、投光中心を使用。XYと向きは取り付けとドライバの座標軸を確認する |

旧配置の北陽電機 UTM-30LX のCAD原点は、機体中心から約 **右267.8 mm、上5.0 mm**。表の姿勢はCAD部品の座標軸を表す。

### 移設後のLiDAR高さ（底面地上高25 mm）

駆動輪3輪の外観メッシュをURDFのゼロ姿勢で配置すると、各輪の最下点は `base_link` の約88.8 mm下。平坦な床でこの点を接地面とすると、機体中心の地上高は約33.8 mmになる。実機の荷重時の機体高さは未確認。

| 高さの基準点 | 床からの高さ (mm) | 機体中心基準の Z (mm) | `base_link` 基準の Z (mm) |
| --- | ---: | ---: | ---: |
| LiDAR筐体の底面 | 25（実機の値） | −8.8 | −63.8 |
| 投光中心（筐体が正立・水平の場合） | 約85.5 | +51.7 | −3.3 |

投光中心は、外形図の寸法（受光中心52 mm、投受光中心差8.5 mm）から、底面より60.5 mm上と読んだ。旧CAD原点が筐体底面に一致する場合、14 mm下降後の底面地上高は設計上約24.8 mmで、実機の25 mmと約0.2 mm差。投光中心の設計上のZは機体中心基準で +51.5 mm、`base_link` 基準で −3.5 mm。現行URDF/XacroにはLiDAR用リンクがない。[北陽電機 UTM-30LX 外形図](https://www.hokuyo-aut.co.jp/p/plan/UTM-30LX%E5%A4%96%E5%BD%A2%E5%9B%B3_1770944037.jpg)

### 機体中心の算出

| 操舵ジョイント | `base_link` 基準の `origin xyz` (m) |
| --- | --- |
| `steering_link_1` | `(-0.395827, -0.228531, -0.054772)` |
| `steering_link_2` | `( 0.071778, -0.228531, -0.054772)` |
| `steering_link_3` | `(-0.162025,  0.176427, -0.054772)` |

XYの平均は `(-0.162025, -0.093545)` m（小数第6位丸め）。Fusionでの `base_link` の出力元は `battery assy v7:1+lipo v2:1` で、その原点のZは `+0.055000` m。Fusion設計原点と同じ高さを使うため、`body_center` のZは `base_link` 基準で `-0.055000` mとした。

機体中心の算出には2026-10-28のFusion出力を使用した。出力一式の所在は[全体URDFの作業記録](../../PROGRESS.md#2026-10-28全体urdf差動連動ビューアーlinuxへの受け渡し)を参照。参照ファイルは出力パッケージの `urdf/differential_swerve.urdf`、`config/FRAME_OVERRIDES.md` と、出力時の `debug/frame_model.json`、`debug/fusion_transforms.json`。

### 移設後のLiDAR TFを確認する

1. 最新のFusionデータまたは実測から、機体中心基準でスキャン原点の `xyz` と `rpy` を求める。センサ外形図のスキャナ回転中心と走査面を参照する。[`UTM-30LX` 外形図](https://www.hokuyo-aut.co.jp/search/single.php?serial=21#plan)
2. `LaserScan` を配信するトピックの `header.frame_id` を確認する。角度0はスキャンフレームの +X、正方向は +Z まわり。固定TFの子フレーム名をこのIDに合わせる。[ROS 2 `LaserScan` 定義](https://raw.githubusercontent.com/ros2/common_interfaces/rolling/sensor_msgs/msg/LaserScan.msg)
3. `ros2 run tf2_ros tf2_echo base_link <実際のframe_id>` で固定TFの位置と向きを確認する。RVizのFixed Frameを `base_link` にして、既知の方向に置いた物体が対応する方向に表示されることを確認する。[ROS 2 TF CLI](https://github.com/ros2/geometry2/blob/rolling/tf2_ros/doc/cli_tools.rst)

## URDFの変換行列

Homogeneous transformation matrices between consecutive frames.
Convention: URDF RPY (XYZ extrinsic / ZYX intrinsic).

## Notation

### Frames

| Index | Link |
|-------|------|
| $L_{0}$ | base_link |
| $L_{1}$ | steering_link_steering_link |
| $L_{2}$ | steering_link_steering_link_2 |
| $L_{3}$ | steering_link_steering_link_3 |
| $L_{4}$ | omni_wheel_link_omni_wheel_link |
| $L_{5}$ | omni_wheel_link_omni_wheel_link_2 |
| $L_{6}$ | omni_wheel_link_omni_wheel_link_3 |
| $L_{7}$ | top_gear_link_1 |
| $L_{8}$ | top_gear_link_1_2 |
| $L_{9}$ | top_gear_link_1_3 |
| $L_{10}$ | bottom_gear_link_7 |
| $L_{11}$ | bottom_gear_link_7_2 |
| $L_{12}$ | bottom_gear_link_7_3 |
| $L_{13}$ | 1_wheel_link |
| $L_{14}$ | main_bevel_1_link |
| $L_{15}$ | main_bevel_2_link_3 |
| $L_{16}$ | 1_wheel_link_2 |
| $L_{17}$ | main_bevel_1_link_2 |
| $L_{18}$ | main_bevel_2_link_2 |
| $L_{19}$ | 1_wheel_link_3 |
| $L_{20}$ | main_bevel_1_link_3 |
| $L_{21}$ | main_bevel_2_link |

### Joint Variables

| Variable | Joint | Type | From | To |
|----------|-------|------|------|----|
| $q_{1}$ | steering_link_1 | continuous (rad) | $L_{0}$ | $L_{1}$ |
| $q_{2}$ | steering_link_2 | continuous (rad) | $L_{0}$ | $L_{2}$ |
| $q_{3}$ | steering_link_3 | continuous (rad) | $L_{0}$ | $L_{3}$ |
| $q_{4}$ | omniwheel_link_right | continuous (rad) | $L_{0}$ | $L_{4}$ |
| $q_{5}$ | omniwheel_link_left | continuous (rad) | $L_{0}$ | $L_{5}$ |
| $q_{6}$ | omniwheel_link_center | continuous (rad) | $L_{0}$ | $L_{6}$ |
| $q_{7}$ | top_gear_link_1 | continuous (rad) | $L_{0}$ | $L_{7}$ |
| $q_{8}$ | top_gear_link_2 | continuous (rad) | $L_{0}$ | $L_{8}$ |
| $q_{9}$ | top_gear_link_3 | continuous (rad) | $L_{0}$ | $L_{9}$ |
| $q_{10}$ | bottom_gear_link_1 | continuous (rad) | $L_{0}$ | $L_{10}$ |
| $q_{11}$ | bottom_gear_link_2 | continuous (rad) | $L_{0}$ | $L_{11}$ |
| $q_{12}$ | bottom_gear_link_3 | continuous (rad) | $L_{0}$ | $L_{12}$ |
| $q_{13}$ | wheel_link_1 | continuous (rad) | $L_{1}$ | $L_{13}$ |
| $q_{14}$ | bevel_top_link_1 | continuous (rad) | $L_{1}$ | $L_{14}$ |
| $q_{15}$ | bevel_bottom_link_3 | continuous (rad) | $L_{1}$ | $L_{15}$ |
| $q_{16}$ | wheel_link_2 | continuous (rad) | $L_{2}$ | $L_{16}$ |
| $q_{17}$ | bevel_top_link_2 | continuous (rad) | $L_{2}$ | $L_{17}$ |
| $q_{18}$ | bevel_bottom_link_2 | continuous (rad) | $L_{2}$ | $L_{18}$ |
| $q_{19}$ | wheel_link_3 | continuous (rad) | $L_{3}$ | $L_{19}$ |
| $q_{20}$ | bevel_top_link_3 | continuous (rad) | $L_{3}$ | $L_{20}$ |
| $q_{21}$ | bevel_bottom_link_1 | continuous (rad) | $L_{3}$ | $L_{21}$ |

Shorthand: $c_i = \cos(q_i)$, $s_i = \sin(q_i)$

### Kinematic Tree

```
L0: base_link
  |-- [continuous] steering_link_1 (q1)
  |   L1: steering_link_steering_link
  |     |-- [continuous] wheel_link_1 (q13)
  |     |   L13: 1_wheel_link
  |     |-- [continuous] bevel_top_link_1 (q14)
  |     |   L14: main_bevel_1_link
  |     +-- [continuous] bevel_bottom_link_3 (q15)
  |         L15: main_bevel_2_link_3
  |-- [continuous] steering_link_2 (q2)
  |   L2: steering_link_steering_link_2
  |     |-- [continuous] wheel_link_2 (q16)
  |     |   L16: 1_wheel_link_2
  |     |-- [continuous] bevel_top_link_2 (q17)
  |     |   L17: main_bevel_1_link_2
  |     +-- [continuous] bevel_bottom_link_2 (q18)
  |         L18: main_bevel_2_link_2
  |-- [continuous] steering_link_3 (q3)
  |   L3: steering_link_steering_link_3
  |     |-- [continuous] wheel_link_3 (q19)
  |     |   L19: 1_wheel_link_3
  |     |-- [continuous] bevel_top_link_3 (q20)
  |     |   L20: main_bevel_1_link_3
  |     +-- [continuous] bevel_bottom_link_1 (q21)
  |         L21: main_bevel_2_link
  |-- [continuous] omniwheel_link_right (q4)
  |   L4: omni_wheel_link_omni_wheel_link
  |-- [continuous] omniwheel_link_left (q5)
  |   L5: omni_wheel_link_omni_wheel_link_2
  |-- [continuous] omniwheel_link_center (q6)
  |   L6: omni_wheel_link_omni_wheel_link_3
  |-- [continuous] top_gear_link_1 (q7)
  |   L7: top_gear_link_1
  |-- [continuous] top_gear_link_2 (q8)
  |   L8: top_gear_link_1_2
  |-- [continuous] top_gear_link_3 (q9)
  |   L9: top_gear_link_1_3
  |-- [continuous] bottom_gear_link_1 (q10)
  |   L10: bottom_gear_link_7
  |-- [continuous] bottom_gear_link_2 (q11)
  |   L11: bottom_gear_link_7_2
  +-- [continuous] bottom_gear_link_3 (q12)
      L12: bottom_gear_link_7_3
```

## Transforms

## steering_link_1

$L_{0}$ **base_link** -> $L_{1}$ **steering_link_steering_link** (continuous)
  Variable: $q_{1}$

- **origin xyz**: (-0.395827, -0.228531, -0.054772) m
- **origin rpy**: (-3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{0}_{1}(q_{1}) = T_{fixed} \cdot R_{axis}(q_{1})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & -0.395827 \\
0 & -1 & 0 & -0.228531 \\
0 & 0 & -1 & -0.054772 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{1}) = \begin{bmatrix}
c_{1} & -s_{1} & 0 & 0 \\
s_{1} & c_{1} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## steering_link_2

$L_{0}$ **base_link** -> $L_{2}$ **steering_link_steering_link_2** (continuous)
  Variable: $q_{2}$

- **origin xyz**: (0.071778, -0.228531, -0.054772) m
- **origin rpy**: (-3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{0}_{2}(q_{2}) = T_{fixed} \cdot R_{axis}(q_{2})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & 0.071778 \\
0 & -1 & 0 & -0.228531 \\
0 & 0 & -1 & -0.054772 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{2}) = \begin{bmatrix}
c_{2} & -s_{2} & 0 & 0 \\
s_{2} & c_{2} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## steering_link_3

$L_{0}$ **base_link** -> $L_{3}$ **steering_link_steering_link_3** (continuous)
  Variable: $q_{3}$

- **origin xyz**: (-0.162025, 0.176427, -0.054772) m
- **origin rpy**: (-3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{0}_{3}(q_{3}) = T_{fixed} \cdot R_{axis}(q_{3})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & -0.162025 \\
0 & -1 & 0 & 0.176427 \\
0 & 0 & -1 & -0.054772 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{3}) = \begin{bmatrix}
c_{3} & -s_{3} & 0 & 0 \\
s_{3} & c_{3} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## omniwheel_link_right

$L_{0}$ **base_link** -> $L_{4}$ **omni_wheel_link_omni_wheel_link** (continuous)
  Variable: $q_{4}$

- **origin xyz**: (-0.257625, -0.28639, -0.061) m
- **origin rpy**: (-1.570796, 0, 1.570796) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{0}_{4}(q_{4}) = T_{fixed} \cdot R_{axis}(q_{4})$ where:

$$
T_{fixed} = \begin{bmatrix}
0 & 0 & -1 & -0.257625 \\
1 & 0 & 0 & -0.28639 \\
0 & -1 & 0 & -0.061 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{4}) = \begin{bmatrix}
c_{4} & -s_{4} & 0 & 0 \\
s_{4} & c_{4} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## omniwheel_link_left

$L_{0}$ **base_link** -> $L_{5}$ **omni_wheel_link_omni_wheel_link_2** (continuous)
  Variable: $q_{5}$

- **origin xyz**: (-0.066425, -0.286391, -0.061) m
- **origin rpy**: (1.570796, 0, 1.570796) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{0}_{5}(q_{5}) = T_{fixed} \cdot R_{axis}(q_{5})$ where:

$$
T_{fixed} = \begin{bmatrix}
0 & 0 & 1 & -0.066425 \\
1 & 0 & 0 & -0.286391 \\
0 & 1 & 0 & -0.061 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{5}) = \begin{bmatrix}
c_{5} & -s_{5} & 0 & 0 \\
s_{5} & c_{5} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## omniwheel_link_center

$L_{0}$ **base_link** -> $L_{6}$ **omni_wheel_link_omni_wheel_link_3** (continuous)
  Variable: $q_{6}$

- **origin xyz**: (-0.162025, -0.309145, -0.061) m
- **origin rpy**: (1.570796, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{0}_{6}(q_{6}) = T_{fixed} \cdot R_{axis}(q_{6})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & -0.162025 \\
0 & 0 & -1 & -0.309145 \\
0 & 1 & 0 & -0.061 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{6}) = \begin{bmatrix}
c_{6} & -s_{6} & 0 & 0 \\
s_{6} & c_{6} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## top_gear_link_1

$L_{0}$ **base_link** -> $L_{7}$ **top_gear_link_1** (continuous)
  Variable: $q_{7}$

- **origin xyz**: (-0.008768, -0.210895, -0.04661) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{0}_{7}(q_{7}) = \begin{bmatrix}
c_{7} & -s_{7} & 0 & -0.008768 \\
s_{7} & c_{7} & 0 & -0.210895 \\
0 & 0 & 1 & -0.04661 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## top_gear_link_2

$L_{0}$ **base_link** -> $L_{8}$ **top_gear_link_1_2** (continuous)
  Variable: $q_{8}$

- **origin xyz**: (-0.340281, -0.167594, -0.04661) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{0}_{8}(q_{8}) = \begin{bmatrix}
c_{8} & -s_{8} & 0 & -0.340281 \\
s_{8} & c_{8} & 0 & -0.167594 \\
0 & 0 & 1 & -0.04661 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## top_gear_link_3

$L_{0}$ **base_link** -> $L_{9}$ **top_gear_link_1_3** (continuous)
  Variable: $q_{9}$

- **origin xyz**: (-0.137025, 0.097854, -0.04661) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{0}_{9}(q_{9}) = \begin{bmatrix}
c_{9} & -s_{9} & 0 & -0.137025 \\
s_{9} & c_{9} & 0 & 0.097854 \\
0 & 0 & 1 & -0.04661 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bottom_gear_link_1

$L_{0}$ **base_link** -> $L_{10}$ **bottom_gear_link_7** (continuous)
  Variable: $q_{10}$

- **origin xyz**: (-0.315281, -0.210895, -0.03411) m
- **origin rpy**: (-3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{0}_{10}(q_{10}) = T_{fixed} \cdot R_{axis}(q_{10})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & -0.315281 \\
0 & -1 & 0 & -0.210895 \\
0 & 0 & -1 & -0.03411 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{10}) = \begin{bmatrix}
c_{10} & -s_{10} & 0 & 0 \\
s_{10} & c_{10} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bottom_gear_link_2

$L_{0}$ **base_link** -> $L_{11}$ **bottom_gear_link_7_2** (continuous)
  Variable: $q_{11}$

- **origin xyz**: (0.016232, -0.167594, -0.03461) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{0}_{11}(q_{11}) = \begin{bmatrix}
c_{11} & -s_{11} & 0 & 0.016232 \\
s_{11} & c_{11} & 0 & -0.167594 \\
0 & 0 & 1 & -0.03461 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bottom_gear_link_3

$L_{0}$ **base_link** -> $L_{12}$ **bottom_gear_link_7_3** (continuous)
  Variable: $q_{12}$

- **origin xyz**: (-0.187025, 0.097854, -0.03461) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{0}_{12}(q_{12}) = \begin{bmatrix}
c_{12} & -s_{12} & 0 & -0.187025 \\
s_{12} & c_{12} & 0 & 0.097854 \\
0 & 0 & 1 & -0.03461 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## wheel_link_1

$L_{1}$ **steering_link_steering_link** -> $L_{13}$ **1_wheel_link** (continuous)
  Variable: $q_{13}$

- **origin xyz**: (-0.02629, 0.006256, 0.000035) m
- **origin rpy**: (-1.570796, 0, 1.336264) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{13}(q_{13}) = T_{fixed} \cdot R_{axis}(q_{13})$ where:

$$
T_{fixed} = \begin{bmatrix}
0.232388 & 0 & -0.972623 & -0.02629 \\
0.972623 & 0 & 0.232388 & 0.006256 \\
0 & -1 & 0 & 0.000035 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{13}) = \begin{bmatrix}
c_{13} & -s_{13} & 0 & 0 \\
s_{13} & c_{13} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_top_link_1

$L_{1}$ **steering_link_steering_link** -> $L_{14}$ **main_bevel_1_link** (continuous)
  Variable: $q_{14}$

- **origin xyz**: (-0.00003, -0.000018, -0.017394) m
- **origin rpy**: (3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{14}(q_{14}) = T_{fixed} \cdot R_{axis}(q_{14})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & -0.00003 \\
0 & -1 & 0 & -0.000018 \\
0 & 0 & -1 & -0.017394 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{14}) = \begin{bmatrix}
c_{14} & -s_{14} & 0 & 0 \\
s_{14} & c_{14} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_bottom_link_3

$L_{1}$ **steering_link_steering_link** -> $L_{15}$ **main_bevel_2_link_3** (continuous)
  Variable: $q_{15}$

- **origin xyz**: (-0.00003, -0.000018, 0.017464) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{1}_{15}(q_{15}) = \begin{bmatrix}
c_{15} & -s_{15} & 0 & -0.00003 \\
s_{15} & c_{15} & 0 & -0.000018 \\
0 & 0 & 1 & 0.017464 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## wheel_link_2

$L_{2}$ **steering_link_steering_link_2** -> $L_{16}$ **1_wheel_link_2** (continuous)
  Variable: $q_{16}$

- **origin xyz**: (0.01681, -0.02116, 0.000035) m
- **origin rpy**: (1.570796, 0, 0.670401) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{2}_{16}(q_{16}) = T_{fixed} \cdot R_{axis}(q_{16})$ where:

$$
T_{fixed} = \begin{bmatrix}
0.783573 & 0 & 0.6213 & 0.01681 \\
0.6213 & 0 & -0.783573 & -0.02116 \\
0 & 1 & 0 & 0.000035 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{16}) = \begin{bmatrix}
c_{16} & -s_{16} & 0 & 0 \\
s_{16} & c_{16} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_top_link_2

$L_{2}$ **steering_link_steering_link_2** -> $L_{17}$ **main_bevel_1_link_2** (continuous)
  Variable: $q_{17}$

- **origin xyz**: (0.000035, -0.000004, -0.017394) m
- **origin rpy**: (3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{2}_{17}(q_{17}) = T_{fixed} \cdot R_{axis}(q_{17})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & 0.000035 \\
0 & -1 & 0 & -0.000004 \\
0 & 0 & -1 & -0.017394 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{17}) = \begin{bmatrix}
c_{17} & -s_{17} & 0 & 0 \\
s_{17} & c_{17} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_bottom_link_2

$L_{2}$ **steering_link_steering_link_2** -> $L_{18}$ **main_bevel_2_link_2** (continuous)
  Variable: $q_{18}$

- **origin xyz**: (0.000035, -0.000004, 0.017464) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{2}_{18}(q_{18}) = \begin{bmatrix}
c_{18} & -s_{18} & 0 & 0.000035 \\
s_{18} & c_{18} & 0 & -0.000004 \\
0 & 0 & 1 & 0.017464 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## wheel_link_3

$L_{3}$ **steering_link_steering_link_3** -> $L_{19}$ **1_wheel_link_3** (continuous)
  Variable: $q_{19}$

- **origin xyz**: (-0.019092, -0.019127, 0.000035) m
- **origin rpy**: (1.570796, 0, -0.785398) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{3}_{19}(q_{19}) = T_{fixed} \cdot R_{axis}(q_{19})$ where:

$$
T_{fixed} = \begin{bmatrix}
0.707107 & 0 & -0.707107 & -0.019092 \\
-0.707107 & 0 & -0.707107 & -0.019127 \\
0 & 1 & 0 & 0.000035 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{19}) = \begin{bmatrix}
c_{19} & -s_{19} & 0 & 0 \\
s_{19} & c_{19} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_top_link_3

$L_{3}$ **steering_link_steering_link_3** -> $L_{20}$ **main_bevel_1_link_3** (continuous)
  Variable: $q_{20}$

- **origin xyz**: (0, -0.000035, -0.017394) m
- **origin rpy**: (3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{3}_{20}(q_{20}) = T_{fixed} \cdot R_{axis}(q_{20})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & 0 \\
0 & -1 & 0 & -0.000035 \\
0 & 0 & -1 & -0.017394 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{20}) = \begin{bmatrix}
c_{20} & -s_{20} & 0 & 0 \\
s_{20} & c_{20} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_bottom_link_1

$L_{3}$ **steering_link_steering_link_3** -> $L_{21}$ **main_bevel_2_link** (continuous)
  Variable: $q_{21}$

- **origin xyz**: (0, -0.000035, 0.017464) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{3}_{21}(q_{21}) = \begin{bmatrix}
c_{21} & -s_{21} & 0 & 0 \\
s_{21} & c_{21} & 0 & -0.000035 \\
0 & 0 & 1 & 0.017464 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## Global Transform Chains

Transform from root $L_0$ to any link, as product of local transforms along the kinematic chain.

$$T^{0}_{13} = T^{0}_{1}(q_{1}) \cdot T^{1}_{13}(q_{13})\quad (L_0 \to L_{13}: \text{1_wheel_link})$$

$$T^{0}_{14} = T^{0}_{1}(q_{1}) \cdot T^{1}_{14}(q_{14})\quad (L_0 \to L_{14}: \text{main_bevel_1_link})$$

$$T^{0}_{15} = T^{0}_{1}(q_{1}) \cdot T^{1}_{15}(q_{15})\quad (L_0 \to L_{15}: \text{main_bevel_2_link_3})$$

$$T^{0}_{16} = T^{0}_{2}(q_{2}) \cdot T^{2}_{16}(q_{16})\quad (L_0 \to L_{16}: \text{1_wheel_link_2})$$

$$T^{0}_{17} = T^{0}_{2}(q_{2}) \cdot T^{2}_{17}(q_{17})\quad (L_0 \to L_{17}: \text{main_bevel_1_link_2})$$

$$T^{0}_{18} = T^{0}_{2}(q_{2}) \cdot T^{2}_{18}(q_{18})\quad (L_0 \to L_{18}: \text{main_bevel_2_link_2})$$

$$T^{0}_{19} = T^{0}_{3}(q_{3}) \cdot T^{3}_{19}(q_{19})\quad (L_0 \to L_{19}: \text{1_wheel_link_3})$$

$$T^{0}_{20} = T^{0}_{3}(q_{3}) \cdot T^{3}_{20}(q_{20})\quad (L_0 \to L_{20}: \text{main_bevel_1_link_3})$$

$$T^{0}_{21} = T^{0}_{3}(q_{3}) \cdot T^{3}_{21}(q_{21})\quad (L_0 \to L_{21}: \text{main_bevel_2_link})$$

## mini PC用のホイール平面位置TF（2026-12-03）

ROS 2ワークスペースで `colcon build --packages-select swerve_localization` 後に `source install/setup.bash`、`ros2 launch swerve_localization wheel_positions.launch.py` で配信する。確認例は `ros2 run tf2_ros tf2_echo base_link odom_wheel_j6_xy`。既存のLiDAR取付TFと併用できる。

親は機体中心の `base_link`（走行方向+X、左+Y）。子は車体XY面への投影点で、Z=0、姿勢は親と同じ。駆動輪は操舵軸位置で、11月29日CADの3軸中心基準XYを (−CAD Y, CAD X) に変換。前右・前左・後ろの順に (0.134986, −0.233802)、(0.134985, 0.233803)、(−0.269972, 0.000001) m。受動輪は ODOMETRY_GEOMETRY.md の機体設計寸法を使用し、J4 (0.200, 0)、J5 (0.193, −0.080)、J6 (0.193, +0.080) m。車軸高さと走行時の舵角はこの平面位置TFの対象外。
