# 走行回収での残差 PPO

[比較結果](../../../output/sim-review/ppo-pickup-20261227/README.md) · [同時再生](../../../output/sim-review/ppo-pickup-20261227/index.html) · [元の走行回収](../rolling/RUNNING.md)

シム専用。車体と腕を分けて学習し、数値試験と 3 輪駆動 PhysX でそれぞれ単独・併用を確認する。既存の動作は引数を付けなければ同じ。実機に接続する機能、運転許可、制御ゲイン、吸着判定には変更なし。

## 付属モデルでの試験

リポジトリ直下、Isaac Sim 用 Python と CMake、C/C++ コンパイラを使用。既存のシム環境に NumPy、SciPy、OpenCV、FCL が必要。学習には PyTorch を使う。CPU で実行できる。推論コードは NumPy と既存シムの依存だけで動く。

```bash
W=tmp/ppo-pickup-20261227/repro
D=simulation/isaac_sim
P="$D/rolling_rl/policies"
B=tmp/run-pickup-20261227
INPUT="$B/direct-red-native/intercept.json"
PY="$HOME/isaacsim-env/bin/python"
export PYTHONPATH="$PWD:$PWD/$D:$PWD/simulation/workbench${PYTHONPATH:+:$PYTHONPATH}"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
cmake -S "$D" -B "$W/host" -DCMAKE_BUILD_TYPE=Release
cmake --build "$W/host" --target upper_arm_path dsd_sim_control -j4
export UPPER_ARM_PATH="$PWD/$W/host/libupper_arm_path.so"
"$PY" -m unittest test_rolling_rl test_driveby_pickup test_rolling_pickup test_pickup_descent_gate
```

`INPUT` は既存の直行比較で球を回収せずに記録した 10 ms 間隔の球位置。記録が手元にない場合は [既存の手順](../rolling/RUNNING.md) で `B` を準備し、別プロセスで `"$PY" -m rolling.running_field "$B" direct` を実行する。取得後に正解の位置を方策に渡すことはない。

```bash
# 学習済みの重みを使う短い再生。全比較には --count 256 を指定する。
"$PY" -m rolling_rl.evaluate "$W" "$INPUT" "$W/smoke" --bundled --count 2 --jobs 4
# 3 輪駆動・カメラによる赤側。別の Kit プロセスで --blue を加えると青。
"$PY" "$D/blender_replay/cad_export.py" "$W/eye"
"$PY" -m rolling.running_field "$W" rgb --wheels --plane --return-policy "$P/fixed.json"
```

`--return-policy` には固定版または `$P/return.json`、`--arm-policy` には `$P/arm-31.json` を指定できる。両方指定すると併用。無指定の保存先に重ねないように、結果はそれぞれ `return-`、`arm-`、`both-` で始まるフォルダーへ出す。固定版と可変版を両方記録するときは、次節のように作業先を分ける。

## 再学習と評価

学習・評価ごとに新しい出力先を指定する。全数値試行は CPU 上での独立プロセス並列。報酬を受け取る前の方策には実際の球位置、球 ID、正解の速度、成功フラグを渡さない。

```bash
for seed in 31 47 73; do
  "$PY" -u -m rolling_rl.train "$W" "$INPUT" "$W/seed$seed" --seed "$seed" --jobs 10
done
"$PY" -u -m rolling_rl.turn_train "$W/turn43" --seed 43
"$PY" -m rolling_rl.path_compare "$W/turn43"
"$PY" -u -m rolling_rl.evaluate "$W" "$INPUT" "$W/holdout" --jobs 10
```

