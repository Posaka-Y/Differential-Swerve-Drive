# Differential Swerve Drive MPC

2026-12-21、ホストとJazzy SILで検証。実機未評価。既定の `feedforward` は従来のチャンク生成を使用する。MPCも追従、配分、停止の権限は中央に残す。

## 起動と入力

```bash
ros2 launch dsd_ros2 robot.launch.py mode:=field sim:=true planner_mode:=mpc route:=figure8
```

ミッションでは route の代わりに `use_mission:=true` を指定する。Planner のパラメータは `mpc_horizon=20`、`mpc_l1_margin=0.95`（利用率）、`mpc_max_accel_mps2=9.0`、`mpc_max_jerk_mps3=180.0`。実装は [mpc_planner.py](../../ros2_ws/src/dsd_ros2/dsd_ros2/mpc_planner.py)。Python 標準ライブラリとリポジトリ内の定数、軌道、通信モジュールだけを使う。

- odom 座標系の静止円を /mpc/obstacles に std_msgs/String で送る。例は `[{"x":1.0,"y":0.0,"radius":0.25}]`。単位は m。最新リストを保持し、空配列で解除する。既定の追加半径は 0。必要な車体分は送信側で加算するか Python API の robot_radius を設定する。FieldBounds は中心位置の範囲。
- WaypointTrajectory と名前付き相対経路に対応する。MovingTargetReference は Python API で等速目標の位置から機体座標の捕球点を一定ヨーで回転して引く。到達時刻の探索は行わない。
- /odom の機体速度を世界座標へ回転する。/joint_states の steering_link_1〜3 が揃えば低速始動の先頭2点で舵角に直交する速度を ±0.001 m/s に投影し、大きな不整合時に初期並進ジャークも抑える。

## モデルと数値解法

