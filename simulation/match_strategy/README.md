# 春ロボ2027の対戦シミュレーター

[作戦帳](../../output/sim-review/match-20261226/README.md)　/　[比較画面](../../output/sim-review/match-20261226/index.html)　/　[条件と結果](../../output/sim-review/match-20261226/results.json)

実機へは接続しない。試合の意思決定はPython標準ライブラリで再現できる。経路の再生成と球・かごの接触試験には別途Isaac Simと上半身のホストライブラリを使う。以下はリポジトリのルートから実行する。

## 早く出る案と4球先行を比べる

[開幕比較と注意点](../../output/sim-review/competition-pace-20261227/README.md)。`opening_race` は既存の審判と対戦モデルで、初回だけ追加球を省く案と、最初の搭載権を使い切ってから残りを補給する案を比較する。元の作戦と走行シムの既定は変更しない。

```bash
W=$(mktemp -d -p tmp opening.XXXXXXXX)
python3 -m simulation.match_strategy.opening_race "$W" --workers 6
```

全比較では [走行回収の記録](../isaac_sim/rolling/RUNNING.md) の赤青 `wheels-rgb-*-plane/trace.jsonl` と同じ作業先の `host/libupper_arm_path.so` を使う。下の `B` はその作業先に合わせる。1行目の処理には Isaac Sim 用の Python、NumPy、SciPy、OpenCV と FCL が必要。Kit や実機は起動しない。

```bash
B=tmp/run-pickup-20261227
export OPENBLAS_NUM_THREADS=1
"$HOME/isaacsim-env/bin/python" -m simulation.match_strategy.opening_limits "$B" "$W" --workers 6
python3 -m simulation.match_strategy.opening_race "$W" --workers 6 --limits "$W/limits.json"
```

`opening_limits` は各球数での退避から入口までを CAD で確認し、開幕の Z 速度だけを仮に変えた場合の引継ぎ時計を求める。戻り球の軌跡を元の試合時計に沿って読み出し、低位置 LiDAR、位置観測、共通軸モデルで走行回収を再計算する。基準の観測 seed 42 で干渉を確認し、別途 7460000 から 128 組で左右両方の旋回案を比較する。後者には全フレームの CAD 検査を含めない。対戦側には開幕の時間だけを反映し、球の回収は対戦モデルの静止球を使う。各群の試合ログは作業先へ保存する。

## 対戦部分を再現する

Python 3.10以降。出力先には新しいディレクトリを使う。CPUの並列数は `--workers` で調整できる。

```bash
mkdir -p tmp
W=$(mktemp -d -p tmp match.XXXXXXXX)
S=simulation/match_strategy
python3 -m unittest discover -s "$S" -t .
python3 -m simulation.match_strategy.experiment --out "$W/fast" --workers 6
python3 -m simulation.match_strategy.depth --run "$W/fast" --workers 6
python3 -m simulation.match_strategy.calibrated --out "$W/rates" --workers 6
python3 -m simulation.match_strategy.counter --run "$W/fast" --rates "$W/rates" --out "$W/final" --workers 6
python3 -m simulation.match_strategy.gate --study "$W/final" --out "$W/gate.json" --workers 6
python3 -m simulation.match_strategy.points --study "$W/final" --out "$W/points.json" --workers 6
python3 -m simulation.match_strategy.encounter --study "$W/final" --out "$W/encounter" --workers 6
```

- [rules.py](rules.py) が得点・同点・搭載権・両軍の球の所在を管理する。試合終了は180秒かポゼッション。得点は各時点の状態から計算する。相手の奪還後も中の球の色は保存する。
- [engine.py](engine.py) が両陣営の動作を1つの時計で進める。完了していない動作は時間切れで打ち切り、相手の搭載通知で当該列からの退出を割り込ませる。初期球、滑り、遮蔽、落球などの乱数列を役割・事象ごとに独立化。同じ比較内で、同じ役割の同種の何回目かの乱数をそろえた。時間ごとに同じ外乱が起きる保証はない。
- [planner.py](planner.py) では各陣営を自陣が西になる座標で計画する。青は180°回転。自分が取れる20点、奪還で相手から外れる点、残っている自色球の点、競合と残り時間を見て列を選ぶ。相手の将来経路や乱数は参照しない。現在のフロント状態と相手の占有は観測できると仮定。先回りは自陣入口外で待機する。旧比較は退出完了を待つ。新比較では接地、把持解除、退出開始、退出完了を別の手掛かりとして扱う。
- [geometry.py](geometry.py) は木枠高さまでの機体投影を使い、3°以下の区間ごとに両端の凸包と回転の弦差で掃引の余裕を下から評価する。軸時刻の圧縮誤差と合成した横ずれ・ヨー誤差を差し引く。全試合での球や対戦相手との接触を完全判定するものではない。

