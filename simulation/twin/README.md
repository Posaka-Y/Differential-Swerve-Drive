# 実機rosbagからシムの係数を決める（デジタルツイン）

流れは bag → 共通データ → 床に対する真値 → 係数の同定 → 同じ指令でシム再生 → 採点 → 次に走る経路の設計。シムの出力も同じ共通データにし、実機とシムを同じ採点器に通す。

| 段 | ファイル | 入力 → 出力 |
|---|---|---|
| 1 読込み | `bag.py` | MCAP → `run.npz` + `run.json` |
| 2 真値とセンサー誤差 | `truth.py` | `run.npz` → `truth.npz` + `sensors.json` |
| 3 同定 | `identify.py`, `plant.py` | `run.npz`, `truth.npz` → `params.json` |
| 4 再生と採点 | `replay.py`, `score.py` | `run.npz`, `params.json` → シムの `run.npz`、`score.json` |
| 5 走行設計 | `design.py` | `params.json`、安全上限 → 次の走行の指令列 |

## 共通データ `run.npz`

時刻 `*_t` は秒（float64）。`(header.stamp − t0_ns)/1e9` とし、受信時刻 log_time は別に残す。中央の時計とセンサーの時計は収録側でROS時刻に換算済み。単位はSI、座標は base_link（x前、y左、反時計回り正）。欠測はNaNで、0で埋めない。

| キー | 形 | 内容 |
|---|---|---|
| `drive_t`, `drive_us` | N | 駆動状態の時刻、中央の時刻 µs |
| `steer_rad`, `wheel_rad_s` | N,3 | 実機の生の符号のまま。車体速度への換算は `run.json` の `wheel_sign`, `front_local_deg`, `position_deg` を使う |
| `current` | N,3,2 | モーターごとの符号付き電流 raw。未収録ならNaN |
| `wheel_cmd_rad_s`, `steer_cmd_rad` | N,3 | 輪ごとの指令。未収録ならNaN |
| `odom_t`, `odom_pose`, `odom_twist` | M / M,3 | 測定輪の推定（x, y, yaw）と車体速度 |
| `imu_t`, `gyro_z`, `accel` | K / K,2 | 角速度 rad/s、加速度 m/s²。座標系は `run.json` の `gyro_frame`（`imu_link` は実機の /imu/data_raw のままで、Zが車体と逆） |
| `scan_t`, `scan` | S / S,1081 | 先頭の点（−135°）の時刻、距離 m。点の間隔は17.361 µs。無効はNaN |
| `current_cmd_raw` | N,3,2 | シムのみ。駆動制御が出した電流指令 raw |
| `floor_pose` | M,3 | シムのみ。`odom_t` での床上の真の姿勢 |
| `cmd_t`, `cmd_twist`, `phase` | C / C,3 / C | 車体速度の指令、試験の段階 |
| `cross_t`, `cross` | X / X,4 | 十字テープ（mm、度）。未検出はNaN |

電流入りのbagでは、発進の前100 ms〜後805 msの1 ms電流（`burst_*`）、5 msごとの輪の指令（`tick_*`）、ローターとPIの内訳（`motor_*`、`*_pi_ff_raw`）なども入る。[全項目の表](../../docs/research/2026-12-20/twin-burst-1.md#追加充足欄)。発進の電流は、50 Hzの `current` でなく `burst_*` を使う。

`run.json` は元bagのSHA-256、版（boot、tag、定数hash）、`source`（real / sim）、幾何、`gyro_frame`、欠落区間、`unavailable`（未収録の信号）を持つ。各信号の受信時刻は `*_log_ns`、受信の順序と欠落は `quality`、往復ごとの除外区間は `legs.<段階>.gaps_s`。全走行で電流が0のままなら未収録とみなす。

## `params.json`

`{"model": 名前, "parameters": {名前: {"value","lo","hi","unit","status","evidence"}}}`。`status` は `fitted`（データが決めた）、`prior`（過去の同定や設計値）、`unidentifiable`（このデータでは決まらない）。決まらない係数を当てはめ値として出さない。

## データの分け方

| 走行 | 使い方 |
|---|---|
| `cross-cycle-20261220-045244`（電流あり、中央DEV7・駆動DEV4） | 往路で同定、復路で検証 |
| `cross-cycle-20261220-034034`（電流なし、中央DEV4・駆動DEV2） | 同定に使わない。別の走行への当てはまりの確認。中身は既に見ているので封印とは呼ばない |
| `cross-cycle-20261220-042214`（発進の1 ms電流なし、中央DEV6・駆動DEV3） | 同定に使わない。開始時の舵が正面から約30〜90°ずれた条件への当てはまりの確認 |
| `cross-cycle-20261220-060349`（電流あり、中央 build 3789674540・駆動 b6101a9e） | 同定に使わない。開始時の舵のずれが0.1°以下の条件への当てはまりの確認 |
| `cross-cycle-20261220-064212`・`064521`・`064806`・`065121`（15・30・45・60 rpm、電流・回転・角度を全区間1 msで欠落なし、止め方は新版） | 第2版の同定の候補。速度ごとの走行抵抗と停止を決める。どれを検証に回すかは、第2版を始める前に固定する |
| `cross-cycle-20261220-050630`（電流あり、045244と同じ版） | 封印。公開済みの帰着差だけを既知とし、波形と電流は開かない。係数を固定した後に1回だけ採点する |

当初は034034の次の走行を封印する予定だったが、それが電流を含む最初の走行だったため、2026-12-20に読む前の段階で同定用へ変えた。

## 実行

ROSは不要。bagの読込みだけ `mcap` と `mcap-ros2-support` を使う（1.7.0、0.7.0で確認）。

```bash
python -m simulation.twin.bag <試験フォルダー> -o .local/twin/<試験名>
python -m simulation.twin.truth .local/twin/<試験名>/run.npz -o .local/twin/<試験名>
cmake -S central_firmware -B tmp/host && cmake --build tmp/host -j4
python -m simulation.twin.replay .local/twin/<試験名>/run.npz -o .local/twin/<試験名>/sim --closed
python -m simulation.twin.score .local/twin/<試験名>/run.npz .local/twin/<試験名>/sim/run.npz -o score.json --html report.html
```

係数の探索は `python -m simulation.twin.identify <run.npz> --config <設定.json> -o <出力先>`。波形が合っても、他の係数で補える場合は `unidentifiable` と出す。[方法と限界](../../docs/research/2026-12-20/twin-lab-3.md)。