- [腕](policy.py) は軸に沿う方向と周方向に分けた目標位置差、速度差、走行補償後の目標速度の 6 入力。バイアスなしの 6→32→32→2 の出力を tanh で制限。50 ms ごとと工程変化時に更新し、100 Hz で向きを変換する。各成分の上限は位置合わせ時 14、降下時 5 mm/s。変えるのは XY 速度参照だけ。吸着待ち、試し上げ、上昇、停止の判断は既存側で行う。
- [腕の学習](train.py) は 64 試行ごとに更新。時刻ゼロの方策は補正ゼロ。各 4,096 試行で、対角ガウス分布からサンプルし、tanh 前の確率比で PPO を計算する。クリップ幅 0.2、割引率 0.985、GAE の λ は 0.93。各区間の真の位置差と滑り、経過時間、補正量にコストを置き、最後の判断に保持進入 +4、未達 −4 を加える。行動がない試行は更新に含めず、検証では未達として残す。8 更新ごとに同じ検証 64 条件で平均報酬を比較。主評価は最初の seed 31、47 と 73 は学習のばらつきの確認用。
- [車体の学習](turn_train.py) は有効な LiDAR 観測後に 1 回だけ経路パラメータを決める 1 ステップの PPO。行動に使うのは円弧終端の予測 XY と XY 速度。512 条件 × 360 更新。所要時間と 2 つの中間制御点を選ぶ 7 出力で、7 次の曲線の両端で位置・速度・加速度をつなぐ。候補を 101 点で評価し、旋回・操舵・モーター回転数・速度・加速度・低速にコストを置く。検証 512 条件で不採用を短縮ゼロとする平均短縮を選択基準にした。個々の案を通しの PhysX で学習したわけではない。
- [経路の適用](departure.py) では最大 2 ms 間隔で再計算する。今回の向き直り区間に対する比較条件は操舵 60 rpm、モーター 100 rpm、並進 0.08〜0.75 m/s、旋回 1.5 rad/s、並進加速度 0.70 m/s²、角加速度 1.90 rad/s²。外れた候補は元の曲線を使う。固定版は正規化した入力がゼロのときの出力。候補の形状補正が固定でも、始点・速度・向きは推定した球の軌道から毎回計算する。
- [数値評価](evaluate.py) はグループごとに未使用の seed 950000、951000、952000、953000 から各 256 件。全方式で同じ入力を使用。過去の比較番号 127000 台、学習用 3100000・4700000・7300000 台、モデル選択用 830000 台とは分離。出力に実行ごとの判定、同じ入力での成否の変化、両方で成功した組の精度、10 種の異常・見送り条件を残す。

## 物理試験と資料の再生成

`B` の比較元は [元の試験](../rolling/RUNNING.md) の平面床・3 輪駆動 RGB 赤青。この 2 試行と、下の各条件を用いる。Blender を `blender` として呼び出せる環境が必要。赤の腕単独は保持位置の逸脱で終了コード 1 が予想される。その場合も `summary.json` と `intercept.json` を確認する。他のプロセスと同じ作業先で同名の条件を同時実行しない。

```bash
mkdir -p "$W/fixed"
ln -s ../host "$W/fixed/host"
ln -s ../eye "$W/fixed/eye"
for team in red blue; do
  colour=()
  if [ "$team" = blue ]; then colour=(--blue); fi
  "$PY" -m rolling.running_field "$W" rgb --wheels --plane "${colour[@]}" --arm-policy "$W/seed31/selected.json"
  "$PY" -m rolling.running_field "$W" rgb --wheels --plane "${colour[@]}" --return-policy "$W/turn43/departure.json"
  "$PY" -m rolling.running_field "$W" rgb --wheels --plane "${colour[@]}" --arm-policy "$W/seed31/selected.json" --return-policy "$W/turn43/departure.json"
  "$PY" -m rolling.running_field "$W/fixed" rgb --wheels --plane "${colour[@]}" --return-policy "$W/turn43/fixed.json"
done
"$PY" -m rolling_rl.report "$W" "$B"
node "$D/rolling/render.cjs" "$W" "$W/paired-red.mp4" film
"$PY" -m rolling_rl.report "$W" "$B" --out "$W/review"
```

動画は Playwright、Chromium、FFmpeg を使用する。必要なら `CHROMIUM_PATH` と `FFMPEG` を指定する。左右の時刻とカメラは共通で、関節・車輪の角度は記録から補間する。

### 再現性と追加観測条件

同じモデルを使い、赤側で腕単独を再実行、さらに観測の乱数だけを 20261227 に変えた基準・固定版を比較する。走行と上半身の同時動作は引き続きシム限定。

```bash
X="$W/repeat"
mkdir -p "$X"
ln -s ../host "$X/host"
ln -s ../eye "$X/eye"
"$PY" -m rolling.running_field "$X" rgb --wheels --plane --arm-policy "$W/seed31/selected.json"
"$PY" -m rolling.running_field "$X" rgb --wheels --plane --seed 20261227
"$PY" -m rolling.running_field "$X" rgb --wheels --plane --seed 20261227 --return-policy "$W/turn43/fixed.json"
"$PY" -m rolling_rl.report "$W" "$B" --out "$W/review" --repeat
```

腕の seed 31 は同じ乱数と学習条件で `--jobs 8` に変えて再現性を検証できる。別の保存先を指定し、`selected.json` の一致と `history.jsonl` の所要時間以外の一致を確認する。