### どの比較を見るか

| プログラム | 検証対象 | seedの先頭と試行数 |
|---|---|---|
| [experiment](experiment.py) | 高速条件。開幕数、列選択、追加球、再補給を探索し上位6系統の再試行・待機を絞る | 2410000で360案×96、2510000で108案×240、固定後2610000で各1,000。別の相手2710000 |
| [depth](depth.py) | 追加4球の順列と全4列、投入時旋回の有無を無外乱で比較。35 mm/s感度、総当たり、単独試走も実施 | 無外乱5,760案、3110000で12案×480、3210000で各1,000、3310000で8×8×192、3410000で各1,000 |
| [calibrated](calibrated.py) | 12/17のZ速度で再探索 | 3510000で288案×96、3610000で72案×240、3710000・3810000・3910000で各1,000、姿勢と速度感度4010000 |
| [counter](counter.py) | 球列の両端での回収と入口外での待機を追加。各速度で探索、同速帯8相手、別速度帯8相手、選抜案自身と比較 | 高速4210000と12/17条件4310000で各30案×480。各先頭に1万・2万・3万を足した独立区間で各1,000。単独外乱4410000 |
| [gate](gate.py) | 入口到着・自色球保持・搭載権1回からの完了時間。自陣奪還は相手の1球入り。相手は退出済み | 4510000より6条件×1,000。両者同じ作戦の確認は4610000より各1万 |
| [points](points.py) | 最初の何本に追加球を入れるかを比較。単独練習と対戦での差を確認 | 4710000から各1,000。別の対戦は4810000、4910000、5010000から各1,000 |
| [encounter](encounter.py) | 相手も早期奪還・先回りを使う場合の再探索 | 高速5300000、12/17条件5400000。各360案×384、+1万で上位12案×1,152、+2万と+3万で各1,000、+4万で直接対戦各2,000 |

[観測条件と新比較](../../output/sim-review/match-20261226/sensing.md)を参照。旧8相手と同じ乱数の感度比較は4220000・4320000から各1,000。新探索は8戦型×4種類の奪還開始条件×2種類の入口外待機の64相手。追加時間は自陣にあるフロントを狙い入口で再確認する時間。実機での搭載認識率や接触時の判定は模擬していない。

比較条件を変えて再探索する際は、評価用の未使用seedも変更する。選抜指標は（勝ち＋0.5×審判判定）÷試合数。順位の同値は平均得点差、停止数、名称の順。退出待ちの対照は `$W/final/summary.json`、追加の奪還比較は `$W/encounter/summary.json`。2D再生は上記試行をseedから再生成する。絞り込み後も複数案を確認しているため、近い順位に優劣の断定はできない。

## 試行32と物理試験

[Isaac Sim環境](../isaac_sim/README.md)、CMake、Cコンパイラが必要。12/23の `af397931`・`c764c686` を含む `8e3ed792` から高速開幕、補正とテストを取り込み、[補正済み試行32](fixtures/trials.json)の再生に必要な数値だけを残した。ファイル内の添字は0。入力は対戦用作戦の前段。赤で画像から推定済みの補正量を青でも回転して使用している。

```bash
P="$HOME/isaacsim-env/bin/python"
I=simulation/isaac_sim
export OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD:$PWD/$I:$PWD/simulation/workbench"
cmake -S "$I" -B "$W/host" -DCMAKE_BUILD_TYPE=Release
cmake --build "$W/host" --target upper_arm_path
LIB="$PWD/$W/host/libupper_arm_path.so"

run_opening() {
  local trial_name="$1"
  shift
  "$P" "$I/camera_four_ball.py" run --library "$LIB" --work "$S/fixtures" --trial 0 --output "$W/$trial_name" "$@"
}
run_opening red32
run_opening blue32 --blue
run_opening red-plane --plane
run_opening blue-plane --blue --plane
"$P" -m simulation.match_strategy.idle_camp --out "$W/idle.json"
```

元の箱床の青 `blue32` はこの環境で異常終了し、`summary.json` にBlue08の脱落が残った。負の対照として保存する。床形状やエンジン版に依存するので、他のエラーを想定済みの失敗として読み飛ばさない。平面接触ではZ=0、材質・かご質量・動的な物体を維持。通し動作は標準で平面を使う。開幕単体の既定床は変更していない。

