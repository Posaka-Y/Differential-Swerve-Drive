# 転がるサプライを1個拾う

開幕からの走行回収は [複数球の LiDAR 探索と手元カメラへの引継ぎ](CONTACTS.md) と [固定探索帯の基準試験](RUNNING.md) へ。ここでは車体を止めた比較試験を扱う。

[判定と比較結果](../../../output/sim-review/rolling-20261227/README.md) · [2視点の再生](../../../output/sim-review/rolling-20261227/index.html) · [動画](../../../output/sim-review/rolling-20261227/pickup.mp4)

車体静止、手先カメラの画角に自色球が入ったところから、100 mm 試験高さまで。単発要求ごとに `Pickup` を作るオフライン試験。実機や ROS 2 の指令経路は持たない。既存の [静止球回収](../ball_pickup.py) と [開幕の鉛直降下条件](../fast_four_ball.py) は変更しない。

## 再現

リポジトリ直下で実行する。既存の Isaac Sim 用 Python 環境に NumPy、SciPy、OpenCV、FCL、USD が必要。ビルドに CMake と C コンパイラを使う。テスト・数値比較は Isaac Sim アプリの起動なし。下記の作業先は Git 管理外。

```bash
W=tmp/rolling-20261227/run
D=simulation/isaac_sim
PY="$HOME/isaacsim-env/bin/python"
export PYTHONPATH="$PWD:$PWD/$D:$PWD/simulation/workbench${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=1
cmake -S "$D" -B "$W/host" -DCMAKE_BUILD_TYPE=Release
cmake --build "$W/host" --target upper_arm_path -j4
UPPER_ARM_PATH="$PWD/$W/host/libupper_arm_path.so" "$PY" -m unittest test_rolling_pickup
"$PY" -u -m rolling.study "$W" sweep
```

最初の動作確認は末尾に `--trials 2` を付けると短い。比較資料を作るときは既定の 100 回を使う。各条件の明細を `sweep-群名.json`、完了時に集計を `sweep.json` に保存する。

```bash
# 実フィールドの球だけを自由転動させる。ヘッドレスの別プロセス。
"$PY" -u -m rolling.rollout "$W"
"$PY" -u -m rolling.study "$W" surfaces
# Blender の実行名は blender。機体とフィールドを既存の USD から書き出す。
"$PY" "$D/blender_replay/cad_export.py" "$W/eye"
"$PY" -u -m rolling.study "$W" cad
"$PY" -u -m rolling.study "$W" optics
```

`native.npz` と `plane.npz` は刻み 2 ms の球の変位・高さ・速度・角速度。`cad` は画像から制御を閉じ、全試行の軌跡、露光と検出、工程遷移、採点を個別 JSON に保存する。`optics` は 112 枚の独立した床球試験。画像は `eye/images/` にある。画像の生成時間は動作時間に含めず、露光から受信までの遅延は別に与える。

動画と再生ページには Node.js、Playwright の Chromium、FFmpeg が必要。外部配信・CDN は使わない。作業先の同名動画は上書きしない。必要に応じて `CHROMIUM_PATH` と `FFMPEG` に実行ファイルを指定する。

```bash
node "$D/rolling/render.cjs" "$W" "$W/strip" strip
node "$D/rolling/render.cjs" "$W" "$W/pickup.mp4" film
"$PY" -m rolling.report "$W" "$W/review"
```

## 入出力と退避

- [vision.py](vision.py) は半解像度 RGB8、露光時刻、同じ時計の odom と関節帰還を受け取る。露光を挟む標本間隔は最大 20 ms。世代の不一致・欠損は無効観測にする。自色判別と初回捕捉には既存の [円弧検出](../perception/occluded_ball.py) を使う。追尾確立後は下側の色境界に対し、レイから中心までの垂直距離が半径 32.5 mm となるように解く。短い輪郭、不安定な解、大きい残差は除く。
- [sequence.py](sequence.py) は 100 Hz で `tick(now, feedback, frame, check_reach)` を呼ぶ。時刻は秒、座標は odom 上の m、速度は m/s。新着なしは `None`、新しい画像に候補なしは `points=()`。古い画像を現在時刻で再送しない。候補が近接したら最近傍に乗り換えず、その試行を終了する。初回は入力した概略位置から 60 mm 以内、追尾中は予測から 25 mm 以内で照合し、75 mm 以内の同色候補が複数なら見送る。
- 過去 0.60 秒の位置から速度を推定し、0.45 秒以上の観測で降下を検討する。35 mm/s 制限比較では 0.80 秒と 0.60 秒。追尾開始は最短 5 枚・120 ms。降下には既存の [DescentGate](../pickup_descent_gate.py) と速度帰還、連続する新しい 3 枚以上・100 ms 以上の実測ずれ、降下・吸着待ち・上昇の干渉確認を使う。画像の有効期間はどちらも 100 ms。
- 追い越し判定では、予測より球が遅れ、2枚続けて先端が進行方向に先行した場合、次の撮影周期までに 5 mm を超えるか調べる。なめらかな減速でも遅れが出るため、最新点を除く等加速度近似と直近 4 枚の移動も照合する。急停止の検出は遅れやすい。撮影時のずれと制御時の見積もりのどちらでも中止できる。
- 接触高さは球が吸着口に収まる姿勢を基準にする。200 ms 追従し、26 mm まで試し上げ。16 mm 以上で床球仮説より吸着口仮説を支持する新規 3 枚が必要。上昇中も保持を調べ、100 mm に達した画像と帰還の両方で完了する（許容 1 mm）。試し上げ失敗と途中脱落を区別する。
- 終了後は `finished` が立ち、そのインスタンスは新しい参照値を返さない。`skip` は降下前、`stop` は降下以降の中止。オフラインではそこで計算を打ち切る。実機の制動距離、負荷を保持した停止、退避動作、再始動の許可はこの試験の対象外。

## モデルの由来

[arm.py](arm.py) で `fast_four_ball.Robot` の URDF 順逆運動学と既存 C 腕経路判定を使用。毎周期の腕と車体の干渉を確認し、詳細試験では木枠・キャンプと実際の FK も照合する。静止位置は (1.0, 1.90, −70°)、初期 θ は −110°。R は URDF 座標、相対センサーの伸展正とは逆符号である。[servo.py](servo.py) は J503/J505 の CAD 接触値で座標を変換し、共通の `axis_servo.c` と [upper_sysid.py](../upper_sysid.py) の 1 ms 積分器を使う。実測由来は Z/R の単軸モデルとゲイン。100 Hz で生成する速度参照、θ 応答、吸着の成否条件はシム上の仮定。

[axes_20261217.json](axes_20261217.json) は 12/17 の `6e8ee084` の 74 収録を [同定手順](../../../output/sim-review/sysid-lidar-20261226/README.md) と同じ 5 群で再同定した値。Z と R は `upper_sysid.run_identification` 出力の `z_axis` と `r_axis`、各軸の `params` と `stroke_mm` は `load_sysid_dataset` で読んだ `z_basic_5` の 13、`r_basic` の 19 から取得した。R は既存指令等価モデル。変更後の共通計算で全 101 区間の 6 出力列が変更前とバイト単位で一致した。原点、個体の生ログ、実機への指令は含まない。

[bench.py](bench.py) が観測生成と正解の採点を分ける。球の真値は画像描画・模擬観測・接触条件・採点にのみ使う。吸着中は横ずれを保存した仮想拘束であり、気流・吸い込み・球の変形・落下後の反発は解かない。球との衝突による進路変化、遠方の球の探索、走行しながらの回収、キャンプまでの搬送も別課題。