[Nguyen らの TinyMPC](https://arxiv.org/abs/2310.16985) の ADMM 分割と [Diehl, Bock, Schlöder の RTI](https://doi.org/10.1137/S0363012902400713) を参考にした有限区間実装。[Cipriano, Oriolo, Cherubini の SWMR 追従](https://www.ugovricerca.uniroma1.it/publication/29423) と同じく操舵特異点を扱う。ここでの減衰逆算と閾値は中央の実装に合わせた。

各軸 x, y, ψ の状態は位置・速度・加速度、入力は一定ジャーク。h = 0.02 s、N = 20 で 0.40 s 先まで解く。内部状態の順は x, y, ψ, vx, vy, ω, ax, ay, α。

```text
A = [[1,h,h²/2],[0,1,h],[0,0,1]]     B = [h³/6,h²/2,h]ᵀ
J = Σ(k=0..N−1) ||x[k+1]−r[k+1]||²_Q + ||u[k]−uref[k]||²_R
Q = diag(40000,180,1) per axis         R = 0.00012
M = 1/(R + ρu + BᵀP_next B)           K = M BᵀP_next A
P = Q + ρI + AᵀP_next A − KᵀK/M
```

終端 P は Q + ρI。全軸で同じ表を共有する。初期化時に無制約用と ADMM 用（ρ = 40、ρu = 0.0001）の表を作り、オンラインでは線形項の後退と状態の前進を O(N) で実行する。前回解を1段ずらして線形化し、無制約最適解から射影を開始する。制約を満たせばそのまま採用する。初回は最大2回、以後は1回の線形化。各回で最大10回の ADMM 更新、残差閾値 1e−4、反復予算は合計8 ms。射影は実行可能点を素通しし、それ以外は補正項付き Dykstra を最大10周する。

### 差動制約

`DRIVE` の3モジュールの座標を (X,Y) とする。線形化点のヨーと角速度を ψ₀, ω₀ として

```text
v = R(−ψ₀) [vx,vy]ᵀ
vi = v + ω [−Y,X]ᵀ
ai = R(−ψ₀) [ax,ay]ᵀ + ω₀ [v_y,−v_x]ᵀ + α [−Y,X]ᵀ
s = |vi₀|     t = vi₀/s     n = (−t_y,t_x)
md = 60 (t·vi) / (2π r drive_ratio)
ms = 30 s (n·ai) / (π steer_ratio (s²+0.04²))
```

s ≤ 0.001 m/s は中央と同じ停止扱い。各輪で ±md ±ms ≤ 0.95 × 422.1 rpm の4面と |ms| ≤ 90 / steer_ratio を使う。非線形検算は各点の実際のヨー、角速度、速度で再計算し、中央と同じく操舵を ±540 deg/s に制限してから加算する。max_ratio の分母は余裕を引く前の 422.1 rpm。

固定初期点を除き、速度・加速度円、角速度・角加速度上下限、ジャーク箱、円の接平面と矩形境界を適用する。正面から円に向かう対称な場合は進行方向の法線に滑らかな迂回参照を作る。反復後はジャークと加速度を制限して再積分し、必要に応じ加速度をゼロに戻す軌道や減速軌道との間で二分探索する。

### 時刻と限界

中央時刻 now + 40 ms の予約状態に、now の実測と予測の差を40 ms先まで外挿して加える。通常ゲインは 0.00001、位置差 0.12 m、ヨー差 0.5 rad、並進速度差 0.8 m/s のいずれかを超えたら 0.8。加速度は引き継ぐ。通常は近似的に C² 連続で、外乱補正時には位置・速度の差を許す。先頭3段の並進係数を直接送信し、二次のヨーには α + h α̇/2 を送って終端角速度を合わせる。計画変更、セッション変更、取消で履歴を消去する。

固定初期点からの制動距離不足や反復打切りでは制約充足を保証できない。有限回の射影は近似で、ノード間の衝突や大域的な経路も保証しない。非有限入力や位置制約違反が残ると静止参照に戻し fallback_count を増やす。静止参照は非常停止を代替しない。mpc_stats の残差は再積分前、max_ratio は再積分後。時間予算は反復を止める基準であり、後処理や OS の割込みを含む実時間保証はない。

## 検証

[試験コード](../../ros2_ws/src/dsd_ros2/test/test_mpc_planner.py)。通常の Python で9件成功、ROS 依存2件をスキップ。figure8 の先頭から1回予熱後、20 ms刻み200回のアダプタ処理（参照生成・パック込み）は平均 0.767675 ms、P95 0.784128 ms、最大 1.257036 ms。制約が常に活性な最悪条件の値ではない。

Jazzy でミッション統合、既存 E2E、ノード試験を含む30件成功。10 ms刻みの stepped CentralBridge、走行開始から経路終了までの /odom と同時刻の経路位置との距離を集計。GNU ld --wrap で CMake ホストビルドを一時ディレクトリに再リンクし、実際の coordinate_twist の出力を記録した。ファームのソース変更なし。

| 経路 | planner_mode | RMS mm | 最大 mm | 最小 common_scale | fallback |
|---|---|---:|---:|---:|---:|
| figure8 | feedforward | 4.277259 | 9.573739 | 1.0 | 0 |
| figure8 | mpc | 4.272255 | 9.572810 | 1.0 | 0 |
| axis_cycle | feedforward | 12.204256 | 71.191523 | 1.0 | 0 |
| axis_cycle | mpc | 10.832477 | 60.593475 | 1.0 | 0 |

再現はリポジトリ直下で行う。

```bash
export PYTHONPATH=.:ros2_ws/src/dsd_ros2
python3 -m unittest ros2_ws/src/dsd_ros2/test/test_mpc_planner.py -v
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j4
bash simulation/isaac_sim/run_ros2.sh --python -m unittest ros2_ws/src/dsd_ros2/test/{test_mpc_planner,test_planner_mission_integration,test_e2e_ros2_sil,test_ros2_nodes}.py -v
```