```bash
for team in red blue; do
  side=()
  if [ "$team" = blue ]; then side=(--blue); fi
  "$P" -m simulation.match_strategy.physical --library "$LIB" --output "$W/standard-$team" "${side[@]}"
  "$P" -m simulation.match_strategy.physical --library "$LIB" --output "$W/short-$team" --near "${side[@]}"
  "$P" -m simulation.match_strategy.physical --library "$LIB" --output "$W/points-$team" --points "${side[@]}"
done
"$P" -m simulation.match_strategy.loaded_front --library "$LIB" --out "$W/loaded.json"
"$P" -m simulation.match_strategy.audit --library "$LIB" --opening "$W/red32/trace.jsonl" \
  --red "$W/standard-red/trace.jsonl" --blue "$W/standard-blue/trace.jsonl" \
  --short-red "$W/short-red/trace.jsonl" --short-blue "$W/short-blue/trace.jsonl" \
  --points-red "$W/points-red/trace.jsonl" --points-blue "$W/points-blue/trace.jsonl" --out "$W/audit.json"
```

[physical.py](physical.py) は試合モデルの時刻、F405の経路補間、台形速度の走行を同じステージに連結。各動作の終端は2 ms単位に切り上げる。最初の押し分けは簡易衝突体、その後は機体・腕・保持を拘束。解放した物体はPhysX。床球を吸着する際は目標中心とのずれ5 mm以内を検査する。負荷による滑りや吸着・把持の成否は判定していない。

[loaded_front.py](loaded_front.py) は相手球入りのフロントを再設置する別試験。球は自由、かごは姿勢拘束。 [audit.py](audit.py) では追加球までの移動区間のCAD包絡、2地点での静止回収、元のメッシュから計算した最大寸法と関節のサンプル間の干渉を別途検査する。全対戦をPhysXで再計算したものではない。

## 小さな入力データを照合する

```bash
"$P" -m simulation.match_strategy.prepare --library "$LIB" --trace "$W/red32/trace.jsonl" --output "$W/course.json"
cmp "$S/course.json" "$W/course.json"
python3 -m simulation.match_strategy.speed "$W/standard-red/trace.jsonl" --out "$W/zr35.json"
cmp "$S/zr35.json" "$W/zr35.json"
# 最後の2行だけ、ローカルの12/17同定データが別途必要
python3 -m simulation.match_strategy.evidence --data .local/firmware/tests/2026-12-17_upper-sysid \
  --trace "$W/standard-red/trace.jsonl" --out "$W/recorded.json"
cmp "$S/recorded.json" "$W/recorded.json"
```

- [course.json](course.json) はUSD、URDF、F405の `arm_path.c` から[生成](prepare.py)。前提のハッシュ、形状、各トレンチの姿勢列と時間、前後の接続姿勢を格納。環境差で比較が一致しなければ、元のステージ・フレーム列・エンジン版を確認する。
- [speed.py](speed.py) と [evidence.py](evidence.py) は同じ姿勢列を保ち、各区間を元の時間と軸ごとの必要秒数の最大値まで伸ばす。ZはURDF座標で上りが正。12/17試行は定速指令に達してから300 msを外し、同じ収録でリミットに触れた以降のデータを使わない。R収納は同等の定速データが足りない。加速度、吸着の失敗、荷重依存の追従、軸間遅れはこの時間伸長のモデル外。
- 対戦モデルは記録から作った動作単位の係数で見積もる。追加球回収と退避の一部は代表動作の係数を流用。100点の物理再生は2 msの入力から改めて時刻を算出。通し再生の得点案は相手なしで最後の退出まで。試合中の条件付き再補給は対戦モデルだけで評価した。

## 比較画面と動画

```bash
OUT="$W/review"
mkdir -p "$OUT"
"$P" -m simulation.match_strategy.sightlines --trace "$W/short-blue/trace.jsonl" --library "$LIB" \
  --out "$OUT/sightlines.json" --html "$OUT/sightlines.html"
python3 -m simulation.match_strategy.report --work "$W" --run "$W/fast" --rates "$W/rates" --counter "$W/final" --encounter "$W/encounter" --out "$OUT"
cp output/sim-review/match-20261226/{README.md,sensing.md,offsets.md,advisor.md} "$OUT/"
node "$S/render.cjs" "$W/standard-red" "$OUT/possession-red.mp4"
node "$S/render.cjs" "$W/short-red" "$OUT/possession-short-red.mp4"
node "$S/render.cjs" "$W/points-red" "$OUT/points-red.mp4"
```

