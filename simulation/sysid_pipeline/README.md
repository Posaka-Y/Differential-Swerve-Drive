# V3 オフライン同定

```sh
python3 -m tools.bagpack export-sysid run.mcap --dt 0.005 --out sysid_dataset
python3 -m simulation.sysid_pipeline fit sysid_dataset --out fit
python3 -m simulation.sysid_pipeline validate fit
python3 -m simulation.sysid_pipeline export-profile fit --out candidate
```

manifest.json に入力 SHA-256 と刻みを保存する。drive_sysid と odom_sysid は CSV と同名列の NPZ（欠測は空欄と NaN）。共通秒グリッド上で直近値を最大 max(0.1秒, 2刻み) 保持する。収録周期以下の刻みを選ぶ。駆動は source_t の重複を除外し、長い欠測をまたぐ区間を除く。時刻は受信基準でセンサーの遅延補正は含まない。

## 必要信号

- 標準 /state/drive の motor_current_a は絶対値和で方向が消える。指令がなければ同定不能として drive は空、検証は false。追加の契約 JSON に符号付き current_cmd_a と wheel_rad_s、または motor_a_rad_s, motor_b_rad_s, current_a_cmd_a, current_b_cmd_a を各3要素で記録する。後者は減速後の軸で A/B 個別、差の半分を drive、和の半分を steer とする。全ゼロ軸は除外。モード別は有効係数であり、混合運動で摩擦が独立とは限らない。
- /localization/pose は独立な base_link 基準姿勢、/imu/data_raw は z 角速度を使用。JSON なら x_m, y_m, yaw_rad と gyro_rad_s。測定輪には /odom、/state/odom または /central/state に追加した符号補正済み j4_m_s, j5_m_s, j6_m_s が必要。姿勢差分を中点方位と正本の測定輪位置で射影し、区間平均に対して reference = scale × (measurement − bias) を推定。bias はジャイロのみ。補正残差が 0.1 m/s 超の連続区間を J4 または pair として記録。融合済み姿勢を用いる場合は独立検証にならない。

## モデルと判定

先頭70%で J dω/dt + B ω + Fc tanh(ω/ω0) = Kt I を前進差分と最小二乗で推定。--omega0 は既定 1 rad/s。--kt は既定 1 で、実際の Nm/A を与えるまで係数は電流換算値。後半30%は連続区間の初速から開ループで計算し、速度および速度積分位置の RMSE と R² を記録。位置は独立した角度計測ではない。validate は保存済み指標を再判定し、駆動の全対象が推定でき両 R² が各0.8以上なら終了値0。オドメトリは別評価。実機の合否とは独立。

sysid_report.md は4096バイト以内。candidate_sim_profile.json の drive_hold は compare.py の PLANTS に渡せる軸別7値。rpm と電流単位に換算（--units-per-amp は仮定値819.2）。静止摩擦は動摩擦と同値、遅れ1 tick、不均衡と角度オフセット0と仮定。trajectory_replay.json の routes.bag.samples は Isaac Sim の curve_field_reference.json と同じ8列。/odom と車輪速度が揃う時刻のみ、速度倍率1。export-profile は検証状態を保持した sim_model_profile.json を別途出力し、既存同名ファイルを拒否する。シミュレータや実機の設定は更新しない。
