# 開幕からの走行回収を再現する

[結果と動画](../../../output/sim-review/run-pickup-20261227/README.md) · [車体静止の単球試験](README.md)

押し出し方を変える場合は [複数球の探索と手元への引継ぎ](CONTACTS.md) を参照。以下は比較の基準として残した固定探索帯の手順。

実機の制御経路には接続しない。既存の開幕 4 球がキャンプに入ったら、同じステージで、最初に押し出した球を腕で追いながら走行する。評価の終点は球を保持した車体がトレンチに入ったところ。フロントのかご搬送・投入は含まない。

## 実行

リポジトリ直下から実行する。Isaac Sim、NumPy、SciPy、OpenCV、FCL、trimesh、CMake と C/C++ ツールチェーンを使う。RGB は既存の `blender` 実行環境を使用する。1 条件ごとに Kit プロセスが終了する。同じ引数で再実行するとその作業先の記録を更新する。

```bash
W=tmp/run-pickup-20261227/repro
D=simulation/isaac_sim
PY="$HOME/isaacsim-env/bin/python"
export PYTHONPATH="$PWD:$PWD/$D:$PWD/simulation/workbench${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=1
cmake -S "$D" -B "$W/host" -DCMAKE_BUILD_TYPE=Release
cmake --build "$W/host" --target upper_arm_path dsd_sim_control -j4
export UPPER_ARM_PATH="$PWD/$W/host/libupper_arm_path.so"
"$PY" -m unittest test_driveby_pickup test_rolling_pickup test_pickup_descent_gate
"$PY" "$D/blender_replay/cad_export.py" "$W/eye"

# 主試験と、同じ駆動・同じ入口での直行
"$PY" -u -m rolling.running_field "$W" rgb --wheels --plane
"$PY" -u -m rolling.running_field "$W" rgb --wheels --plane --blue
"$PY" -u -m rolling.running_field "$W" direct --wheels --plane
```

以下は床・箱・走行軌道の対照。2 件の未達も結果として保存する。異常終了時にはログと `summary.json` を確認する。箱条件は `continuation.reason=image_error`、標準床の青は `failure` に 1 球目がキャンプ外だったことを記録した。

```bash
"$PY" -u -m rolling.running_field "$W" rgb
"$PY" -u -m rolling.running_field "$W" rgb --plane
"$PY" -u -m rolling.running_field "$W" rgb --plane --blue
"$PY" -u -m rolling.running_field "$W" direct
"$PY" -u -m rolling.driveby_trials "$W" --count 100
# 以下の2条件は評価未達時に非ゼロ終了する。
"$PY" -u -m rolling.running_field "$W" rgb --wheels --plane --box
"$PY" -u -m rolling.running_field "$W" rgb --blue
```

動画には Node.js、Playwright、Chromium、FFmpeg が必要。必要に応じて `CHROMIUM_PATH` と `FFMPEG` を指定する。動画は上書きしない。実行フォルダーの JSON、同梱の Three.js と機体 GLB、撮影済みの画像だけを使い、外部への配信は行わない。

```bash
O="$W/review"
mkdir -p "$O"
node "$D/rolling/render.cjs" "$W/wheels-rgb-red-plane" "$O/pass-red.mp4" realtime
node "$D/rolling/render.cjs" "$W/wheels-rgb-red-plane" "$O/driveby-red.mp4" film
node "$D/rolling/render.cjs" "$W/wheels-rgb-blue-plane" "$O/driveby-blue.mp4" film
node "$D/rolling/render.cjs" "$W/wheels-rgb-red-plane" "$W/strips" strip
"$PY" -m rolling.running_report "$W" "$O"
```

## データと時刻