HTMLの生成と利用はオフライン。Node.js、Playwright、Chromiumは描画検査と動画化時のみ必要。録画にはWebGLとH.264対応のFFmpegも使う。既存の実行ファイルを使う場合は `CHROMIUM_PATH` と `FFMPEG` を指定する。出力済みの動画は上書きしない。画面はチームの座標と離散イベントを補間し、球の移動は状態変化で表示する。動画は[SWERVE TRACEの軽量CAD](../../tools/health_monitor/README.md)を用い、車輪の回転とグリッパー開度は参考表示。実測ログや実機の運転許可を表すものではない。

## ずらされたかごの試験

[かごずれの結果と試験条件](../../output/sim-review/match-20261226/offsets.md)　/　[経路を比較](../../output/sim-review/match-20261226/offsets.html)　/　[観察用GUI](../../tools/health_monitor/opponent.html)

上記の平面床の開幕と比較画面に続けて実行する。`W`、`P`、`LIB`、`S`、`PYTHONPATH`、`OUT` は前節のものを使う。格子の計算だけならPython標準ライブラリで動く。合成走査はNumPy、SciPyを含む環境で実行する。かご配置を変える試験では、新しい作業先を使う。

```bash
D="$W/offset"
mkdir -p "$D"
python3 -m simulation.match_strategy.offset_study --out "$D/grid.json"
"$P" -m simulation.match_strategy.offset_cad --red "$W/red-plane/trace.jsonl" --blue "$W/blue-plane/trace.jsonl" --library "$LIB" --output "$D/cad.json"
"$P" -m simulation.match_strategy.offset_cad --red "$W/red-plane/trace.jsonl" --blue "$W/blue-plane/trace.jsonl" --library "$LIB" --watch --output "$D/observation.json"
"$P" -m simulation.match_strategy.loaded_front --displaced --library "$LIB" --out "$D/shifted.json"
"$P" -m simulation.match_strategy.offset_scan --out "$D/scan-guarded" --workers 6
"$P" -m simulation.match_strategy.offset_cargo_scan --out "$D/check-blind" --seed 6510000 --workers 8
"$P" -m simulation.match_strategy.offset_cargo_scan --out "$D/cargo-blind" --seed 6610000 --workers 8
for side in 0 1; do
  "$P" -m simulation.match_strategy.offset_camp --library "$LIB" --side "$side" --out "$D/camp-$side"
done
for c in 0 5; do
  "$P" -m simulation.match_strategy.camp_margin --library "$LIB" --centre-mm "$c" "$c" --out "$D/camp-$c-envelope.json"
done
"$P" -m simulation.match_strategy.offset_replay --library "$LIB" --out "$D/replay"
python3 -m simulation.match_strategy.offset_report --work "$D" --out "$OUT"
node "$S/render.cjs" "$D/replay" "$OUT/offset-red.mp4"
node "$S/check-review.cjs" "$OUT/index.html" "$W/screenshots"
"$P" -m unittest discover -s "$S" -t .
"$P" -m unittest tools.localization.test_lidar_mesh_basket
```

ROS 2のテストだけがスキップされるときは、Jazzyを読み込んだ環境で `ros2_ws/src/dsd_ros2` をPythonの検索先に追加する。今回の検証ではIsaac SimのPython 3.12環境と同梱Jazzyを利用した。次の設定はこのテストに限って使う。

```bash
R=$("$P" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"] + "/isaacsim/exts/isaacsim.ros2.core/jazzy")')
ROS_DISTRO=jazzy AMENT_PREFIX_PATH="$R" LD_LIBRARY_PATH="$R/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
  PYTHONPATH="$PWD:$PWD/ros2_ws/src/dsd_ros2:$R/rclpy" "$P" -m unittest -v tools.localization.test_lidar_mesh_basket
```