- [running_field.py](running_field.py) が[既存の試行32](../../match_strategy/fixtures/trials.json)の補正済み経路を 12/17 速度条件で展開し、[開幕試験](../fast_four_ball.py)の終了時に処理を引き継ぐ。開幕中は押し出し用の外形と計画姿勢を使う。4 球目解放後に 1 秒の静止区間がある。車体の動力学はこの静止姿勢から開始する。別置きしておいた 3 輪の物理モデルを一度だけその姿勢に初期化し、最初の接線方向にあらかじめ操舵済みとした。球やかごの再配置はしない。
- `trace.jsonl` は開幕のフィールド座標、`intercept.json` は引継ぎからの相対秒、m、rad。青側はフィールド中心で 180° 回したチーム座標にそろえる。青の実際の球名と時刻は `summary.json` の `continuation` で照合する。`camera` は露光時刻と検出結果、`eye/images/` は当該画像。物理ステップ 2 ms、参照値 10 ms、撮影 30 Hz。
- [approach.py](approach.py) が車体移動中の反転 LiDAR の正面 ±90° を 0.25° ごとに模擬する。高さ 39.8 mm、40 Hz、各ビームの原点と方位で木枠・かご・球の先頭反射を計算。球は走査中の短い区間だけ等速近似、かごは下部の円近似。既存の [移動補正・円弧検出](../../../tools/localization/lidar_objects.py)を使う。球 ID を渡さず、南側から戻る外側の球の探索帯（X 0.66〜0.92 m、Y 1.35〜2.25 m）から選ぶ。1 走査の候補全体が 20 mm 未満に収まるときだけ、割れた輪郭として統合する。12 走査以上、0.4 秒以上の履歴を要求する。LiDAR の色は未知のため手先で自色を再確認する。
- 経路は推定した球の中心を等速外挿し、そこから CAD 上の腕先ベクトルを引いた円弧。車体を毎秒 0.53 rad で旋回させ、並進と回転による先端の動きを相殺する。接続には位置・速度・加速度が連続する多項式を使う。走行開始から 1.80 秒までが探索、4.50 秒からカメラ追尾、6.60 秒で回収カーブが終わる。間に合わなければ降下しない。
- [chassis.py](chassis.py) はホスト用 `dsd_sim_control`、車輪の接地と受動オムニの摩擦モデルを使用。既定の 12/7 RC 比較用コアと 12/10 駆動プロファイルを使用し、制御 1 ms を 2 回分平均して PhysX に渡す。追従は既知の走行参照の 40 ms 先の速度と、シム位置誤差への比例補正（5 /s）。[軸同定](servo.py)で生成した参照値に物理関節を追従させる。Z 位置駆動の静的沈み込み 8.8 mm を補償した。
- [intercept.py](intercept.py) はこの試験専用の移動条件を持つ。露光時の姿勢を補間して odom に球を保存し、腕先の速度指令から車体並進と旋回による速度を引く。吸着待ち後は保持点を車体座標で固定する。[driveby.py](driveby.py) は水平差 5 mm・相対速度 25 mm/s・継続 100 ms、観測鮮度 100 ms の既存条件を使用。試し上げには新しい画像が必要。直行の分岐は回収判断前だけで、異常中止後に再発進しない。
- [cup.py](cup.py) はシム上でのみ吸着口の閉じた干渉箱を、上側の箱と CAD の 144 個の凸包に置き換える。中心に置いた半径 32.5 mm の球が最初に接する位置から着座高さを求める。元の URDF と C の干渉ガードは維持する。保持は 200 ms の位置・速度・高さ条件を満たした場合だけ仮想拘束を使い、解除後の物理や空気力はモデル化しない。
- [running_guard.py](running_guard.py) と [running_report.py](running_report.py) が相手なしの場で、腕の干渉、木枠と低部凸包、引継ぎの連続性、同じ球の変位、接触中の誤差、持ち上げ後の画像、入口を越えた車体後端を検査する。[driveby_trials.py](driveby_trials.py) は直行試験で記録した球の自由転動を再利用する別の感度試験。位置と速度が観測できた場合の数値比較で、既存カメラの実機性能を表さない。