- [displaced.py](displaced.py) は観測中心から縁に正対する車体の向きを解き、弧の内部極値を含めてトレンチ境界を検査する。真値を使うのは評価側。[offset_study.py](offset_study.py) が赤青全列の格子を生成する。格子の横ずれはフィールドの+Yが第1側。前後は相手側が正。CAD、PhysXとキャンプ試験は自陣が西になる座標を用いる。
- [offset_cad.py](offset_cad.py) は低い部分の事前判定と腕・車体の区間検査、`--watch` は観測姿勢への移動を比較する。[loaded_front.py](loaded_front.py) の `--displaced` で12種の位置と推定誤差を追加。基準の中央設置は引数なしのまま。[offset_replay.py](offset_replay.py) は同じ処理から球と車体を同期した動画用の時系列を生成する。
- [offset_scan.py](offset_scan.py) は木枠と網の合成走査による10条件の対照。集計の `settled` は3走査一致、`isolated` は前景検査を追加。`all` は幾何余裕5 mmに仮の位置誤差5 mmを足した判定。`isolated_sensitivity` の `radial_bound_mm=10` は誤差10 mmを加算した主比較で、`proxy["5"]` が把持の仮条件に合う件数。`_static` は測定後の移動誤差だけをゼロにする。
- [offset_cargo_scan.py](offset_cargo_scan.py) は連続一様な2,000配置ごとに4つの球配置を同じ乱数で比較。開発と独立評価のseedを分ける。`_clear` が前景検査あり。床球で遮られた場合は測定結果だけを数え、経路は評価しない。
- [offset_camp.py](offset_camp.py) は1試行ごとにKitを起動し、開幕指令を固定したまま自陣キャンプを移動。収納数とCAD判定を別記し、不成立の試行も報告する。[camp_margin.py](camp_margin.py) は静的な位置誤差の正方形全体に対する余裕を調べる。
- [offset_report.py](offset_report.py) で詳細格子を埋め込んだHTMLと数値集計を生成する。観察画面は [report.py](report.py) がSWERVE TRACEの単一ファイルを複製する。判定や表示は本番ROSノードや対戦エンジンの入力を変更しない。

## 次のトレンチの提案

[作戦提案の根拠](../../output/sim-review/match-20261226/advisor.md)

### 所要時間の表

[advisor.py](advisor.py) は [gate.py](gate.py) の開始位置、対象列、吸着口の有無を指定できるようにして使う。従来の呼出しは引き続き入口からの球保持試験。準備済みの `W`、`P`、`LIB`、`OUT`、`S` を使う。

```bash
python3 -m simulation.match_strategy.advisor --out "$OUT/advisor-times.json" --workers 6
cmp "$OUT/advisor-times.json" output/sim-review/match-20261226/advisor-times.json
node tools/health_monitor/test_lane_advisor.cjs
```

数値を意図して更新する場合は集計と両方の実装を照合する。候補の時間表を[ブラウザー版](../../tools/health_monitor/opponent.html)と[Android版](../../mobile/android/src/org/dsd/monitor/LaneAdvisor.java)に内蔵し、通信と切り離す。ブラウザーの定数は集計ファイルとテストで一致を検査する。Androidとの照合は[モバイルのテスト](../../mobile/README.md#開発)を使う。
### かごの駒と手入力

```bash
node simulation/match_strategy/check-baskets.cjs output/sim-review/match-20261226/opponent.html
node tools/health_monitor/test_basket_input.cjs
```

[タッチ操作試験](check-baskets.cjs)はChromiumのタッチイベントを使い、開始位置、解放、横断、取りやめ、連打、2本指、誤った列、キーボード選択、赤青の訂正、履歴の復元を確認する。第2引数を追加すると画面の保存先を指定できる。[JVMとの照合](../../mobile/README.md#開発)では同じ28,800通りの変位と中断判定を通す。

### 作戦提案の対戦試験

```bash
python3 -m simulation.match_strategy.advisor_games --workers 6 --out "$OUT/advisor-games.json"
python3 -m simulation.match_strategy.advisor_games --intent --workers 6 --out "$OUT/advisor-intent.json" --chart
node "$S/check-review.cjs" "$OUT/index.html" "$W/screenshots"
```

- [advisor_table.cjs](advisor_table.cjs) は観察画面から純粋な候補選択処理を読み、候補外・中央・相手得点の3状態×4列、起点5つ、残り0〜180秒の選択表を作る。確定した盤面の比較なので、両者の現在の位置関係、退出と得点は正解を与える。未知の列への案内はこの表に入れず、別のUI試験で検査する。
- [advisor_games.py](advisor_games.py) は同じシナリオで選択表だけを交換して180秒戦を比較する。上昇未完了での時間切れや搭載時の停止を搭載前に戻す感度評価は終了後だけに適用する。`--intent` では相手の入口への移動中に人工的な1列の予想を渡し、予想の対象を除外した条件とも比較する。`--chart` は同じ出力先の2つのJSONから[比較画面](../../output/sim-review/match-20261226/advisor-results.html)を作る。
- [所要時間と結果の読み方](../../output/sim-review/match-20261226/advisor.md)。実機の行動を予約したり、実機から手入力を自動補完したりする機能は持たない。
